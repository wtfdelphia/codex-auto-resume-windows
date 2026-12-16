//! The usage read (`codex/transport.py` `Backend.usage`), which relay mode tells apart when Codex refuses it for want
//! of an account, and relay mode's `set_goal_active`.

use car_machine::json::{Map, Value};

use super::{Backend, canonical_uuid};
use crate::appserver::Protocol;
use crate::errors::{Error, Result};
use crate::usage::parse_usage;

impl Backend {
    /// `usage()`: the usage the App Server reports, or the one answer that says it could not be read.
    pub fn usage(&mut self) -> Result<Map> {
        let mut no_account = false;
        let read = (|| -> Result<Map> {
            let mut client = Protocol::open(self)?;
            let result = match client.call("account/rateLimits/read", None) {
                Ok(result) => result,
                Err(error) => {
                    no_account = client.no_account;
                    return Err(error);
                }
            };
            let parsed = parse_usage(&result).map_err(Error::Python)?;
            client.close();
            Ok(parsed)
        })();
        match read {
            Ok(found) => Ok(found),
            Err(Error::Adapter(_) | Error::Os | Error::Python("ValueError")) => {
                let mut answer = Map::new();
                answer.insert("available".into(), Value::Null);
                answer.insert("reset_at".into(), Value::Null);
                answer.insert("limit_type".into(), Value::from("unknown"));
                // Relay mode: Codex refusing the read because no account is signed in is told apart by its reason
                // alone - still neither available nor not, and nothing of its words is kept.
                answer.insert(
                    "reason".into(),
                    Value::from(if no_account {
                        crate::usage::NO_ACCOUNT
                    } else {
                        "usage_probe_unavailable"
                    }),
                );
                Ok(answer)
            }
            Err(other) => Err(other),
        }
    }

    /// `set_goal_active(thread_id)` (relay mode, `engine/relaygoals.py`): ask Codex's app server to set conversation
    /// `thread_id`'s existing goal active. True where Codex answered without an error; whether the goal is active is
    /// read back from the goals database by the caller. Never an error.
    pub fn set_goal_active(&mut self, thread_id: &str) -> bool {
        if canonical_uuid(thread_id).is_err() {
            return false;
        }
        let set = (|| -> Result<()> {
            let mut client = Protocol::open(self)?;
            client.set_goal_active(thread_id)?;
            client.close();
            Ok(())
        })();
        set.is_ok()
    }
}
