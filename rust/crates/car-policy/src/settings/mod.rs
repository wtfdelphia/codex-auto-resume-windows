//! `settings.py`: the one authoritative definition of configurable policy (S2.2 seat).
//!
//! Every front end reads and writes through this module: one schema, one set of defaults, one validator, one
//! persistence path and one migration. Only *policy* is configurable, and an invalid or unknown value is never fatal
//! and never widens behaviour: it falls back to its default, the conservative choice. A write ([`validate_update`])
//! refuses instead, in the field's own words where it has any.
//!
//! Beside it, the modules the seat ports with it (each says which Python it replaces): `ownvalues`, `homes`,
//! `notice_kinds`, `memguard`, `schema` (`settings_schema.py`), `config` (`config.py`'s three settings functions, cut
//! C2), `managed`, `statusfile`, `poweraction`, `demo` and `selfcheck` (`domain/public.self_check`, cut C1). What the
//! settings read of S2.1's modules (`continuation`, `ladder`, `quiet`, `guards`, `power`, `needsyou`, `projects`, `failures`) is theirs, in `crate::classify`; `homefind` holds the one function of `homefind.py` they read. Paths are asked of [`os::Os`], handed in.
//! Held to the reference by `tests/rustdiff/diffs_settings_*.py`.

pub mod config;
pub mod demo;
pub mod homefind;
pub mod homes;
pub mod managed;
pub mod memguard;
pub mod notice_kinds;
pub mod os;
pub mod ownvalues;
pub mod poweraction;
pub mod schema;
pub mod selfcheck;
pub mod statusfile;
#[rustfmt::skip]
pub mod unicode_gen;
#[rustfmt::skip]
pub mod vocab_gen;

use std::io::Write;
use std::path::Path;

use car_machine::json::{self, Map, Options, Str, Value};
use car_machine::pyval::{self, Num, Py};
use car_words::l10n;

use crate::classify::text::has_non_space;
use crate::classify::{continuation, guards, ladder, needsyou, power, projects, quiet};
use os::Os;
use ownvalues::Own;
use vocab_gen::settings as words;

mod fields;
use FieldDefault as D;
pub use fields::*;

pub const CONFIG_VERSION: i64 = 2;
/// The most a settings file may hold (v0.6.23): 4 MiB.
pub const MAX_SETTINGS_BYTES: u64 = 4 * 1024 * 1024;
/// The longest Codex path Windows takes.
pub const CODEX_EXE_MAX: usize = 32767;
pub const CONFIGURABLE_CATEGORIES: &[&str] = words::CONFIGURABLE_CATEGORIES;
pub const NOTIFICATION_EVENTS: &[&str] = words::NOTIFICATION_EVENTS;
pub const FOLDED_DESIGN: &str = words::FOLDED_DESIGN;
pub const NOT_YET_OFFERED: &[&str] = words::NOT_YET_OFFERED;
pub const ROW_ACTION_FIELDS: &[&str] = words::ROW_ACTION_FIELDS;
pub const DASHBOARD_ONLY: &[&str] = words::DASHBOARD_ONLY;
pub const NEEDS_YOU_FIELDS: &[&str] = words::NEEDS_YOU_FIELDS;
/// A limit above its "high" is warned of on every surface that edits it.
pub const HIGH_LIMITS: &[(&str, i64)] = &[
    ("max_recovery_attempts", 8),
    ("max_no_progress", 5),
    ("max_chain_continuations", 8),
];
/// A notice told under another's switch (`GOVERNED_BY`).
pub const GOVERNED_BY: &[(&str, &str)] =
    &[("objection", "starting"), ("after_sleep", "interruption")];

/// What a settings call refuses with, as the Python raises it.
#[derive(Clone, Debug, PartialEq)]
pub enum SettingsError {
    /// `SettingsError(message)`: a rejected write.
    Refused(Str),
    /// `Unreadable(reason, transient)`: a file that is there and cannot be read now, holds no JSON, or is too large.
    Unreadable { reason: String, transient: bool },
    /// Another Python exception that leaves the call as it is (its class): `RecursionError` from a file nested past
    /// the reader's depth, an `OSError` of the folder or the temporary file a save makes outside its own guard.
    Raised(&'static str),
}

impl SettingsError {
    fn refused(text: impl Into<String>) -> SettingsError {
        SettingsError::Refused(Str::from(text.into()))
    }

    /// The exception's class name.
    pub fn class(&self) -> &'static str {
        match self {
            SettingsError::Refused(_) => "SettingsError",
            SettingsError::Unreadable { .. } => "Unreadable",
            SettingsError::Raised(class) => class,
        }
    }

    /// Whether `except SettingsError` catches it (`Unreadable` is one).
    pub fn is_settings_error(&self) -> bool {
        !matches!(self, SettingsError::Raised(_))
    }

    /// `str(exc)`.
    pub fn message(&self) -> Str {
        match self {
            SettingsError::Refused(text) => text.clone(),
            SettingsError::Unreadable {
                reason,
                transient: true,
            } => Str::from(format!(
                "the settings file could not be read just now ({reason}); try again"
            )),
            SettingsError::Unreadable {
                reason,
                transient: false,
            } => Str::from(format!(
                "the settings file cannot be read ({reason}): it is kept as it is and nothing was saved; fix it, or \
                 Restore defaults sets it aside and starts again"
            )),
            SettingsError::Raised(_) => Str::default(),
        }
    }
}

/// The Python class of an OSError raised for `error`: car-machine's (car-config's `Paths::ensure` answers it too).
pub use car_machine::pyfile::os_error_class;

// ------------------------------------------------------------------------------------------ coercion

/// `whole_text(value)`: whether every text in `value` can be written as UTF-8 (and the value as strict JSON).
pub fn whole_text(value: &Value) -> bool {
    json::to_string(value, &Options::wire()).is_ok()
}

/// `_storable(value, default)`: a stored field as it can be saved - the whole entries of a list or an object.
fn storable(value: Value, default: Value) -> Value {
    if whole_text(&value) {
        return value;
    }
    match value {
        Value::Object(map) => Value::Object(
            map.into_iter()
                .filter(|(key, item)| {
                    whole_text(&Value::Array(vec![Value::Str(key.clone()), item.clone()]))
                })
                .collect(),
        ),
        Value::Array(items) => Value::Array(items.into_iter().filter(whole_text).collect()),
        _ => default,
    }
}

/// `coerce(raw)`: a complete settings dict from a candidate mapping; unknown keys dropped, invalid values defaulted.
pub fn coerce(os: &dyn Os, raw: &Value) -> Map {
    let mut values = defaults();
    if let Value::Object(given) = raw {
        for field in FIELDS {
            if let Some(found) = given.get(field.name) {
                let coerced = coerce_field(os, field, found);
                values.insert(
                    Str::from(field.name),
                    storable(coerced, field.default.value()),
                );
            }
        }
        // Relay mode (`ladder.relay_coerced`): on, the later Custom waits read as relay mode takes them. Off, only a
        // wait relay mode alone allows - one the usual coercion made the default and relay mode's does not - is kept as
        // stored, so turning relay mode off and on again loses nothing; `custom_steps` reads it as the default meanwhile.
        let on = matches!(values.get(ladder::RELAY_FIELD), Some(Value::Bool(true)));
        for field in FIELDS {
            let (Some(found), Some(coerce)) = (given.get(field.name), relay_coerce(field.name))
            else {
                continue;
            };
            let default = field.default.value();
            let relayed = Field { coerce, ..*field };
            let relayed = storable(coerce_field(os, &relayed, found), default.clone());
            let usual_default = values
                .get(field.name)
                .is_some_and(|usual| pyval::eq(usual, &default));
            if on || (usual_default && !pyval::eq(&relayed, &default)) {
                values.insert(Str::from(field.name), relayed);
            }
        }
    }
    values
}

/// `_relay_for(changes, relay)`: whether an edit is checked as relay mode takes it - as the edit itself sets relay
/// mode, else as `relay` says (the stored settings', where the caller read them). Never on by default.
fn relay_for(changes: &Map, relay: Option<bool>) -> bool {
    match changes.get(ladder::RELAY_FIELD) {
        Some(value) => matches!(value, Value::Bool(true)),
        None => relay == Some(true),
    }
}

/// `relay_matters(changes)`: whether an edit holds a later Custom wait without saying whether relay mode is on.
pub fn relay_matters(changes: &Value) -> bool {
    let Value::Object(changes) = changes else {
        return false;
    };
    !changes.contains_key(ladder::RELAY_FIELD)
        && changes.keys().any(|name| {
            name.as_str()
                .is_some_and(|name| relay_coerce(name).is_some())
        })
}

/// `relay_stored(path)`: whether relay mode is on in the settings stored at `path`, read as `load` reads them.
pub fn relay_stored(os: &dyn Os, path: &Path) -> bool {
    load(os, path).is_ok_and(|values| ladder::relay(&Value::Object(values)))
}

/// `_right_type(name, value)`: whether `value` is of this field's type, asked before anything looks at the value.
fn right_type(field: &Field, value: &Value) -> bool {
    match value {
        Value::Null => matches!(field.default, D::Null),
        Value::Bool(_) => field_type(field.name) == "boolean",
        Value::Int(_) => matches!(field_type(field.name), "integer" | "number"),
        Value::Float(_) => field_type(field.name) == "number",
        Value::Str(_) => field_type(field.name) == "string",
        Value::Object(_) => field_type(field.name) == "object",
        Value::Array(_) => field_type(field.name) == "array",
    }
}

/// `_refuse(name, value)`: the refusal for one field, in that field's own words where it has any.
fn refuse(name: &str, value: &Value) -> SettingsError {
    if is_custom_text(name)
        && name != continuation::BY_THREAD_FIELD
        && !matches!(value, Value::Null)
        && let Err(error) = continuation::validate_custom(value)
    {
        return SettingsError::refused(error.message);
    }
    if name == "design" && pyval::is(value, FOLDED_DESIGN) {
        return SettingsError::refused(format!(
            "invalid value for design: expected one of {}",
            words::DESIGNS.join(", ")
        ));
    }
    if name == "continuation_style"
        && let Value::Str(text) = value
        && continuation::FOLDED_STYLES
            .iter()
            .any(|(folded, _)| text.as_str() == Some(folded))
    {
        return SettingsError::refused(format!(
            "invalid value for continuation_style: expected one of {}",
            continuation::STYLES.join(", ")
        ));
    }
    SettingsError::refused(format!("invalid value for {name}"))
}

/// `validate_update(changes)`: strictly validate an explicit edit - a bad value is refused, never replaced.
pub fn validate_update(os: &dyn Os, changes: &Value) -> Result<Map, SettingsError> {
    validate_update_relay(os, changes, None)
}

/// `validate_update(changes, relay=)`: with relay mode on - set by the edit, or `relay`, the stored settings' - the
/// later Custom waits are checked as relay mode takes them; otherwise exactly as `validate_update`.
pub fn validate_update_relay(
    os: &dyn Os,
    changes: &Value,
    relay: Option<bool>,
) -> Result<Map, SettingsError> {
    let Value::Object(changes) = changes else {
        return Err(SettingsError::refused("settings must be an object"));
    };
    let mut unknown: Vec<&Str> = changes
        .keys()
        .filter(|name| name.as_str().is_none_or(|n| field_named(n).is_none()))
        .collect();
    unknown.sort();
    unknown.dedup();
    if !unknown.is_empty() {
        let mut message: Vec<u8> = b"unknown setting: ".to_vec();
        for (index, name) in unknown.iter().enumerate() {
            if index > 0 {
                message.extend_from_slice(b", ");
            }
            message.extend_from_slice(name.as_bytes());
        }
        return Err(SettingsError::Refused(
            Str::from_surrogatepass(message).expect("whole names"),
        ));
    }
    let relay_on = relay_for(changes, relay);
    let mut clean = Map::new();
    for (name, value) in changes {
        let named = field_named(name.as_str().unwrap_or_default()).expect("known names only");
        let relayed = relay_coerce(named.name)
            .filter(|_| relay_on)
            .map(|coerce| Field { coerce, ..*named });
        let field = relayed.as_ref().unwrap_or(named);
        if !right_type(field, value) {
            return Err(refuse(field.name, value));
        }
        match json::to_string(value, &Options::wire()) {
            Ok(_) => {}
            Err(json::Error::TooDeep) => return Err(SettingsError::Raised("RecursionError")),
            Err(_) => {
                return Err(SettingsError::refused(format!(
                    "invalid value for {}: it holds half of a character pair, which cannot be stored",
                    field.name
                )));
            }
        }
        let coerced = coerce_field(os, field, value);
        let same = pyval::eq(&coerced, value)
            || (field.name == "codex_exe" && matches!(value, Value::Null))
            || own(field.name)
                .map(|spec| match field.coerce {
                    Coerce::Own(_, relayed) if relay_on => relayed,
                    _ => spec,
                })
                .and_then(|spec| ownvalues::canonical(Some(spec), value, &[]))
                .is_some_and(|spelled| pyval::eq(&spelled, &coerced));
        if !same {
            return Err(refuse(field.name, value));
        }
        clean.insert(name.clone(), coerced);
    }
    Ok(clean)
}

// ------------------------------------------------------------------------------------------ readers of values

fn get<'a>(values: &'a Value, name: &str) -> Option<&'a Value> {
    match values {
        Value::Object(map) => map.get(name),
        _ => None,
    }
}

/// `high_limits(values)`: the limits set above their "high", in the order they are shown.
pub fn high_limits(values: &Value) -> Vec<&'static str> {
    HIGH_LIMITS
        .iter()
        .filter(|(name, high)| match get(values, name) {
            Some(Value::Int(int)) => pyval::compare(
                Num::of(&Value::Int(int.clone())).expect("an int"),
                Num::Whole(i128::from(*high)),
            )
            .is_some_and(|order| order.is_gt()),
            _ => false,
        })
        .map(|(name, _)| *name)
        .collect()
}

fn choice_of(values: &Value, name: &str, allowed: &[&str], default: &'static str) -> Value {
    match get(values, name) {
        Some(found) if is_str_in(found, allowed) => found.clone(),
        _ => Value::from(default),
    }
}

/// `theme_preference(values)`: system, light or dark - never anything else.
pub fn theme_preference(values: &Value) -> Value {
    choice_of(values, "theme", words::THEMES, words::DEFAULT_THEME)
}

/// `design_preference(values)`: soft, classic or plain - never anything else.
pub fn design_preference(values: &Value) -> Value {
    choice_of(values, "design", words::DESIGNS, words::DEFAULT_DESIGN)
}

/// `tier_of(values, own)`: the conversation's own tier, or else the default in `values`.
pub fn tier_of(values: &Value, own: &Value) -> Value {
    if pyval::in_tuple(own, words::TIERS) {
        return own.clone();
    }
    choice_of(values, "default_tier", words::TIERS, words::DEFAULT_TIER)
}

/// `values or {}`: a falsy value reads as the empty dict; a truthy one that is not a dict has no `.get`.
fn mapping(values: &Value) -> Py<Option<&Map>> {
    match values {
        Value::Object(map) => Ok(Some(map)),
        other if !pyval::truthy(other) => Ok(None),
        _ => Err("AttributeError"),
    }
}

/// `category_enabled(values, category)`: whether automatic recovery is allowed for one failure category.
pub fn category_enabled(values: &Value, category: &str) -> Py<bool> {
    let key = format!("recover_{category}");
    let Some(field) = field_named(&key) else {
        return Ok(true);
    };
    let found = mapping(values)?.and_then(|map| map.get(key.as_str()).cloned());
    Ok(pyval::truthy(
        &found.unwrap_or_else(|| field.default.value()),
    ))
}

/// `notification_enabled(values, event)`.
pub fn notification_enabled(values: &Value, event: &str) -> Py<bool> {
    let map = mapping(values)?;
    let lookup = |key: &str, otherwise: Value| {
        map.and_then(|map| map.get(key).cloned())
            .unwrap_or(otherwise)
    };
    if !pyval::truthy(&lookup("notifications", Value::Bool(true))) {
        return Ok(false);
    }
    let governed = GOVERNED_BY
        .iter()
        .find(|(name, _)| *name == event)
        .map_or(event, |(_, by)| *by);
    let key = format!("notify_{governed}");
    let otherwise = field_named(&key).map_or(Value::Bool(true), |field| field.default.value());
    Ok(pyval::truthy(&lookup(&key, otherwise)))
}

// ------------------------------------------------------------------------------------------ persistence

/// `_fold_design(raw)` and `_fold_style(raw)`: a stored Still as Soft with Reduce motion on, a stored Careful as
/// Detailed.
fn fold(mut raw: Map) -> Map {
    if raw
        .get("design")
        .is_some_and(|design| pyval::is(design, FOLDED_DESIGN))
    {
        raw.insert(Str::from("design"), Value::from(words::DEFAULT_DESIGN));
        raw.insert(Str::from("reduce_motion"), Value::Bool(true));
    }
    if let Some(Value::Str(style)) = raw.get("continuation_style")
        && let Some((_, became)) = continuation::FOLDED_STYLES
            .iter()
            .find(|(folded, _)| style.as_str() == Some(folded))
    {
        raw.insert(Str::from("continuation_style"), Value::from(*became));
    }
    raw
}

/// `_migrate(raw)`: bring an older settings file forward without losing what the user chose.
pub fn migrate(raw: &Value) -> Map {
    let Value::Object(raw) = raw else {
        return Map::new();
    };
    let versioned = match raw.get("config_version") {
        Some(Value::Int(int)) => {
            int.as_i64().is_none_or(|version| version >= 1) && !int.to_string().starts_with('-')
        }
        Some(Value::Bool(on)) => *on,
        _ => false,
    };
    if !versioned {
        // v0.4.x wrote a flat file with no version marker: its fields that still exist keep their values.
        let kept: Map = FIELDS
            .iter()
            .filter_map(|field| {
                raw.get(field.name)
                    .map(|value| (Str::from(field.name), value.clone()))
            })
            .collect();
        return fold(kept);
    }
    fold(raw.clone())
}

/// `read(path)`: the settings, or Unreadable for a file that is there and cannot be read now, holds no JSON, or is
/// too large. No file (or a link) is the defaults.
pub fn read(os: &dyn Os, path: &Path) -> Result<Map, SettingsError> {
    if !std::fs::metadata(path).is_ok_and(|found| found.is_file()) || os.is_symlink(path) {
        return Ok(defaults());
    }
    let transient = |error: &std::io::Error| match os_error_class(error) {
        "FileNotFoundError" => Ok(defaults()),
        class => Err(SettingsError::Unreadable {
            reason: class.to_owned(),
            transient: true,
        }),
    };
    let size = match std::fs::metadata(path) {
        Ok(found) => found.len(),
        Err(error) => return transient(&error),
    };
    if size > MAX_SETTINGS_BYTES {
        return Err(SettingsError::Unreadable {
            reason: "too_large".into(),
            transient: false,
        });
    }
    let bytes = {
        use std::io::Read;
        // Python's open(): shared for reading and writing, not for deleting.
        let opened = car_machine::pyfile::open(path);
        let mut bytes = Vec::new();
        match opened.and_then(|mut file| file.read_to_end(&mut bytes)) {
            Ok(_) => bytes,
            Err(error) => return transient(&error),
        }
    };
    let Ok(text) = std::str::from_utf8(&bytes) else {
        return Err(SettingsError::Unreadable {
            reason: "UnicodeDecodeError".into(),
            transient: false,
        });
    };
    let raw = match car_machine::compat::loads(text) {
        Ok(raw) => raw,
        Err(car_machine::compat::LoadsError::Value) => {
            return Err(SettingsError::Unreadable {
                reason: "JSONDecodeError".into(),
                transient: false,
            });
        }
        Err(car_machine::compat::LoadsError::IntTooLong) => {
            return Err(SettingsError::Unreadable {
                reason: "ValueError".into(),
                transient: false,
            });
        }
        // F4 (AUDIT-v0628): a file nested past the JSON depth is an unreadable file, as any other damaged one - where
        // v0.6.26 let a RecursionError out of `read`, so `load` raised and the watcher could not start on it.
        Err(car_machine::compat::LoadsError::Recursion) => {
            return Err(SettingsError::Unreadable {
                reason: "RecursionError".into(),
                transient: false,
            });
        }
    };
    Ok(coerce(os, &Value::Object(migrate(&raw))))
}

/// `load(path)`: read, falling back to the defaults for a file that cannot be read.
pub fn load(os: &dyn Os, path: &Path) -> Result<Map, SettingsError> {
    match read(os, path) {
        Err(SettingsError::Unreadable { .. }) => Ok(defaults()),
        other => other,
    }
}

/// `kept(path)`: what a save keeps - never the defaults for a file it cannot read.
pub fn kept(os: &dyn Os, path: &Path) -> Result<Map, SettingsError> {
    read(os, path)
}

/// The bytes `save` writes for a complete settings dict: with config_version, indent 2, keys sorted, UTF-8.
pub fn file_bytes(complete: &Map) -> Result<Vec<u8>, SettingsError> {
    let mut payload = complete.clone();
    payload.insert(Str::from("config_version"), Value::from(CONFIG_VERSION));
    match json::to_string(
        &Value::Object(payload),
        &Options::wire().indent(2).sort_keys(true),
    ) {
        Ok(text) => Ok(text.into_bytes()),
        Err(json::Error::Surrogate) => Err(SettingsError::Raised("UnicodeEncodeError")),
        Err(json::Error::TooDeep) => Err(SettingsError::Raised("RecursionError")),
        Err(_) => Err(SettingsError::Raised("ValueError")),
    }
}

/// A new file in `folder` named `<prefix><8 random characters>.json.tmp`, made exclusively (`tempfile.mkstemp`).
pub(crate) fn temporary_named(
    folder: &Path,
    prefix: &str,
) -> std::io::Result<(std::path::PathBuf, std::fs::File)> {
    use std::sync::atomic::{AtomicU64, Ordering};
    static COUNTER: AtomicU64 = AtomicU64::new(0);
    const LETTERS: &[u8] = b"abcdefghijklmnopqrstuvwxyz0123456789_";
    let seed = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_or(0, |since| since.as_nanos() as u64)
        ^ u64::from(std::process::id()).rotate_left(32);
    let mut last = None;
    for attempt in 0..10_000u64 {
        let mut state = seed
            ^ COUNTER
                .fetch_add(1, Ordering::Relaxed)
                .wrapping_mul(0x9E37_79B9_7F4A_7C15)
            ^ attempt;
        let name: String = (0..8)
            .map(|_| {
                state = state
                    .wrapping_mul(6_364_136_223_846_793_005)
                    .wrapping_add(1_442_695_040_888_963_407);
                char::from(LETTERS[((state >> 33) % LETTERS.len() as u64) as usize])
            })
            .collect();
        let path = folder.join(format!("{prefix}{name}.json.tmp"));
        // tempfile.mkstemp's os.open(O_CREAT | O_EXCL): shared as the C runtime shares.
        match car_machine::pyfile::options()
            .write(true)
            .create_new(true)
            .open(&path)
        {
            Ok(file) => return Ok((path, file)),
            Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => last = Some(error),
            Err(error) => return Err(error),
        }
    }
    Err(last.unwrap_or_else(|| std::io::Error::other("no temporary name")))
}

/// `save(path, values)`: persist a complete settings dict atomically; what was written.
pub fn save(os: &dyn Os, path: &Path, values: &Value) -> Result<Map, SettingsError> {
    let complete = coerce(os, values);
    let folder = path.parent().unwrap_or(Path::new("."));
    if let Err(error) = std::fs::create_dir_all(folder) {
        return Err(SettingsError::Raised(os_error_class(&error)));
    }
    let data = file_bytes(&complete)?;
    if data.len() as u64 > MAX_SETTINGS_BYTES {
        return Err(SettingsError::refused(format!(
            "the settings would be {} bytes, past the {MAX_SETTINGS_BYTES} allowed",
            data.len()
        )));
    }
    let (temporary, mut file) = temporary_named(folder, "settings.")
        .map_err(|error| SettingsError::Raised(os_error_class(&error)))?;
    let written = file
        .write_all(&data)
        .and_then(|_| file.flush())
        .and_then(|_| file.sync_all());
    drop(file);
    if written.and_then(|_| os.replace(&temporary, path)).is_err() {
        let _ = std::fs::remove_file(&temporary);
        return Err(SettingsError::refused("cannot save settings"));
    }
    Ok(complete)
}

/// `update(path, changes)`: validate and merge an edit into the stored settings.
pub fn update(os: &dyn Os, path: &Path, changes: &Value) -> Result<Map, SettingsError> {
    let relay = relay_matters(changes).then(|| relay_stored(os, path));
    let clean = validate_update_relay(os, changes, relay)?;
    let mut merged = kept(os, path)?;
    for (name, value) in clean {
        merged.insert(name, value);
    }
    save(os, path, &Value::Object(merged))
}
