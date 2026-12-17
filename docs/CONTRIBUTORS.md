# Contributors

This project was created by one human maintainer working with two AI development tools. The split below
is recorded honestly: the AI assistance was substantial, and it is not hidden.

## songyb111-gachon

Project creator and maintainer. Copyright holder.

- Project conception and goal definition
- Requirements definition
- Safety constraints (local-only, read-only, exact-thread, fail-closed, and the explicit list of
  techniques that are out of scope)
- Architecture direction
- Provided and validated the real Windows / ChatGPT / Codex environment
- Testing and verification decisions
- Final approval
- Release and maintenance

## OpenAI Codex

*AI-assisted development contribution.*

- Initial investigation of the Windows ChatGPT/Codex desktop app architecture
- Codex protocol and local-state investigation
- Exact-thread queue proof of concept
- loaded / notLoaded behaviour verification, including the measurement that established the project's
  central limitation
- `usageLimitExceeded` and reset-timestamp investigation
- Initial implementation of the detector, durable store, Windows adapter, and first scheduler

## Anthropic Claude Code

*AI-assisted development contribution.*

- Inherited and reviewed the Codex prototype
- Completed the watcher loop, CLI, Windows integration, and persistence
- Expanded the automated test suite
- Fixed correctness bugs, including two that made the inherited prototype non-functional end to end
- Security review and adversarial audit (three rounds, plus mutation testing, a crash-window matrix, and
  a cross-process race test)
- Public release preparation
- The v0.6.x development, maintenance and releases: the Dashboard, the two editions, the installer and the
  releases themselves, as [CHANGELOG.md](CHANGELOG.md) tells release by release

## People who reported, suggested and tested

Everyone below is a person outside the project who helped it, in the order they first did.

- [@cervinho](https://github.com/cervinho) asked for the computer to shut down or sleep once every recovery has
  finished ([discussion #22](https://github.com/songyb111-gachon/codex-auto-resume-windows/discussions/22)), and later for the
  same once tasks they picked have finished, which v0.6.20 brought to the advanced edition
  ([discussion #57](https://github.com/songyb111-gachon/codex-auto-resume-windows/discussions/57)). They then found their
  antivirus blocking PowerShell when the app raised notifications, which led to the app no longer handing PowerShell encoded
  command lines ([#65](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/65)), and came back to confirm the
  fix on v0.6.25, with the power action tried end to end. They later suggested History as one timeline with sorting and filters, a line telling when each
  scheduled feature last ran, and a button that opens the log at that feature's lines
  ([discussion #76](https://github.com/songyb111-gachon/codex-auto-resume-windows/discussions/76)).
- [@barkshah2002-pixel](https://github.com/barkshah2002-pixel) reported a usage-limit interruption that was not
  detected ([#27](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/27)) and suggested logging every failed turn the watcher does not take up, with why.
- [@ZionZhang42](https://github.com/ZionZhang42) proved the cause of that missed detection ([#27](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/27)).
- [@aca22jy](https://github.com/aca22jy) reported a missed detection on a desktop conversation ([#27](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/27)) and then a conversation whose turns Codex
  records under another id ([#30](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/30)).
- [@Hunweibyn](https://github.com/Hunweibyn) suggested watching the usage limit ahead of time, with a safe pause
  and resume ([#29](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/29)).
- [@TheEleage](https://github.com/TheEleage) reviewed the Russian labels in their fork; the Russian *Retry now* button and the two
  strings that quote it follow their wording.
- [@Zephreo](https://github.com/Zephreo) suggested resuming a goal that was running ([#36](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/36)).
- [@Kdevaulo](https://github.com/Kdevaulo) reported a terminal conversation continued in the Codex Desktop that
  was left out of recovery ([#37](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/37)) and an update status that misled when GitHub could not be reached ([#41](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/41)),
  and sent the fix that resumes a goal after a usage-limit reset ([#49](https://github.com/songyb111-gachon/codex-auto-resume-windows/pull/49)) and the one that
  sends a continuation to Codex's managed daemon where one runs and says in fixed words what a queue answer without a receipt was
  ([#53](https://github.com/songyb111-gachon/codex-auto-resume-windows/pull/53)). They also reported a goal left paused after a
  usage-limit reset once goal continuation reached its ceiling for one conversation, and suggested the fix: a reset the
  watcher verified no longer counts toward that ceiling ([#59](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/59)). They then sent the fix that lets the installer find the Microsoft Store Codex engine when its bin folder
  is absent ([#69](https://github.com/songyb111-gachon/codex-auto-resume-windows/pull/69)), and proposed keeping native goal continuation working across Codex engine updates, with a
  review of the measurement and compatibility code that led to measuring M2b again on the newer engine
  ([#70](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/70)). They also reported that a native goal still making progress stopped at the chain's cap after
  repeated usage-limit resets ([#73](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/73)).
- [@weng-wen-jun](https://github.com/weng-wen-jun) asked for a manual rescan that reconciles obsolete
  pending recoveries ([#39](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/39)), then proposed the Pending and editor work for queued messages and the
  usage check behind Retry now and Rescan, and the searchable conversation picker that became Find a conversation, and
  the follow-up that became pictures beside the words of a queued message, the steer send mode and the follow-through view in History
  ([#50](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/50)), and confirmed the app-server pairing fix end to end on a later Codex
  app, with the note that led the guide to send people on older versions to an update first
  ([#67](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/67)).
- [@kano0222](https://github.com/kano0222) reported that a conversation an agent made was never recovered, even when the
  person went on using it from the input box, and traced it to the exact rule in the code ([#54](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/54)).
- [@CuuuuteBrainGoo](https://github.com/CuuuuteBrainGoo) reported that opening the Dashboard from the notification area opened another
  window each time ([#55](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/55)).
- [@Chen017](https://github.com/Chen017) reported that every recovery waited when the Codex app ran its engine from its own package instead of the
  usual folder, with the engine path read out of the code and the diagnostics attached ([#58](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/58)).
- [@Amin-Tgz](https://github.com/Amin-Tgz) sent Persian: the catalogs of both editions, Persian among the right-to-left
  languages on every surface, and the language lists and counts in the documents ([#63](https://github.com/songyb111-gachon/codex-auto-resume-windows/pull/63)).
- [@7Magicbunny](https://github.com/7Magicbunny) reported that a conversation forked from a `codex exec` run into the Codex Desktop was left out of recovery,
  with the shape of its records and a fix they had checked themselves ([#66](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/66)).
- [@a115599663322](https://github.com/a115599663322) reported that every recovery waited when the Codex app started its server under one of its
  own helper processes, with the cause read out of the code and a patch ([#67](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/67)).
- [@harshespop](https://github.com/harshespop) reported the same wait at a usage-limit reset on a version before that fix, with the process tree, the watcher's
  timeline and the rule read out of the code ([#68](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/68)).
- [@godadom](https://github.com/godadom) reported that starting the 5-hour window early stopped working after the watcher had recovered a
  conversation, and traced it to the database waiting on its own lock ([#72](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/72)).
- [@umeyir061](https://github.com/umeyir061) reported, with a screenshot, that two saved Codex accounts could show the same
  shortened e-mail address on the saved-accounts list, so the rows could not be told apart, and then asked for the switch that shows
  whole addresses on *Switch the Codex account* too ([#74](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/74)).
- [@wwwcome2026](https://github.com/wwwcome2026) reported that a Codex app Windows had moved to another drive was never recognized,
  traced it to the exact path checks and proposed a fix ([#75](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/75)).

## A note on the AI contributors

**OpenAI Codex and Anthropic Claude Code are AI development tools, not human contributors or GitHub
accounts.**

They are credited here because they did meaningful design and implementation work, and because readers
of the source deserve to know how it was produced. They are deliberately **not**:

- given GitHub accounts, profiles, or contributor avatars,
- named as copyright holders,
- given an e-mail address of their own invention.

The commits that were written with Claude carry a `Co-Authored-By` trailer that names the Claude model that wrote
them, with Anthropic's own `noreply@anthropic.com` address. People, the maintainer and everyone who reported or
suggested something, are credited by their GitHub login.

Copyright is held by the human maintainer. Responsibility for the code, including its safety properties,
rests with the maintainer, not with the tools.

See [docs/DEVELOPMENT.md](DEVELOPMENT.md) for the phase-by-phase history.
