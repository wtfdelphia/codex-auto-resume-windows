//! `codex/goals.py`: relay mode's look at Codex's goals database, read-only - which conversations have a paused goal,
//! never what it says. The newest `goals_<N>.sqlite` in the Codex home by its number, a link never followed, its four
//! columns required, opened read-only (`sql::connect`: `mode=ro`, `query_only`, `trusted_schema` off). `objective`,
//! the person's own words, is never read. Anything that goes wrong is [`GoalsUnavailable`]: relay mode then sets
//! nothing.

use std::path::Path;

use car_config::winpath;
use car_machine::domain::ids::is_uuid;
use car_machine::json::Value;
use car_machine::pytext::decimal_value;

use crate::paths::{child, parent_of, safe_path};
use crate::sql::{self, Cell, Param};
use crate::system::PolicyOs;

pub const TABLE: &str = "thread_goals";
pub const COLUMNS: &[&str] = &["thread_id", "goal_id", "status", "updated_at_ms"];
/// The statuses Codex stores (a CHECK of exactly these); relay mode acts on PAUSED alone.
pub const STATUSES: &[&str] = &[
    "active",
    "paused",
    "blocked",
    "usage_limited",
    "budget_limited",
    "complete",
];
pub const ACTIVE: &str = "active";
pub const PAUSED: &str = "paused";
pub const SELECT_ONE: &str =
    "SELECT goal_id, status, updated_at_ms FROM thread_goals WHERE thread_id=?";
pub const SELECT_PAUSED: &str =
    "SELECT thread_id, goal_id, updated_at_ms FROM thread_goals WHERE status=? LIMIT ?";
pub const MAX_GOAL_ID: usize = 128;
/// The most paused goals one look reads.
pub const MAX_PAUSED: i64 = 256;

/// `GoalsUnavailable`: the goals database could not be read as this reads it. A static reason only.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct GoalsUnavailable(pub &'static str);

pub type Read<T> = std::result::Result<T, GoalsUnavailable>;

/// One conversation's goal: which conversation, which goal, its status, when it last changed.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Goal {
    pub thread_id: String,
    pub goal_id: String,
    pub status: String,
    pub updated_at_ms: i64,
}

/// `PATTERN.fullmatch(name)`: `goals_(\d+)\.sqlite`, its number as `int()` reads it.
pub fn generation(name: &str) -> Option<u128> {
    let digits = name.strip_prefix("goals_")?.strip_suffix(".sqlite")?;
    if digits.is_empty() {
        return None;
    }
    digits.chars().try_fold(0u128, |sum, c| {
        decimal_value(c).map(|digit| sum.saturating_mul(10).saturating_add(u128::from(digit)))
    })
}

/// `_shaped(thread_id, goal_id, status, updated)`.
fn shaped(thread_id: &Cell, goal_id: &Cell, status: &str, updated: &Cell) -> Option<Goal> {
    let (Cell::Text(thread_id), Cell::Text(goal_id), Cell::Int(updated)) =
        (thread_id, goal_id, updated)
    else {
        return None;
    };
    if !is_uuid(&Value::from(thread_id.as_str()))
        || goal_id.is_empty()
        || goal_id.chars().count() > MAX_GOAL_ID
        || !STATUSES.contains(&status)
    {
        return None;
    }
    Some(Goal {
        thread_id: thread_id.clone(),
        goal_id: goal_id.clone(),
        status: status.to_owned(),
        updated_at_ms: *updated,
    })
}

/// The goals database of one Codex home.
pub struct Goals {
    /// `_safe_path(Path(home))`.
    pub home: String,
}

impl Goals {
    /// `Goals(home)`.
    pub fn new(home: &str) -> Read<Goals> {
        let home = safe_path(&PolicyOs, home)
            .map_err(|_| GoalsUnavailable("the Codex home cannot be resolved"))?;
        Ok(Goals { home })
    }

    /// `_path()`: the newest generation's file.
    fn path(&self) -> Read<String> {
        let listing = || GoalsUnavailable("the Codex home cannot be listed");
        let mut best: Option<(u128, String)> = None;
        for entry in std::fs::read_dir(&self.home).map_err(|_| listing())? {
            let entry = entry.map_err(|_| listing())?;
            let name = entry.file_name().to_string_lossy().into_owned();
            let Some(number) = generation(&name) else {
                continue;
            };
            let full = child(&self.home, &name);
            if Path::new(&full).is_file() && !car_platform::links::is_symlink(Path::new(&full)) {
                // `max` keeps the first of equals.
                if best.as_ref().is_none_or(|(held, _)| number > *held) {
                    best = Some((number, full));
                }
            }
        }
        let Some((_, path)) = best else {
            return Err(GoalsUnavailable("no goals database"));
        };
        let path = safe_path(&PolicyOs, &path)
            .map_err(|_| GoalsUnavailable("the goals database cannot be read"))?;
        if !winpath::same_path(&parent_of(&path), &self.home) {
            return Err(GoalsUnavailable(
                "the goals database is outside the Codex home",
            ));
        }
        Ok(path)
    }

    /// `_rows(query, arguments)`.
    fn rows(&self, query: &str, arguments: &[Param<'_>]) -> Read<Vec<sql::Row>> {
        let cannot = || GoalsUnavailable("the goals database cannot be read");
        let path = self.path()?;
        let connection = sql::connect(Path::new(&path)).map_err(|_| cannot())?;
        let found = sql::columns(&connection, TABLE).map_err(|_| cannot())?;
        if !COLUMNS
            .iter()
            .all(|column| found.iter().any(|each| each == column))
        {
            return Err(GoalsUnavailable("the goals table has moved on"));
        }
        sql::query(&connection, query, arguments).map_err(|_| cannot())
    }

    /// `read(thread_id)`: the goal of conversation `thread_id`, or none where it has none. Unavailable for a goal of
    /// no shape.
    pub fn read(&self, thread_id: &str) -> Read<Option<Goal>> {
        let rows = self.rows(SELECT_ONE, &[Param::Text(thread_id)])?;
        let Some(row) = rows.into_iter().next() else {
            return Ok(None);
        };
        let status = row.at(1).text().unwrap_or_default().to_owned();
        shaped(
            &Cell::Text(thread_id.to_owned()),
            row.at(0),
            &status,
            row.at(2),
        )
        .map(Some)
        .ok_or(GoalsUnavailable("a goal of no shape this knows"))
    }

    /// `paused()`: every conversation's goal whose status is paused - at most MAX_PAUSED - skipping a row of no shape.
    pub fn paused(&self) -> Read<Vec<Goal>> {
        Ok(self
            .rows(
                SELECT_PAUSED,
                &[Param::Text(PAUSED), Param::Int(MAX_PAUSED)],
            )?
            .iter()
            .filter_map(|row| shaped(row.at(0), row.at(1), PAUSED, row.at(2)))
            .collect())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_generation_is_its_number_and_nothing_else() {
        assert_eq!(generation("goals_12.sqlite"), Some(12));
        assert_eq!(generation("goals_.sqlite"), None);
        assert_eq!(generation("goals_1.sqlite-wal"), None);
        assert_eq!(generation("goal_1.sqlite"), None);
    }

    #[test]
    fn a_goal_of_no_shape_is_skipped() {
        let thread = Cell::Text("0198f0f2-2b8e-7c31-9a1d-6f2e3b4c5d6e".into());
        let goal = Cell::Text("g1".into());
        assert!(shaped(&thread, &goal, PAUSED, &Cell::Int(1)).is_some());
        assert!(shaped(&thread, &goal, "dreaming", &Cell::Int(1)).is_none());
        assert!(
            shaped(
                &Cell::Text("not a uuid".into()),
                &goal,
                PAUSED,
                &Cell::Int(1)
            )
            .is_none()
        );
        assert!(shaped(&thread, &Cell::Text(String::new()), PAUSED, &Cell::Int(1)).is_none());
        assert!(shaped(&thread, &Cell::Text("x".repeat(129)), PAUSED, &Cell::Int(1)).is_none());
        assert!(shaped(&thread, &goal, PAUSED, &Cell::Text("1".into())).is_none());
    }
}
