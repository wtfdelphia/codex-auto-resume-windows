"""The settings, as this layer offers them.

Named `policy` and not `settings`: the module it calls is `codex_auto_resume/settings.py`, and
two files of that name one directory apart is a puzzle for a reader whatever Python resolves.

From v0.6.11 the settings every surface is shown, and the watcher works from, are the stored ones as
an administrator's policy keys leave them (managed.py): read here, where the keys are asked for, and
applied after the settings are read, never written into the file.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import time

from .. import config, homefind, homes, ladder, managed, notice_kinds, settings
from ..store import StoreError
from ..win import folderid, policykeys, userenv
from .errors import ControlError, _thread_id


def managed_policy() -> managed.Managed:
    """What an administrator's policy keys hold (managed.py), asked afresh each time.

    Only an installed copy asks Windows - the copy an administrator's PC runs, from its `app`
    folder (config.installed_home). A copy run from a source checkout is managed by nothing, and
    that is what keeps the test suite, which runs from one, off this machine's registry; a test
    that means to be managed says so by standing in for this function."""
    if config.installed_home() is None:
        return managed.NONE
    return managed.parse(policykeys.read())


class SettingsMixin:
    """Reading, writing and describing the stored settings."""

    # ------------------------------------------------------------------ settings
    def settings_path(self) -> Path:
        return self.paths.settings_file

    def managed(self) -> managed.Managed:
        """The policy keys in force now: managed_policy, looked up when asked, so a test that stands
        in for it is asked instead."""
        return managed_policy()

    def get_settings(self) -> dict:
        return managed.clamp(settings.load(self.settings_path()), self.managed())

    def stored_settings(self) -> dict:
        """v0.6.23: the stored settings an edit builds a whole list or table on, read as a save keeps them
        (settings.kept) - never the defaults `get_settings` shows for a file a sync tool or an antivirus holds just
        now: an edit merged into those saved them over the person's own (every other conversation's message, the
        Always and Never lists, the folders set aside). Such a read is refused, as the save itself is: try again."""
        try:
            return managed.clamp(settings.kept(self.settings_path()), self.managed())
        except settings.SettingsError as exc:
            raise ControlError(str(exc), code="request_failed") from None

    def update_settings(self, changes: dict) -> dict:
        held = self.managed()
        try:
            if held.active:
                # Checked as ever first, so a wrong value is refused in the validator's own words;
                # then a setting a key decides keeps what the key says (managed.admit).
                settings.validate_update(changes, relay=_relay_for(self.settings_path(), changes))
                effective = managed.clamp(settings.kept(self.settings_path()), held)
                changes, refused = managed.admit(changes, effective, held)
                if refused is not None:
                    raise ControlError("%s is set by your administrator" % refused, code="managed_by_policy")
            self._strict_homes(changes)
            changes = self._keep_unlisted_kinds(changes)
            saved = settings.update(self.settings_path(), changes)
        except settings.SettingsError as exc:
            # The sentence is the validator's own and names the setting it refused. The
            # closed set has no code for "this value is out of range", because a code is
            # there for a refusal a front end must word itself and both settings surfaces
            # already frame this one in their own language - "Not saved: {reason}" - around
            # the English detail. So this carries the generic code deliberately.
            raise ControlError(str(exc), code="request_failed") from None
        saved = managed.clamp(saved, held)
        if isinstance(changes, dict) and "observe_only" in changes or held.force_observe_only:
            self._observe_only(saved)
        return saved

    def check_setting(self, name, value) -> dict:
        """Whether one setting would take `value`, and as what (v0.6.11): the settings validator's own
        answer, which the Dashboard's Custom... asks before it shows a value of the person's own - the
        window holds no bound of its own (ownvalues.py). Nothing is written: Save writes it, through
        update_settings, and is answered by the same validator."""
        if not isinstance(name, str):
            raise ControlError("name a setting", code="request_failed")
        try:
            clean = settings.validate_update({name: value}, relay=_relay_for(self.settings_path(), {name: value}))
        except settings.SettingsError as exc:
            raise ControlError(str(exc), code="request_failed") from None
        return {"name": name, "value": clean[name]}

    def set_conversation_message(self, thread_id, text) -> dict:
        """One conversation's own continuation message (v0.6.11): `text` for it, or None - or text of
        nothing but spaces - to take it away. A Custom message in every way: checked by the same
        validator and sent exactly as typed, for that conversation only, whatever the style.

        The Dashboard's alone, from a task's row. No MCP tool calls this and update_settings refuses
        the field, because words a model set would be sent into the conversation later, on the
        person's behalf, when nobody is watching (A27). Nothing is sent now."""
        thread = _thread_id(thread_id)
        field = settings.CONVERSATION_MESSAGES
        held = dict(self.stored_settings().get(field) or {})
        if text is None or (isinstance(text, str) and not text.strip()):
            held.pop(thread, None)
        else:
            # Refused, if it is, in the Custom message's validator's own words.
            self.validated_text(text)
            held[thread] = text
            if len(held) > settings.MAX_CONVERSATION_MESSAGES:
                raise ControlError("at most %d conversations can have a message of their own"
                                   % settings.MAX_CONVERSATION_MESSAGES, code="too_many_messages")
        saved = self.update_settings({field: held or None})
        own = (saved.get(field) or {}).get(thread)
        return {"thread_id": thread, "set": own is not None, "count": len(saved.get(field) or {})}

    @staticmethod
    def validated_text(text) -> str:
        """`text` as a Custom message is stored, or the refusal the settings validator words for it."""
        try:
            return settings.validate_update({"custom_message": text})["custom_message"]
        except settings.SettingsError as exc:
            raise ControlError(str(exc), code="request_failed") from None

    def _keep_unlisted_kinds(self, changes):
        """v0.6.16: the kinds of notice that stay on screen as written, with every stored id this process lists no
        kind for kept after them - an edition's, chosen while it ran - so a Save made where it has no box (the
        standard Dashboard) never drops it, as notice_kinds.coerce promises. The edition's plug is taken first, so
        its kinds are this process's own and ticking one off removes it."""
        if not isinstance(changes, dict) or not isinstance(changes.get(notice_kinds.FIELD), list):
            return changes
        self.plug
        written = changes[notice_kinds.FIELD]
        listed = set(notice_kinds.ids())
        stored = notice_kinds.coerce(settings.kept(self.settings_path()).get(notice_kinds.FIELD), [])
        kept = [kind for kind in stored if kind not in listed and kind not in written]
        return dict(changes, **{notice_kinds.FIELD: written + kept}) if kept else changes

    @staticmethod
    def _strict_homes(changes) -> None:
        """v0.6.15-beta: the Codex homes as written, checked against the folders on this PC (homes.strict):
        each one that can be watched, none the default home or another under a second name."""
        if not isinstance(changes, dict) or homes.FIELD not in changes:
            return
        try:
            homes.strict(changes[homes.FIELD], config.codex_home(), folderid.identity)
        except ValueError as exc:
            raise settings.SettingsError(str(exc)) from None

    def home_suggestion(self) -> dict:
        """v0.6.18: the Codex home Settings > Advanced offers to watch too (homefind.offer) - one this PC's Codex
        uses that is not watched yet and was not set aside - and whether it looks at all and every home is added.
        Read only: nothing is added here; Add writes `codex_homes` through update_settings, as the card's own Add."""
        values = self.get_settings()
        looked = homefind.on(values)
        named = homefind.found(userenv.codex_home, installed=config.installed_home()) if looked else []
        return homefind.offer(values, config.codex_home(), named, folderid.identity)

    def dismiss_home_suggestion(self, path) -> dict:
        """v0.6.18: Not now - `path` is never offered again (homefind.DISMISSED) - and what is offered next."""
        if not isinstance(path, str) or not path.strip():
            raise ControlError("name the folder to set aside", code="request_failed")
        stored = self.stored_settings().get(homefind.DISMISSED)
        self.update_settings({homefind.DISMISSED: homefind.dismissed_with(stored, path.strip())})
        return self.home_suggestion()

    def restore_defaults(self) -> dict:
        try:
            # The Codex homes are where to watch, not a preference: Restore defaults keeps them, and with them
            # every recovery waiting there (removing a home cancels those, homes.py) - never through a read that failed.
            try:
                kept = {homes.FIELD: settings.kept(self.settings_path())[homes.FIELD]}
            except settings.Unreadable as exc:
                if exc.transient:
                    raise
                # v0.6.23: a file it cannot read at all (no JSON, too large) is the one way out of a save it refuses -
                # kept beside it first (settings.set_aside), never written over; the defaults are what was asked for.
                set_aside(self.settings_path())
                kept = {}
            saved = settings.save(self.settings_path(), dict(settings.defaults(), **kept))
        except settings.SettingsError as exc:
            # Generic for the same reason as `update_settings` above.
            raise ControlError(str(exc), code="request_failed") from None
        saved = managed.clamp(saved, self.managed())
        self._observe_only(saved)
        return saved

    def _observe_only(self, values: dict) -> None:
        """Write Observe only into the state as the settings now say it (v0.6.11), where the claim
        itself refuses every send while it is on. A state that cannot take it now - an older watcher
        still owns it, or it is busy - is left to the watcher, which writes it from the settings the
        next time it reads them (runtime/app.py); until then its engine refuses on the setting alone."""
        try:
            with self._open() as store:
                store.set_observe_only(bool(values.get("observe_only")))
        except (ControlError, StoreError):
            pass

    def describe_settings(self) -> list:
        """settings.describe(), with `"managed": true` on each setting a policy key decides while
        one does - which every surface draws greyed, as set by your administrator - and, on one the key
        holds only under a ceiling, `"ceiling": <the most it may be>`, which stays editable up to there. With no key set,
        exactly settings.describe(). The edition's plug is taken first (v0.6.16): making it is when an edition registers
        its kinds of notice (notice_kinds.register), which the schema lists among the ones that may stay on screen."""
        self.plug
        described = settings.describe()
        held = self.managed()
        decided, ceilings = managed.fields(held), managed.ceilings(held)
        if decided:
            # v0.6.19: a setting a key holds under a ceiling (managed.ceilings) also carries the
            # ceiling, and a surface keeps it editable up to there instead of greying it.
            described = [dict(entry, managed=True, **({"ceiling": ceilings[entry["name"]]}
                                                      if entry["name"] in ceilings else {}))
                         if entry["name"] in decided else entry
                         for entry in described]
        return described


# Where Restore defaults keeps a settings file the product cannot read before it writes the defaults (v0.6.23, audit
# K1): beside it, never over another; an uninstall that purges the settings takes it too (config.owned_state_files).
SET_ASIDE_PREFIX = "settings.unreadable-"
SET_ASIDE_GLOB = SET_ASIDE_PREFIX + "*.json"
# v0.6.26 (maintainer 2026-11-22): the newest few are kept and a new copy deletes the older ones; only a plain file of
# exactly the name `set_aside` makes (never a link), in the settings file's own folder.
SET_ASIDE_KEEP = 5
_SET_ASIDE_NAME = re.compile(re.escape(SET_ASIDE_PREFIX) + r"(\d{8}T\d{6}Z)(?:-(\d+))?\.json")


def _prune_set_aside(folder: Path, made: Path) -> None:
    """Delete all but the newest SET_ASIDE_KEEP copies in `folder`, oldest first; one that cannot be deleted stays.
    `made`, the copy just made, is always one of those kept, whatever its name's time says against the others' (review
    K4: a clock set back after five copies stamped later would otherwise delete the person's settings at once)."""
    found = []
    try:
        for entry in folder.iterdir():
            named = _SET_ASIDE_NAME.fullmatch(entry.name)
            if named and entry.name != made.name and entry.is_file() and not config.is_link(entry):
                found.append((named.group(1), int(named.group(2) or 0), entry))
    except OSError:
        return
    found.sort(key=lambda item: item[:2])
    for _stamp, _number, entry in found[:max(0, len(found) - (SET_ASIDE_KEEP - 1))]:
        try:
            entry.unlink()
        except OSError:
            pass


def set_aside(path) -> Path | None:
    """Rename the settings file at `path` to settings.unreadable-<UTC time>.json beside it: its new path, or None when
    there is no file (a link is never followed). Raises SettingsError when it cannot be kept, and nothing is written."""
    target = Path(path)
    if not target.is_file() or target.is_symlink():
        return None
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    for number in range(100):
        aside = target.with_name("%s%s%s.json" % (SET_ASIDE_PREFIX, stamp, "-%d" % number if number else ""))
        try:
            if not aside.exists():
                os.rename(target, aside)            # never replaces on Windows: a name taken meanwhile tries the next
                _prune_set_aside(target.parent, aside)
                return aside
        except FileExistsError:
            continue
        except OSError as exc:
            raise settings.SettingsError("the settings file could not be set aside; nothing was written") from exc
    raise settings.SettingsError("the settings file could not be set aside; nothing was written")


def _relay_for(path, changes):
    """Relay mode as stored, for checking an edit that holds a later Custom wait and does not set relay mode itself
    (settings.validate_update); None - checked as ever - for every other edit, so nothing else is read for it."""
    return ladder.relay(settings.load(path)) if ladder.relay_matters(changes) else None
