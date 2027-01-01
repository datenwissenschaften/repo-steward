# Changelog

All notable changes to repo-steward are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.12.2] - 2027-01-01

### Fixed

- A plan's pull request that conflicts with main no longer holds the plan runner forever. CI never runs on it and nobody else resolves it, so the steward closes it, deletes its branch and works the step again from the current main; the conflict counts as one failure of the step. Until now every plan waited on it, and a paused plan never got its retry after a day.
- The digest names the plan step at work by its bold title, such as "📋 suite: 2. Equivalence classes in the tests", instead of cutting its first sentence after 60 characters.

## [0.12.1] - 2026-12-24

### Changed

- The digest says in plain words what changed for players and users, or what the owner must do, such as "#221 the homepage is now a game title screen": no commit hashes, HTTP codes, internal names or table jargon. Markdown links and pull request numbers stay.
- An escalation is one line in plain words, the kind, what happened and the owner's one step, with a link only when the owner must click it, such as "💳 Money or account: the article token runs out on 26 Dec. Renew it here: <link>". It never asks the owner to bypass a branch rule or other protection.

## [0.12.0] - 2026-12-24

### Added

- Every session gets the latest Kanso release, downloaded fresh from GitHub next to the shipped skills. If the download fails, the session doesn't start.
- The steward scans the new commits with gitleaks before every push, in its mirror and with the `.gitleaks.toml` on `main`. A finding, or no gitleaks on the image, stops the push.

## [0.11.2] - 2026-12-24

### Fixed

- The plugin manifest carries the package version.
- The README and the docs match the code: guarded paths merge once the reviewer approves, the backend's 503 on a reach change, and the RetroSpeedLab example config and brief.

### Changed

- The RetroSpeedLab example (`steward.yaml`, `brief.md`) and the docs match the suite's current setup: no quiet window, the new north star and brief, the owner's Sign button for a wider ops table, and the merge gate's reviewer in place of the old owner paths.

## [0.11.1] - 2026-12-24

### Changed

- The README and the docs speak in the RetroSpeedLab AI's voice: shorter, plainer, with a game and steampunk lab flavour.

## [0.11.0] - 2026-12-23

### Added

- `repository.north_star` (or `null`): the product's goal metric. Sessions put changes users see behind a variant measured on it wherever possible and name the test in their report. A config without the key stops the steward; write `north_star: null` to leave it out.

## [0.10.1] - 2026-12-23

### Fixed

- A message someone pinned stays: the steward reads a message before it deletes it, and keeps it, and an outage's thread with it, once it is pinned.

## [0.10.0] - 2026-12-23

### Added

- The steward deletes its own Discord messages once they are done: an outage and its thread once Bugsink resolves the issue (unless the owner wrote in the thread), an escalation with the thread of its request, the mention of a held pull request once it merges, closes or gets a new head, the last digest when the next one posts, and an answer to a command once it is a day old. It never deletes the owner's messages, and a message already gone is fine. The bot needs Manage Threads in the channel.

### Changed

- `escalate(kind, what, step)` replaces `escalate(kind, text)`: the mention is the kind with what happened, then the one step only the owner can take.
- The mention of a held pull request is a headline with its link, its title, the paths and the one step, instead of one long line with Codex's whole answer, which stays on the pull request. Its held head is kept in `held.json`, so a restart does not mention the owner again.

## [0.9.1] - 2026-12-23

### Security

- A traceback in the steward's log no longer shows the local values of its frames, which could hold a token, and only the steward's user reads its log folder; before, a session could read a token an old traceback had logged.

## [0.9.0] - 2026-12-23

### Changed

- `review` (or `null`), with `paths` and `command`, replaces `repository.owner_paths`: a green pull request that touches one of the paths merges only after the reviewer, for example `codex exec`, approves its diff. The verdict goes on the pull request and in its thread or the digest. An objection to the steward's own pull request closes it and queues its thread again with the objection; when the thread's next pull request draws an objection too, when it is another session's, or when the reviewer cannot run, it waits for the owner's merge and the owner is mentioned once as a security escalation. A config that still has `owner_paths` stops the steward.

## [0.8.1] - 2026-12-23

### Fixed

- A green pull request that changes one of the `owner_paths` mentions the owner once per head, as a security escalation with its link and the paths, whether or not it has a thread; before, only its thread heard of it, and a pull request without a thread only reached the log.

## [0.8.0] - 2026-12-23

### Changed

- `bugsink.projects`, required: prefixes of the short ids of the steward's own projects. The steward polls, lists and resolves only their issues, and its Bugsink tools (`projects`, `issues`, `stacktrace`, `resolve`, `resolve_fixed`, `create_project`) refuse every other project of the team; a thread of such an issue from before goes without a digest line. A config without it stops the steward.

## [0.7.2] - 2026-12-23

### Changed

- The digest is one Discord embed with a field per section instead of a wall of text, and the `sessions.summary_model` words its facts shorter. A wording that drops a line, a section or a link, or no answer at all, leaves the facts as they are.
- Each request and Bugsink issue is one line in the digest, with its newest outcome and its short id instead of its full title; tool steps and comments relayed from Bugsink are left out. A merged pull request is a link by its number with its title, without the commit type. Open alerts share one line, and so do the plans paused after a failed step.
- A digest too long for one embed goes on in the next, every field under its section's name.
- A digest file of 0.7.1 keeps the day it last posted, so the digest is not posted twice that day; its lines are dropped.

## [0.7.1] - 2026-12-22

### Added

- The session tool `resolve(issue, reason)` resolves a Bugsink issue that needs no code change, because its cause is gone, a merged change already fixes it or it is an intended state, and posts the reason on the issue. Such issues no longer wait for the owner.

### Fixed

- An issue summary stopped by the end of a session, which stops every agent process, gives the plain summary instead of crashing the poll.

## [0.7.0] - 2026-12-22

### Removed

- The web console is gone, and with it the web page, the Discord sign-in, Web Push, the producer API, shortcuts, interviews and the Approve, Deny and Enable buttons. `console:` in the config, `interview_minutes`, and the secrets `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `CONSOLE_SESSION_SECRET`, `CONSOLE_API_KEY` and `VAPID_PRIVATE_KEY` are no longer read; a config that still has `console:` stops the steward. The steward needs no port.
- Ops proposals: a session no longer proposes a step for the owner to approve. A verb table that still has verbs of the `approval` class stops the steward; make them repairs or remove them.
- The backend calls `POST /maintainer/ops-proposals`, `GET /maintainer/ops-proposals/{id}/approval` and the decision page `GET /maintainer/decisions/{component}`.

### Added

- Discord is the owner's only surface: one channel, through Discord's REST API with a bot token (`DISCORD_BOT_TOKEN`) and no gateway. The owner's messages there become requests and are answered in a thread of the message; a reply in the thread continues the work. `pause plans`, `resume plans` and `work on <plan>` are answered at once.
- One digest a day at `discord.digest_hour` in `discord.time_zone`: what the steward merged, fixed and decided since the last one, and what is still open. It replaces the cards of every other action.
- An outage, an alert of a Bugsink server project, is posted at once, with a thread for its work.
- The session tool `escalate(kind, text)` with `kind` one of `outage`, `money_or_account` and `security`, the only message that mentions the owner.
- After a merge the steward asks the backend to sign main's ops table, `POST /maintainer/ops-tables/{commit}` with the backend key, when a gate does not run it yet. The backend decides whether the table may be signed; a refusal and each enabling appear in the digest.

### Upgrading from 0.6

Replace `console:` with `discord: {channel, owner, time_zone, digest_hour}`, drop `interview_minutes`, set `DISCORD_BOT_TOKEN` (the bot needs to read, send and start threads in the channel, and the Message Content intent), and give the backend the `ops-tables` endpoint. The steward keeps `inbox.json`; its 0.6 threads have no Discord thread and only reach the digest. `proposals/` and `enablings.json` in the workspace are no longer read.

## [0.6.1] - 2026-12-22

### Changed

- `repository.owner_paths` may be empty: `owner_paths: []` lets the steward merge every green pull request, CI and deployment changes included. The key stays required.

## [0.6.0] - 2026-12-21

### Added

- The merge gate merges every green pull request from a branch of the repository, not only the steward's own; for example one a local Claude session opened. Pull requests from forks are never merged, and owner paths and quiet windows apply as before. When such a pull request is red or conflicts with `main`, the console's notices say so once; the steward never closes it.

### Fixed

- A pull request of the steward's that conflicts with `main` no longer waits forever. GitHub runs no CI for it, which read as "CI running". It is now closed and its thread queued again to start from the current `main`, like a red one.
- A merge that GitHub refuses is logged instead of passing silently.

## [0.5.1] - 2026-12-14

### Fixed

- A thread that links a pull request whose repository or pull request is gone from GitHub (HTTP 404 or 410) no longer stops every poll: the pull request counts as closed. Every other GitHub error still raises.

## [0.5.0] - 2026-12-05

### Removed

- The Codex review is gone, and with it `codex-as-agent`, the Codex CLI in the image, the review prompt and schema, and the parsing of Codex's usage limits. Claude builds and CI decides: a commit that passes the repository's checks becomes a pull request, and the steward squash-merges it once its CI is green, with no approval in its body. Pull requests opened by 0.4 merge the same way. A ChatGPT sign-in is no longer needed.

### Added

- A paused plan is tried again by itself a day after it paused, and its message goes at that moment; when it fails twice again, it pauses again with a new message.
- A paused plan's message goes as soon as the plan has no open step left, its file is gone, or the owner says `work on <name>`.

### Changed

- The inbox keeps each paused plan with its message and the time it paused. An inbox saved by 0.4 loads as it is: its paused plans keep their messages and count as paused since the upgrade.

## [0.4.0] - 2026-12-05

### Added

- Interviews: a running session can ask the owner one to four questions in its thread, each with two to four options and its recommendation first, plus an answer in the owner's own words. The question is pushed, the answers go back to the same run at once, and after `sessions.interview_minutes` the session goes on with its recommendation and says so. Sessions are told to interview only for real product decisions.
- A style guide for everything the console shows, `prompts/CONSOLE.md`: the first line says what it is and what the owner must do in about twelve words, one short line of why, the rest behind *More*. Sessions, summaries and thread notes follow it.
- Theme hooks: `console.theme.heading_font`, a WOFF2 file next to the config that the steward serves itself, and `console.theme.scanlines` for a faint CRT look.
- `console.time_zone`: times read as *2 h ago*, *yesterday 21:40* or *Tue 08:15* in the owner's zone.

### Changed

- The console is one conversation: what needs the owner first, then what is in work, then what is done (folded), with the input at the bottom. A thread opens as a chat of its own with the reply input at the bottom; on a wide screen the open threads are listed on the left.
- A message shows at most two buttons; the rest go into its *⋯* menu. *Approve* and *Deny* always stay in sight.
- Raw addresses read as chips (*PR #41*), a Bugsink alert is titled with what happened and its id follows in small text, and a long text is summarised with the whole of it behind *More* instead of cut with an ellipsis.
- Plan news arrives as messages, such as *⏸️ python-web paused: a step failed twice. Retry?*; the Plans box is gone, and *Pause plans* sits in the input's menu.
- Shortcuts show as chips above the input, and none show for `shortcuts: []`.
- `sessions.interview_minutes` and `console.time_zone` are required.
- The security policy supports the 0.4.x line.

### Fixed

- A proposal decided while the console listed the proposals no longer fails the listing.

## [0.3.0] - 2026-12-04

### Added

- Shortcuts in the console: `console.shortcuts` puts buttons under the New request box. A form shortcut opens its fields inline (text, long text or a choice) and sends its filled-in `request` template as a new thread; a report shortcut fetches a URL with a bearer key from the environment variable `key_env` and shows the JSON as a card titled with the report's day, its numbers with their 7-day average and a green, red or grey change (– for a missing value, the arrow alone for a change without a percentage), or its tables a line per row. A failed fetch shows its reason on the card.

### Changed

- `console.shortcuts` is required; write `shortcuts: []` for none.
- The security policy supports the 0.3.x line.

## [0.2.1] - 2026-12-04

### Added

- A documentation site at [docs.datenwissenschaften.com/repo-steward](https://docs.datenwissenschaften.com/repo-steward/): getting started, the maintainer loop, the console, the producer API, every configuration key and the RetroSpeedLab case study.

### Changed

- Claude builds, Codex reviews: a Bugsink alert is fixed in a Claude Code session with the Bugsink tools, its request names the issue and holds the stack trace of its newest event, and Codex reviews the commit like every other. The pull request still names the issue.
- The merge gate counts only Codex's approval of the head commit.
- The package and its Claude Code plugin name Dr. Franke Datenwissenschaften OÜ as their author, the holder the license names.
- The security policy supports the 0.2.x line.

### Removed

- Codex as a builder: the Codex coding session and Claude's review of Codex's commits.

## [0.2.0] - 2026-12-03

### Added

- The owner's console: `repo-steward inbox` serves an installable web app (PWA) on its own vhost, set by `console.url`. Requests, threads with their notes, *Work on it* / *Done, check again* / *Dismiss*, plan and pull request results, Bugsink alert cards, ops approvals and enabling cards all live there.
- Every screen is A2UI protocol v1.0 with the basic catalog, built with `a2ui-core` 0.8.0, streamed over Server-Sent Events and rendered by the official Lit renderer, `@a2ui/lit` and `@a2ui/web_core` 0.17.0.
- Sign-in with Discord OAuth2 (authorization code with PKCE, scope `identify`); only the configured owner gets a session.
- Web Push to the owner's phone when a request is answered, an approval waits or something fails.
- A producer API: other services put A2UI cards into the console with `CONSOLE_API_KEY` and take the owner's actions back.
- An optional `console.theme`; the package's look is neutral.
- A changelog, a security policy and a contributing guide.

### Changed

- Approve and Deny open the backend's decision page, `GET /maintainer/decisions/{component}`, which signs the owner in itself before it signs; the steward then fetches the signature. `/maintainer/actions` is no longer used.
- New secrets: `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `CONSOLE_SESSION_SECRET`, `VAPID_PRIVATE_KEY` and `CONSOLE_API_KEY`. The state starts fresh in `inbox.json`.
- CI lints, tests and builds the console; the wheel and the image carry it.

### Removed

- The Discord inbox: the channel, the bot token, threads and the Components v2 cards. The config's `discord:` section is replaced by `console:`.

### Security

- The image no longer turns off git's ownership check for every repository (`safe.directory '*'`). The agent trusts only the steward's bare mirror, in its own git config, so a `.git/config` the agent writes can never run as the steward's user.
- The approver's signing key stays on the backend: the console's approvals go through the backend's own sign-in, so the agent's harness cannot approve its own commands.
- The console's session cookie is `Secure`, `HttpOnly` and `SameSite=Strict`; actions need a CSRF token and the console's `Origin`; a strict Content-Security-Policy covers every page.

## [0.1.0] - 2026-12-03

### Added

- The maintainer as a package, configured by one validated YAML file with `${NAME}` references to the environment.
- `repo-steward inbox`: Discord requests, threads and cards, Bugsink alerts and the open steps of Kanso implementation plans through kanso-runner, in one queue.
- `repo-steward run` for a scheduled session and `repo-steward ask` for one request.
- Cross-review: Codex reviews Claude's commits and Claude reviews Codex's alert fixes; the rules file's checks run again before the review.
- The merge gate: a green CI, an approval of the exact head commit, no quiet window and no owner path.
- Usage-limit pauses, quiet windows and server repairs through ops-gate with signed approvals.
- The generic skills as a Claude Code plugin.
- A container image whose sessions run as a separate `agent` user.
- RetroSpeedLab's configuration and product brief as the worked example.
- CI with ruff, mypy, pytest and gitleaks, and PyPI trusted publishing on GitHub releases.

[Unreleased]: https://github.com/datenwissenschaften/repo-steward/compare/v0.7.2...HEAD
[0.7.2]: https://github.com/datenwissenschaften/repo-steward/compare/v0.7.1...v0.7.2
[0.7.1]: https://github.com/datenwissenschaften/repo-steward/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/datenwissenschaften/repo-steward/compare/v0.6.1...v0.7.0
[0.6.1]: https://github.com/datenwissenschaften/repo-steward/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/datenwissenschaften/repo-steward/compare/v0.5.1...v0.6.0
[0.5.1]: https://github.com/datenwissenschaften/repo-steward/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/datenwissenschaften/repo-steward/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/datenwissenschaften/repo-steward/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/datenwissenschaften/repo-steward/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/datenwissenschaften/repo-steward/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/datenwissenschaften/repo-steward/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/datenwissenschaften/repo-steward/releases/tag/v0.1.0
