"""The one authoritative definition of configurable policy.

Every front end - the command line, the Codex skill, the MCP server and the standalone
Windows settings window - reads and writes through this module. There is exactly one
schema, one set of defaults, one validator, one persistence path and one migration, so
a value set in any interface is the same value everywhere.

Two rules shape what may live here:

* Only *policy* is configurable. Safety properties are not settings. There is no field
  that can retry an unknown failure, resolve a thread by title, skip revalidation or
  resend an uncertain submission - those are invariants of the engine, not preferences.
* An invalid or unknown value is never fatal and never silently widens behaviour. It
  falls back to the default, which is always the conservative choice.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile

from . import (continuation, failures, guards, homefind, homes, l10n, ladder, memguard, needsyou, notice_kinds,
               ownvalues, power, projects, quiet, reasons, settings_schema, statusfile)
from .domain.vocabulary import (Design, ImportanceTier, NewConversationPolicy, NotifyEvent,
                                ProjectPolicy, Theme)

CONFIG_VERSION = 2
# The most a settings file may hold (v0.6.23, audit K1; 256 KiB, which 28 Korean messages passed, each character then a
# 6-byte escape), from the limits (tests/test_settings_size.py, every field at its most): this version writes 0.9 MB at
# most (UTF-8, `save`), an earlier one 1.8 MB (escaped) - 4 MiB holds each twice over; gui/SoftTheme.cs has the same.
MAX_SETTINGS_BYTES = 4 * 1024 * 1024
CODEX_EXE_MAX = 32767           # v0.6.23: the longest Codex path, the longest Windows takes, so every field has a most

# Recovery categories a user may turn off. The set is intentionally exactly the
# categories the classifier can already recover: enabling something here can never
# introduce a new class of automatic action.
CONFIGURABLE_CATEGORIES = (
    failures.USAGE_LIMIT,
    "network_transient",
    "timeout",
    "rate_limit_transient",
    "server_5xx",
    "stream_interrupted",
    # Not `auth_service_transient`, from v0.6.10: nothing in the classifier ever produced it, so its switch (v0.6.3)
    # and Custom message changed nothing. It is reserved (failures.RESERVED): no field, and a file that still carries
    # its two keys loads as it always did, them dropped on read like any key this build does not have.
)

# Notification events, each independently suppressible.
NOTIFICATION_EVENTS = tuple(NotifyEvent)

# Retry timing presets, unchanged since v0.6.10. v0.6.11's Custom is five waits, each a choice or one of the
# person's own within its bounds (ladder.py, ownvalues.py), so none is ever zero or unbounded.
RETRY_TIMING = ladder.PRESETS
RETRY_TIMINGS = ladder.TIMINGS
DEFAULT_TIMING = ladder.DEFAULT_TIMING

# Light or dark, for the settings window, the popup and the notification card - and the panel in Codex while its own
# choice is "same". "system" is not a colour: it is the standing instruction to follow the host (Windows' app mode,
# Codex's own theme for the panel), so a later change there carries every surface. High Contrast outranks every choice.
THEME_SYSTEM = "system"
THEMES = tuple(Theme)
DEFAULT_THEME = THEME_SYSTEM

# The panel's own, from v0.6.6: a Light or Dark Theme bound the panel too, so nobody could keep the window dark and
# let the panel follow Codex. "same" follows the Theme above (what every panel did before: the default); "system" is
# Codex's own theme.
PANEL_THEME_SAME = "same"
PANEL_THEMES = (PANEL_THEME_SAME, THEME_SYSTEM, "light", "dark")
DEFAULT_PANEL_THEME = PANEL_THEME_SAME

# v0.6.10: how every surface is drawn, in whichever theme is in effect - Soft (the design they all
# drew until then, so the default, and an upgrade changes nothing anybody can see), Classic (v0.6.2's
# flat cards) or Plain. brand.DESIGN says what each draws. It is not called `look`: the drawing code
# already uses that name for what a surface resolved. High Contrast outranks every design, and Reduce
# motion stops the motion in each; no design stops it on its own (see _migrate for the one that did).
DESIGNS = tuple(Design)
DEFAULT_DESIGN = "soft"

# v0.6.11: the drop-downs that also take a value of the person's own, bounded by its module (ownvalues.py).
OWN = {**quiet.OWN, **ladder.OWN, **power.OWN, **needsyou.OWN, **memguard.OWN, **guards.OWN}


class SettingsError(ValueError):
    """A rejected write. `load` never raises; it falls back to defaults (`read` tells a file it cannot read)."""


class Unreadable(SettingsError):
    """v0.6.18: the settings file is there and could not be read now (`transient`: a sharing violation from an
    antivirus, a backup or a sync tool), holds no JSON (a typo), or (v0.6.23) is too large. Never the defaults."""

    def __init__(self, reason: str, transient: bool):
        super().__init__(("the settings file could not be read just now (%s); try again" if transient else
                          "the settings file cannot be read (%s): it is kept as it is and nothing was saved; fix "
                          "it, or Restore defaults sets it aside and starts again") % reason)
        self.reason, self.transient = reason, transient


def _boolean(value, default):
    return value if isinstance(value, bool) else default


def _bounded_int(value, default, low, high):
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return value if low <= value <= high else default


def _bounded_number(value, default, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return float(value) if low <= value <= high else default


def _choice(value, default, allowed):
    return value if isinstance(value, str) and value in allowed else default


def _optional_text(value, default):
    return value if isinstance(value, str) and value.strip() and len(value) <= CODEX_EXE_MAX else default


# name -> (default, coercer). The coercer takes (raw, default) and always returns a
# valid value; that is what makes a malformed file harmless.
FIELDS = {
    "max_recovery_attempts": (4, lambda v, d: _bounded_int(v, d, 1, 20)),
    "max_no_progress": (3, lambda v, d: _bounded_int(v, d, 1, 10)),
    # How many continuations one task may receive in total, across every failure of it.
    # Never above 10, whatever the other limits say.
    "max_chain_continuations": (6, lambda v, d: _bounded_int(v, d, 1, 10)),
    "retry_timing": (DEFAULT_TIMING, lambda v, d: _choice(v, d, RETRY_TIMINGS)),
    "detection_lookback_hours": (6.0, lambda v, d: _bounded_number(v, d, 0.0, 24 * 7)),
    "notifications": (True, _boolean),
    # The watcher's notification-area icon. Showing it changes nothing about recovery.
    "show_tray": (True, _boolean),
    # v0.6.5: notifications drawn as the product's own card beside the notification area, with a
    # silent copy in Windows' notification center; off, every notification is Windows' own toast
    # as before. It chooses where a notification is drawn, never whether there is one: that is
    # `notifications` and `notify_<event>`. It changes nothing about recovery.
    "notification_card": (True, _boolean),
    # v0.6.9: start the watcher when Codex starts this plugin's MCP server, as well as - or
    # instead of - at Windows sign-in. Off by default. It decides when the watcher starts,
    # never what it does once it runs: the MCP server launches the same launcher sign-in uses,
    # only while no watcher runs and no installation holds its lock (control.start_for_codex).
    "start_with_codex": (False, _boolean),
    # First in Appearance, so it comes before Reduce motion wherever the schema is listed.
    # Changes nothing but colours; the notification-area icon stays as it is.
    "theme": (DEFAULT_THEME, lambda v, d: _choice(v, d, THEMES)),
    # The panel in Codex's own light or dark, or "same" as the Theme above (the default).
    "panel_theme": (DEFAULT_PANEL_THEME, lambda v, d: _choice(v, d, PANEL_THEMES)),
    # v0.6.10: the design every surface is drawn in, after the themes and before Reduce motion.
    # Added without raising CONFIG_VERSION, as panel_theme was: a file without it reads as Soft.
    "design": (DEFAULT_DESIGN, lambda v, d: _choice(v, d, DESIGNS)),
    # Stops every animation - the status light, the controls, the card - on every surface, the
    # panel in Codex included since v0.6.10, in every design, on top of Windows' own "Animation
    # effects" switch, which is honoured anyway. It can only stop motion, never start it.
    "reduce_motion": (False, _boolean),
    "codex_exe": (None, _optional_text),
}
# Every configurable category defaults ON: these are the failures already proven safe
# to recover, and a fresh install should recover them.
for _category in CONFIGURABLE_CATEGORIES:
    FIELDS["recover_" + _category] = (True, _boolean)
for _event in NOTIFICATION_EVENTS:
    # Every event on, as it always was - but the needs-you notice (v0.6.11), which v0.6.10 never raised.
    FIELDS["notify_" + _event] = (_event != NotifyEvent.NEEDS_YOU, _boolean)
# v0.6.11: which kinds a needs-you notice is raised for, each on once the notice is (needsyou.py);
# a turn that stops moving, told after a time chosen here (never, by default); and a sound of the notice's own, which
# only Windows' notification can carry (notify.py). A kind is switched off here, in Settings - never on the notice (A28).
for _field in needsyou.KIND_FIELDS.values():
    FIELDS[_field] = (True, _boolean)
FIELDS[needsyou.STALL_FIELD] = (needsyou.DEFAULT_STALL, ownvalues.coercer(needsyou.STALL_WAITS, OWN["stall_after"]))
FIELDS[needsyou.SOUND_FIELD] = (False, _boolean)

# ------------------------------------------------------------------- language
# Two languages, deliberately independent: what the product says to you, and what it says to Codex on your behalf.
# A Korean interface with English continuations is a real preference, which a product that tied the two could not say.
FIELDS["interface_language"] = (l10n.SYSTEM,
                                lambda v, d: _choice(v, d, l10n.CHOICES))
# `follow` is not a locale: it is the standing instruction to use whatever the
# interface resolves to, so a later interface change carries the continuation with it
# unless the user has said otherwise.
FOLLOW_INTERFACE = "follow"
CONTINUATION_LANGUAGES = (FOLLOW_INTERFACE,) + l10n.OFFERED
FIELDS["continuation_language"] = (FOLLOW_INTERFACE,
                                   lambda v, d: _choice(v, d, CONTINUATION_LANGUAGES))

# -------------------------------------------------------- continuation message
# A folded style (continuation.FOLDED_STYLES) reads as the style it became; a write of one is refused.
FIELDS["continuation_style"] = (continuation.DEFAULT_STYLE,
                                lambda v, d: _choice(continuation.fold_style(v), d, continuation.STYLES))
FIELDS["custom_message_mode"] = (continuation.DEFAULT_CUSTOM_MODE,
                                 lambda v, d: _choice(v, d, continuation.CUSTOM_MODES))


def _custom_message(value, default):
    """Stored exactly as typed, or refused. Never rewritten.

    `None` means "not configured", which is not the same as an empty message: the
    first falls back, the second would be a message that says nothing.
    """
    if value is None:
        return None
    try:
        return continuation.validate_custom(value)
    except continuation.CustomMessageError:
        return default


FIELDS["custom_message"] = (None, _custom_message)
# One field per recoverable category, generated from the registry rather than listed,
# so a category added to the classifier cannot end up without a place to put its text.
for _category in reasons.RECOVERABLE:
    FIELDS["custom_message_" + _category] = (None, _custom_message)
# v0.6.11: a message for one conversation, at most 50 of them - written from a task's row in the
# Dashboard (Control.set_conversation_message) and by no settings editor (ROW_ACTION_FIELDS).
CONVERSATION_MESSAGES, MAX_CONVERSATION_MESSAGES = continuation.BY_THREAD_FIELD, continuation.MAX_CONVERSATIONS
FIELDS[CONVERSATION_MESSAGES] = (None, continuation.coerce_by_thread)

# ------------------------------------------------------------ quiet hours and tiers (v0.6.11)
# Each defaults to what v0.6.10 did (tests/test_defaults_golden.py, ADDED): no quiet hours (the start is `off`; the
# end and the days change nothing until a start is chosen), every conversation resumed automatically. They can only
# hold a recovery back: a due one waits until quiet hours end, or a tier that asks first holds it for a person or gives
# them the objection window's minutes to stop it (quiet.py).
QUIET_STARTS, QUIET_TIMES, QUIET_DAYS = quiet.STARTS, quiet.TIMES, quiet.DAYS
FIELDS["quiet_hours_start"] = (quiet.DEFAULT_START, ownvalues.coercer(QUIET_STARTS, OWN["quiet_hours_start"]))
FIELDS["quiet_hours_end"] = (quiet.DEFAULT_END, ownvalues.coercer(QUIET_TIMES, OWN["quiet_hours_end"]))
FIELDS["quiet_hours_days"] = (quiet.DEFAULT_DAYS, ownvalues.coercer(QUIET_DAYS, OWN["quiet_hours_days"]))
# The tier a conversation without one of its own has, least asking first; and how long the
# objection window gives a person to stop a continuation before it is sent.
TIERS = tuple(ImportanceTier)
DEFAULT_TIER = ImportanceTier.AUTOMATIC.value
FIELDS["default_tier"] = (DEFAULT_TIER, lambda v, d: _choice(v, d, TIERS))
FIELDS["objection_minutes"] = (5, lambda v, d: _bounded_int(v, d, 1, 60))

# ------------------------------------------------ observe only, and who may resume (v0.6.11)
# Observe only: every check is made and when a continuation would have gone is recorded, and nothing is sent - the
# engine refuses it, and the state's own switch (control/policy.py, runtime/app.py) makes the claim refuse it. Off.
FIELDS["observe_only"] = (False, _boolean)
# What a conversation this product has never seen gets: the same as every other (the default), or Only notify me, so
# nothing is sent for it until a person says so. And which projects may resume without a person (projects.py): every
# one. The two lists a task row's Always and Never write are keys, never paths, and no editor draws them
# (ROW_ACTION_FIELDS). Each can only hold a recovery back, and none does at the defaults.
NEW_CONVERSATION_POLICIES = tuple(NewConversationPolicy)
PROJECT_POLICIES = tuple(ProjectPolicy)
FIELDS["new_conversation_policy"] = (NewConversationPolicy.RESUME.value,
                                     lambda v, d: _choice(v, d, NEW_CONVERSATION_POLICIES))
FIELDS["project_policy"] = (projects.DEFAULT_POLICY, lambda v, d: _choice(v, d, PROJECT_POLICIES))
FIELDS[projects.ALWAYS] = ("", projects.coerce_keys)
FIELDS[projects.NEVER] = ("", projects.coerce_keys)

# ------------------------------------------- waits, a time ceiling and two guards (v0.6.11)
# The Custom ladder's five waits, read only while retry_timing is Custom; jitter, which only lengthens a wait; how long
# a task may keep failing with a temporary error; and the task-changed and context-cost guards (guards.py). Each
# defaults to what v0.6.10 did: the waits are inert under a preset, jitter and the ceiling are off, no guard holds.
for _field, _default in zip(ladder.STEP_FIELDS, ladder.DEFAULT_STEPS):
    FIELDS[_field] = (_default, ownvalues.coercer(ladder.choices_for(_field), OWN[_field]))
FIELDS["retry_jitter"] = (False, _boolean)
STEP_FIELDS = ladder.STEP_FIELDS
CHAIN_CEILINGS, TASK_GUARDS, CONTEXT_GUARDS = ladder.CEILINGS, guards.TASK_GUARDS, guards.CONTEXT_GUARDS
FIELDS["chain_time_ceiling"] = (ladder.DEFAULT_CEILING, ownvalues.coercer(CHAIN_CEILINGS, OWN["chain_time_ceiling"]))
FIELDS["task_changed_guard"] = (guards.DEFAULT_TASK_GUARD, lambda v, d: _choice(v, d, TASK_GUARDS))
FIELDS["context_guard"] = (guards.DEFAULT_CONTEXT_GUARD, ownvalues.coercer(CONTEXT_GUARDS, OWN["context_guard"]))

# ------------------------------------------- sleep, keeping awake and the network (v0.6.11)
# What fell due during a long sleep waits for a person; a due recovery waits while Windows reports no internet; this
# PC is kept awake while a task waits, for at most the hours chosen (power.py). Each is off: nothing is asked of Windows.
KEEP_AWAKE_MODES, AWAKE_CAPS, SLEEP_WAITS = power.KEEP_AWAKE_MODES, power.AWAKE_CAPS, power.SLEEP_WAITS
FIELDS[power.SLEEP_FIELD] = (power.DEFAULT_SLEEP, ownvalues.coercer(SLEEP_WAITS, OWN[power.SLEEP_FIELD]))
FIELDS[power.NETWORK_FIELD] = (False, _boolean)
FIELDS[power.KEEP_AWAKE_FIELD] = (power.DEFAULT_KEEP_AWAKE, lambda v, d: _choice(v, d, KEEP_AWAKE_MODES))
FIELDS[power.AWAKE_CAP_FIELD] = (power.DEFAULT_AWAKE_CAP, ownvalues.coercer(AWAKE_CAPS, OWN[power.AWAKE_CAP_FIELD]))

# ------------------------------------------------- the watcher's memory, and a status file (v0.6.11)
# The memory guard - off, warn, or warn and stop between ticks - and its limit, read only while it is on (memguard.py);
# and a status file for other tools (statusfile.py). Each is off: the watcher only shows its memory's peak, as before.
MEMORY_GUARD_MODES, MEMORY_LIMITS = memguard.MODES, memguard.LIMITS
FIELDS[memguard.GUARD_FIELD] = (memguard.DEFAULT_MODE, lambda v, d: _choice(v, d, MEMORY_GUARD_MODES))
FIELDS[memguard.LIMIT_FIELD] = (memguard.DEFAULT_LIMIT, ownvalues.coercer(MEMORY_LIMITS, OWN[memguard.LIMIT_FIELD]))
FIELDS[statusfile.FIELD] = (False, _boolean)
# v0.6.15-beta: the Codex homes watched beside the default one (homes.py) - none by default, the default
# home alone, as before. Written in the Dashboard alone (DASHBOARD_ONLY), where each is checked (homes.strict).
FIELDS[homes.FIELD] = ([], homes.coerce)
# v0.6.18: whether the Dashboard offers a Codex home it finds that is not watched yet, and the folders set aside with
# Not now (homefind.py) - both the Dashboard's alone (DASHBOARD_ONLY): a folder is a path, which MCP is never told.
FIELDS[homefind.SWITCH] = (True, _boolean)
FIELDS[homefind.DISMISSED] = ([], homefind.coerce_dismissed)
# v0.6.16: where a click on a notice goes (notifier.click_uri) - its Dashboard page, the conversation's chat here, or
# Codex at that conversation. Read only while the in-app chat is on, and from v0.6.19 written in the advanced edition's
# chat card alone (DASHBOARD_ONLY); with the chat off every click opens the page.
NOTICE_CLICKS = ("page", "chat", "codex")
FIELDS["notice_click"] = ("page", lambda v, d: _choice(v, d, NOTICE_CLICKS))
# v0.6.16: the kinds of notice that stay on screen until clicked (notice_kinds.py) - none by default, each going away
# by itself after a while as before. Offered in the Dashboard's Notifications card alone (settings_schema).
FIELDS[notice_kinds.FIELD] = ([], notice_kinds.coerce)
FIELDS[ladder.RELAY_FIELD] = (False, _boolean)  # relay mode: off by default, off changes nothing (ladder.py)


def is_custom_text(name) -> bool:
    """Whether a settings field holds Custom continuation text: the user's own words, which
    the watcher sends into their conversations on their behalf.

    The one test of it. The MCP server never offers these fields to a model, the Preview
    validates them as text, the diagnostics bundle never quotes them, and the settings
    surfaces draw them as free text. `custom_message_mode` is not one of them: it chooses
    which message is used.
    """
    return name.startswith("custom_message") and name != "custom_message_mode"

# A refusal a person can act on. "invalid value for X" is enough for a number with a published range and
# useless for free text: "invalid value for custom_message" does not say the problem is a placeholder that
# would have leaked the conversation. A choice this version folded - v0.6.10's design "still" (FOLDED_DESIGN),
# v0.6.11-beta's style "careful" (continuation.FOLDED_STYLES) - is answered with the ones it has (`_refuse`).
EXPLAIN = {name: lambda value: continuation.validate_custom(value)
           for name in FIELDS if is_custom_text(name) and name != continuation.BY_THREAD_FIELD}

DEFAULTS = {name: default for name, (default, _coerce) in FIELDS.items()}

# Ranges published to the user interfaces so a spin box cannot offer a value the validator would reject.
# v0.6.11: a limit above its "high" gets a warning beside it on every surface that edits it - a
# task that keeps failing may then be continued many times, each one using the person's Codex usage.
HIGH_LIMITS = {"max_recovery_attempts": 8, "max_no_progress": 5, "max_chain_continuations": 8}

RANGES = {
    "max_recovery_attempts": {"min": 1, "max": 20, "high": HIGH_LIMITS["max_recovery_attempts"]},
    "max_no_progress": {"min": 1, "max": 10, "high": HIGH_LIMITS["max_no_progress"]},
    "max_chain_continuations": {"min": 1, "max": 10, "high": HIGH_LIMITS["max_chain_continuations"]},
    "detection_lookback_hours": {"min": 0.0, "max": float(24 * 7)},
    # Each preset's waits as a person is shown them (ladder.preview), for the surfaces to look up.
    "retry_timing": {"choices": list(RETRY_TIMINGS), "waits": ladder.previews(), "relay_waits": ladder.previews(True)},
    "theme": {"choices": list(THEMES)},
    "panel_theme": {"choices": list(PANEL_THEMES)},
    "design": {"choices": list(DESIGNS)},
    "interface_language": {"choices": list(l10n.CHOICES)},
    "continuation_language": {"choices": list(CONTINUATION_LANGUAGES)},
    "continuation_style": {"choices": list(continuation.STYLES)},
    "custom_message_mode": {"choices": list(continuation.CUSTOM_MODES)},
    "quiet_hours_start": {"choices": list(QUIET_STARTS)},
    "quiet_hours_end": {"choices": list(QUIET_TIMES)},
    "quiet_hours_days": {"choices": list(QUIET_DAYS)},
    "default_tier": {"choices": list(TIERS)},
    "objection_minutes": {"min": 1, "max": 60},
    "new_conversation_policy": {"choices": list(NEW_CONVERSATION_POLICIES)},
    "project_policy": {"choices": list(PROJECT_POLICIES)},
    **{field: ladder.step_ranges(field) for field in ladder.STEP_FIELDS},
    "chain_time_ceiling": {"choices": list(CHAIN_CEILINGS)},
    "task_changed_guard": {"choices": list(TASK_GUARDS)},
    "context_guard": {"choices": list(CONTEXT_GUARDS)},
    needsyou.STALL_FIELD: {"choices": list(needsyou.STALL_WAITS)},
    power.SLEEP_FIELD: {"choices": list(SLEEP_WAITS)},
    power.KEEP_AWAKE_FIELD: {"choices": list(KEEP_AWAKE_MODES)},
    power.AWAKE_CAP_FIELD: {"choices": list(AWAKE_CAPS)},
    memguard.GUARD_FIELD: {"choices": list(MEMORY_GUARD_MODES)},
    memguard.LIMIT_FIELD: {"choices": list(MEMORY_LIMITS)},
}

# The fields that shape a needs-you notice (v0.6.11), in the order they follow its switch.
NEEDS_YOU_FIELDS = tuple(needsyou.KIND_FIELDS.values()) + (needsyou.STALL_FIELD, needsyou.SOUND_FIELD)


# What each published type accepts on a write. A number takes an integer - JSON has one
# numeric type, and a person who types 6 into a box that measures hours has given a
# number - and nothing takes a boolean but a boolean, because `bool` is an `int` in
# Python and is not one in JSON, so a tick box is not a count.
_ACCEPTED_TYPES = {"boolean": (bool,), "integer": (int,), "number": (int, float),
                   "string": (str,), "object": (dict,), "array": (list,)}


def field_type(name: str) -> str:
    """The JSON type this field's values have: "boolean", "integer", "number" or "string".

    One derivation, read by `describe()` - and therefore by the MCP schema and by every
    window's editor - and by `validate_update`. What the schema will not offer, the
    validator will not take.
    """
    default = FIELDS[name][0]
    return ("object" if name == continuation.BY_THREAD_FIELD else "array" if isinstance(default, list)
            else "boolean" if isinstance(default, bool)
            else "integer" if isinstance(default, int)
            else "number" if isinstance(default, float)
            else "string")


def _right_type(name: str, value) -> bool:
    """Whether `value` is of this field's type, asked before anything looks at the value."""
    if value is None:
        # `null` empties a field that can have no value - the Codex path, and each custom
        # message. Every other field has one, and null is not it.
        return FIELDS[name][0] is None
    if isinstance(value, bool):
        return field_type(name) == "boolean"
    return isinstance(value, _ACCEPTED_TYPES[field_type(name)])


def _refuse(name: str, value):
    """Raise the refusal for one field, in that field's own words where it has any."""
    explain = EXPLAIN.get(name)
    if explain is not None and value is not None:
        # The field's own validator says what is wrong with it. A range is
        # self-explanatory; free text is not.
        try:
            explain(value)
        except ValueError as exc:
            raise SettingsError(str(exc)) from None
    if name == "design" and value == FOLDED_DESIGN:
        raise SettingsError("invalid value for design: expected one of %s" % ", ".join(DESIGNS))
    if name == "continuation_style" and isinstance(value, str) and value in continuation.FOLDED_STYLES:
        raise SettingsError("invalid value for continuation_style: expected one of %s"
                            % ", ".join(continuation.STYLES))
    raise SettingsError("invalid value for %s" % name)


def defaults() -> dict:
    return dict(DEFAULTS)


def whole_text(value) -> bool:
    """Whether every text in `value` can be written as UTF-8: none holds a lone surrogate (half of a pair, which a
    person's JSON escape or an older file's holds), which would make every save raise (v0.6.26)."""
    try:
        json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (UnicodeEncodeError, ValueError):
        return False
    return True


def _storable(value, default):
    """A stored field as it can be saved: the whole entries of a list or an object, a text its default."""
    if whole_text(value):
        return value
    if isinstance(value, dict):
        return {key: item for key, item in value.items() if whole_text([key, item])}
    return [item for item in value if whole_text(item)] if isinstance(value, list) else default


def coerce(raw) -> dict:
    """Validate a candidate mapping into a complete settings dict.

    Unknown keys are dropped and invalid values fall back to their default, so neither
    a hand-edited file nor a newer version's file can break the running watcher.
    """
    values = dict(DEFAULTS)
    if isinstance(raw, dict):
        for name, (default, coercer) in FIELDS.items():
            if name in raw:
                values[name] = _storable(coercer(raw[name], default), default)
        values.update(ladder.relay_coerced(raw, values, DEFAULTS, _storable))  # relay mode's later Custom waits
    return values


def validate_update(changes, relay=None) -> dict:
    """Strictly validate an explicit user edit. Unlike `coerce`, this rejects.

    A write is a deliberate act, so a bad value is reported rather than quietly
    replaced - otherwise a user would set 999 and be told it worked. Relay mode: ladder.relay_for.
    """
    if not isinstance(changes, dict):
        raise SettingsError("settings must be an object")
    unknown = sorted(set(changes) - set(FIELDS))
    if unknown:
        raise SettingsError("unknown setting: %s" % ", ".join(unknown))
    relay_on, clean = ladder.relay_for(changes, relay), {}
    for name, value in changes.items():
        default, coercer = FIELDS[name][0], (relay_on and ladder.RELAY_COERCERS.get(name)) or FIELDS[name][1]
        # The type first, and only then the value. A coercer answers a value it does not
        # like with the field's default, and this used to decide by comparing that answer
        # with the value supplied - so a wrong type that happened to equal the default was
        # read as "unchanged" and written. Which wrong types those were depended on the
        # default, so `{"reduce_motion": 0}` was taken and `{"notifications": 0}` refused,
        # and `{"max_no_progress": 3.0}` was taken and 5.0 refused. Asking the type first
        # closes it for every field at once and leaves the range check exactly as it was. v0.6.11: a value of the
        # person's own spelled another exact way (`m60`) is taken as its one spelling (`h1`), never refused for it.
        if not _right_type(name, value):
            _refuse(name, value)
        if not whole_text(value):
            raise SettingsError("invalid value for %s: it holds half of a character pair, which cannot be stored"
                                % name)
        coerced = coercer(value, default)
        if (coerced != value and not (name == "codex_exe" and value is None)
                and not (name in OWN and ownvalues.canonical(ladder.own_of(OWN, name, relay_on), value) == coerced)):
            _refuse(name, value)
        clean[name] = coerced
    return clean


def timing_ladder(values) -> tuple:
    """The five waits in effect: a preset's, or the Custom ones (ladder.py)."""
    return ladder.ladder(values)


def high_limits(values) -> list:
    """The limits set above their "high", in the order they are shown: each is warned of."""
    values = values if isinstance(values, dict) else {}
    return [name for name, high in HIGH_LIMITS.items()
            if isinstance(values.get(name), int) and not isinstance(values.get(name), bool)
            and values[name] > high]


def theme_preference(values) -> str:
    """The stored theme choice - "system", "light" or "dark" - never anything else.

    Only the choice. What "system" resolves to depends on the surface (Windows' app mode,
    or the host's colour scheme in Codex), and High Contrast outranks every choice, so
    resolving it belongs to the surface that draws.
    """
    raw = values.get("theme") if isinstance(values, dict) else None
    return _choice(raw, DEFAULT_THEME, THEMES)


def design_preference(values) -> str:
    """The stored design - "soft", "classic" or "plain" - never anything else.

    Read as the settings layer reads it, so a surface drawing from a settings dict it was handed
    draws the design the watcher would: anything unreadable is Soft. A stored "still" is Soft here
    as well, and the Reduce motion that keeps its picture is `load`'s to add (_migrate).
    """
    raw = values.get("design") if isinstance(values, dict) else None
    return _choice(raw, DEFAULT_DESIGN, DESIGNS)


def tier_of(values, own=None) -> str:
    """The tier a conversation has: its own (`threads.tier`), or else the default in `values`."""
    if own in TIERS:
        return own
    raw = values.get("default_tier") if isinstance(values, dict) else None
    return _choice(raw, DEFAULT_TIER, TIERS)


def category_enabled(values, category: str) -> bool:
    """Whether automatic recovery is allowed for one failure category.

    A category this build does not expose is treated as enabled: the classifier already
    decided it is recoverable, and the absence of a toggle is not a instruction to stop.
    """
    key = "recover_" + str(category)
    if key not in FIELDS:
        return True
    return bool((values or {}).get(key, DEFAULTS[key]))


# v0.6.11: a notice about to be acted on - the objection window's "Continuing at 14:07" - is told
# under the switch of the notice it comes before, Recovery starting.
GOVERNED_BY = {"objection": NotifyEvent.STARTING.value,
               # and a long sleep's (power.py), about tasks held for a person, under the switch of the
               # notice that says a task was held: A task was interrupted.
               "after_sleep": NotifyEvent.INTERRUPTION.value}


def notification_enabled(values, event: str) -> bool:
    values = values or {}
    if not values.get("notifications", DEFAULTS["notifications"]):
        return False
    key = "notify_" + GOVERNED_BY.get(str(event), str(event))
    return bool(values.get(key, DEFAULTS.get(key, True)))


# --------------------------------------------------------------------- persistence
# v0.6.10's fourth design. "still" was Soft with nothing moving, which on every surface is exactly
# what Soft draws under Reduce motion; two ways to one picture only confused, so v0.6.11 folded it
# into Reduce motion, the one way to stop motion. A file that stored it reads as Soft with Reduce
# motion on - whatever Reduce motion said beside it - so the person keeps the picture they chose,
# and the next save writes those two, which v0.6.10 also reads as that picture. CONFIG_VERSION does
# not move: nothing else in the file changes meaning, and a file v0.6.10 wrote needs no marker to
# say it may hold "still".
FOLDED_DESIGN = "still"


def _fold_design(raw: dict) -> dict:
    """A stored Still as Soft with Reduce motion on; any other file as it is."""
    if raw.get("design") != FOLDED_DESIGN:
        return raw
    return dict(raw, design=DEFAULT_DESIGN, reduce_motion=True)


# v0.6.11-beta's Careful, folded into Detailed (continuation.FOLDED_STYLES): read as Detailed, and the
# next save writes Detailed, which every earlier version reads too; CONFIG_VERSION stays, as for Still.
def _fold_style(raw: dict) -> dict:
    """A stored folded style as the style it became; any other file as it is."""
    style = raw.get("continuation_style")
    if not isinstance(style, str) or style not in continuation.FOLDED_STYLES:
        return raw
    return dict(raw, continuation_style=continuation.FOLDED_STYLES[style])


def _migrate(raw) -> dict:
    """Bring an older settings file forward without losing what the user chose."""
    if not isinstance(raw, dict):
        return {}
    version = raw.get("config_version")
    if not isinstance(version, int) or version < 1:
        # v0.4.x wrote a flat file with no version marker. Its field names that still
        # exist keep their values; everything else takes the new default. A hand-written
        # file with no marker may hold a Still or a Careful too, and keeps its choice like any other.
        return _fold_style(_fold_design({name: raw[name] for name in FIELDS if name in raw}))
    return _fold_style(_fold_design(raw))


def read(path: Path) -> dict:
    """Read settings as `load` does, but raise Unreadable for a file that is there and cannot be read now or holds no
    JSON (v0.6.18), or is too large (v0.6.23): the watcher keeps its settings, a save the file. None: the defaults."""
    target = Path(path)
    try:
        if not target.is_file() or target.is_symlink():
            return defaults()
        too_large = target.stat().st_size > MAX_SETTINGS_BYTES
        raw = None if too_large else json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return defaults()               # gone between the look and the read: no file
    except OSError as exc:
        raise Unreadable(type(exc).__name__, True) from None
    except (ValueError, UnicodeError) as exc:
        raise Unreadable(type(exc).__name__, False) from None
    if too_large:
        raise Unreadable("too_large", False)
    return coerce(_migrate(raw))


def load(path: Path) -> dict:
    """Read settings, falling back to defaults for anything missing or malformed."""
    try:
        return read(path)
    except Unreadable:
        return defaults()


def kept(path: Path) -> dict:
    """What a save keeps: never the defaults for a file it cannot read (v0.6.18; one with no JSON or too large from
    v0.6.23, repaired with the defaults until then) - the save is refused; Restore defaults sets it aside (policy)."""
    return read(path)


def save(path: Path, values: dict) -> dict:
    """Persist a complete settings dict atomically. Returns what was written."""
    target = Path(path)
    complete = coerce(values)
    payload = dict(complete, config_version=CONFIG_VERSION)
    target.parent.mkdir(parents=True, exist_ok=True)
    # mkstemp + replace: a reader never observes a half-written file, and a pre-planted
    # symlink at a predictable temp name cannot be followed.
    # v0.6.23: as UTF-8, which every reader takes (read, gui/*.cs), and never a file the next read refuses (K1).
    data = json.dumps(payload, indent=2, sort_keys=True, allow_nan=False, ensure_ascii=False).encode("utf-8")
    if len(data) > MAX_SETTINGS_BYTES:
        raise SettingsError("the settings would be %d bytes, past the %d allowed" % (len(data), MAX_SETTINGS_BYTES))
    descriptor, temporary = tempfile.mkstemp(dir=str(target.parent), prefix="settings.", suffix=".json.tmp")
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    except OSError as exc:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise SettingsError("cannot save settings") from exc
    return complete


def update(path: Path, changes: dict) -> dict:
    """Validate and merge an edit into the stored settings."""
    clean = validate_update(changes, relay=ladder.relay(load(path)) if ladder.relay_matters(changes) else None)
    return save(path, dict(kept(path), **clean))


# Fields that exist - stored, validated, defaulted - but that no surface offers yet, because
# nothing reads them yet. `describe()` leaves them out, and the Dashboard, the panel and the MCP
# schema are all drawn from it, so none of them shows a switch that would change nothing.
# `notification_card` waited here until the watcher handed notices to the notifier (app.py) and the
# icon's thread hosted the card (tray.py); tests/test_notice_card.py (SettingTests) holds the name here
# exactly while that wiring is missing.
#
# `start_with_codex` is here for the opposite reason: it is wired, and what it would do cannot be done. v0.6.9-alpha
# measured Codex 26.915: it runs each plugin's MCP server in a job (KILL_ON_JOB_CLOSE, no breakaway) and cancels the
# server seconds after it starts, so every watcher started from there died within about six seconds. A switch that never
# leaves one running would be false, so no surface offers it; `Control.start_for_codex` refuses for the same reason and
# writes what the job said to logs/codex-start.log. The advanced edition builds it in v0.6.11, outside the host's job.
NOT_YET_OFFERED = frozenset({"start_with_codex"})

# Fields a task's row writes and no settings editor offers (v0.6.11): the projects set to Always and to
# Never, each a list of keys a person has no way to read (projects.py), and the messages for one
# conversation each, written from that conversation's row in the Dashboard alone. `describe()` leaves them out, so
# the Dashboard, the panel and the MCP schema draw nothing for them, and update_settings refuses them
# as it refuses every field its schema does not offer; Restore defaults empties them with the rest.
ROW_ACTION_FIELDS = frozenset({projects.ALWAYS, projects.NEVER, continuation.BY_THREAD_FIELD})

# Fields only the Dashboard's own section writes (v0.6.15-beta): the Codex homes, each checked against the
# folders on this PC when it is written (control/policy.py). `describe()` leaves them out, so no generated
# editor draws them and MCP's schema never offers them - and update_settings refuses them by name besides.
# v0.6.19: and where a click on a notice goes (`notice_click`), which waited in NOT_YET_OFFERED from v0.6.16 until the
# in-app chat came: the advanced edition's chat card writes it while the chat is on, and nothing else does.
DASHBOARD_ONLY = frozenset({homes.FIELD, homefind.SWITCH, homefind.DISMISSED, "notice_click"})


def describe() -> list:
    """Machine-readable schema for the settings interfaces (settings_schema.py, out of this module at
    its line budget in v0.6.15-beta)."""
    return settings_schema.describe(sys.modules[__name__])
