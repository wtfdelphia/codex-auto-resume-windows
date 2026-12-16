//! Relay mode's part of the App Server protocol (`codex/appserver.py`): Codex's refusal of `account/rateLimits/read`
//! for want of an account told apart, and `thread/goal/set`, the one call that sets an existing goal active.

use car_machine::json::Value;

use super::{Protocol, note, object};
use crate::errors::{Error, Result};

/// Relay mode's one method (`engine/relaygoals.py`), NOT a member of [`PROTOCOL_METHODS`] - the generic
/// `call("thread/goal/set")` stays `protocol_method_not_allowed` - and written only by [`Protocol::set_goal_active`],
/// which sets an existing goal of one conversation active: the thread and the status alone, never a goal created.
pub const RELAY_METHODS: [&str; 1] = ["thread/goal/set"];
/// Relay mode: the words of Codex's refusal of `account/rateLimits/read` when no ChatGPT account is signed in (an API
/// key behind a relay), matched case-blind as a part of the error answer's message, which is then dropped - never kept,
/// logged or written. The one place to change if a real Codex words it otherwise. RESULTS still keeps REFUSED for it.
pub const NO_ACCOUNT_MESSAGES: [&str; 1] =
    ["codex account authentication required to read rate limits"];
/// `no_account(error)`: whether Codex's error answer says no account is signed in to read the usage with
/// ([`NO_ACCOUNT_MESSAGES`]). Only whether one of those words is in its message is read; the message is dropped.
pub fn no_account(error: &Value) -> bool {
    let Value::Object(error) = error else {
        return false;
    };
    let Some(Value::Str(message)) = error.get("message") else {
        return false;
    };
    let folded = String::from_utf8_lossy(message.as_bytes()).to_lowercase();
    NO_ACCOUNT_MESSAGES
        .iter()
        .any(|words| folded.contains(&words.to_lowercase()))
}

impl Protocol<'_> {
    /// `set_goal_active(thread_id)` (relay mode, [`RELAY_METHODS`]): `thread/goal/set` for one conversation, status
    /// active - the one call that writes it. Its answer, or the call's error; noted like every other call.
    pub fn set_goal_active(&mut self, thread_id: &str) -> Result<Value> {
        let method = RELAY_METHODS[0];
        let params = object(vec![
            ("threadId", Value::from(thread_id)),
            ("status", Value::from("active")),
        ]);
        match self.exchange(method, Some(params)) {
            Ok(result) => {
                note(self.backend, method, "ok");
                Ok(result)
            }
            Err(Error::Adapter(code)) => {
                let met = self.noted(code);
                note(self.backend, method, met);
                Err(Error::Adapter(code))
            }
            Err(other) => Err(other),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::super::{PROTOCOL_METHODS, ROUTE_METHODS};
    use super::*;
    use car_machine::json::Map;

    fn error_with(message: Option<&str>) -> Value {
        let mut map = Map::new();
        map.insert("code".into(), Value::from(-32600));
        if let Some(message) = message {
            map.insert("message".into(), Value::from(message));
        }
        Value::Object(map)
    }

    /// Relay mode (A): only Codex's refusal for no account reads as one - case-blind, as a part of its message.
    #[test]
    fn no_account_is_read_from_the_refusal_message_alone() {
        assert!(no_account(&error_with(Some(
            "Codex account authentication required to read rate limits"
        ))));
        assert!(no_account(&error_with(Some(
            "error: CODEX ACCOUNT AUTHENTICATION REQUIRED TO READ RATE LIMITS (401)"
        ))));
        assert!(!no_account(&error_with(Some("rate limits unavailable"))));
        assert!(!no_account(&error_with(Some("authentication required"))));
        assert!(!no_account(&error_with(None)));
        assert!(!no_account(&Value::Null));
        assert!(!no_account(&Value::from(
            "codex account authentication required to read rate limits"
        )));
    }

    /// Relay mode (D): `thread/goal/set` is written only by `set_goal_active`, never by the generic call.
    #[test]
    fn the_relay_method_is_not_a_protocol_method() {
        for method in RELAY_METHODS {
            assert!(!PROTOCOL_METHODS.contains(&method));
            assert!(!ROUTE_METHODS.contains(&method));
        }
    }
}
