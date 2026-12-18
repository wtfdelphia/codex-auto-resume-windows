//! `subagent_parent`'s code (seat S7.2e1b; `engine/subagent.py`): a parent conversation is told which of its subagents
//! stopped on a failure - in core's own words at P4 (5a), and, once MS passes, in a continuation of its own at P8 and P2
//! (5b).
//!
//! P4: core's words for a parent's continuation, and one line per subagent whose latest turn stopped on a failure and
//! was not told yet (at most MAX_LINES; DEFER past 2,000 characters); the children are told (`mentioned`) only once the
//! claim carrying the lines commits (`words_sent`). P8's errand: each conversation that finished a turn lately with no
//! error, whose subagent stopped, gets one continuation with the lines. Its seams are
//! [`super::emptyreply::LookWorld`]'s.
//!
//! v0.6.27 beta.2 (seat nt-a; NARROW-TRY-DESIGN 2.4 SP, DECISIONS.md "The seven narrowed capabilities" Q-A, Q-B): made
//! with a [`Narrowing`] (the product's world only), 5b also runs on a Codex MS has no verdict for (or only a FAIL made on
//! another Codex), with the reading checking itself on each look: the spawn edges and the children's turns both answered
//! (a reading that raised - a missing table or column - adds nothing), every child's status a word the reader knows, and
//! the same stopped child (its parent, its id, its turn) seen on two looks at least [`SECOND_LOOK`] apart before its line
//! is sent. A look whose reading fails a check adds nothing (5a alone, as v0.6.26) and the engine's record of
//! `localproof::Route::SubagentFollowUp` gains a contradicted reading; a follow-up added gains a verified one (shown,
//! never deciding: the route is self-checked). The first sightings are memory only: a restart starts them again. A PASS
//! or a FAIL on the engine in force answers exactly v0.6.26's.

use std::collections::BTreeMap;
use std::sync::{Arc, Mutex, PoisonError};

use car_config::Paths;
use car_machine::domain::ids;
use car_machine::json::Value;
use car_policy::classify::vocab_gen::failures;
use car_policy::plug::{Errand, Guards, HookFailed, View};

use super::emptyreply::{
    Continuations, LookWorld, count, due, enabled, int, key_of, part, rebind, waiting_records,
    widened, withdraw_not_own,
};
use super::localproof::{Outcome, Route};
use super::narrowlook::{Narrowing, Unsettled};
use crate::capabilities::{Binding, Code, Raised, Said, Spoke};
use crate::codex::lineage::Child;
use crate::engine::continued::words_pass;
use crate::state::errors::Result as StateResult;
use crate::state::scoped::Scoped;
use crate::vocabulary::{ContinuationKind, ContinuationReason, Measurement};

pub const CAPABILITY: &str = "subagent_parent";
pub const MAX_LINES: usize = 5;
pub const LINE_KEY: &str = "continue.subagent.line";
pub const KIND_PREFIX: &str = "continue.subagent.kind.";
/// The closed kind a subagent's stop is told as: a usage limit, a temporary failure, an interruption, or an error.
pub const KINDS: [&str; 4] = ["usage_limit", "temporary", "interrupted", "error"];
pub const LOOK_EVERY: f64 = 60.0;
pub const RECENT: f64 = 3600.0;
pub const SEEN_LIMIT: usize = 256;
/// How long a parent's words with the lines may be, at most (in characters).
pub const WORDS_LIMIT: usize = 2000;
/// On a Codex MS is unsettled for (seat nt-a, SP): how far apart two looks must have seen the same stopped child -
/// empty_response's second look.
pub const SECOND_LOOK: f64 = super::emptyreply::SECOND_LOOK;

fn is(value: &Value, word: &str) -> bool {
    matches!(value, Value::Str(text) if text.as_str() == Some(word))
}

/// `kind_of(child)`: the closed kind word a subagent's latest turn is told as, or None for one that did not stop on a
/// failure.
pub fn kind_of(child: &Child) -> Option<&'static str> {
    if is(&child.status, "interrupted") {
        return Some("interrupted");
    }
    if !is(&child.status, "failed") {
        return None;
    }
    if is(&child.category, failures::USAGE_LIMIT) {
        return Some("usage_limit");
    }
    Some(
        if failures::TRANSIENT
            .iter()
            .any(|word| is(&child.category, word))
        {
            "temporary"
        } else {
            "error"
        },
    )
}

/// `line(child, kind, locale=None)`: one subagent's line, in the catalog's words - its canonical id and its kind word.
pub fn line(world: &LookWorld, child: &Child, kind: &str) -> Option<String> {
    if !ids::is_uuid(&Value::Str(child.thread_id.as_str().into())) || !KINDS.contains(&kind) {
        return None;
    }
    let word = (world.words)(&format!("{KIND_PREFIX}{kind}"), None, &[])
        .unwrap_or_else(|| "None".to_owned());
    (world.words)(
        LINE_KEY,
        None,
        &[("child", child.thread_id.to_lowercase()), ("kind", word)],
    )
}

/// What P4 put in a parent's words, by its interruption: the parent and the children's keys.
type Pending = BTreeMap<String, (Value, Vec<Value>)>;

#[derive(Default)]
pub(crate) struct Memory {
    looked: Option<f64>,
    pub(crate) pending: Pending,
    /// Seat nt-a (SP): when each stopped child (by its key) was first seen by a look on an unsettled Codex, and seen on
    /// every look since; memory only.
    pub(crate) first_seen: BTreeMap<String, f64>,
}

/// `SubagentParent(paths, home=None)`.
pub struct SubagentParent {
    pub paths: Paths,
    binding: Option<Binding>,
    world: LookWorld,
    pub(crate) memory: Arc<Mutex<Memory>>,
    narrowing: Option<Narrowing>,
}

/// Seat nt-a (SP): every child's status a word the reader knows - a latest turn's status, or none for a child whose
/// latest turn is not one this reads.
pub fn children_read_cleanly(children: &[Child]) -> bool {
    children.iter().all(|child| match &child.status {
        Value::Null => true,
        Value::Str(word) => word
            .as_str()
            .is_some_and(|word| car_codex::values::KNOWN_STATUSES.contains(&word)),
        _ => false,
    })
}

/// `_stopped(parent)`: [(key, line)] for each of `parent`'s subagents whose latest turn stopped on a failure and was not
/// told yet, at most MAX_LINES; empty where the children cannot be read. Err: a read of its own state that raised.
fn stopped(
    world: &LookWorld,
    handle: &Continuations<'_, '_>,
    parent: &Value,
) -> StateResult<Vec<(Value, String)>> {
    let Ok(children) = world.looks.children(parent) else {
        return Ok(Vec::new());
    };
    stopped_of(world, handle, parent, &children)
}

/// [`stopped`] over the children already read.
fn stopped_of(
    world: &LookWorld,
    handle: &Continuations<'_, '_>,
    parent: &Value,
    children: &[Child],
) -> StateResult<Vec<(Value, String)>> {
    let mut found = Vec::new();
    for child in children {
        let Some(kind) = kind_of(child) else {
            continue;
        };
        if matches!(child.turn_id, Value::Null) {
            continue;
        }
        let key = key_of(&[
            CAPABILITY.to_owned(),
            part(parent),
            child.thread_id.clone(),
            part(&child.turn_id),
        ]);
        if handle.get(&key)?.is_some() {
            continue;
        }
        if let Some(text) = line(world, child, kind) {
            found.push((key, text));
        }
        if found.len() >= MAX_LINES {
            break;
        }
    }
    Ok(found)
}

fn joined(found: &[(Value, String)]) -> String {
    found
        .iter()
        .map(|(_, text)| text.as_str())
        .collect::<Vec<_>>()
        .join("\n")
}

struct Look {
    binding: Binding,
    world: LookWorld,
    memory: Arc<Mutex<Memory>>,
    /// Seat nt-a: the route on an unsettled Codex, and the store it keeps its outcomes in (None: v0.6.26's look).
    checked: Option<(Narrowing, Unsettled)>,
}

impl Errand for Look {
    fn run(&self, view: &dyn View, _guards: &mut Guards<'_>) -> Result<Value, HookFailed> {
        let mut seen = Vec::new();
        let looked = self
            .binding
            .with(|scoped| self.look(scoped, view, &mut seen));
        // Seat nt-a: what the look's readings came to, kept after it let its state go (GFR-N1).
        if let Some((narrowing, unsettled)) = &self.checked {
            narrowing.keep(unsettled, &seen, view.now());
        }
        match looked {
            Some(Err(_)) => Err(HookFailed),
            _ => Ok(Value::Null),
        }
    }
}

impl Look {
    /// `look(view)` (5b): each conversation that finished a turn lately, with no error, whose subagent stopped - one
    /// continuation to it, with the lines. On an unsettled Codex (seat nt-a) the reading checks itself and a child's
    /// line goes only once two looks [`SECOND_LOOK`] apart saw it; `seen` gathers what the readings came to.
    fn look(
        &self,
        scoped: &Scoped<'_>,
        view: &dyn View,
        seen: &mut Vec<Outcome>,
    ) -> StateResult<()> {
        let handle = Continuations { scoped };
        if !handle.on() {
            return Ok(());
        }
        let now = scoped.now();
        self.memory
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .looked = Some(now);
        let looks = self.world.looks.as_ref();
        let Ok(candidates) = looks.recent(now - RECENT) else {
            return Ok(());
        };
        let wide = widened(scoped);
        withdraw_not_own(&handle, looks, wide);
        let checking = self.checked.is_some();
        let mut sighted: BTreeMap<String, f64> = BTreeMap::new();
        let mut reading_failed = false;
        for parent in candidates {
            if enabled(view, &parent) != Some(true) || !matches!(looks.own(&parent, wide), Ok(true))
            {
                continue;
            }
            let Ok(Some(turn)) = looks.latest(&parent) else {
                continue;
            };
            if turn.status != "completed" || turn.errored {
                continue;
            }
            let found = if checking {
                match looks.children(&parent) {
                    Ok(children) if children_read_cleanly(&children) => {
                        let found = stopped_of(&self.world, &handle, &parent, &children)?;
                        self.seen_twice(found, now, &mut sighted)
                    }
                    _ => {
                        reading_failed = true;
                        continue;
                    }
                }
            } else {
                stopped(&self.world, &handle, &parent)?
            };
            if found.is_empty() {
                continue;
            }
            let words = Value::Str(joined(&found).as_str().into());
            let key = key_of(&[
                CAPABILITY.to_owned(),
                "followed_up".to_owned(),
                part(&parent),
                turn.turn_id.clone(),
            ]);
            if handle.get(&key)?.is_some() || !words_pass(&words) {
                continue;
            }
            let ordinal = int(turn.ordinal);
            if handle.add(
                &key,
                ContinuationKind::Subagent,
                &parent,
                &words,
                &ordinal,
                &Value::from(1),
            )? {
                for (child, _) in &found {
                    handle.note(
                        child,
                        ContinuationKind::Subagent,
                        &parent,
                        ContinuationReason::Mentioned,
                        &ordinal,
                        &Value::from(0),
                    )?;
                }
                count(scoped, "followed_up");
                if checking {
                    seen.push(Outcome::Verified);
                }
            }
        }
        if checking {
            if reading_failed {
                seen.push(Outcome::Contradicted);
            }
            let mut memory = self.memory.lock().unwrap_or_else(PoisonError::into_inner);
            memory.first_seen = if sighted.len() > SEEN_LIMIT {
                BTreeMap::new()
            } else {
                sighted
            };
        }
        Ok(())
    }

    /// Seat nt-a (SP): of `found`, the children a look at least [`SECOND_LOOK`] ago saw stopped already (and every look
    /// since); every one found now is remembered in `sighted` with its first sighting.
    fn seen_twice(
        &self,
        found: Vec<(Value, String)>,
        now: f64,
        sighted: &mut BTreeMap<String, f64>,
    ) -> Vec<(Value, String)> {
        let memory = self.memory.lock().unwrap_or_else(PoisonError::into_inner);
        found
            .into_iter()
            .filter(|(key, _)| {
                let name = part(key);
                let first = memory.first_seen.get(&name).copied().unwrap_or(now);
                sighted.insert(name, first);
                now - first >= SECOND_LOOK
            })
            .collect()
    }
}

impl SubagentParent {
    pub fn new(paths: Paths, world: LookWorld) -> SubagentParent {
        SubagentParent {
            paths,
            binding: None,
            world,
            memory: Arc::new(Mutex::new(Memory::default())),
            narrowing: None,
        }
    }

    /// The product's (seat nt-a): 5b checked by its own reading on an unsettled Codex.
    pub fn narrowed(paths: Paths, world: LookWorld, narrowing: Narrowing) -> SubagentParent {
        SubagentParent {
            narrowing: Some(narrowing),
            ..SubagentParent::new(paths, world)
        }
    }

    /// P4's body inside its own Scoped: Ok(None) is DEFER, Err a raise.
    fn words(
        &self,
        scoped: &Scoped<'_>,
        record: &Value,
        text: &str,
        thread: &Value,
    ) -> StateResult<Option<String>> {
        let handle = Continuations { scoped };
        let found = stopped(&self.world, &handle, thread)?;
        if found.is_empty() {
            return Ok(None);
        }
        let words = format!("{text}\n\n{}", joined(&found));
        if words.chars().count() > WORDS_LIMIT {
            return Ok(None);
        }
        let key = match record {
            Value::Object(map) => map.get("interruption_id").cloned().unwrap_or(Value::Null),
            _ => Value::Null,
        };
        if !ids::is_interruption_id(&key, false) || !handle.on() {
            return Ok(None);
        }
        let mut memory = self.memory.lock().unwrap_or_else(PoisonError::into_inner);
        if memory.pending.len() >= SEEN_LIMIT {
            memory.pending.clear();
        }
        let name = part(&key);
        memory.pending.insert(
            name,
            (
                thread.clone(),
                found.into_iter().map(|(child, _)| child).collect(),
            ),
        );
        Ok(Some(words))
    }
}

impl Code for SubagentParent {
    fn bind(&mut self, binding: Binding) -> Option<Result<(), Raised>> {
        self.binding = Some(binding);
        Some(Ok(()))
    }

    /// P4 (5a): core's own words and a line for each subagent that stopped - or DEFER.
    fn text(&mut self, record: &Value, text: &Value) -> Spoke {
        let thread = match record {
            Value::Object(map) => map.get("thread_id").cloned().unwrap_or(Value::Null),
            _ => Value::Null,
        };
        let (Some(binding), Value::Str(text)) = (&self.binding, text) else {
            return Ok(Said::Defer);
        };
        if !ids::is_uuid(&thread) {
            return Ok(Said::Defer);
        }
        let text = text.as_str().unwrap_or_default().to_owned();
        match binding.with(|scoped| self.words(scoped, record, &text, &thread)) {
            None | Some(Ok(None)) => Ok(Said::Defer),
            Some(Ok(Some(words))) => Ok(Said::Value(Value::Str(words.as_str().into()))),
            Some(Err(error)) => Err(Raised::new(error.class())),
        }
    }

    /// The claim that carried P4's lines for `record` committed: each child told.
    fn words_sent(&mut self, record: &Value) -> Option<Result<(), Raised>> {
        let key = match record {
            Value::Object(map) => map.get("interruption_id").cloned().unwrap_or(Value::Null),
            _ => Value::Null,
        };
        let pending = self
            .memory
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .pending
            .remove(&part(&key));
        let Some((thread, children)) = pending else {
            return Some(Ok(()));
        };
        let Some(binding) = &self.binding else {
            return Some(Err(Raised::new("AttributeError")));
        };
        let told = binding.with(|scoped| -> StateResult<()> {
            let handle = Continuations { scoped };
            for child in &children {
                handle.note(
                    child,
                    ContinuationKind::Subagent,
                    &thread,
                    ContinuationReason::Mentioned,
                    &Value::Null,
                    &Value::from(0),
                )?;
            }
            count(scoped, "told");
            Ok(())
        });
        Some(match told {
            Some(Err(error)) => Err(Raised::new(error.class())),
            _ => Ok(()),
        })
    }

    /// P8 (5b): the look, at most once a minute, once MS passed - or, made with a Narrowing (seat nt-a), where MS is
    /// unsettled for the Codex in force and the route is wide there (self-checked: always).
    fn tick(&mut self, _view: &dyn View) -> Spoke {
        let Some(binding) = &self.binding else {
            return Ok(Said::Defer);
        };
        let found = binding.with(|scoped| {
            (
                scoped.passed(&Value::Str(Measurement::Ms.as_str().into())),
                scoped.now(),
            )
        });
        let Some((passed, now)) = found else {
            return Ok(Said::Defer);
        };
        if !passed && self.narrowing.is_none() {
            return Ok(Said::Defer);
        }
        let looked = self
            .memory
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .looked;
        if !due(looked, now, LOOK_EVERY) {
            return Ok(Said::Defer);
        }
        // Seat nt-a: asked only when a look is due, so the view and the table are read at most once a minute.
        let checked = match (&self.narrowing, passed) {
            (Some(narrowing), false) => match narrowing.unsettled(Route::SubagentFollowUp, now) {
                Some(unsettled) if unsettled.decision.wide => Some((narrowing.clone(), unsettled)),
                _ => return Ok(Said::Defer),
            },
            _ => None,
        };
        Ok(Said::Errand(Box::new(Look {
            binding: rebind(binding),
            world: self.world.clone(),
            memory: self.memory.clone(),
            checked,
        })))
    }

    /// P2 (5b): every continuation of this capability waiting, with its words.
    fn records(&mut self, _view: &dyn View) -> Spoke {
        waiting_records(self.binding.as_ref())
    }
}

/// `make(paths)`: the capability's code with the world a code made from `paths` alone has.
pub fn make(paths: &Paths) -> Option<Box<dyn Code>> {
    make_with(paths, LookWorld::bare())
}

/// `SubagentParent(paths, home=...)` with an entry point's or a test's own world.
pub fn make_with(paths: &Paths, world: LookWorld) -> Option<Box<dyn Code>> {
    Some(Box::new(SubagentParent::new(paths.clone(), world)))
}

/// The product's (v0.6.27 beta.2, seat nt-a): [`make_with`] and the narrowed route's seams.
pub fn make_narrowed(
    paths: &Paths,
    world: LookWorld,
    narrowing: Narrowing,
) -> Option<Box<dyn Code>> {
    Some(Box::new(SubagentParent::narrowed(
        paths.clone(),
        world,
        narrowing,
    )))
}
