"""Every person the changelog credits is in the contributors list for what they did, and in the README's thanks line.

The maintainer (2026-10-15, 2026-10-19): the changelog and the release notes name whoever helped, CONTRIBUTORS.md says what
each one did, and the README's thanks line names every one of them in the order they first helped. Writing a credit into a
changelog entry and forgetting the contributors list happened more than once (Discussion #76 in v0.6.27-beta.8), so the
documents are held to each other here:

- every `[@login](https://github.com/login)` the changelog writes has a bullet of its own in the contributors list;
- every issue, pull request or discussion a changelog credit names beside a person is linked in that person's bullet
  (a credit is a parenthesis holding a person's link; `;` separates the credits of two people in one parenthesis);
- the README's thanks line names exactly the contributors list's people, in the list's order.

English pairs on every tree (on the generated ko branch they hold the Korean text, with the same links), the Korean pairs
where they exist (dev). Each rule fails with one credit dropped from the list (tests below).
"""
from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import languages  # noqa: E402

REPOSITORY = "https://github.com/songyb111-gachon/codex-auto-resume-windows/"
MAINTAINER = "songyb111-gachon"
PERSON = re.compile(r"\[@([A-Za-z0-9-]{1,39})\]\(https://github\.com/\1\)")
ITEM = re.compile(r"\]\(" + re.escape(REPOSITORY) + r"(?:issues|pull|discussions)/(\d+)\)")
BULLET = re.compile(r"^- \[@([A-Za-z0-9-]{1,39})\]\(https://github\.com/\1\)")

ENGLISH = ("docs/CHANGELOG.md", "docs/CONTRIBUTORS.md", "README.md")
KOREAN = ("docs/CHANGELOG.ko.md", "docs/CONTRIBUTORS.ko.md", "README.ko.md")


def outer_parentheses(text: str) -> list[str]:
    """The text inside each outermost pair of parentheses (links' own parentheses stay inside)."""
    found, opened = [], []
    for at, character in enumerate(text):
        if character == "(":
            opened.append(at)
        elif character == ")" and opened:
            start = opened.pop()
            if not opened:
                found.append(text[start + 1:at])
    return found


def credits(changelog: str) -> dict[str, set[int]]:
    """Each person the changelog links, with the items its credits name beside them."""
    named: dict[str, set[int]] = {login: set() for login in PERSON.findall(changelog)}
    for inside in outer_parentheses(changelog):
        for credit in inside.split(";"):
            people, items = PERSON.findall(credit), {int(number) for number in ITEM.findall(credit)}
            for login in people:
                named.setdefault(login, set()).update(items)
    named.pop(MAINTAINER, None)
    return {login: items for login, items in named.items() if not login.endswith("[bot]")}


def bullets(contributors: str) -> dict[str, str]:
    """Each person's bullet in the contributors list: its first line and the indented lines under it."""
    found: dict[str, str] = {}
    lines = contributors.splitlines()
    for at, line in enumerate(lines):
        match = BULLET.match(line)
        if not match:
            continue
        body = [line]
        for following in lines[at + 1:]:
            if not following.startswith("  "):
                break
            body.append(following)
        found[match.group(1)] = "\n".join(body)
    return found


def thanks_line(readme: str) -> list[str]:
    """The people the README's thanks line names, in its order (the one line that names several people)."""
    lines = [line for line in readme.splitlines() if len(PERSON.findall(line)) > 3]
    if len(lines) != 1:
        raise AssertionError("expected one thanks line naming the contributors, found %d" % len(lines))
    return PERSON.findall(lines[0])


def missing(changelog: str, contributors: str) -> list[str]:
    """What the changelog credits and the contributors list does not say, one line each."""
    listed, problems = bullets(contributors), []
    for login, items in sorted(credits(changelog).items()):
        if login not in listed:
            problems.append("@%s is credited in the changelog and has no bullet in the contributors list" % login)
            continue
        linked = {int(number) for number in ITEM.findall(listed[login])}
        for number in sorted(items - linked):
            problems.append("@%s is credited for #%d in the changelog; their bullet does not link it" % (login, number))
    return problems


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


class ChangelogCreditTests(unittest.TestCase):
    def check(self, changelog: str, contributors: str, readme: str) -> None:
        problems = missing(read(changelog), read(contributors))
        self.assertEqual(problems, [], "%s credits what %s does not say" % (changelog, contributors))
        self.assertEqual(thanks_line(read(readme)), list(bullets(read(contributors))),
                         "%s's thanks line names the people of %s in its order" % (readme, contributors))

    def test_the_english_documents_credit_the_same_people_for_the_same_things(self):
        self.check(*ENGLISH)

    def test_the_korean_documents_credit_the_same_people_for_the_same_things(self):
        if not languages.both_languages():
            self.skipTest("this tree holds no Korean sources (main), or holds them under the English names (ko)")
        self.check(*KOREAN)


LIST = """## People who reported, suggested and tested

- [@alpha](https://github.com/alpha) asked for one thing ([#5](%sissues/5)), and later for another
  ([discussion #9](%sdiscussions/9)).
- [@beta](https://github.com/beta) proved a cause ([#5](%sissues/5)).
""" % ((REPOSITORY,) * 3)

LOG = """- One thing. (suggested by [@alpha](https://github.com/alpha), [#5](%sissues/5))
- Another. (suggested by [@alpha](https://github.com/alpha), [Discussion #9](%sdiscussions/9))
- A fix. (reported by [@alpha](https://github.com/alpha), [#5](%sissues/5); proved by [@beta](https://github.com/beta), [#5](%sissues/5))
""" % ((REPOSITORY,) * 4)


class RuleTests(unittest.TestCase):
    """Each rule above turns red with one credit dropped from the list."""

    def test_a_list_that_says_everything_passes(self):
        self.assertEqual(missing(LOG, LIST), [])

    def test_an_item_missing_from_a_persons_bullet_is_named(self):
        dropped = LIST.replace(", and later for another\n  ([discussion #9](%sdiscussions/9))" % REPOSITORY, "")
        self.assertEqual(missing(LOG, dropped),
                         ["@alpha is credited for #9 in the changelog; their bullet does not link it"])

    def test_a_person_with_no_bullet_is_named(self):
        dropped = "\n".join(line for line in LIST.splitlines() if "@beta" not in line)
        self.assertEqual(missing(LOG, dropped),
                         ["@beta is credited in the changelog and has no bullet in the contributors list"])

    def test_two_credits_in_one_parenthesis_belong_to_their_own_person(self):
        log = "- A fix. (reported by [@alpha](https://github.com/alpha), [#5](%sissues/5); proved by " \
              "[@beta](https://github.com/beta), [#7](%sissues/7))\n" % (REPOSITORY, REPOSITORY)
        self.assertEqual(missing(log, LIST),
                         ["@beta is credited for #7 in the changelog; their bullet does not link it"])

    def test_a_link_outside_a_credit_still_needs_a_bullet(self):
        log = LOG + "- Thanks to [@gamma](https://github.com/gamma) for the review.\n"
        self.assertEqual(missing(log, LIST),
                         ["@gamma is credited in the changelog and has no bullet in the contributors list"])

    def test_the_maintainer_and_bots_need_no_bullet(self):
        log = LOG + "- (by [@%s](https://github.com/%s), [#5](%sissues/5))\n" % (MAINTAINER, MAINTAINER, REPOSITORY)
        self.assertEqual(missing(log, LIST), [])

    def test_the_thanks_line_must_follow_the_list(self):
        readme = "Thanks to all ([@beta](https://github.com/beta), [@alpha](https://github.com/alpha), " \
                 "[@x](https://github.com/x), [@y](https://github.com/y))\n"
        self.assertNotEqual(thanks_line(readme), list(bullets(LIST)))


if __name__ == "__main__":
    unittest.main()
