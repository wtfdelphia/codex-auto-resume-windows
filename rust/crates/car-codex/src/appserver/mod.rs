//! `codex/appserver.py`: the App Server, spoken to for exactly three things and closed again.
//!
//! A finite separate stdio server, opened for one call and shut: it reads the usage or deletes one queued message
//! this product itself queued. `PROTOCOL_METHODS` is the whole of what it may be asked. The lines it writes are the
//! reference's bytes (`json.dumps(payload, ensure_ascii=False, allow_nan=False)` and the `\r\n` a text-mode pipe
//! writes on Windows); the lines it reads are decoded as a text-mode pipe decodes them (UTF-8 with replacement,
//! universal newlines) and counted in characters, as `readline(LINE_LIMIT + 1)` counts them.

use car_platform::spawn::Child;
use std::io::{BufRead, BufReader, Read, Write};
use std::process::ChildStdin;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{Receiver, RecvTimeoutError, SyncSender, TrySendError, sync_channel};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use car_machine::compat::{LoadsError, loads, raw_decode};
use car_machine::json::{Int, Map, Options, Str, Value, to_string};
use car_machine::pytext::{decimal_value, is_space};
use car_machine::pyval;

use crate::errors::{Error, Result};
use crate::system::object;
use crate::transport::Backend;
use crate::usage::parse_usage;

mod helper;
mod oversize;
mod reader;
mod relay;

pub use helper::*;
pub use oversize::*;
pub use reader::*;
pub use relay::{NO_ACCOUNT_MESSAGES, RELAY_METHODS, no_account};

/// The only App Server methods the finite helper may call.
pub const PROTOCOL_METHODS: [&str; 3] = [
    "initialize",
    "account/rateLimits/read",
    "thread/queue/delete",
];
/// NU11 (NU11-13-DESIGN 1.3): the one method of A2's second way. It is NOT a member of [`PROTOCOL_METHODS`] - the
/// generic `call("thread/queue/add")` stays `protocol_method_not_allowed` - and is written only by
/// [`Helper::queue_add`], the typed add core's send makes inside its launch guard.
pub const ROUTE_METHODS: [&str; 1] = ["thread/queue/add"];
pub const METHOD_UNKNOWN: &str = "protocol_method_unknown";
pub const REFUSED: &str = "protocol_request_refused";
/// The codes that mean Codex answered, and not in a way this version knows.
pub const BROKEN: [&str; 4] = [
    "protocol_home_mismatch",
    "protocol_platform_mismatch",
    METHOD_UNKNOWN,
    "protocol_reply_unknown",
];
const METHOD_NOT_FOUND: i64 = -32601;
const INVALID_REQUEST: i64 = -32600;
/// A line up to LINE_LIMIT characters is parsed whole; a longer one is read to its newline keeping its ends.
pub const LINE_LIMIT: usize = 1024 * 1024;
pub const KEPT: usize = 64 * 1024;
/// The one word an answer too large to keep carries.
pub const OVERSIZE: &str = "_oversize";
/// How long one call waits for its answer, in seconds.
pub const CALL_SECONDS: f64 = 25.0;
/// How long the helper is given to end once its input is closed, and again once it is ended.
pub const EXIT_SECONDS: f64 = 4.0;
/// How long the reader is waited for at the end.
pub const JOIN_SECONDS: f64 = 1.0;
/// How many answers wait for their caller before the reader stops.
pub const RESPONSES: usize = 64;

/// What the helper last met, by method: (code, the count that orders them).
pub type Results = Vec<(String, (String, u64))>;

struct Noted {
    results: Results,
    sequence: u64,
}

static RESULTS: Mutex<Noted> = Mutex::new(Noted {
    results: Vec::new(),
    sequence: 0,
});

fn noted() -> std::sync::MutexGuard<'static, Noted> {
    RESULTS
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
}

/// A fresh process's `RESULTS` (for the harness and tests).
pub fn reset() {
    let mut held = noted();
    held.results.clear();
    held.sequence = 0;
}

/// This process's `RESULTS`, as they are now.
pub fn results() -> Results {
    noted().results.clone()
}

/// Replace this process's `RESULTS` (for the harness and tests, as a test assigns the reference's dict).
pub fn set_results(results: Results) {
    let mut held = noted();
    held.sequence = results.iter().map(|(_, (_, at))| *at).max().unwrap_or(0);
    held.results = results;
}

fn put(results: &mut Results, method: &str, entry: (String, u64)) {
    match results.iter_mut().find(|(each, _)| each == method) {
        Some(slot) => slot.1 = entry,
        None => results.push((method.to_owned(), entry)),
    }
}

/// `_unknown(error, method)`: whether Codex's error answer says it does not know the method.
pub fn unknown(error: &Value, method: &str) -> bool {
    let Value::Object(error) = error else {
        return false;
    };
    let (code, message) = (
        error.get("code").unwrap_or(&Value::Null),
        error.get("message").unwrap_or(&Value::Null),
    );
    let Value::Int(code) = code else {
        return false;
    };
    if code.as_i64() == Some(METHOD_NOT_FOUND) {
        return true;
    }
    let named = format!("`{method}`");
    code.as_i64() == Some(INVALID_REQUEST)
        && matches!(message, Value::Str(text)
            if contains(text, "unknown variant") && contains(text, &named))
}

fn contains(text: &Str, needle: &str) -> bool {
    let hay: Vec<u32> = text.code_points().collect();
    let needle: Vec<u32> = needle.chars().map(|c| c as u32).collect();
    hay.windows(needle.len().max(1))
        .any(|window| window == needle.as_slice())
        || needle.is_empty()
}

/// `_note(backend, method, code)`: keep what the helper met for `method`.
pub fn note(backend: &mut Backend, method: &str, code: &str) {
    let entry = {
        let mut held = noted();
        held.sequence += 1;
        let entry = (code.to_owned(), held.sequence);
        put(&mut held.results, method, entry.clone());
        entry
    };
    put(&mut backend.protocol_results, method, entry);
}

/// `last_result(method, results)`: what the helper last met for `method` - its own call's code, or the start's where
/// that came after it - or None where it has not been asked here.
pub fn last_result(method: &str, results: Option<&Results>) -> Option<String> {
    let global;
    let results = match results {
        Some(results) => results,
        None => {
            global = noted().results.clone();
            &global
        }
    };
    let find = |name: &str| {
        results
            .iter()
            .find(|(each, _)| each == name)
            .map(|(_, entry)| entry.clone())
    };
    let (own, start) = (find(method), find("initialize"));
    if let Some(start) = &start
        && start.0 != "ok"
        && own.as_ref().is_none_or(|own| start.1 > own.1)
    {
        return Some(start.0.clone());
    }
    own.map(|own| own.0)
}

// ------------------------------------------------------------------------------------------------ the helper
/// What a protocol session writes to: the helper's input, shared by the caller and the reader.
type Input = Arc<Mutex<Option<ChildStdin>>>;

/// What a text-mode pipe opened with `errors="replace"` writes of a value's texts: each lone surrogate as `?`.
fn replaced(value: &Value) -> Value {
    let text = |text: &Str| {
        if text.has_surrogate() {
            let kept: String = text
                .code_points()
                .map(|point| char::from_u32(point).unwrap_or('?'))
                .collect();
            Str::new(&kept)
        } else {
            text.clone()
        }
    };
    match value {
        Value::Str(each) => Value::Str(text(each)),
        Value::Array(items) => Value::Array(items.iter().map(replaced).collect()),
        Value::Object(map) => Value::Object(
            map.iter()
                .map(|(key, each)| (text(key), replaced(each)))
                .collect(),
        ),
        other => other.clone(),
    }
}

/// `_write(payload)`: `json.dumps(payload, ensure_ascii=False, allow_nan=False)` and a new line, through the
/// helper's text-mode input (UTF-8, `errors="replace"`): a lone surrogate - an echoed request id can hold one - is
/// written as `?`, never refused.
fn write_line(input: &Input, payload: &Value) -> Result<()> {
    let text = match to_string(payload, &Options::wire()) {
        Ok(text) => text,
        Err(car_machine::json::Error::Surrogate) => to_string(&replaced(payload), &Options::wire())
            .map_err(|_| Error::Python("ValueError"))?,
        Err(_) => return Err(Error::Python("ValueError")),
    };
    let mut held = input
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    let stream = held.as_mut().ok_or(Error::Os)?;
    // A text-mode pipe on Windows writes "\n" as "\r\n".
    let bytes = text.replace('\n', "\r\n").into_bytes();
    stream.write_all(&bytes)?;
    stream.write_all(b"\r\n")?;
    stream.flush()?;
    Ok(())
}

/// Where the reader's lines are written (the reference's `logging.getLogger(__name__).info`, a child of the product's
/// logger): the log of a process that set one up - the watcher's - and nowhere in a process with none.
pub type LogLine = Arc<dyn Fn(&str) + Send + Sync>;

static LOG: Mutex<Option<LogLine>> = Mutex::new(None);

/// The watcher hands its log here as it is made (car-watcher `api::set_log`).
pub fn set_log(sink: LogLine) {
    *LOG.lock().unwrap_or_else(|poisoned| poisoned.into_inner()) = Some(sink);
}

/// How many of the reader's latest lines `SAID` keeps: a server that keeps sending oversize lines holds no more.
pub const SAID_KEPT: usize = 64;

/// The reader's latest lines (at most `SAID_KEPT`), for the harness that asks what was logged; the log has them all.
pub static SAID: Mutex<Vec<String>> = Mutex::new(Vec::new());

/// One line the reader's logger is told: written to the process's log and kept among the latest in `SAID`.
pub fn said(line: &str) {
    let sink = LOG
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
        .clone();
    if let Some(sink) = sink {
        sink(line);
    }
    let mut kept = SAID.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
    kept.push(line.to_owned());
    let extra = kept.len().saturating_sub(SAID_KEPT);
    kept.drain(..extra);
}

/// `Protocol`: a finite separate stdio server that reads the usage or deletes one owned queue item.
pub struct Protocol<'a> {
    pub backend: &'a mut Backend,
    process: Option<Child>,
    input: Input,
    answers: Option<Receiver<Map>>,
    reader: Option<std::thread::JoinHandle<()>>,
    /// `process.stdout.close()`, as the reader sees it.
    closed: Arc<AtomicBool>,
    sequence: i64,
    /// What the last error answer was: METHOD_UNKNOWN or REFUSED.
    pub refusal: Option<&'static str>,
    /// Relay mode: whether the last error answer was a refusal for no account ([`no_account`]).
    pub no_account: bool,
}

impl<'a> Protocol<'a> {
    /// `__enter__`: start the helper, say who we are, and check that it serves this home on Windows.
    pub fn open(backend: &'a mut Backend) -> Result<Protocol<'a>> {
        backend.compatible()?;
        let mut session = Protocol {
            backend,
            process: None,
            input: Arc::new(Mutex::new(None)),
            answers: None,
            reader: None,
            closed: Arc::new(AtomicBool::new(false)),
            sequence: 0,
            refusal: None,
            no_account: false,
        };
        match session.start() {
            Ok(()) => Ok(session),
            Err(error) => {
                if let Error::Adapter(code) = &error
                    && code.starts_with("protocol_")
                {
                    let met = session.noted(code);
                    note(session.backend, "initialize", met);
                }
                session.close();
                Err(error)
            }
        }
    }

    fn start(&mut self) -> Result<()> {
        let mut argv = self.backend.argv();
        argv.extend(["app-server".to_owned(), "--stdio".to_owned()]);
        let spawn = car_platform::spawn::Spawn::new(argv)
            .with_env(self.backend.environment())
            .with_cwd(&self.backend.codex_home)
            .with_streams(
                car_platform::spawn::Stream::Piped,
                car_platform::spawn::Stream::Piped,
                car_platform::spawn::Stream::Null,
            );
        let mut child = car_platform::spawn::SystemStarter
            .start_listed_guarded(&spawn, cfg!(test))
            .map_err(|_| Error::Os)?;
        let stdout = child.stdout.take();
        *self.input.lock().unwrap_or_else(|p| p.into_inner()) = child.stdin.take();
        self.process = Some(child);
        let (send, receive) = sync_channel(RESPONSES);
        self.answers = Some(receive);
        if let Some(stdout) = stdout {
            let input = Arc::clone(&self.input);
            let stdout = Closable {
                inner: stdout,
                closed: Arc::clone(&self.closed),
            };
            self.reader = Some(spawn_reader(stdout, input, send));
        }
        let version = self.backend.product_version.clone();
        let params = object(vec![
            (
                "clientInfo",
                object(vec![
                    ("name", Value::from("codex_auto_resume")),
                    ("version", Value::from(version.as_str())),
                ]),
            ),
            (
                "capabilities",
                object(vec![("experimentalApi", Value::Bool(true))]),
            ),
        ]);
        let response = self.call("initialize", Some(params))?;
        let Value::Object(reply) = &response else {
            return Err(Error::Adapter("protocol_home_mismatch"));
        };
        let home = match reply.get("codexHome") {
            None => String::new(),
            Some(Value::Str(text)) => text
                .as_str()
                .map(str::to_owned)
                .unwrap_or_else(|| String::from_utf8_lossy(text.as_bytes()).into_owned()),
            Some(_) => return Err(Error::Python("TypeError")),
        };
        let resolved = self
            .backend
            .system
            .resolve(&car_config::winpath::path_str(&home))
            .ok_or(Error::Os)?;
        if crate::refold::lower_points(&crate::refold::points(&resolved))
            != crate::refold::lower_points(&crate::refold::points(&self.backend.codex_home))
        {
            return Err(Error::Adapter("protocol_home_mismatch"));
        }
        if !pyval::is(reply.get("platformOs").unwrap_or(&Value::Null), "windows") {
            return Err(Error::Adapter("protocol_platform_mismatch"));
        }
        write_line(
            &self.input,
            &object(vec![("method", Value::from("initialized"))]),
        )?;
        note(self.backend, "initialize", "ok");
        Ok(())
    }

    /// `_noted(error)`: what the helper met, as RESULTS keeps it.
    fn noted(&self, code: &'static str) -> &'static str {
        if code == "protocol_request_failed" {
            self.refusal.unwrap_or(REFUSED)
        } else {
            code
        }
    }

    /// `call(method, params)`.
    pub fn call(&mut self, method: &str, params: Option<Value>) -> Result<Value> {
        if !PROTOCOL_METHODS.contains(&method) {
            return Err(Error::Adapter("protocol_method_not_allowed"));
        }
        if method == "initialize" {
            return self.exchange(method, params);
        }
        let result = match self.exchange(method, params) {
            Ok(result) => result,
            Err(Error::Adapter(code)) => {
                let met = self.noted(code);
                note(self.backend, method, met);
                return Err(Error::Adapter(code));
            }
            Err(other) => return Err(other),
        };
        let unread = method == "account/rateLimits/read"
            && pyval::is(
                parse_usage(&result)
                    .map_err(Error::Python)?
                    .get("reason")
                    .unwrap_or(&Value::Null),
                "usage_snapshot_unknown",
            );
        note(
            self.backend,
            method,
            if unread {
                "protocol_reply_unknown"
            } else {
                "ok"
            },
        );
        Ok(result)
    }

    /// `_call(method, params)`: one request, and its answer within CALL_SECONDS.
    fn exchange(&mut self, method: &str, params: Option<Value>) -> Result<Value> {
        self.refusal = None;
        self.no_account = false;
        self.sequence += 1;
        let sequence = Value::from(self.sequence);
        let mut request = Map::new();
        request.insert(Str::from("id"), sequence.clone());
        request.insert(Str::from("method"), Value::from(method));
        if let Some(params) = params {
            request.insert(Str::from("params"), params);
        }
        let unavailable = Error::Adapter("protocol_unavailable");
        if write_line(&self.input, &Value::Object(request)).is_err() {
            return Err(unavailable);
        }
        let deadline = Instant::now() + Duration::from_secs_f64(CALL_SECONDS);
        let Some(answers) = &self.answers else {
            return Err(unavailable);
        };
        while Instant::now() < deadline {
            let left = deadline
                .saturating_duration_since(Instant::now())
                .max(Duration::from_millis(10));
            let response = match answers.recv_timeout(left) {
                Ok(response) => response,
                // F6 (AUDIT-v0628): a reader that has ended (the helper exited, or sent a line nested too deep) can
                // answer nothing more, so the call says so at once - v0.6.26's `queue.get(timeout=...)` waited its
                // whole 25 s, and so did every later call of that helper.
                Err(RecvTimeoutError::Timeout | RecvTimeoutError::Disconnected) => {
                    return Err(unavailable);
                }
            };
            if !pyval::eq(response.get("id").unwrap_or(&Value::Null), &sequence) {
                // Another call's answer: dropped, as the reference's queue drops it.
                continue;
            }
            if response.contains_key("error") {
                self.refusal = Some(
                    if unknown(response.get("error").unwrap_or(&Value::Null), method) {
                        METHOD_UNKNOWN
                    } else {
                        REFUSED
                    },
                );
                self.no_account = self.refusal == Some(REFUSED)
                    && no_account(response.get("error").unwrap_or(&Value::Null));
                return Err(Error::Adapter("protocol_request_failed"));
            }
            return Ok(response.get("result").cloned().unwrap_or(Value::Null));
        }
        Err(Error::Adapter("protocol_timeout"))
    }

    /// `__exit__`: close the helper's input, give it EXIT_SECONDS to end, end it, give the reader JOIN_SECONDS, then
    /// close its stdout: the close waits for the read in progress (a process the helper started can hold the pipe
    /// open after the helper ended), the next read fails, and the reader thread is joined - none is left running.
    pub fn close(&mut self) {
        shut(
            &mut self.process,
            &self.input,
            &mut self.reader,
            &self.closed,
            &mut self.answers,
        );
    }
}

/// `__exit__`'s steps on a helper's parts (a [`Protocol`]'s or a [`Helper`]'s).
fn shut(
    process: &mut Option<Child>,
    input: &Input,
    reader: &mut Option<std::thread::JoinHandle<()>>,
    closed: &AtomicBool,
    answers: &mut Option<Receiver<Map>>,
) {
    let Some(mut process) = process.take() else {
        return;
    };
    drop(
        input
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner())
            .take(),
    );
    if !wait(&mut process, EXIT_SECONDS) {
        let _ = process.kill(); // only our own finite helper
        wait(&mut process, EXIT_SECONDS);
    }
    if let Some(reader) = reader.take() {
        let until = Instant::now() + Duration::from_secs_f64(JOIN_SECONDS);
        while !reader.is_finished() && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(5));
        }
        closed.store(true, Ordering::SeqCst);
        let _ = reader.join();
    }
    *answers = None;
}

impl Drop for Protocol<'_> {
    fn drop(&mut self) {
        self.close();
    }
}

/// Wait up to `seconds` for the process to end: whether it did.
fn wait(process: &mut Child, seconds: f64) -> bool {
    let until = Instant::now() + Duration::from_secs_f64(seconds);
    loop {
        match process.try_wait() {
            Ok(Some(_)) => return true,
            Ok(None) => {}
            Err(_) => return false,
        }
        if Instant::now() >= until {
            return false;
        }
        std::thread::sleep(Duration::from_millis(10));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// D15: a reader whose stream panics ends as a reader at the stream's end does - its sender dropped, so a call
    /// meets the closed stream - and its thread joins clean.
    #[test]
    fn a_reader_whose_stream_panics_ends_as_a_closed_stream() {
        struct Panicking;
        impl Read for Panicking {
            fn read(&mut self, _: &mut [u8]) -> std::io::Result<usize> {
                panic!("IndexError: a line that fails")
            }
        }
        let (send, receive) = sync_channel(RESPONSES);
        let reader = spawn_reader(Panicking, Arc::new(Mutex::new(None)), send);
        assert!(matches!(
            receive.recv_timeout(Duration::from_secs(10)),
            Err(std::sync::mpsc::RecvTimeoutError::Disconnected)
        ));
        assert!(reader.join().is_ok(), "the reader's panic was not caught");
    }

    /// F6 (AUDIT-v0628): a call whose reader has ended - the helper exited, or sent a line nested too deep - answers
    /// `protocol_unavailable` at once. v0.6.26 (and this port until now) waited the whole 25 s for an answer that could
    /// not come, and so did every later call. The helper here is a program that reads its input and says nothing; the
    /// reader's end is its sender dropped.
    #[test]
    fn a_call_after_the_reader_ended_answers_at_once() {
        let system: Arc<dyn crate::system::System> = Arc::new(crate::system::Platform::new());
        let mut backend = Backend::new(system, "C:\\codex-home", "C:\\codex.exe", false, "0.6.26");
        let started =
            car_platform::spawn::Spawn::new(["cmd".to_owned(), "/c".to_owned(), "more".to_owned()])
                .with_streams(
                    car_platform::spawn::Stream::Piped,
                    car_platform::spawn::Stream::Null,
                    car_platform::spawn::Stream::Null,
                );
        let mut helper = car_platform::spawn::SystemStarter
            .start_listed_guarded(&started, cfg!(test))
            .expect("a helper that reads and never answers");
        let (ended, answers) = sync_channel::<Map>(1);
        drop(ended);
        let mut session = Protocol {
            backend: &mut backend,
            process: None,
            input: Arc::new(Mutex::new(helper.stdin.take())),
            answers: Some(answers),
            reader: None,
            closed: Arc::new(AtomicBool::new(false)),
            sequence: 0,
            refusal: None,
            no_account: false,
        };
        let began = Instant::now();
        for _ in 0..2 {
            let answer = session.exchange("account/rateLimits/read", None);
            assert_eq!(answer, Err(Error::Adapter("protocol_unavailable")));
        }
        let waited = began.elapsed();
        let _ = helper.kill();
        let _ = helper.wait();
        assert!(
            waited < Duration::from_secs(5),
            "two calls waited {waited:?} for an answer that could not come"
        );
    }

    /// `errors="replace"` on the helper's input: a lone surrogate of an echoed id is `?`, the rest as it is.
    #[test]
    fn a_lone_surrogate_is_written_as_a_question_mark() {
        let lone = Str::from_code_points([0x61, 0xD800, 0x62, 0xDC00, 0x1F600]).unwrap();
        let mut payload = Map::new();
        payload.insert(Str::from("id"), Value::Str(lone));
        payload.insert(Str::from("n"), Value::from(1));
        let payload = Value::Object(payload);
        assert!(matches!(
            to_string(&payload, &Options::wire()),
            Err(car_machine::json::Error::Surrogate)
        ));
        assert_eq!(
            to_string(&replaced(&payload), &Options::wire()).unwrap(),
            "{\"id\": \"a?b?\u{1F600}\", \"n\": 1}"
        );
    }

    /// Seat saidcap: a server that keeps sending oversize notifications has each one's line written to the log, in
    /// v0.6.26's words (appserver.py `_oversize`), and `SAID` keeps only the latest `SAID_KEPT` of them - before, a
    /// shipped build kept every line and wrote none.
    #[test]
    fn oversize_lines_go_to_the_log_and_said_stays_capped() {
        let count = SAID_KEPT + 6;
        let filler = "a".repeat(LINE_LIMIT);
        let mut stream = String::new();
        for index in 0..count {
            stream.push_str(&format!(
                "{{\"method\": \"saidcap/{index}\", \"params\": {{\"x\": \"{filler}\"}}}}\n"
            ));
        }
        let logged: Arc<Mutex<Vec<String>>> = Arc::new(Mutex::new(Vec::new()));
        let into = Arc::clone(&logged);
        set_log(Arc::new(move |line: &str| {
            if line.contains("saidcap/") {
                into.lock().unwrap().push(line.to_owned());
            }
        }));
        let (send, _receive) = sync_channel(RESPONSES);
        let reader = spawn_reader(
            std::io::Cursor::new(stream.into_bytes()),
            Arc::new(Mutex::new(None)),
            send,
        );
        assert!(reader.join().is_ok());
        let logged = logged.lock().unwrap().clone();
        let expected: Vec<String> = (0..count)
            .map(|index| format!("a notification of 2 MB was not read: saidcap/{index}"))
            .collect();
        assert_eq!(logged, expected);
        let kept = SAID.lock().unwrap().clone();
        assert!(kept.len() <= SAID_KEPT, "SAID kept {} lines", kept.len());
        assert_eq!(kept.last(), expected.last());
    }
}
