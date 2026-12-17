//! `ladder.py`: how long a temporary failure waits before its continuation - the ladders, and what a person is
//! shown. Pure: nothing here reads a clock, a file or Codex.

use car_machine::json::Value;
use car_machine::pytext;
use car_machine::pyval::Py;

use super::value::{dict_or_empty, get, in_tuple, python_int, text};
pub use super::vocab_gen::ladder::{
    CEILINGS, CUSTOM, DEFAULT_CEILING, DEFAULT_STEPS, DEFAULT_TIMING, EARLY_STATES, FIRST_WAITS,
    LATER_WAITS, STEP_FIELDS, TIMINGS, WAITS,
};
use crate::settings::ownvalues::{Own, OwnKind, WEEK, amount};

/// `PRESETS`, v0.6.10's own.
pub const PRESETS: &[(&str, [i64; 5])] = &[
    ("conservative", [15, 45, 120, 300, 600]),
    ("normal", [5, 15, 30, 60, 120]),
    ("aggressive", [3, 8, 20, 45, 90]),
];
/// The engine's floor for one conversation: 15 minutes between two continuations, five a day.
pub const SPACING: i64 = 900;
pub const PER_DAY: i64 = 5;
/// A rate limit's first wait is never shorter (A22).
pub const RATE_LIMIT_FIRST: i64 = 60;
/// `WAIT_SECONDS`.
pub const WAIT_SECONDS: &[(&str, i64)] = &[
    ("s5", 5),
    ("s15", 15),
    ("s30", 30),
    ("m1", 60),
    ("m2", 120),
    ("m5", 300),
    ("m10", 600),
    ("m15", 900),
    ("m30", 1800),
    ("h1", 3600),
    ("h2", 7200),
    ("h3", 10800),
    ("h6", 21600),
];
/// `CEILING_SECONDS` (`off` is none).
pub const CEILING_SECONDS: &[(&str, Option<i64>)] = &[
    ("off", None),
    ("h1", Some(3600)),
    ("h3", Some(3 * 3600)),
    ("h6", Some(6 * 3600)),
    ("h12", Some(12 * 3600)),
    ("h24", Some(24 * 3600)),
];
/// Jitter: up to this share of a wait added to it, never taken off.
pub const JITTER_SHARE: f64 = 0.2;
/// The bounds of a failure the edition's plug took up (P17).
pub const ADMITTED_WAITS: [i64; 3] = [600, 900, 1800];
pub const ADMISSION_MAX_AGE: i64 = 6 * 3600;
pub const ADMITTED_MAX_SECONDS: i64 = 86400;
/// A capacity error the plug vouches for (CAPACITY).
pub const CAPACITY_WAITS: [i64; 4] = [60, 120, 240, 300];
pub const CAPACITY_SPACING: i64 = 60;
pub const CAPACITY_PER_DAY: i64 = 96;
pub const CAPACITY_MAX_SECONDS: i64 = 24 * 3600;
/// A usage limit whose reset core recorded has passed (VERIFIED_RESET): at most this many in 24 hours.
pub const RESET_PER_DAY: i64 = 24;
/// A usage-limited record the plug looks at early (EARLY).
pub const EARLY_SPACING: i64 = 300;
pub const EARLY_WINDOW: i64 = 30;

/// `OWN[field]`'s three: the first wait, a later one and the chain's time ceiling.
pub const OWN_FIRST: Own = Own::new(OwnKind::Duration, 5, 2 * 3600, &["s", "m", "h"]);
pub const OWN_LATER: Own = Own::new(OwnKind::Duration, SPACING, 6 * 3600, &["m", "h"]);
pub const OWN_CEILING: Own = Own::new(OwnKind::Duration, SPACING, WEEK, &["m", "h"]);

/// Relay mode (settings `relay_mode`, off by default): only while it is on, the engine's floor for one conversation is
/// RELAY_SPACING seconds and RELAY_PER_DAY a day, and the second to fifth Custom waits may be that short, in seconds,
/// minutes or hours, up to the same six hours. Off, every list, bound and preview here is the one above, unchanged.
pub const RELAY_FIELD: &str = "relay_mode";
/// The reason of a usage read Codex refused because no account is signed in (`codex/usage.NO_ACCOUNT`).
pub const USAGE_NO_ACCOUNT: &str = "usage_no_account";
pub const RELAY_SPACING: i64 = 15;
pub const RELAY_PER_DAY: i64 = 96;
/// `RELAY_LATER_WAITS`: the waits from RELAY_SPACING to six hours, in the waits' order.
pub const RELAY_LATER_WAITS: &[&str] = &[
    "s15", "s30", "m1", "m2", "m5", "m10", "m15", "m30", "h1", "h2", "h3", "h6",
];
/// `RELAY_OWN[field]`: a later wait of a person's own with relay mode on.
pub const OWN_RELAY_LATER: Own =
    Own::new(OwnKind::Duration, RELAY_SPACING, 6 * 3600, &["s", "m", "h"]);

/// `relay(values)`: whether relay mode is on in `values` - only a stored True is.
pub fn relay(values: &Value) -> bool {
    matches!(get(dict_or_empty(values), RELAY_FIELD), Value::Bool(true))
}

/// `spacing(values)`: the engine's floor between two continuations to one conversation, as `values` set it.
pub fn spacing(values: &Value) -> i64 {
    if relay(values) {
        RELAY_SPACING
    } else {
        SPACING
    }
}

/// `own_for(field, relay_on)`: what one step of the Custom ladder (or the ceiling) takes of a person's own.
pub fn own_for(field: &str, relay_on: bool) -> Option<&'static Own> {
    if relay_on && STEP_FIELDS[1..].contains(&field) {
        Some(&OWN_RELAY_LATER)
    } else {
        own(field)
    }
}

/// `choices_for(field, relay_on)`: the waits one step of the Custom ladder may be, with relay mode on or off.
pub fn choices_for_relay(field: &str, relay_on: bool) -> &'static [&'static str] {
    if field == STEP_FIELDS[0] || !relay_on {
        choices_for(field)
    } else {
        RELAY_LATER_WAITS
    }
}

/// `OWN[field]`.
pub fn own(field: &str) -> Option<&'static Own> {
    if field == STEP_FIELDS[0] {
        Some(&OWN_FIRST)
    } else if STEP_FIELDS[1..].contains(&field) {
        Some(&OWN_LATER)
    } else if field == "chain_time_ceiling" {
        Some(&OWN_CEILING)
    } else {
        None
    }
}

/// `WAIT_SECONDS[RetryWait(word)]`.
pub fn wait_seconds(word: &str) -> Option<i64> {
    WAIT_SECONDS
        .iter()
        .find(|(each, _)| *each == word)
        .map(|(_, seconds)| *seconds)
}

/// `choices_for(field)`: the waits one step of the Custom ladder may be.
pub fn choices_for(field: &str) -> &'static [&'static str] {
    if field == STEP_FIELDS[0] {
        FIRST_WAITS
    } else {
        LATER_WAITS
    }
}

/// `timing(values)`: the timing chosen; anything else is Normal.
pub fn timing(values: &Value) -> &'static str {
    let chosen = get(dict_or_empty(values), "retry_timing");
    TIMINGS
        .iter()
        .copied()
        .find(|each| text(chosen) == Some(*each))
        .unwrap_or(DEFAULT_TIMING)
}

/// `custom_steps(values)`: the five Custom waits in seconds.
pub fn custom_steps(values: &Value) -> [i64; 5] {
    let relay_on = relay(values);
    let values = dict_or_empty(values);
    let mut found = [0; 5];
    for (at, (field, default)) in STEP_FIELDS.iter().zip(DEFAULT_STEPS).enumerate() {
        let chosen = get(values, field);
        let spec = own_for(field, relay_on).expect("a step has its own");
        found[at] = match amount(spec, chosen).and_then(|measured| measured.number()) {
            Some(seconds) => seconds,
            None => {
                let word = if in_tuple(chosen, choices_for_relay(field, relay_on)) {
                    text(chosen).unwrap_or(default)
                } else {
                    default
                };
                wait_seconds(word).expect("a choice is a wait")
            }
        };
    }
    found
}

/// `ladder(values)`: the five waits in effect.
pub fn ladder(values: &Value) -> [i64; 5] {
    let chosen = timing(values);
    if chosen == CUSTOM {
        return custom_steps(values);
    }
    PRESETS
        .iter()
        .find(|(name, _)| *name == chosen)
        .map(|(_, steps)| *steps)
        .expect("a timing other than Custom is a preset")
}

/// `walks(values)`: whether the n-th attempt waits the n-th wait (Custom only).
pub fn walks(values: &Value) -> bool {
    timing(values) == CUSTOM
}

/// `wait_before(values, attempt, category)`: the wait before the `attempt`-th attempt at a task (1 for its first).
pub fn wait_before(values: &Value, attempt: &Value, category: &Value) -> Py<i64> {
    let steps = ladder(values);
    let walking = walks(values);
    let index = if walking {
        let count = python_int(attempt)?.min(steps.len() as i128);
        (count - 1).max(0) as usize
    } else {
        0
    };
    let mut delay = steps[index];
    if text(category) == Some("rate_limit_transient") && (index == 0 || !walking) {
        delay = delay.max(RATE_LIMIT_FIRST);
    }
    Ok(delay)
}

/// `preview(values)`: the wait before each of five attempts at a task, if each continuation fails at once.
pub fn preview(values: &Value) -> Vec<i64> {
    let steps = ladder(values);
    let floor = spacing(values);
    if walks(values) {
        let mut found = vec![steps[0]];
        found.extend(steps[1..].iter().map(|step| (*step).max(floor)));
        return found;
    }
    let mut found = vec![steps[0]];
    found.extend(std::iter::repeat_n(steps[0] + floor, steps.len() - 1));
    found
}

/// `previews()`: every preset's preview, in the presets' order.
pub fn previews() -> Vec<(&'static str, Vec<i64>)> {
    previews_relay(false)
}

/// `previews(relay_on)`: every preset's preview as relay mode on or off keeps it.
pub fn previews_relay(relay_on: bool) -> Vec<(&'static str, Vec<i64>)> {
    PRESETS
        .iter()
        .map(|(name, _)| {
            let mut values = car_machine::json::Map::new();
            if relay_on {
                values.insert(RELAY_FIELD.into(), Value::Bool(true));
            }
            values.insert("retry_timing".into(), Value::from(*name));
            (*name, preview(&Value::Object(values)))
        })
        .collect()
}

/// `round(x, 6)`: correctly rounded to six places, ties to even, as CPython rounds a float.
fn round6(x: f64) -> f64 {
    if !x.is_finite() {
        return x;
    }
    format!("{x:.6}").parse().unwrap_or(x)
}

/// `jittered(delay, values, draw)`: `delay`, lengthened by up to a fifth when jitter is on.
pub fn jittered(delay: &Value, values: &Value, draw: &Value) -> Py<Value> {
    if !matches!(
        get(dict_or_empty(values), "retry_jitter"),
        Value::Bool(true)
    ) {
        return Ok(delay.clone());
    }
    let share = match draw {
        Value::Float(x) if (0.0..1.0).contains(x) => *x,
        _ => 0.0,
    };
    let base = match delay {
        Value::Bool(on) => f64::from(u8::from(*on)),
        Value::Int(number) => pytext::to_float(&Value::Int(number.clone()))?,
        Value::Float(x) => *x,
        _ => return Err("TypeError"),
    };
    let rounded = round6(base * (1.0 + JITTER_SHARE * share));
    if rounded.is_nan() {
        return Err("ValueError");
    }
    if rounded.is_infinite() {
        return Err("OverflowError");
    }
    let ceiled = rounded.ceil();
    if ceiled.abs() < 9.0e18 {
        Ok(Value::from(ceiled as i64))
    } else {
        Ok(Value::Int(
            car_machine::json::Int::parse(&format!("{ceiled:.0}")).ok_or("OverflowError")?,
        ))
    }
}

/// `ceiling(values)`: the time ceiling in seconds, or None.
pub fn ceiling(values: &Value) -> Option<i64> {
    let chosen = get(dict_or_empty(values), "chain_time_ceiling");
    if let Some(word) = text(chosen)
        && let Some((_, seconds)) = CEILING_SECONDS.iter().find(|(each, _)| *each == word)
    {
        return *seconds;
    }
    amount(&OWN_CEILING, chosen).and_then(|found| found.number())
}

#[cfg(test)]
mod relay_tests {
    //! Relay mode (B/C): its floors only while `relay_mode` is True; off, every wait is v0.6.26's.
    use super::*;
    use car_machine::json::Map;

    fn values(pairs: &[(&str, Value)]) -> Value {
        let mut map = Map::new();
        for (key, value) in pairs {
            map.insert((*key).into(), value.clone());
        }
        Value::Object(map)
    }

    #[test]
    fn only_a_stored_true_is_relay_mode() {
        assert!(!relay(&values(&[])));
        assert!(!relay(&Value::Null));
        assert!(!relay(&values(&[(RELAY_FIELD, Value::from("true"))])));
        assert!(!relay(&values(&[(RELAY_FIELD, Value::from(1))])));
        assert!(relay(&values(&[(RELAY_FIELD, Value::Bool(true))])));
    }

    #[test]
    fn the_floors_are_fifteen_seconds_and_96_a_day_only_with_relay_mode_on() {
        assert_eq!((RELAY_SPACING, RELAY_PER_DAY), (15, 96));
        assert_eq!(spacing(&values(&[])), SPACING);
        assert_eq!(
            spacing(&values(&[(RELAY_FIELD, Value::Bool(false))])),
            SPACING
        );
        assert_eq!(
            spacing(&values(&[(RELAY_FIELD, Value::Bool(true))])),
            RELAY_SPACING
        );
    }

    #[test]
    fn the_later_custom_waits_take_seconds_only_with_relay_mode_on() {
        let custom = |relay_on: bool| {
            values(&[
                ("retry_timing", Value::from(CUSTOM)),
                ("retry_wait_1", Value::from("s5")),
                ("retry_wait_2", Value::from("s15")),
                ("retry_wait_3", Value::from("s30")),
                ("retry_wait_4", Value::from("m1")),
                ("retry_wait_5", Value::from("h1")),
                (RELAY_FIELD, Value::Bool(relay_on)),
            ])
        };
        assert_eq!(custom_steps(&custom(true)), [5, 15, 30, 60, 3600]);
        // Off: a wait under fifteen minutes is not one of the waits, so its step's default stands.
        let off = custom_steps(&custom(false));
        assert_eq!(off[0], 5);
        assert_eq!(&off[1..3], &[900, 900]);
        assert_eq!(off[4], 3600);
        assert_eq!(preview(&custom(true)), vec![5, 15, 30, 60, 3600]);
        assert!(
            preview(&custom(false))[1..]
                .iter()
                .all(|wait| *wait >= SPACING)
        );
    }

    #[test]
    fn the_first_wait_and_the_choices_are_unchanged_by_relay_mode() {
        assert_eq!(
            choices_for_relay(STEP_FIELDS[0], true),
            choices_for(STEP_FIELDS[0])
        );
        assert_eq!(
            choices_for_relay(STEP_FIELDS[1], false),
            choices_for(STEP_FIELDS[1])
        );
        assert_eq!(choices_for_relay(STEP_FIELDS[1], true), RELAY_LATER_WAITS);
        // By value: a `const`'s address is not one place (each use may be its own copy, and the release test
        // build's was not), so `std::ptr::eq` said no to the very same bounds.
        assert_eq!(own_for(STEP_FIELDS[0], true), own(STEP_FIELDS[0]));
        assert_eq!(own_for(STEP_FIELDS[2], true), Some(&OWN_RELAY_LATER));
        assert_ne!(own_for(STEP_FIELDS[2], true), own(STEP_FIELDS[2]));
        assert_eq!(previews(), previews_relay(false));
    }

    #[test]
    fn presets_wait_the_relay_floor_with_relay_mode_on() {
        for ((name, off), (_, on)) in previews_relay(false).into_iter().zip(previews_relay(true)) {
            assert_eq!(off[0], on[0], "{name}");
            assert_eq!(off[1], off[0] + SPACING, "{name}");
            assert_eq!(on[1], on[0] + RELAY_SPACING, "{name}");
        }
    }
}
