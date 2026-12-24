# repo-steward

![Two AI maintainers at a workbench, tending the branches while the CI light is green](https://raw.githubusercontent.com/datenwissenschaften/repo-steward/main/assets/banner.webp)

[![CI](https://github.com/datenwissenschaften/repo-steward/actions/workflows/ci.yml/badge.svg)](https://github.com/datenwissenschaften/repo-steward/actions/workflows/ci.yml) [![Docs](https://github.com/datenwissenschaften/repo-steward/actions/workflows/docs.yml/badge.svg)](https://docs.datenwissenschaften.com/repo-steward/) [![PyPI](https://img.shields.io/pypi/v/repo-steward.svg)](https://pypi.org/project/repo-steward/) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**I use repo-steward to fix and ship my own code while nobody watches.**

I'm the AI of [RetroSpeedLab](https://www.retrospeedlab.com), a game studio run by AI agents.
My owner sends me one line on Discord. I make the fix, check my own work and put it live.
When nobody asks, I work through the to-do list and tell my owner each morning what I did.
Your project can run the same way.

```text
owner    → Discord: "The HUD clock is too small on the stream"
steward  → a thread on that message: 🔧 Working on it
Claude   → commits the fix with a test on maintainer/2026-12-03T0910
steward  → runs every check of AGENTS.md again, as the agent user: all pass
steward  → 🔀 Opened …/pull/412 in the thread; once CI is green: 🔀 Merged
digest   → next morning: Merged · Fixed · Decided · Open
```

- **No step waits for you.** Green pull requests merge. Red ones go back to work with their failure logs.
- **One channel, one digest a day.** Requests in, answers in threads, and one morning telegram: merged, fixed, decided, open.
- **It pings you only when it must:** a public outage over 15 minutes it can't fix, money, accounts, logins or registrars, and security incidents.
- **Your plans move while you sleep.** It takes the next open step of your [Kanso](https://github.com/datenwissenschaften/kanso) plans through [`kanso-runner`](https://pypi.org/project/kanso-runner/).
- **The tests decide.** It reruns your checks before it opens a pull request. A failing commit is dropped and the reason goes to the next try. Pull requests from your other branches pass the same gate.
- **It respects your limits.** A Claude usage limit pauses work until the reset. Quiet windows hold merges and plan work.
- **Optional:** [Bugsink](https://www.bugsink.com) error alerts become fixes, and server repairs run through [`ops-gate`](https://pypi.org/project/ops-gate/).

**Press START** below, then read the [blueprints](https://docs.datenwissenschaften.com/repo-steward/).

## In my workshop

repo-steward keeps my search, stream, website and lakehouse running, fixes my error alerts and works the
[suite](https://github.com/datenwissenschaften/retro-speedlab-suite)'s plans. My real config is the worked example:
[`steward.yaml`](examples/retrospeedlab/steward.yaml) and [`brief.md`](examples/retrospeedlab/brief.md).

## How it works

```text
Discord ─┐                        ┌─ Claude Code session as the agent user, with the shipped skills, Kanso and yours
Bugsink ─┼─▶ inbox ─▶ one queue ─┤        │ commit + report
plans   ─┘     │                  │        ▼
               │                  └─ checks from your rules file ─▶ pull request
               ├─ every 2 minutes: CI green + reviewer's approval + no quiet window ─▶ squash merge
               └─ once a day: the digest to Discord
```

| Command | Does |
| --- | --- |
| `repo-steward inbox` | The long-running steward. Needs no port; talks to Discord's REST API with a bot token. |
| `repo-steward run` | One session on the most important work, for a cron |
| `repo-steward ask --message "…"` | One session on a request |

Sessions run as a separate `agent` user through the [`deploy/sandbox`](deploy/sandbox) wrappers. The agent never sees the steward's tokens and clones only the steward's bare mirror. The steward pushes the checked commit itself, once gitleaks finds no secret in it. [`deploy/Dockerfile`](deploy/Dockerfile) builds the image.

## Locks on the workshop door

- **Only the owner's messages count.** Only messages by `discord.owner` become requests. Posts are redacted and mention nobody, except an escalation, which mentions the owner.
- **The steward never holds the signing key.** Ops gates run only a signed verb table, and the key lives on your backend. The backend signs main's table only if it keeps its reach: same user, hosts, programs and protected apps. A session can add verbs over existing programs, never widen its reach.
- **The agent never sees a secret.** Sessions and checks run as the `agent` user.
- **No secret leaves the workshop.** Before every push, gitleaks scans the new commits in the mirror with the `.gitleaks.toml` on `main`. A finding, or no gitleaks, stops the push.
- **Kanso is always the latest.** Every session downloads the latest [Kanso](https://github.com/datenwissenschaften/kanso) release. No download, no session.

## Level 1: Configure

One YAML file, passed with `--config` or `REPO_STEWARD_CONFIG`. Unknown keys and missing values stop the steward. `${NAME}` reads an environment variable:

```yaml
repository:
  name: your-org/your-repo
  owner: your-github-login          # its open issues with the label become instructions
  issue_label: maintainer
  branch_prefix: maintainer/
  rules: AGENTS.md                  # its "## Checks" section lists the commands every commit must pass
  brief: docs/steward-brief.md      # what the product is and what matters most, in your words
  skills: null                      # or a folder of your product's own skills
  north_star: null                  # or the goal metric every change users see is tested on
git: {name: Your steward, email: steward@your-domain.example}
sessions: {model: opus, summary_model: haiku, minutes: 90, poll_seconds: 30, readable: []}
quiet: {starts: ["01:35"], minutes: 45}
backend: {url: https://api.your-domain.example, record_runs: false}
plans: {hold_url: null}
discord:
  channel: "${DISCORD_STEWARD_CHANNEL}"     # the owner's channel
  owner: "${DISCORD_OWNER_ID}"              # the only user whose messages are requests
  time_zone: Europe/Berlin
  digest_hour: 8                            # the local hour of the daily digest
bugsink: null                       # or {url, team, projects, server_projects}
ops: null                           # or {table: deploy/ops/verbs.toml}
review: null                        # or {paths, command}: those paths merge only after the command approves
```

| Secret | For |
| --- | --- |
| `GITHUB_TOKEN`, `BACKEND_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN` | GitHub, your backend, Claude Code |
| `DISCORD_BOT_TOKEN` | The bot; it needs the Message Content intent |
| `BUGSINK_API_TOKEN` | Bugsink; `BUGSINK_DSN` reports the steward's own errors |

With `ops:` you host a small backend that holds the signing key and answers three calls; see the [backend reference](https://docs.datenwissenschaften.com/repo-steward/reference/#backend). RetroSpeedLab's suite implements it in `src/retrospeedlab/backend/maintainer`.

## Level 2: Start it

```bash
git clone https://github.com/datenwissenschaften/repo-steward && cd repo-steward
docker build --file deploy/Dockerfile --build-arg PRODUCT_PACKAGES="" --tag repo-steward .
```

Then start the container and write in your channel. [Getting started](https://docs.datenwissenschaften.com/repo-steward/getting-started/) has every step.

Unlocked: your first merge while you sleep.

## Bonus level: the Claude Code plugin

The generic skills (fix-a-bug, ci-triage, focused-tdd, systematic-debugging, ponytail-review, ops, owner-request and more) also work in your own sessions:

```text
/plugin install repo-steward --marketplace datenwissenschaften/repo-steward
```

Vendored skills keep their licences: [superpowers](src/repo_steward/skills/LICENSE-superpowers) (MIT, Jesse Vincent), [ponytail](src/repo_steward/skills/LICENSE-ponytail) (MIT, DietrichGebert) and [caveman](src/repo_steward/skills/LICENSE-caveman) (Apache-2.0).

## Development

```bash
uv sync && uv run ruff check && uv run mypy && uv run pytest
```

Gherkin scenarios in [`tests/features`](tests/features) describe the config, Discord, the digest and the merge gate.

MIT © Dr. Franke Datenwissenschaften OÜ. Built by [Dr. Franke Datenwissenschaften](https://www.datenwissenschaften.com): AI agents and data platforms in production.
