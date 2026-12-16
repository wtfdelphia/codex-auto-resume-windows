//! Relay mode's review fixes on car-policy (the fork's relay-mode branch, tests/test_relay_mode.py's twins):
//!
//! * turning relay mode off keeps a later Custom wait only relay mode allows (`s15`) as stored - `coerce` does not turn it
//!   into the default - while `custom_steps` reads it as the step's default; on again, it is back;
//! * an administrator's policy, any key at all, holds relay mode off (`managed::clamp`); with no key, it is untouched.

use std::path::Path;

use car_machine::json::{Map, Str, Value};
use car_policy::classify::ladder::{self, RELAY_FIELD};
use car_policy::settings::managed::{self, Managed};
use car_policy::settings::os::Os;

struct StdOs;

impl Os for StdOs {
    fn is_symlink(&self, path: &Path) -> bool {
        std::fs::symlink_metadata(path).is_ok_and(|found| found.file_type().is_symlink())
    }
    fn is_junction(&self, _path: &Path) -> bool {
        false
    }
    fn normcase(&self, text: &[u16]) -> Vec<u16> {
        text.to_vec()
    }
    fn abspath(&self, text: &[u16]) -> Vec<u16> {
        text.to_vec()
    }
    fn resolve(&self, text: &[u16]) -> Result<Vec<u16>, &'static str> {
        Ok(text.to_vec())
    }
}

fn values(pairs: &[(&str, Value)]) -> Value {
    let mut map = Map::new();
    for (key, value) in pairs {
        map.insert(Str::from(*key), value.clone());
    }
    Value::Object(map)
}

fn text(map: &Map, name: &str) -> String {
    map.get(name)
        .and_then(car_machine::pyval::text)
        .unwrap_or_default()
        .to_owned()
}

#[test]
fn a_relay_only_wait_is_kept_while_relay_mode_is_off_and_used_again_once_on() {
    let stored = |relay_on: bool| {
        values(&[
            (RELAY_FIELD, Value::Bool(relay_on)),
            ("retry_timing", Value::from("custom")),
            ("retry_wait_2", Value::from("s15")),
            ("retry_wait_3", Value::from("m20")),
            ("retry_wait_4", Value::from("s5")),
        ])
    };
    let on = car_policy::settings::coerce(&StdOs, &stored(true));
    assert_eq!(text(&on, "retry_wait_2"), "s15");
    assert_eq!(
        ladder::custom_steps(&Value::Object(on.clone()))[1..3],
        [15, 1200]
    );
    let off = car_policy::settings::coerce(&StdOs, &stored(false));
    // Kept as stored, never rewritten to the default; a wait relay mode does not allow either is the default.
    assert_eq!(text(&off, "retry_wait_2"), "s15");
    assert_eq!(text(&off, "retry_wait_3"), "m20");
    assert_eq!(text(&off, "retry_wait_4"), "m15");
    // Computed as the default while off.
    assert_eq!(
        ladder::custom_steps(&Value::Object(off.clone()))[1..3],
        [900, 1200]
    );
    // Read back again (a save's coerce of what was kept) it stays, and on again it is 15 seconds.
    let again = car_policy::settings::coerce(&StdOs, &Value::Object(off.clone()));
    assert_eq!(text(&again, "retry_wait_2"), "s15");
    let mut back = again.clone();
    back.insert(Str::from(RELAY_FIELD), Value::Bool(true));
    let back = car_policy::settings::coerce(&StdOs, &Value::Object(back));
    assert_eq!(ladder::custom_steps(&Value::Object(back))[1], 15);
}

#[test]
fn an_administrators_policy_holds_relay_mode_off() {
    let Value::Object(on) = values(&[
        (RELAY_FIELD, Value::Bool(true)),
        ("observe_only", Value::Bool(false)),
    ]) else {
        unreachable!()
    };
    assert_eq!(
        managed::clamp(&on, &Managed::default()).get(RELAY_FIELD),
        Some(&Value::Bool(true))
    );
    for held in [
        Managed {
            disable_update_check: true,
            ..Managed::default()
        },
        Managed {
            max_recovery_attempts: Some(3),
            ..Managed::default()
        },
        Managed {
            force_observe_only: true,
            ..Managed::default()
        },
    ] {
        assert_eq!(
            managed::clamp(&on, &held).get(RELAY_FIELD),
            Some(&Value::Bool(false)),
            "{held:?}"
        );
    }
    // A mapping without relay mode is not given one.
    let mut without = on.clone();
    without.shift_remove(RELAY_FIELD);
    let clamped = managed::clamp(
        &without,
        &Managed {
            disable_update_check: true,
            ..Managed::default()
        },
    );
    assert!(clamped.get(RELAY_FIELD).is_none());
}
