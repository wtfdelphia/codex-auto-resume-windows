"""How long a temporary failure waits before its continuation: the ladders, and what a person is shown.

A ladder is five waits. The three presets are v0.6.10's, unchanged, and so is what the watcher does
with them: every interruption of a temporary kind waits the preset's first step once it is detected
(a rate limit at least a minute, standard A22), and the engine's own floor - a continuation to one
conversation at most every 15 minutes, five in any 24 hours (A20) - does the rest.

Custom (v0.6.11) is five waits a person picks, each from a list or, with Custom..., a wait of their own
between that list's first and last (ownvalues.py) - so no wait can be zero or unbounded, whoever typed
it. The n-th attempt at a task waits the n-th of them,
and the fifth again after that. The engine floor is not a setting and binds whatever is picked, which
is why the second to fifth waits start at 15 minutes: a shorter one would be the floor anyway, and a
list that offered it would show a person a wait the watcher never keeps (`preview`).

Three more things only ever lengthen a wait. A wait Codex names in a structured error (a Retry-After)
is the least the first wait may be (failures.retry_after). Jitter, off by default, adds up to a fifth
to each wait. And the time ceiling, off by default, stops a task whose temporary failures have gone on
for longer than it, measured from its first failure to its latest less every wait aside - a person's,
a postponement or an objection window, quiet hours, a closed app - which never count against it
(domain/gates.py, chain_span). The retry waits and the engine's floor between two continuations do.

Pure: nothing here reads a clock, a file or Codex. The engine asks it (engine/options.py), the settings
publish what the surfaces draw from it (settings.describe), and the preview is the same function for
the Dashboard, the panel and the tests.
"""
from __future__ import annotations

import math

from . import ownvalues
from .domain.vocabulary import ChainCeiling, RetryTiming, RetryWait

# The presets, v0.6.10's own (settings.RETRY_TIMING is this table).
PRESETS = {
    RetryTiming.CONSERVATIVE.value: (15, 45, 120, 300, 600),
    RetryTiming.NORMAL.value: (5, 15, 30, 60, 120),
    RetryTiming.AGGRESSIVE.value: (3, 8, 20, 45, 90),
}
CUSTOM = RetryTiming.CUSTOM.value
TIMINGS = tuple(RetryTiming)
DEFAULT_TIMING = RetryTiming.NORMAL.value

# The engine's floor for one conversation (engine/options.py: thread_cooldown_seconds and
# max_submissions_per_thread_per_day). Constants of the engine, never settings; said here for the
# preview and the choice lists, and held equal to the engine's by tests/test_ladder_and_guards.py.
SPACING = 900
PER_DAY = 5
# A rate limit's first wait is never shorter (A22): Codex already retried it several times.
RATE_LIMIT_FIRST = 60

WAIT_SECONDS = {
    RetryWait.S5: 5, RetryWait.S15: 15, RetryWait.S30: 30, RetryWait.M1: 60, RetryWait.M2: 120,
    RetryWait.M5: 300, RetryWait.M10: 600, RetryWait.M15: 900, RetryWait.M30: 1800,
    RetryWait.H1: 3600, RetryWait.H2: 7200, RetryWait.H3: 10800, RetryWait.H6: 21600,
}
WAITS = tuple(RetryWait)
# The first wait comes before a task's first continuation, so it may be short; every later one comes
# after a continuation of the same task, where the floor is 15 minutes whatever is chosen.
FIRST_WAITS = tuple(wait.value for wait in WAITS if WAIT_SECONDS[wait] <= 7200)
LATER_WAITS = tuple(wait.value for wait in WAITS if WAIT_SECONDS[wait] >= SPACING)
STEP_FIELDS = tuple("retry_wait_%d" % number for number in range(1, 6))
# Custom, left as it comes: Normal's own sequence when each continuation fails at once - five
# seconds, then the 15 minutes the floor makes of every later wait (`preview`).
DEFAULT_STEPS = ("s5", "m15", "m15", "m15", "m15")

CEILINGS = tuple(ChainCeiling)
DEFAULT_CEILING = ChainCeiling.OFF.value
CEILING_SECONDS = {ChainCeiling.OFF: None, ChainCeiling.H1: 3600, ChainCeiling.H3: 3 * 3600,
                   ChainCeiling.H6: 6 * 3600, ChainCeiling.H12: 12 * 3600, ChainCeiling.H24: 24 * 3600}
# Jitter: up to this share of a wait added to it, never taken off.
JITTER_SHARE = 0.2
# v0.6.14 (stage 3b): the bounds of a failure the edition's plug took up that the standard edition
# never recovers alone (domain/plug.py, P17) - constants of the engine, which no plug can widen
# (engine/detect.py, engine/dispatch.py). Its waits by the attempt at its task: ten, fifteen and thirty
# minutes. Only a failure from the last six hours is taken up, the standard edition's default look-back
# (settings.py, detection_lookback_hours; the maintainer, 2026-11-10; it was the last hour) - a PC that slept longer
# leaves it for the person - and one taken up ends unsent a day after it was detected, on the clock, whatever
# it waited for meanwhile.
ADMITTED_WAITS = (600, 900, 1800)
ADMISSION_MAX_AGE = 6 * 3600
ADMITTED_MAX_SECONDS = 86400
# A capacity error the plug vouches for (CAPACITY): a minute after the failure, then two, four and five,
# each lengthened by up to a fifth (jitter always on), at least a minute apart and 96 a day in one
# conversation, for at most 24 hours on the clock from the task's first failure (v0.6.22: the advanced edition's ceilings
# were raised; the plug's own choice, one to 24 hours, never passes these).
CAPACITY_WAITS = (60, 120, 240, 300)
CAPACITY_SPACING = 60
CAPACITY_PER_DAY = 96
CAPACITY_MAX_SECONDS = 24 * 3600
# A usage limit whose reset core recorded has passed, continued through the plug's own channel or route
# (VERIFIED_RESET, v0.6.22, issue #59): claimed under the conversation's own spacing (SPACING) and within this many in
# 24 hours, not its five - a usage window resets a few times a day, and the plug's own ceilings count beside it.
RESET_PER_DAY = 24
# A usage-limited record the plug looks at early (EARLY): one window of looks every five minutes at
# most, for every record together, each window as long as one usage reading lasts (engine/freshness.py).
EARLY_SPACING = 300
EARLY_WINDOW = 30
# The waits such a record may be looked at early in: a usage limit's reset, or a poll for one - and, from
# v0.6.14, a wait for usage a usage read found unavailable. The engine looks early in exactly these, and
# the claim takes an early look in exactly these (engine/relaxed.py, store/ledger.py).
EARLY_STATES = ("waiting_reset", "waiting_poll", "waiting_for_usage")
# Custom... (ownvalues.py): a wait of a person's own between its list's first and last, in whole seconds for
# the first and whole minutes after it; and a ceiling from the engine's 15 minutes to a week - Off is none.
OWN = {STEP_FIELDS[0]: ownvalues.Own(ownvalues.DURATION, 5, 2 * 3600, ("s", "m", "h")),
       **{field: ownvalues.Own(ownvalues.DURATION, SPACING, 6 * 3600, ("m", "h")) for field in STEP_FIELDS[1:]},
       "chain_time_ceiling": ownvalues.Own(ownvalues.DURATION, SPACING, ownvalues.WEEK, ("m", "h"))}

# Relay mode (settings `relay_mode`, off by default): an API key behind a relay, where Codex's 503s come often and no
# usage window can be read. Only while it is on, the engine's floor for one conversation is a continuation at most every
# RELAY_SPACING seconds and RELAY_PER_DAY in 24 hours (engine/options.py caps), and the second to fifth Custom waits may
# be as short as that floor, in seconds, minutes or hours, up to the same six hours. The first wait is as it always is.
# Off, every list, bound and preview here is the one above, unchanged (tests/test_ladder_and_guards.py).
RELAY_FIELD = "relay_mode"
RELAY_SPACING = 15
RELAY_PER_DAY = 96
# The reason of a usage read Codex refused because no account is signed in (codex/usage.NO_ACCOUNT).
USAGE_NO_ACCOUNT = "usage_no_account"
RELAY_LATER_WAITS = tuple(wait.value for wait in WAITS if RELAY_SPACING <= WAIT_SECONDS[wait] <= 6 * 3600)
RELAY_OWN = {field: ownvalues.Own(ownvalues.DURATION, RELAY_SPACING, 6 * 3600, ("s", "m", "h"))
             for field in STEP_FIELDS[1:]}


def relay(values) -> bool:
    """Whether relay mode is on in `values`: only a stored True is."""
    return _values(values).get(RELAY_FIELD) is True


def relay_passes(values, usage) -> bool:
    """Relay mode: whether a usage read that said neither available nor not passes the usage gate anyway (engine/
    dispatch.py, the gate and the recheck before a send) - only where relay mode is on in `values` and Codex refused
    the read because no account is signed in (USAGE_NO_ACCOUNT): an API key behind a relay, whose usage no read can
    ever give. Every other unknown read, and every read that says unavailable, waits as it always did; the schedule
    gate before it is untouched, and so is a look early, which only a reading that shows room may send from."""
    return (relay(values) and isinstance(usage, dict) and usage.get("available") is None
            and usage.get("reason") == USAGE_NO_ACCOUNT)


def usage_holds(values, usage, early) -> bool:
    """Whether a usage read holds a continuation back: one that does not say available, unless relay_passes lets it
    through - never in a look early (`early`)."""
    return usage.get("available") is not True and (bool(early) or not relay_passes(values, usage))


def spacing(values) -> int:
    """The engine's floor between two continuations to one conversation, as `values` set it: SPACING, or RELAY_SPACING
    with relay mode on."""
    return RELAY_SPACING if relay(values) else SPACING


def choices_for(field: str, relay_on: bool = False) -> tuple:
    """The waits one step of the Custom ladder may be; with relay mode on, the second to fifth from RELAY_SPACING."""
    if field == STEP_FIELDS[0]:
        return FIRST_WAITS
    return RELAY_LATER_WAITS if relay_on is True else LATER_WAITS


def own_for(field: str, relay_on: bool = False):
    """What one step of the Custom ladder (or the ceiling) takes of a person's own; with relay mode on, the second to
    fifth from RELAY_SPACING, in seconds too."""
    if relay_on is True and field in RELAY_OWN:
        return RELAY_OWN[field]
    return OWN[field]


# With relay mode on, the second to fifth Custom waits are coerced by these instead (settings.coerce, validate_update).
RELAY_COERCERS = {field: ownvalues.coercer(choices_for(field, True), own_for(field, True)) for field in STEP_FIELDS[1:]}


def relay_ranges(field: str) -> dict:
    """Relay mode's lists of one Custom step, for the surfaces to draw while it is on (settings.RANGES): what the
    second to fifth take then, beside what they take off; nothing for the first."""
    if field not in RELAY_OWN:
        return {}
    return {"relay_choices": list(choices_for(field, True)),
            "relay_seconds": {wait: WAIT_SECONDS[wait] for wait in choices_for(field, True)},
            "relay_custom": ownvalues.published(own_for(field, True))}


def own_of(own: dict, field: str, relay_on: bool):
    """`own[field]`, a person's own of any setting - but with relay mode on, a later Custom wait's relay one."""
    return RELAY_OWN[field] if relay_on is True and field in RELAY_OWN else own[field]


def relay_coerced(raw, values, defaults, storable) -> dict:
    """Relay mode's later Custom waits of `raw` as relay mode takes them (settings.coerce), where `values` has it on.
    With it off, only a wait relay mode alone allows (one the usual coercion turned into the default, and relay mode's
    does not) - kept as stored, so turning relay mode off and on again loses nothing; `custom_steps` reads it as the
    step's default while relay mode is off. `defaults` are the settings' defaults and `storable` their own last step."""
    if not isinstance(raw, dict):
        return {}
    on, found = relay(values), {}
    for name, coerce in RELAY_COERCERS.items():
        if name not in raw:
            continue
        relayed = storable(coerce(raw[name], defaults[name]), defaults[name])
        if on or (values.get(name) == defaults[name] and relayed != defaults[name]):
            found[name] = relayed
    return found


def step_ranges(field: str) -> dict:
    """One Custom step's waits as a surface is told them (settings.RANGES), relay mode's beside them."""
    return {"choices": list(choices_for(field)),
            "seconds": {wait: WAIT_SECONDS[wait] for wait in choices_for(field)}, **relay_ranges(field)}


def relay_for(changes, relay_stored) -> bool:
    """Whether an edit is checked as relay mode takes it: as the edit itself sets relay mode, else as `relay_stored`
    says (the stored settings', where the caller read them). Never on by default."""
    if isinstance(changes, dict) and RELAY_FIELD in changes:
        return changes[RELAY_FIELD] is True
    return relay_stored is True


def relay_matters(changes) -> bool:
    """Whether an edit holds a later Custom wait without saying whether relay mode is on: only then is the stored
    relay mode read for it."""
    return isinstance(changes, dict) and RELAY_FIELD not in changes and any(name in changes for name in RELAY_COERCERS)


def _values(values) -> dict:
    return values if isinstance(values, dict) else {}


def timing(values) -> str:
    """The timing chosen, read as the settings layer reads it: anything else is Normal."""
    chosen = _values(values).get("retry_timing")
    return chosen if chosen in TIMINGS else DEFAULT_TIMING


def custom_steps(values) -> tuple:
    """The five Custom waits in seconds; a step that is neither one of its choices nor a wait of the person's
    own within its bounds is its default."""
    found = []
    relay_on = relay(values)
    for field, default in zip(STEP_FIELDS, DEFAULT_STEPS):
        chosen = _values(values).get(field)
        own = ownvalues.amount(own_for(field, relay_on), chosen)
        if own is None:
            own = WAIT_SECONDS[RetryWait(chosen if chosen in choices_for(field, relay_on) else default)]
        found.append(own)
    return tuple(found)


def ladder(values) -> tuple:
    """The five waits in effect: a preset's, or the Custom ones."""
    chosen = timing(values)
    return custom_steps(values) if chosen == CUSTOM else PRESETS[chosen]


def walks(values) -> bool:
    """Whether the n-th attempt at a task waits the n-th wait: Custom only. A preset keeps v0.6.10's
    first wait for every interruption, and the floor spaces the rest."""
    return timing(values) == CUSTOM


def wait_before(values, attempt: int, category=None) -> int:
    """The wait between an interruption being detected and its continuation, for the `attempt`-th
    attempt at its task (1 for a task's first). A rate limit's first wait is at least a minute."""
    steps = ladder(values)
    index = max(0, min(int(attempt), len(steps)) - 1) if walks(values) else 0
    delay = steps[index]
    if category == "rate_limit_transient" and (index == 0 or not walks(values)):
        delay = max(RATE_LIMIT_FIRST, delay)
    return delay


def preview(values) -> list:
    """What a person is shown: the wait before each of five attempts at a task, in seconds, if each
    continuation fails at once. The floor is in it - a preset's later waits are its first plus the 15
    minutes that must pass after a continuation - so it is the sequence the watcher keeps, not the one
    it was asked for. Not a rate limit (whose first wait is a minute at least) and without jitter,
    which each surface says in words beside it."""
    steps = ladder(values)
    floor = spacing(values)
    if walks(values):
        return [steps[0]] + [max(step, floor) for step in steps[1:]]
    return [steps[0]] + [steps[0] + floor] * (len(steps) - 1)


def previews(relay_on: bool = False) -> dict:
    """Every preset's preview, for the surfaces to look up (settings.describe): Custom's is the steps. With
    `relay_on`, as relay mode keeps them."""
    extra = {RELAY_FIELD: True} if relay_on is True else {}
    return {name: preview(dict(extra, retry_timing=name)) for name in PRESETS}


def jittered(delay, values, draw) -> int:
    """`delay`, lengthened by up to a fifth when jitter is on; `draw` is a number in [0, 1)."""
    if _values(values).get("retry_jitter") is not True:
        return delay
    share = draw if isinstance(draw, float) and 0.0 <= draw < 1.0 else 0.0
    # Rounded before it is rounded up, so 100 s and a tenth is 110 s and never 111 for a float's last digit.
    return int(math.ceil(round(delay * (1.0 + JITTER_SHARE * share), 6)))


def ceiling(values):
    """The time ceiling in seconds, or None: off, the default, and anything it would not store."""
    chosen = _values(values).get("chain_time_ceiling")
    if chosen in CEILINGS:
        return CEILING_SECONDS[ChainCeiling(chosen)]
    return ownvalues.amount(OWN["chain_time_ceiling"], chosen)
