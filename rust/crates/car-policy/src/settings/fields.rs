//! The settings' fields: the `Field` table, its lookups, the previews and ranges, and `coerce_field`.

use super::*;

/// What a field's raw value is coerced by (each coercer always answers a valid value).
#[derive(Clone, Copy, Debug)]
pub enum Coerce {
    Boolean,
    Int(i64, i64),
    Number(f64, f64),
    Choice(&'static [&'static str]),
    /// `continuation_style`: a folded style as the one it became, then a choice.
    Style,
    OptionalText,
    Custom,
    ByThread,
    Own(&'static [&'static str], &'static Own),
    Keys,
    Homes,
    Dismissed,
    NoticeKinds,
}

/// A field's default.
#[derive(Clone, Copy, Debug)]
pub enum FieldDefault {
    Null,
    Bool(bool),
    Int(i64),
    Float(f64),
    Str(&'static str),
    EmptyList,
}

impl FieldDefault {
    pub fn value(self) -> Value {
        match self {
            FieldDefault::Null => Value::Null,
            FieldDefault::Bool(on) => Value::Bool(on),
            FieldDefault::Int(number) => Value::from(number),
            FieldDefault::Float(number) => Value::Float(number),
            FieldDefault::Str(text) => Value::from(text),
            FieldDefault::EmptyList => Value::Array(Vec::new()),
        }
    }
}

/// One setting: its name, its default and its coercer (`FIELDS[name]`).
#[derive(Clone, Copy, Debug)]
pub struct Field {
    pub name: &'static str,
    pub default: FieldDefault,
    pub coerce: Coerce,
}

const fn field(name: &'static str, default: FieldDefault, coerce: Coerce) -> Field {
    Field {
        name,
        default,
        coerce,
    }
}

use Coerce as C;
use FieldDefault as D;

/// `FIELDS`, in the order the Python builds it.
pub static FIELDS: &[Field] = &[
    field("max_recovery_attempts", D::Int(4), C::Int(1, 20)),
    field("max_no_progress", D::Int(3), C::Int(1, 10)),
    field("max_chain_continuations", D::Int(6), C::Int(1, 10)),
    field(
        "retry_timing",
        D::Str(ladder::DEFAULT_TIMING),
        C::Choice(words::RETRY_TIMINGS),
    ),
    field(
        "detection_lookback_hours",
        D::Float(6.0),
        C::Number(0.0, 168.0),
    ),
    field("notifications", D::Bool(true), C::Boolean),
    field("show_tray", D::Bool(true), C::Boolean),
    field("notification_card", D::Bool(true), C::Boolean),
    field("start_with_codex", D::Bool(false), C::Boolean),
    field(
        "theme",
        D::Str(words::DEFAULT_THEME),
        C::Choice(words::THEMES),
    ),
    field(
        "panel_theme",
        D::Str(words::DEFAULT_PANEL_THEME),
        C::Choice(words::PANEL_THEMES),
    ),
    field(
        "design",
        D::Str(words::DEFAULT_DESIGN),
        C::Choice(words::DESIGNS),
    ),
    field("reduce_motion", D::Bool(false), C::Boolean),
    field("codex_exe", D::Null, C::OptionalText),
    field("recover_usage_limit", D::Bool(true), C::Boolean),
    field("recover_network_transient", D::Bool(true), C::Boolean),
    field("recover_timeout", D::Bool(true), C::Boolean),
    field("recover_rate_limit_transient", D::Bool(true), C::Boolean),
    field("recover_server_5xx", D::Bool(true), C::Boolean),
    field("recover_stream_interrupted", D::Bool(true), C::Boolean),
    field("notify_interruption", D::Bool(true), C::Boolean),
    field("notify_starting", D::Bool(true), C::Boolean),
    field("notify_result", D::Bool(true), C::Boolean),
    field("notify_stopped", D::Bool(true), C::Boolean),
    field("notify_needs_you", D::Bool(false), C::Boolean),
    field("notify_needs_you_invalid", D::Bool(true), C::Boolean),
    field("notify_needs_you_policy", D::Bool(true), C::Boolean),
    field("notify_needs_you_auth", D::Bool(true), C::Boolean),
    field("notify_needs_you_failure", D::Bool(true), C::Boolean),
    field(
        needsyou::STALL_FIELD,
        D::Str(needsyou::DEFAULT_STALL),
        C::Own(needsyou::STALL_WAITS, &needsyou::OWN_STALL),
    ),
    field(needsyou::SOUND_FIELD, D::Bool(false), C::Boolean),
    field(
        "interface_language",
        D::Str(l10n::SYSTEM),
        C::Choice(l10n::CHOICES),
    ),
    field(
        "continuation_language",
        D::Str(words::FOLLOW_INTERFACE),
        C::Choice(words::CONTINUATION_LANGUAGES),
    ),
    field(
        "continuation_style",
        D::Str(continuation::DEFAULT_STYLE),
        C::Style,
    ),
    field(
        "custom_message_mode",
        D::Str(continuation::DEFAULT_CUSTOM_MODE),
        C::Choice(continuation::CUSTOM_MODES),
    ),
    field("custom_message", D::Null, C::Custom),
    field("custom_message_usage_limit", D::Null, C::Custom),
    field("custom_message_rate_limit_transient", D::Null, C::Custom),
    field("custom_message_network_transient", D::Null, C::Custom),
    field("custom_message_timeout", D::Null, C::Custom),
    field("custom_message_server_5xx", D::Null, C::Custom),
    field("custom_message_stream_interrupted", D::Null, C::Custom),
    field(continuation::BY_THREAD_FIELD, D::Null, C::ByThread),
    field(
        "quiet_hours_start",
        D::Str(quiet::DEFAULT_START),
        C::Own(quiet::STARTS, &quiet::OWN_CLOCK),
    ),
    field(
        "quiet_hours_end",
        D::Str(quiet::DEFAULT_END),
        C::Own(quiet::TIMES, &quiet::OWN_CLOCK),
    ),
    field(
        "quiet_hours_days",
        D::Str(quiet::DEFAULT_DAYS),
        C::Own(quiet::DAY_CHOICES, &quiet::OWN_DAYS),
    ),
    field(
        "default_tier",
        D::Str(words::DEFAULT_TIER),
        C::Choice(words::TIERS),
    ),
    field("objection_minutes", D::Int(5), C::Int(1, 60)),
    field("observe_only", D::Bool(false), C::Boolean),
    field(
        "new_conversation_policy",
        D::Str("resume"),
        C::Choice(words::NEW_CONVERSATION_POLICIES),
    ),
    field(
        "project_policy",
        D::Str(projects::DEFAULT_POLICY),
        C::Choice(words::PROJECT_POLICIES),
    ),
    field(projects::ALWAYS, D::Str(""), C::Keys),
    field(projects::NEVER, D::Str(""), C::Keys),
    field(
        "retry_wait_1",
        D::Str("s5"),
        C::Own(ladder::FIRST_WAITS, &ladder::OWN_FIRST),
    ),
    field(
        "retry_wait_2",
        D::Str("m15"),
        C::Own(ladder::LATER_WAITS, &ladder::OWN_LATER),
    ),
    field(
        "retry_wait_3",
        D::Str("m15"),
        C::Own(ladder::LATER_WAITS, &ladder::OWN_LATER),
    ),
    field(
        "retry_wait_4",
        D::Str("m15"),
        C::Own(ladder::LATER_WAITS, &ladder::OWN_LATER),
    ),
    field(
        "retry_wait_5",
        D::Str("m15"),
        C::Own(ladder::LATER_WAITS, &ladder::OWN_LATER),
    ),
    field("retry_jitter", D::Bool(false), C::Boolean),
    field(
        "chain_time_ceiling",
        D::Str(ladder::DEFAULT_CEILING),
        C::Own(ladder::CEILINGS, &ladder::OWN_CEILING),
    ),
    field(
        "task_changed_guard",
        D::Str(guards::DEFAULT_TASK_GUARD),
        C::Choice(guards::TASK_GUARDS),
    ),
    field(
        "context_guard",
        D::Str(guards::DEFAULT_CONTEXT_GUARD),
        C::Own(guards::CONTEXT_GUARDS, &guards::OWN_CONTEXT),
    ),
    field(
        power::SLEEP_FIELD,
        D::Str(power::DEFAULT_SLEEP),
        C::Own(power::SLEEP_WAITS, &power::OWN_SLEEP),
    ),
    field(power::NETWORK_FIELD, D::Bool(false), C::Boolean),
    field(
        power::KEEP_AWAKE_FIELD,
        D::Str(power::DEFAULT_KEEP_AWAKE),
        C::Choice(power::KEEP_AWAKE_MODES),
    ),
    field(
        power::AWAKE_CAP_FIELD,
        D::Str(power::DEFAULT_AWAKE_CAP),
        C::Own(power::AWAKE_CAPS, &power::OWN_AWAKE_CAP),
    ),
    field(
        memguard::GUARD_FIELD,
        D::Str(memguard::DEFAULT_MODE),
        C::Choice(memguard::MODES),
    ),
    field(
        memguard::LIMIT_FIELD,
        D::Str(memguard::DEFAULT_LIMIT),
        C::Own(memguard::LIMITS, &memguard::LIMIT_OWN),
    ),
    field(statusfile::FIELD, D::Bool(false), C::Boolean),
    field(homes::FIELD, D::EmptyList, C::Homes),
    field(homefind::SWITCH, D::Bool(true), C::Boolean),
    field(homefind::DISMISSED, D::EmptyList, C::Dismissed),
    field(
        "notice_click",
        D::Str("page"),
        C::Choice(words::NOTICE_CLICKS),
    ),
    field(notice_kinds::FIELD, D::EmptyList, C::NoticeKinds),
    // Relay mode (`ladder::RELAY_FIELD`): off by default, and off changes nothing at all. A desktop preference: the
    // Dashboard alone writes it (its group, schema.rs).
    field(ladder::RELAY_FIELD, D::Bool(false), C::Boolean),
];

/// With relay mode on, the second to fifth Custom waits are coerced by these instead (`settings.RELAY_STEP_COERCERS`).
pub fn relay_coerce(name: &str) -> Option<Coerce> {
    if ladder::STEP_FIELDS[1..].contains(&name) {
        Some(C::Own(ladder::RELAY_LATER_WAITS, &ladder::OWN_RELAY_LATER))
    } else {
        None
    }
}

/// `FIELDS[name]`.
pub fn field_named(name: &str) -> Option<&'static Field> {
    FIELDS.iter().find(|field| field.name == name)
}

/// `OWN[name]`: the drop-downs that also take a value of the person's own.
pub fn own(name: &str) -> Option<&'static Own> {
    match field_named(name)?.coerce {
        C::Own(_, spec) => Some(spec),
        _ => None,
    }
}

/// `is_custom_text(name)`: whether a field holds Custom continuation text (not `custom_message_mode`).
pub fn is_custom_text(name: &str) -> bool {
    name.starts_with("custom_message") && name != "custom_message_mode"
}

/// `defaults()`: every setting at its default, in FIELDS' order.
pub fn defaults() -> Map {
    FIELDS
        .iter()
        .map(|field| (Str::from(field.name), field.default.value()))
        .collect()
}

/// `field_type(name)`: the JSON type a field's values have.
pub fn field_type(name: &str) -> &'static str {
    if name == continuation::BY_THREAD_FIELD {
        return "object";
    }
    match field_named(name).map(|field| field.default) {
        Some(D::EmptyList) => "array",
        Some(D::Bool(_)) => "boolean",
        Some(D::Int(_)) => "integer",
        Some(D::Float(_)) => "number",
        _ => "string",
    }
}

/// `ladder.previews()` as a surface is told it: each preset's waits, in the presets' order.
fn previews() -> Value {
    previews_of(false)
}

/// `ladder.previews(relay_on)` as a surface is told it.
fn previews_of(relay_on: bool) -> Value {
    Value::Object(
        ladder::previews_relay(relay_on)
            .into_iter()
            .map(|(name, waits)| {
                (
                    Str::from(name),
                    Value::Array(waits.into_iter().map(Value::from).collect()),
                )
            })
            .collect(),
    )
}

/// `RANGES[name]`: what a surface is told of a field's range or choices.
pub fn ranges(name: &str) -> Option<Map> {
    let mut range = Map::new();
    let mut put = |key: &str, value: Value| {
        range.insert(Str::from(key), value);
    };
    let list = |items: &[&str]| Value::Array(items.iter().map(|each| Value::from(*each)).collect());
    let field = field_named(name)?;
    match (name, field.coerce) {
        (_, C::Int(low, high)) => {
            put("min", Value::from(low));
            put("max", Value::from(high));
            if let Some((_, high)) = HIGH_LIMITS.iter().find(|(limit, _)| *limit == name) {
                put("high", Value::from(*high));
            }
        }
        (_, C::Number(low, high)) => {
            put("min", Value::Float(low));
            put("max", Value::Float(high));
        }
        ("retry_timing", C::Choice(choices)) => {
            put("choices", list(choices));
            put("waits", previews());
            put("relay_waits", previews_of(true));
        }
        ("notice_click", _) => return None,
        (_, C::Choice(choices)) => put("choices", list(choices)),
        (_, C::Style) => put("choices", list(continuation::STYLES)),
        (_, C::Own(choices, _)) => {
            let seconds_of = |choices: &[&str]| {
                let mut seconds = Map::new();
                for choice in choices {
                    let wait = ladder::WAIT_SECONDS
                        .iter()
                        .find(|(each, _)| each == choice)
                        .map_or(0, |(_, s)| *s);
                    seconds.insert(Str::from(*choice), Value::from(wait));
                }
                Value::Object(seconds)
            };
            put("choices", list(choices));
            if ladder::STEP_FIELDS.contains(&name) {
                put("seconds", seconds_of(choices));
            }
            // Relay mode's lists, for the surfaces to draw while it is on, beside the above.
            if ladder::STEP_FIELDS[1..].contains(&name) {
                put("relay_choices", list(ladder::RELAY_LATER_WAITS));
                put("relay_seconds", seconds_of(ladder::RELAY_LATER_WAITS));
                put(
                    "relay_custom",
                    ownvalues::published(&ladder::OWN_RELAY_LATER),
                );
            }
        }
        _ => return None,
    }
    Some(range)
}

// ------------------------------------------------------------------------------------------ errors

pub(super) fn is_str_in(value: &Value, allowed: &[&str]) -> bool {
    matches!(value, Value::Str(text) if text.as_str().is_some_and(|text| allowed.contains(&text)))
}

/// The field's coercer: `coercer(raw, default)`, which always answers a valid value.
pub fn coerce_field(os: &dyn Os, field: &Field, raw: &Value) -> Value {
    let default = field.default.value();
    match field.coerce {
        C::Boolean => match raw {
            Value::Bool(_) => raw.clone(),
            _ => default,
        },
        C::Int(low, high) => match raw {
            Value::Int(int)
                if int
                    .as_i64()
                    .is_some_and(|number| low <= number && number <= high) =>
            {
                raw.clone()
            }
            _ => default,
        },
        C::Number(low, high) => match (raw, Num::of(raw)) {
            (Value::Int(_) | Value::Float(_), Some(number)) => {
                let inside = pyval::compare(Num::Real(low), number)
                    .is_some_and(|order| order.is_le())
                    && pyval::compare(number, Num::Real(high)).is_some_and(|order| order.is_le());
                if inside {
                    Value::Float(number.as_f64())
                } else {
                    default
                }
            }
            _ => default,
        },
        C::Choice(allowed) => {
            if is_str_in(raw, allowed) {
                raw.clone()
            } else {
                default
            }
        }
        C::Style => {
            let folded = continuation::fold_style(raw);
            if is_str_in(&folded, continuation::STYLES) {
                folded
            } else {
                default
            }
        }
        C::OptionalText => match raw {
            Value::Str(text) if has_non_space(text) && text.len() <= CODEX_EXE_MAX => raw.clone(),
            _ => default,
        },
        C::Custom => match raw {
            Value::Null => Value::Null,
            _ => match continuation::validate_custom(raw) {
                Ok(_) => raw.clone(),
                Err(_) => default,
            },
        },
        C::ByThread => continuation::coerce_by_thread(raw, &default),
        C::Own(choices, spec) => ownvalues::coerce(raw, &default, choices, spec),
        C::Keys => projects::coerce_keys(raw, &default),
        C::Homes => homes::coerce(os, raw, &default),
        C::Dismissed => homefind::coerce_dismissed(os, raw, &default),
        C::NoticeKinds => notice_kinds::coerce(raw, &default),
    }
}
