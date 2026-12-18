//! Failures and what a notice names: latest_failures, passed-over turns, identity, task facts, progress, reset hints.

use super::*;

impl LocalSource {
    /// `latest_failures(since, needs_you, admissible, shapes)`: every conversation's latest turn that failed since
    /// `since` and that this product would recover (`detect`). `needs_you` (v0.6.11) adds those of these categories,
    /// normalized the same way with the id `detect` would give, but never through it: none can become a record
    /// (A14).
    ///
    /// v0.6.14, only while the plug wants P17: `admissible` adds, marked so, those it may take up, and `shapes` gives
    /// each entry its error's shape - never a word of a message; each through the same check of its conversation
    /// (A15).
    pub fn latest_failures(
        &self,
        since: &Value,
        needs_you: &BTreeSet<String>,
        admissible: bool,
        shapes: bool,
    ) -> Result<Vec<Map>> {
        if !epoch(since)? {
            return Err(Error::source("Invalid detection start timestamp"));
        }
        // Read only failure metadata; no transcript scanning or folder traversal.
        let rows = self.with_db("history", |connection| {
            Ok(sql::query(
                connection,
                "SELECT t.thread_id,t.turn_id,t.status,t.started_at,t.completed_at,\
                 t.rollout_ordinal,t.error_json FROM thread_turns t \
                 WHERE t.status='failed' AND t.completed_at>=? \
                 AND NOT EXISTS (SELECT 1 FROM thread_turns n \
                 WHERE n.thread_id=t.thread_id AND n.rollout_ordinal>t.rollout_ordinal)",
                &[number_param(since)],
            )?)
        })?;
        let mut result = Vec::new();
        for row in &rows {
            // A turn recorded under another id is read as its conversation's (`owner`); no owner, no failure.
            let dict = row.dict();
            let (owner, why, index) = if judge(&dict, needs_you, admissible, shapes)?.is_some() {
                self.owner(row.get("thread_id").text(), row.get("turn_id").text())?
            } else {
                (None, None, 0)
            };
            if let Some(owner) = owner
                && why.is_none()
            {
                let placed = rollout::placed(&dict, &Value::from(owner.as_str()), index);
                if let Some(found) = judge(&placed, needs_you, admissible, shapes)? {
                    result.push(found);
                }
            }
        }
        Ok(result)
    }

    /// `passed_over(since, before, every_status, known, newest, deadline)`: what `latest_failures` does not bring, and
    /// why (v0.6.16-beta.3, issue #27). "passed": each failed turn completed at `before` or later - or, with
    /// `every_status` (the Diagnostics check), every conversation's latest turn - whose turn id is not in `known`,
    /// with the reason (`domain/skips.py`) it stops at, in the order `latest_failures` decides: a later turn (A17),
    /// before `since` (A16), its conversation (A15, `owner`), its kind (A13); None where it would be brought, or is no
    /// failure. "seen": how many failed latest turns from `since` on the read held. Lifecycle columns, ids and kind
    /// words only. With `newest` (every_status only) the most recent that many conversations, "more" saying how many
    /// are left out; past `deadline` (`rollout::monotonic`) nothing more is explained, "unchecked" saying how many were
    /// not.
    pub fn passed_over(
        &self,
        since: &Value,
        before: &Value,
        every_status: bool,
        known: &BTreeSet<String>,
        newest: Option<usize>,
        deadline: Option<f64>,
    ) -> Result<Map> {
        self.passed_over_with(since, before, every_status, known, newest, deadline, false)
    }

    /// b2fix (beta.2 review): `passed_over(since, before, known=known)` for a look that comes back every minute (NU5's
    /// unknown labels): each failed turn's owner is looked up once and remembered ([`Owners`]), so a second look over
    /// the same day reads the turns again but scans the threads table only for the turns it has not seen.
    pub fn passed_over_remembered(
        &self,
        since: &Value,
        before: &Value,
        known: &BTreeSet<String>,
    ) -> Result<Map> {
        self.passed_over_with(since, before, false, known, None, None, true)
    }

    /// How many owners `passed_over_remembered` has looked up (not found remembered) in this reader's life.
    pub fn owners_looked_up(&self) -> usize {
        self.owners
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
            .looked_up
    }

    /// `owner(turns_id, turn_id)`, remembered where `remember` is set and both ids are text.
    fn owner_for(
        &self,
        turns_id: Option<&str>,
        turn_id: Option<&str>,
        remember: bool,
    ) -> Result<Owned> {
        let (true, Some(thread), Some(turn)) = (remember, turns_id, turn_id) else {
            return self.owner(turns_id, turn_id);
        };
        let owners = || {
            self.owners
                .lock()
                .unwrap_or_else(std::sync::PoisonError::into_inner)
        };
        let key = (thread.to_owned(), turn.to_owned());
        let now = rollout::monotonic();
        {
            let mut held = owners();
            held.scoped(&self.widened, &self.session_kinds);
            if let Some(found) = held.get(&key, now) {
                return Ok(found);
            }
        }
        let found = self.owner(turns_id, turn_id)?;
        owners().put(key, now, found.clone());
        Ok(found)
    }

    #[allow(clippy::too_many_arguments)]
    fn passed_over_with(
        &self,
        since: &Value,
        before: &Value,
        every_status: bool,
        known: &BTreeSet<String>,
        newest: Option<usize>,
        deadline: Option<f64>,
        remember: bool,
    ) -> Result<Map> {
        if !epoch(since)? || !epoch(before)? {
            return Err(Error::source("Invalid detection start timestamp"));
        }
        let newest = newest.filter(|each| *each != 0);
        let rows = self.with_db("history", |connection| {
            let ending = if newest.is_some() {
                " AND NOT EXISTS (SELECT 1 FROM thread_turns n WHERE n.thread_id=t.thread_id AND n.rollout_ordinal\
                 >t.rollout_ordinal) ORDER BY coalesce(t.completed_at,t.started_at) DESC"
            } else {
                ""
            };
            Ok(sql::query(
                connection,
                &format!(
                    "SELECT t.thread_id,t.turn_id,t.status,t.started_at,t.completed_at,t.rollout_ordinal,t.error_json,\
                     EXISTS (SELECT 1 FROM thread_turns n WHERE n.thread_id=t.thread_id \
                     AND n.rollout_ordinal>t.rollout_ordinal) AS later FROM thread_turns t \
                     WHERE (t.status='failed' OR ?) AND coalesce(t.completed_at,t.started_at)>=?{ending}"
                ),
                &[Param::Int(i64::from(every_status)), number_param(before)],
            )?)
        })?;
        let total = rows.len();
        let kept = newest.unwrap_or(total);
        let more = total.saturating_sub(kept);
        let rows = &rows[..kept.min(total)];
        let (mut seen, mut found, mut unchecked) = (0i64, Vec::new(), 0i64);
        for row in rows {
            if let Some(limit) = deadline
                && rollout::monotonic() > limit
            {
                unchecked += 1;
                continue;
            }
            let failed = row.get("status").text() == Some("failed");
            let when = row.value("completed_at");
            let later = row.get("later").truthy();
            let inside = epoch(&when)? && pyval::less_or_equal(since, &when)?;
            seen += i64::from(failed && inside && !later);
            let turn = row.get("turn_id");
            if (every_status && later) || turn.text().is_some_and(|word| known.contains(word)) {
                continue;
            }
            let dict = row.dict();
            let category: Option<&'static str> = if failed {
                normalize(&Value::Object(dict.clone()))?
                    .and_then(|found| found.get("category").cloned())
                    .and_then(|held| match held {
                        Value::Str(text) => text.as_str().and_then(|word| {
                            failures::CATEGORIES
                                .iter()
                                .find(|each| **each == word)
                                .copied()
                        }),
                        _ => None,
                    })
            } else {
                None
            };
            let thread_value = row.value("thread_id");
            let (owner, why, index): (Value, Option<Why>, usize) = if later {
                (thread_value.clone(), Some(Why::new(skips_newer(), None)), 0)
            } else if failed && !inside {
                (
                    thread_value.clone(),
                    Some(Why::new(skips_before(), None)),
                    0,
                )
            } else {
                let (owner, why, index) =
                    self.owner_for(row.get("thread_id").text(), turn.text(), remember)?;
                (
                    owner.map_or(Value::Null, |each| Value::from(each.as_str())),
                    why,
                    index,
                )
            };
            let mut why = why;
            if why.is_none() && failed {
                let placed = rollout::placed(&dict, &owner, index);
                if judge(&placed, &BTreeSet::new(), false, false)?.is_none() {
                    why = Some(Why::new(
                        skips_not_recovered(),
                        Some(skips::kind(&category.map_or(Value::Null, Value::from))),
                    ));
                }
            }
            let owner_or = if pyval::truthy(&owner) {
                owner.clone()
            } else {
                thread_value.clone()
            };
            let turns_id = if !pyval::eq(&owner, &Value::Null) && !pyval::eq(&owner, &thread_value)
            {
                thread_value.clone()
            } else {
                Value::Null
            };
            let status = row_status(&row.value("status"))?;
            found.push(Value::Object(obj(vec![
                ("thread_id", owner_or),
                ("turn_id", row.value("turn_id")),
                ("turns_id", turns_id),
                ("status", status.map_or(Value::Null, Value::from)),
                ("category", category.map_or(Value::Null, Value::from)),
                (
                    "completed_at",
                    if epoch(&when)? {
                        when.clone()
                    } else {
                        Value::Null
                    },
                ),
                (
                    "reason",
                    why.as_ref()
                        .map_or(Value::Null, |each| Value::from(each.reason)),
                ),
                (
                    "kind",
                    why.as_ref()
                        .and_then(|each| each.kind.as_deref())
                        .map_or(Value::Null, Value::from),
                ),
            ])));
        }
        Ok(obj(vec![
            ("seen", Value::from(seen)),
            ("passed", Value::Array(found)),
            ("more", Value::from(more as i64)),
            ("unchecked", Value::from(unchecked)),
        ]))
    }

    /// `identity(thread_id)`: human-facing labels for one thread, never used to *find* one. Only `threads.name` is
    /// read as a title: `title`, `preview` and `first_user_message` hold the raw first prompt (up to 67 KB seen), so
    /// they are never touched; `name` is capped and single-line-checked anyway. A missing column is no error.
    pub fn identity(&self, thread_id: &str) -> Result<Map> {
        if !is_uuid(thread_id) {
            return Ok(blank_identity());
        }
        blank_unread(self.with_db("state", |connection| {
            let columns = sql::columns(connection, "threads")?;
            identity_in(connection, &columns, thread_id)
        }))
    }

    /// `identity` of each of `threads`, the state database opened once for all of them rather than once each: what a
    /// list of recoveries asks (car-control's `described`, every refresh of an open Dashboard - v0.6.26 opened it twice
    /// for each saved recovery, about 13 ms and 140 file operations). Nothing is kept between two calls. One whose
    /// `identity` would be an error is left out.
    pub fn identities<'a>(
        &self,
        threads: impl IntoIterator<Item = &'a str>,
    ) -> std::collections::BTreeMap<&'a str, Map> {
        let mut found = std::collections::BTreeMap::new();
        let mut wanted = std::collections::BTreeSet::new();
        for thread in threads {
            if is_uuid(thread) {
                wanted.insert(thread);
            } else {
                found.insert(thread, blank_identity());
            }
        }
        if wanted.is_empty() {
            return found;
        }
        let read = self.with_db("state", |connection| {
            let columns = sql::columns(connection, "threads")?;
            for thread in &wanted {
                if let Ok(labels) = blank_unread(identity_in(connection, &columns, thread)) {
                    found.insert(*thread, labels);
                }
            }
            Ok(blank_identity())
        });
        // A database none of them can be read from names none of them.
        if read.is_err()
            && let Ok(blank) = blank_unread(read)
        {
            found.extend(wanted.into_iter().map(|thread| (thread, blank.clone())));
        }
        found
    }

    /// `project_key(thread_id)`: the key of the project a conversation is filed under (`projects::key_for`), or None:
    /// its project id or else its folder, digested here - the key is all that leaves, and nothing is found by it (B8).
    /// Asked only when Settings let some projects resume and not others; the two columns the labels read.
    pub fn project_key(&self, thread_id: &str) -> Result<Option<String>> {
        if !is_uuid(thread_id) {
            return Ok(None);
        }
        let found = self.with_db("state", |connection| {
            let columns = sql::columns(connection, "threads")?;
            let wanted: Vec<&str> = ["project_id", "cwd"]
                .into_iter()
                .filter(|name| columns.iter().any(|each| each == name))
                .collect();
            if wanted.is_empty() {
                return Ok(None);
            }
            Ok(sql::first(
                connection,
                &format!("SELECT {} FROM threads WHERE id=?", wanted.join(",")),
                &[Param::Text(thread_id)],
            )?)
        });
        let row = match found {
            Err(Error::Source(_) | Error::Sqlite | Error::Os | Error::Python("ValueError")) => {
                return Ok(None);
            }
            Err(other) => return Err(other),
            Ok(row) => row,
        };
        let Some(row) = row else {
            return Ok(None);
        };
        let project = if row.has("project_id") {
            row.value("project_id")
        } else {
            Value::Null
        };
        let cwd = if row.has("cwd") {
            row.value("cwd")
        } else {
            Value::Null
        };
        Ok(projects::key_for(&project, &cwd))
    }

    /// `task_facts(thread_id, fingerprint, tokens)`: what the two guards of v0.6.11 read of a conversation
    /// (`guards`), and only what they ask: "print", the digest of its model, approval mode and folder's git HEAD
    /// (`workspace.rs`), and "tokens", Codex's own count where `tokens_used` is a numeric column - each None where it
    /// cannot be read. Each column only if it is there (B5); only the digest and the count leave, and neither guard is
    /// on at the defaults.
    pub fn task_facts(&self, thread_id: &str, fingerprint: bool, tokens: bool) -> Result<Map> {
        let mut found = obj(vec![("print", Value::Null), ("tokens", Value::Null)]);
        if !is_uuid(thread_id) || !(fingerprint || tokens) {
            return Ok(found);
        }
        let read = self.with_db("state", |connection| {
            let columns = sql::column_types(connection, "threads")?;
            let has = |name: &str| columns.iter().any(|(each, _)| each == name);
            let mut wanted: Vec<&str> = ["cwd", "model", "approval_mode"]
                .into_iter()
                .filter(|name| fingerprint && has(name))
                .collect();
            let counted = tokens
                && columns
                    .iter()
                    .find(|(each, _)| each == "tokens_used")
                    .is_some_and(|(_, declared)| declared.contains("INT"));
            if counted {
                wanted.push("tokens_used");
            }
            if wanted.is_empty() {
                return Ok(None);
            }
            Ok(sql::first(
                connection,
                &format!("SELECT {} FROM threads WHERE id=?", wanted.join(",")),
                &[Param::Text(thread_id)],
            )?
            .map(|row| (row, counted)))
        });
        let (row, counted) = match read {
            Err(Error::Source(_) | Error::Sqlite | Error::Os | Error::Python("ValueError")) => {
                return Ok(found);
            }
            Err(other) => return Err(other),
            Ok(None) => return Ok(found),
            Ok(Some(pair)) => pair,
        };
        if counted {
            found.insert(
                Str::from("tokens"),
                guards::tokens(&row.value("tokens_used")).map_or(Value::Null, Value::from),
            );
        }
        if fingerprint {
            let text = |name: &str| match row.get(name) {
                Cell::Text(each) if row.has(name) => Value::from(each.as_str()),
                _ => Value::Null,
            };
            let (cwd, model, approval) = (text("cwd"), text("model"), text("approval_mode"));
            let head = match &cwd {
                Value::Str(folder) if !folder.is_empty() => {
                    workspace::head_digest(folder.as_str().unwrap_or(""))
                }
                _ => workspace::UNREADABLE.to_owned(),
            };
            let print = guards::fingerprint(&model, &approval, &Value::from(head.as_str()))?;
            found.insert(Str::from("print"), Value::from(print));
        }
        Ok(found)
    }

    /// `progress(thread_id, after_ordinal)`: content-free evidence that something happened after a given turn:
    /// whether a later turn exists, one completed, and a completed one recorded a final agent item - lifecycle
    /// columns only.
    pub fn progress(&self, thread_id: &str, after_ordinal: &Value) -> Result<Map> {
        let empty = || {
            obj(vec![
                ("later_turn", Value::Bool(false)),
                ("later_completed", Value::Bool(false)),
                ("assistant_reply", Value::Bool(false)),
            ])
        };
        if !is_uuid(thread_id) || !pyval::is_int(after_ordinal) {
            return Ok(empty());
        }
        let outcome = (|| -> Result<(Vec<Row>, bool)> {
            let chain = self.ids(thread_id)?;
            let (condition, parameters) = Self::after(&chain, after_ordinal, "")?;
            self.with_db("history", |connection| {
                let columns = sql::columns(connection, "thread_turns")?;
                let last = columns.iter().any(|each| each == "final_agent_item_id");
                let rows = sql::query(
                    connection,
                    &format!(
                        "SELECT status, completed_at{} FROM thread_turns WHERE {condition}",
                        if last { ", final_agent_item_id" } else { "" }
                    ),
                    &parameters,
                )?;
                Ok((rows, last))
            })
        })();
        let (rows, last) = match outcome {
            Err(Error::Source(_) | Error::Sqlite | Error::Os | Error::Python("ValueError")) => {
                return Ok(empty());
            }
            Err(other) => return Err(other),
            Ok(pair) => pair,
        };
        let mut result = empty();
        result.insert(Str::from("later_turn"), Value::Bool(!rows.is_empty()));
        for row in &rows {
            if row.get("status").text() == Some("completed")
                && *row.get("completed_at") != Cell::Null
            {
                result.insert(Str::from("later_completed"), Value::Bool(true));
                if last && row.get("final_agent_item_id").truthy() {
                    result.insert(Str::from("assistant_reply"), Value::Bool(true));
                }
            }
        }
        Ok(result)
    }

    /// `reset_hint(thread_id, turn_id)`: when the usage limit a turn failed on says it resets, from the file its turn
    /// was written to.
    pub fn reset_hint(&self, thread_id: &str, turn_id: &str) -> Result<Map> {
        self.hint(thread_id, turn_id, false)
    }

    /// v0.6.27 beta (seat nu-a, NU6): `failure_snapshot(thread_id, turn_id)`: the rate-limit snapshot Codex wrote
    /// before a failed turn whose error tag this version does not know, as the reset hint reads one
    /// (`rollout::failure_scan`, `payload::choose_reset`) - what may corroborate it as a usage limit
    /// (`failures::snapshot_spent`, `snapshot_high`). The unknown hint for anything else: a turn not failed, one
    /// classified (a usage limit's own hint is `reset_hint`), a file not readable.
    pub fn failure_snapshot(&self, thread_id: &str, turn_id: &str) -> Result<Map> {
        self.hint(thread_id, turn_id, true)
    }

    /// The reset hint of a usage limit (`unknown_tag` false, v0.6.26's `reset_hint`) or of an unknown failure
    /// (`unknown_tag` true, NU6), read the same way from the file its turn was written to.
    fn hint(&self, thread_id: &str, turn_id: &str, unknown_tag: bool) -> Result<Map> {
        if !is_uuid(thread_id) || !is_uuid(turn_id) {
            return Ok(unknown_reset());
        }
        let (path, chain, _) = self.chain(thread_id, false, None)?;
        let Some(path) = path else {
            return Ok(unknown_reset());
        };
        let (row, bounded) = self.with_db("history", |connection| {
            let mut parameters = texts(&chain);
            parameters.push(Param::Text(turn_id));
            // v0.6.27 beta (NU12a): the byte bound is only a hint's - a history without that column is as supported as
            // one with it, and its turns have no bound: `NULL`, as a turn whose column holds none, so the hint is none.
            let bounded = sql::columns(connection, "thread_turns")?
                .iter()
                .any(|each| each == END_OFFSET);
            let bound = if bounded {
                END_OFFSET
            } else {
                "NULL AS rollout_end_byte_offset"
            };
            Ok((
                sql::first(
                    connection,
                    &format!(
                        "SELECT thread_id,turn_id,status,started_at,completed_at,\
                         rollout_ordinal,error_json,{bound} \
                         FROM thread_turns WHERE {} AND turn_id=?",
                        of(&chain, "thread_id")
                    ),
                    &parameters,
                )?,
                bounded,
            ))
        })?;
        let eligible = match &row {
            Some(row) => {
                let mut dict = row.dict();
                dict.insert(Str::from("thread_id"), Value::from(thread_id));
                if unknown_tag {
                    payload::needing(&Value::Object(dict), &[failures::UNKNOWN])?
                } else {
                    detect(&Value::Object(dict))?
                }
            }
            None => None,
        };
        // A reset timestamp only means anything for a usage limit - read from the file its turn was written to.
        let last = chain.last().cloned().unwrap_or_default();
        let files: Vec<(String, String)> = if chain.len() > 1 {
            rollout::earlier(self.os(), &self.home, thread_id, &last)
        } else {
            Vec::new()
        };
        let held = match &row {
            Some(row) if row.get("thread_id").text() == Some(last.as_str()) => Some(path.clone()),
            Some(row) => row
                .get("thread_id")
                .text()
                .and_then(|id| files.iter().rev().find(|(other, _)| other == id))
                .map(|(_, file)| file.clone()),
            None => None,
        };
        let wanted = if unknown_tag {
            failures::UNKNOWN
        } else {
            failures::USAGE_LIMIT
        };
        let usage = eligible
            .as_ref()
            .is_some_and(|found| pyval::is(found.get("category").unwrap_or(&Value::Null), wanted));
        let (Some(row), Some(held), true) = (&row, held, usage) else {
            return Ok(unknown_reset());
        };
        // F5 (AUDIT-v0628): a rate-limit snapshot no reset time can be read from (a 400-digit `resets_at`) is no hint
        // - v0.6.26 let its OverflowError out of the call, so the one conversation's hint ended the tick's read.
        let scan = if unknown_tag {
            rollout::failure_scan
        } else {
            rollout::reset_scan
        };
        // Seat nufix2 (REVIEW-nu11 NU11R-2): NU6's snapshot DECIDES whether an unknown failure is taken up (car-engine
        // detect.rs `corroborated`), so where the history has no byte-bound column at all it is read up to the end of the
        // line holding the turn's own task_complete, found in the file (`rollout::turn_end`) - the bytes the column would
        // name - and NU6 decides from what it would decide from with the column. The usage-limit reset hint keeps design
        // 2.3's "None without the column" (the policy then reads the usage or polls).
        let end = if unknown_tag && !bounded {
            rollout::turn_end(&held, turn_id).map_or(Value::Null, |end| {
                i64::try_from(end).map_or(Value::Null, Value::from)
            })
        } else {
            row.value("rollout_end_byte_offset")
        };
        Ok(scan(&held, &end, turn_id, &row.value("completed_at"))
            .unwrap_or_else(|_| unknown_reset()))
    }
}

/// No label: what a conversation that cannot be named answers.
fn blank_identity() -> Map {
    obj(vec![
        ("name", Value::Null),
        ("project", Value::Null),
        ("cwd_basename", Value::Null),
    ])
}

/// What could not be read names nothing; any other error stays one.
fn blank_unread(found: Result<Map>) -> Result<Map> {
    match found {
        Err(Error::Source(_) | Error::Sqlite | Error::Os | Error::Python("ValueError")) => {
            Ok(blank_identity())
        }
        other => other,
    }
}

/// One conversation's labels, read on an open state database whose `threads` has `columns`.
fn identity_in(connection: &Connection, columns: &[String], thread_id: &str) -> Result<Map> {
    let wanted: Vec<&str> = ["name", "cwd", "project_id"]
        .into_iter()
        .filter(|name| columns.iter().any(|each| each == name))
        .collect();
    if wanted.is_empty() {
        return Ok(blank_identity());
    }
    let row = sql::first(
        connection,
        &format!("SELECT {} FROM threads WHERE id=?", wanted.join(",")),
        &[Param::Text(thread_id)],
    )?;
    let Some(row) = row else {
        return Ok(blank_identity());
    };
    let mut project = Value::Null;
    let project_id = if row.has("project_id") {
        row.get("project_id").clone()
    } else {
        Cell::Null
    };
    if project_id != Cell::Null {
        let has_projects = sql::first(
            connection,
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='projects'",
            &[],
        )?;
        if has_projects.is_some() {
            let named = sql::first(
                connection,
                "SELECT name FROM projects WHERE id=?",
                &[project_id.param()],
            )?;
            if let Some(named) = named {
                project = label(&named.value("name")).map_or(Value::Null, Value::from);
            }
        }
    }
    let cwd = if row.has("cwd") {
        row.get("cwd").clone()
    } else {
        Cell::Null
    };
    let mut base = Value::Null;
    if let Cell::Text(cwd) = &cwd
        && !car_machine::pytext::strip(cwd).is_empty()
    {
        // SQLite stores Windows extended paths; the prefix is not part of a name.
        let plain = cwd.strip_prefix("\\\\?\\").unwrap_or(cwd);
        base = label(&Value::from(name_of(plain).as_str())).map_or(Value::Null, Value::from);
    }
    let name = if row.has("name") {
        row.value("name")
    } else {
        Value::Null
    };
    Ok(obj(vec![
        ("name", label(&name).map_or(Value::Null, Value::from)),
        ("project", project),
        ("cwd_basename", base),
    ]))
}
