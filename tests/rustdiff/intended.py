"""The intended differences (seat audit0): from the first v0.6.27 beta a Rust answer may differ from the reference only as
a NAMED entry of `intended.json` that rests on the maintainer's word.

Every diff that routes a comparison through `held(test, case, reference, rust)` gets one of three verdicts for that case:

* EQUAL     - both sides gave the same value and no entry names the case;
* INTENDED  - an entry names the case, the reference gave the entry's `reference` and Rust the entry's `rust` (both sides
              still run: a Rust answer that drifts from what the entry allows is a DIFFER);
* DIFFER    - anything else: a difference with no entry, a drift from an entry, or a reference that no longer answers what
              the entry says it did. The test fails.

An entry whose case gives the same value on both sides is STALE and fails at once; an entry whose test ran but never
reached its case (the case is gone) is STALE too, and `run.py` fails the run (`stale()`). `diffs_intended.py` holds the
file's shape: every entry's source text is found in AUDIT-v0628.md (under "Intended differences the maintainer accepted") or
is a DECISIONS.md heading, no id twice, every family and test exists.

An entry (one object of the list in intended.json):

    {"id": "O2-watcher-running-not-running",                 # unique
     "source": {"file": "AUDIT-v0628.md", "text": "..."},    # the maintainer's word, quoted as the file has it
     "family": "diffs_cli",                                   # the diff module (tests/rustdiff/<family>.py)
     "test": "SetupDiff.test_every_command",                  # Class.method in that module
     "cases": {"<case name>": {"reference": <value>, "rust": <value>}, ...},   # a large value as {"$sha256": ...}
     "summary": "one sentence: what differs, as a person notices it"}

Values are compared as JSON (a tuple is a list); a case name is what the diff hands `held` (README.md, "Intended
differences").

A word a beta lays into the bridge's `strings` (car-words `beta::TRANSLATED`, seat auditleft) is a case named
`word <locale> <key>` whose reference is null (v0.6.26's catalog has no such key) and whose Rust answer is the sentence.
Its own diff (diffs_auditleft `O4WordsDiff`) judges it in every language through `held`; every other stream of the bridge
families takes exactly that `, "<key>": <sentence>` out of Rust's bytes before comparing (`without_added_words`), so any
other difference there - and a sentence that drifted from its entry - still fails.

The fork's relay mode (nu13.py) is taken out the same way at this entry: where the reference's answer has no
`relay_mode`, Rust's answer is judged with relay mode's fields and catalog words removed
exactly as they stand (`without_relay`), so a case that differs only by relay mode is EQUAL and anything else - a
drifted relay value included - still differs. A count relay mode moves (a catalog's words) is not removed here; it is
an intended entry's, judged where the count is made (nu13.settle_counts).
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILE = HERE / "intended.json"
SOURCES = ("AUDIT-v0628.md", "DECISIONS.md")
KEYS = {"id", "source", "family", "test", "cases", "summary"}
COLLECT = "CAR_INTENDED_COLLECT"

# What this process saw: entry id -> the case names reached; the per-verdict count of cases.
REACHED: dict[str, set] = {}
TALLY: Counter = Counter()
INTENDED_SEEN: list[tuple[str, str, str]] = []  # (test id, entry id, case)


_CACHED: dict = {}


def load(path: Path = FILE) -> list[dict]:
    # Held per case (ten thousand settings cases in one family): the file is read once, not per case.
    stamp = path.stat().st_mtime_ns
    if _CACHED.get(path, (None,))[0] != stamp:
        _CACHED[path] = (stamp, json.loads(path.read_text(encoding="utf-8")))
    return _CACHED[path][1]


def _json(value):
    return json.loads(json.dumps(value, sort_keys=True, default=_bytes))


def _bytes(value):
    if isinstance(value, (bytes, bytearray)):
        return {"$bytes": bytes(value).hex()}
    if isinstance(value, (set, frozenset)):
        return sorted(value, key=repr)
    raise TypeError("not a JSON value: %r" % type(value).__name__)


def case_name(label: str, case, ascii_only: bool = False) -> str:
    """`<label>: <the case as JSON>` - a long case (a deep or huge input) as its first 200 characters and a digest of the
    whole, so an entry names it without carrying it."""
    import hashlib
    text = json.dumps(case, ensure_ascii=ascii_only, sort_keys=True)
    if len(text) > 300:
        text = "%s...#%s" % (text[:200], hashlib.sha256(text.encode("utf-8")).hexdigest()[:12])
    return "%s: %s" % (label, text)


def reordered(reference, rust) -> bool:
    """Whether two answers hold the same values with their keys in another order: `held` compares as sorted JSON, and a
    family whose diff is byte for byte (keys in order) must not read such a case as EQUAL."""
    return _json(reference) == _json(rust) and json.dumps(reference, default=_bytes) != json.dumps(rust, default=_bytes)
WORD = "word "


def added_words(entries=None) -> list[tuple[str, str, str]]:
    """(locale, key, sentence) of every `word <locale> <key>` case whose reference is null."""
    found = []
    for entry in entries if entries is not None else load():
        for case, sides in (entry.get("cases") or {}).items():
            if case.startswith(WORD) and isinstance(sides, dict) and sides.get("reference") is None:
                locale, _, key = case[len(WORD):].partition(" ")
                if key and isinstance(sides.get("rust"), str):
                    found.append((locale, key, sides["rust"]))
    return found


def without_added_words(data: bytes, entries=None) -> bytes:
    """`data` (a stream of the bridge's JSON lines) with each added word taken out where it stands exactly as its entry
    allows: `, "<key>": <the sentence as the wire writes it>`. Nothing else is touched."""
    for _locale, key, sentence in added_words(entries):
        data = data.replace((", %s: %s" % (json.dumps(key), json.dumps(sentence, ensure_ascii=False))).encode("utf-8"),
                            b"")
    return data


def test_name(test) -> tuple[str, str]:
    """(family, "Class.method") of a running unittest case (its id is `rustdiff.<family>.<Class>.<method>`)."""
    parts = test.id().split(".")
    if parts and parts[0] == "rustdiff":
        parts = parts[1:]
    method = parts[-1].split(" ")[0]
    return parts[0], "%s.%s" % (parts[-2], method)


def entry_for(family: str, test: str, case: str, entries=None):
    for entry in entries if entries is not None else load():
        if entry.get("family") == family and entry.get("test") == test and case in (entry.get("cases") or {}):
            return entry
    return None


def digest(value) -> dict:
    """A large answer as an entry may hold it (seat fixb): `{"$sha256": <hex>}` of its JSON, keys sorted, ASCII."""
    text = json.dumps(_json(value), sort_keys=True, ensure_ascii=True)
    return {"$sha256": hashlib.sha256(text.encode("ascii")).hexdigest()}


def _matches(found, allowed) -> bool:
    """Whether an answer is what an entry allows: equal, or, where the entry holds a digest, of that digest."""
    if isinstance(allowed, dict) and set(allowed) == {"$sha256"}:
        return digest(found) == allowed
    return found == _json(allowed)


def verdict(entry, case: str, reference, rust) -> tuple[str, str]:
    """(EQUAL | INTENDED | DIFFER | STALE, why) for one case."""
    reference, rust = _json(reference), _json(rust)
    if entry is None:
        if reference == rust:
            return "EQUAL", ""
        return "DIFFER", "no intended entry names this case"
    allowed = entry["cases"][case]
    if reference == rust:
        return "STALE", "entry %s names this case, but both sides answer the same (%s)" % (
            entry["id"], json.dumps(rust)[:300])
    if not _matches(reference, allowed.get("reference")):
        return "DIFFER", "entry %s: the reference no longer answers what the entry says (it said %s)" % (
            entry["id"], json.dumps(reference)[:300])
    if not _matches(rust, allowed.get("rust")):
        return "DIFFER", "entry %s: Rust drifted from the entry's allowed answer (it said %s)" % (
            entry["id"], json.dumps(rust)[:300])
    return "INTENDED", entry["id"]


def without_relay(rust, reference):
    """Rust's answer with relay mode's fields and catalog words taken out exactly, where the reference's answer has
    no relay mode; the answer itself otherwise. Objects are walked, text and bytes go through nu13's removal."""
    if not _has_relay(rust):
        return rust
    if "relay_mode" in json.dumps(_json(reference), default=repr):
        return rust
    return _without_relay(rust, reference)


def _short_wait(value) -> bool:
    """A relay-only wait of steps 2-5: a duration of 15 seconds to h6 that is none of the reference's choices
    (m15, m30, h1, h2, h3, h6), which the reference coerces to m15."""
    if not isinstance(value, str) or len(value) < 2 or value[0] not in "smh" or not value[1:].isdigit():
        return False
    seconds = int(value[1:]) * {"s": 1, "m": 60, "h": 3600}[value[0]]
    return value not in ("m15", "m30", "h1", "h2", "h3", "h6") and 15 <= seconds <= 21600 and \
        (seconds < 900 or value[0] == "s")


def _has_relay(value) -> bool:
    """Whether an answer carries relay mode's pieces at all; most answers do not, and they are judged as they stand
    without walking them or dumping the reference."""
    if isinstance(value, str):
        if "relay" in value or "retry_wait" in value:
            return True
        if len(value) > 40 and len(value) % 2 == 0 and all(each in "0123456789abcdef" for each in value):
            try:
                raw = bytes.fromhex(value)
            except ValueError:
                return False
            return b"relay_mode" in raw or b"retry_wait" in raw
        return False
    if isinstance(value, (bytes, bytearray)):
        return b"relay" in bytes(value)
    if isinstance(value, dict):
        return any("relay" in str(key) or (str(key) in ("retry_wait_2", "retry_wait_3", "retry_wait_4",
                                                         "retry_wait_5") and _short_wait(each))
                   or _has_relay(each) for key, each in value.items())
    if isinstance(value, (list, tuple)):
        return any(_has_relay(each) for each in value)
    return False


def _without_relay(rust, reference):
    from rustdiff import nu13
    if isinstance(rust, str) and len(rust) > 40 and len(rust) % 2 == 0 and all(
            each in "0123456789abcdef" for each in rust):
        # A file's bytes as hex (the settings families): relay mode's pieces come out of the file, then it is hex again.
        try:
            raw = bytes.fromhex(rust)
        except ValueError:
            raw = b""
        if b"relay_mode" in raw:
            return nu13.without_relay(raw, reference).hex()
        return rust
    if isinstance(rust, (bytes, bytearray, str)):
        return nu13.without_relay(rust, reference) if _has_relay(rust) else rust
    if isinstance(rust, dict):
        out = {}
        for key, value in rust.items():
            if key in ("retry_wait_2", "retry_wait_3", "retry_wait_4", "retry_wait_5") and _short_wait(value):
                # A relay-only short wait kept while relay mode is off; the reference coerces it to m15.
                out[key] = "m15"
                continue
            if key in nu13.RELAY_FIELDS:
                if key == "relay_mode" and value is False:
                    continue
                if _json(value) == nu13.RELAY_VALUES.get(key):
                    continue
            if key in nu13.RELAY_WORDS and value in _relay_sentences(key):
                continue
            out[key] = _without_relay(value, reference)
        return out
    if isinstance(rust, (list, tuple)):
        return [_without_relay(each, reference) for each in rust
                if not (isinstance(each, dict) and _json(each) == nu13.RELAY_DESCRIPTOR)]
    return rust


_RELAY_SENTENCES: dict | None = None


def _relay_sentences(key: str) -> set:
    """Every language's sentence for a relay catalog word, as this checkout's catalogs say it."""
    global _RELAY_SENTENCES
    if _RELAY_SENTENCES is None:
        from rustdiff import nu13
        _RELAY_SENTENCES = {word: {ours[word] for ours, _old in nu13.pairs() if word in ours}
                            for word in nu13.RELAY_WORDS}
    return _RELAY_SENTENCES.get(key, set())


def held(test, case: str, reference, rust, message: str = "", entries=None) -> str:
    """Judge one case of the running unittest `test`; fail it on DIFFER or STALE. Returns the verdict."""
    family, name = test_name(test)
    entry = entry_for(family, name, case, entries)
    rust = without_relay(rust, reference)
    found, why = verdict(entry, case, reference, rust)
    TALLY[found] += 1
    if entry is not None:
        REACHED.setdefault(entry["id"], set()).add(case)
    if found == "INTENDED":
        INTENDED_SEEN.append((test.id(), entry["id"], case))
        return found
    if found == "DIFFER" and os.environ.get("CAR_RUSTDIFF_RECORD"):
        # Seat acctmask: where an intended difference is being written, every DIFFER's whole two answers, one JSON line
        # each (the failure message cuts them at 1,500 characters), and the test goes on so one pass records them all:
        # a recording run is never a verdict (run.py's tally still counts each DIFFER).
        with open(os.environ["CAR_RUSTDIFF_RECORD"], "a", encoding="utf-8") as record:
            record.write(json.dumps({"family": family, "test": name, "case": case,
                                     "entry": entry["id"] if entry else None, "reference": _json(reference),
                                     "rust": _json(rust)}) + "\n")
        return found
    if found == "DIFFER" and entry is None and os.environ.get(COLLECT):
        # Authoring only (README "Intended differences"): the case and both answers go to a file as JSON lines instead
        # of failing, to be copied into an entry. Never set on CI.
        with open(os.environ[COLLECT], "a", encoding="utf-8") as stream:
            stream.write(json.dumps({"family": family, "test": name, "case": case, "reference": _json(reference),
                                     "rust": _json(rust)}, ensure_ascii=False) + "\n")
        return found
    if found in ("DIFFER", "STALE"):
        test.fail("%s %s - case %r: %s%s\nreference: %s\nrust:      %s" % (
            found, test.id(), case, why, (" (%s)" % message) if message else "",
            json.dumps(_json(reference))[:1500], json.dumps(_json(rust))[:1500]))
    return found


_LOADED: list | None = None


def case_digest(label: str, case) -> str:
    """A stable name for a case of a family whose cases are lists or objects (advdiff's, advreport's; seat fixb): its
    label and the first 12 hex digits of the sha256 of its JSON, every absolute path in it as `<path>` (a scratch home
    or the tag's tree is in another place on each run)."""
    def scrub(value):
        if isinstance(value, str):
            return "<path>" if len(value) > 2 and value[1:3] in (":\\", ":/") else value
        if isinstance(value, (list, tuple)):
            return [scrub(each) for each in value]
        if isinstance(value, dict):
            return {key: scrub(each) for key, each in value.items()}
        return value
    text = json.dumps(scrub(case), sort_keys=True, ensure_ascii=True, default=repr)
    return "%s#%s" % (label, hashlib.sha256(text.encode("ascii")).hexdigest()[:12])


def held_where_named(test, label: str, case, reference, rust, equal: bool, message: str = "") -> str:
    """For a family that compares in its own way (`equal`, seat fixb): an equal case no entry names passes as it always
    did; any other goes through `held` under `case_digest(label, case)` - a difference no entry names is a DIFFER, as
    the family's plain failure was, and a named case is judged as every entry is."""
    global _LOADED
    if _LOADED is None:
        _LOADED = load()
    name = case_digest(label, case)
    family, method = test_name(test)
    if equal and entry_for(family, method, name, _LOADED) is None:
        TALLY["EQUAL"] += 1
        return "EQUAL"
    return held(test, name, reference, rust, message)


def stale(ran: set, entries=None) -> list[str]:
    """The entries whose test ran (`ran`: "family.Class.method" ids) and passed without reaching every case they name."""
    out = []
    for entry in entries if entries is not None else load():
        if "%s.%s" % (entry.get("family"), entry.get("test")) not in ran:
            continue
        missing = sorted(set(entry.get("cases") or {}) - REACHED.get(entry["id"], set()))
        if missing:
            out.append("STALE %s: its test ran but never reached %s" % (entry["id"], ", ".join(map(repr, missing))))
    return out


def report(results: dict) -> tuple[list[str], bool]:
    """run.py's summary from `results` (test id -> "pass" | "fail" | "skip"): the lines to print and whether the run
    holds (no DIFFER, no STALE). A passing test that reached an INTENDED case counts as INTENDED, every other passing
    test as EQUAL, a failing or erring one as DIFFER."""
    intended_tests = {test for test, _, _ in INTENDED_SEEN}
    counts = Counter()
    for test, outcome in results.items():
        if outcome == "fail":
            counts["DIFFER"] += 1
        elif outcome == "pass":
            counts["INTENDED" if test in intended_tests else "EQUAL"] += 1
    ran = set()
    for test, outcome in results.items():
        if outcome != "skip":
            parts = test.split(".")
            ran.add(".".join(parts[1:] if parts[0] == "rustdiff" else parts))
    stale_lines = stale(ran)
    lines = ["intended differences: tests %d EQUAL, %d INTENDED, %d DIFFER; cases through the rails %d EQUAL, %d INTENDED, "
             "%d DIFFER, %d STALE" % (counts["EQUAL"], counts["INTENDED"], counts["DIFFER"], TALLY["EQUAL"],
                                      TALLY["INTENDED"], TALLY["DIFFER"], TALLY["STALE"] + len(stale_lines))]
    for entry_id in sorted({entry for _, entry, _ in INTENDED_SEEN}):
        cases = sorted({case for _, entry, case in INTENDED_SEEN if entry == entry_id})
        lines.append("  INTENDED %s (%d case%s)" % (entry_id, len(cases), "" if len(cases) == 1 else "s"))
    lines.extend("  " + line for line in stale_lines)
    from rustdiff import nopy  # the entry nopy-not-installed-hint is also read where the sentence turns up in an answer
    lines[1:1] = nopy.report()
    return lines, not stale_lines and not counts["DIFFER"] and not TALLY["STALE"]
