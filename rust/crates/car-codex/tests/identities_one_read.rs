//! The labels of a list of conversations are read with the state database opened once (the v0.6.27 final; the Dashboard
//! asks them of up to 200 recoveries twice in every refresh), and are what `identity` says of each alone.

use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::atomic::{AtomicUsize, Ordering};

use car_codex::source::LocalSource;
use car_machine::json::{Map, Value};
use car_policy::settings::os::Os;

/// The questions about a path, answered by the standard library; `resolve` is counted: the reader asks it each time it
/// opens a database.
#[derive(Default)]
struct Counted(AtomicUsize);

impl Os for Counted {
    fn is_symlink(&self, path: &Path) -> bool {
        std::fs::symlink_metadata(path).is_ok_and(|found| found.file_type().is_symlink())
    }
    fn is_junction(&self, _path: &Path) -> bool {
        false
    }
    fn normcase(&self, text: &[u16]) -> Vec<u16> {
        String::from_utf16_lossy(text)
            .to_lowercase()
            .encode_utf16()
            .collect()
    }
    fn abspath(&self, text: &[u16]) -> Vec<u16> {
        text.to_vec()
    }
    fn resolve(&self, text: &[u16]) -> Result<Vec<u16>, &'static str> {
        self.0.fetch_add(1, Ordering::SeqCst);
        let plain = String::from_utf16_lossy(text);
        let found = std::fs::canonicalize(&plain).map_or(plain, |each| {
            let shown = each.to_string_lossy().into_owned();
            shown
                .strip_prefix("\\\\?\\")
                .map_or(shown.clone(), str::to_owned)
        });
        Ok(found.encode_utf16().collect())
    }
}

fn thread(at: usize) -> String {
    format!("0a1b2c3d-0001-7000-8000-{at:012x}")
}

fn home(name: &str, statements: &[String]) -> (PathBuf, Arc<Counted>, LocalSource) {
    let folder = std::env::temp_dir().join(format!(
        "car-codex-identities-{}-{name}",
        std::process::id()
    ));
    let _ = std::fs::remove_dir_all(&folder);
    std::fs::create_dir_all(folder.join("sessions")).expect("a scratch folder");
    let connection =
        rusqlite::Connection::open(folder.join("state_5.sqlite")).expect("a state database");
    for statement in statements {
        connection.execute_batch(statement).expect("a statement");
    }
    drop(connection);
    let os = Arc::new(Counted::default());
    let source =
        LocalSource::new(os.clone(), &folder.to_string_lossy(), None).expect("a reader of it");
    (folder, os, source)
}

fn counted<T>(os: &Counted, act: impl FnOnce() -> T) -> (T, usize) {
    let before = os.0.load(Ordering::SeqCst);
    let said = act();
    (said, os.0.load(Ordering::SeqCst) - before)
}

fn alone(source: &LocalSource, threads: &[String]) -> Vec<Map> {
    threads
        .iter()
        .map(|each| source.identity(each).expect("the labels of one"))
        .collect()
}

#[test]
fn two_hundred_conversations_are_labelled_with_the_work_of_one_and_as_one_by_one() {
    let mut made = vec![
        "CREATE TABLE threads (id TEXT PRIMARY KEY, rollout_path TEXT, source TEXT, thread_source TEXT, archived INTEGER, history_mode TEXT, name TEXT, cwd TEXT, project_id TEXT)"
            .to_owned(),
        "CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT)".to_owned(),
        "INSERT INTO projects VALUES ('p1', 'A project'), ('p2', NULL)".to_owned(),
    ];
    for at in 0..200 {
        let project = ["'p1'", "'p2'", "'gone'", "NULL"][at % 4];
        let cwd = ["'C:\\work\\one'", "'\\\\?\\D:\\two'", "'  '", "NULL"][at / 4 % 4];
        let name = ["'Name one'", "NULL", "'two\nlines'"][at % 3];
        made.push(format!(
            "INSERT INTO threads (id, name, cwd, project_id) VALUES ('{}', {name}, {cwd}, {project})",
            thread(at)
        ));
    }
    let (folder, os, source) = home("two-hundred", &made);
    // Beside them: one Codex does not know, one that is no conversation id, one asked twice.
    let mut threads: Vec<String> = (0..200).map(thread).collect();
    threads.extend([
        thread(0xfff),
        "not-a-thread".to_owned(),
        String::new(),
        thread(3),
    ]);

    let one_by_one = alone(&source, &threads);
    let (_, one) = counted(&os, || source.identity(&thread(0)));
    let (together, all) = counted(&os, || {
        source.identities(threads.iter().map(String::as_str))
    });
    assert!(one > 0);
    assert_eq!(
        all, one,
        "the database is opened once, however many are asked"
    );
    for (each, wanted) in threads.iter().zip(&one_by_one) {
        assert_eq!(together.get(each.as_str()), Some(wanted), "{each:?}");
    }
    assert_eq!(together.len(), 203);
    assert!(
        together
            .values()
            .any(|labels| labels.get("name") == Some(&Value::from("Name one")))
    );
    assert!(
        together
            .values()
            .any(|labels| labels.get("project") == Some(&Value::from("A project")))
    );
    assert!(
        together
            .values()
            .any(|labels| labels.get("cwd_basename") == Some(&Value::from("two")))
    );
    let _ = std::fs::remove_dir_all(&folder);
}

#[test]
fn a_database_that_cannot_answer_leaves_every_label_empty_as_one_by_one() {
    let threads: Vec<String> = (0..5).map(thread).collect();
    for (name, statements) in [
        ("no-table", vec!["CREATE TABLE other (id TEXT)".to_owned()]),
        (
            "no-label-column",
            vec!["CREATE TABLE threads (id TEXT PRIMARY KEY, rollout_path TEXT, source TEXT, thread_source TEXT, archived INTEGER, history_mode TEXT)".to_owned()],
        ),
    ] {
        let (folder, os, source) = home(name, &statements);
        let one_by_one = alone(&source, &threads);
        let (_, one) = counted(&os, || source.identity(&threads[0]));
        let (together, all) =
            counted(&os, || source.identities(threads.iter().map(String::as_str)));
        assert_eq!(all, one, "{name}: asked once, not once each");
        for (each, wanted) in threads.iter().zip(&one_by_one) {
            assert_eq!(wanted.get("name"), Some(&Value::Null), "{name}");
            assert_eq!(together.get(each.as_str()), Some(wanted), "{name}");
        }
        let _ = std::fs::remove_dir_all(&folder);
    }
    // Not a database at all.
    let (folder, _, source) = home("damaged", &[]);
    std::fs::write(folder.join("state_5.sqlite"), b"this is no database").expect("a damaged file");
    let one_by_one = alone(&source, &threads);
    let together = source.identities(threads.iter().map(String::as_str));
    for (each, wanted) in threads.iter().zip(&one_by_one) {
        assert_eq!(together.get(each.as_str()), Some(wanted), "damaged");
    }
    assert!(source.identities(std::iter::empty()).is_empty());
    let _ = std::fs::remove_dir_all(&folder);
}
