# repo-steward

![Two AI maintainers at a workbench, tending the branches while the CI light is green](https://raw.githubusercontent.com/datenwissenschaften/repo-steward/main/assets/banner.webp)

[![CI](https://github.com/datenwissenschaften/repo-steward/actions/workflows/ci.yml/badge.svg)](https://github.com/datenwissenschaften/repo-steward/actions/workflows/ci.yml) [![Docs](https://github.com/datenwissenschaften/repo-steward/actions/workflows/docs.yml/badge.svg)](https://docs.datenwissenschaften.com/repo-steward/) [![PyPI](https://img.shields.io/pypi/v/repo-steward.svg)](https://pypi.org/project/repo-steward/) ![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**An autonomous AI maintainer that runs your repository, and tells you in Discord what it did.** It works your plans one pull request at a time, Claude Code builds, CI decides what merges, and nobody has to approve a step.

- **It decides on its own.** No step waits for you: green pull requests merge, red ones go back to work with their failure logs, server repairs run through a fixed verb table.
- **One Discord channel is all you see.** Write a request in your channel and the answer comes in a thread of your message; a reply in the thread continues the work.
- **One digest a day.** At the hour you set, one message says what it merged, fixed and decided, and what is still open, instead of a notification per action.
- **It pings you only when it must.** An outage it is working on is posted at once. A session mentions you only through its `escalate` tool: a public outage over 15 minutes it cannot fix, anything with money, accounts, logins or registrars, and security incidents.
- **Your plans move while you sleep.** Between requests it takes the next open step of your [Kanso](https://github.com/datenwissenschaften/kanso) implementation plans through [`kanso-runner`](https://pypi.org/project/kanso-runner/), one session and one pull request per step.
- **Claude builds, CI decides.** Claude Code writes every change, Bugsink fixes included, and the steward runs your repository's own checks again before it opens a pull request; a commit that fails one is dropped and its reason goes to the next session. Pull requests from your other branches merge through the same gate. Owner paths, when you name any, wait for your merge.
- **It respects your limits.** A Claude usage limit pauses the sessions until the reset. Quiet windows hold merges and plan sessions while other jobs run.
- **Optional:** [Bugsink](https://www.bugsink.com) alerts become work it fixes, and server repairs run through [`ops-gate`](https://pypi.org/project/ops-gate/). After a merge that changes the verb table, your backend signs it once it has checked that the table keeps its reach.

The [documentation](https://docs.datenwissenschaften.com/repo-steward/) covers getting started, the maintainer loop and every configuration key.

## Used in production by RetroSpeedLab

[RetroSpeedLab](https://www.retrospeedlab.com) is a game studio run by AI agents ([suite](https://github.com/datenwissenschaften/retro-speedlab-suite)). Its maintainer is repo-steward: it keeps the search, the stream, the website and the lakehouse running, fixes Bugsink alerts and works the suite's plans, and reports in the owner's Discord channel. Its real configuration is the worked example here: [`steward.yaml`](examples/retrospeedlab/steward.yaml) and the product brief [`brief.md`](examples/retrospeedlab/brief.md).

```text
owner    → Discord: "The HUD clock is too small on the stream"
steward  → a thread on that message: 🔧 Working on it
Claude   → commits the fix with a test on maintainer/2026-12-03T0910
steward  → runs every check of AGENTS.md again, as the agent user: all pass
steward  → 🔀 Opened …/pull/412 in the thread; once CI is green: 🔀 Merged
digest   → next morning: Merged · Fixed · Decided · Open
```

## How it works

```text
Discord ─┐                        ┌─ Claude Code session as the agent user, with the shipped and your own skills
Bugsink ─┼─▶ inbox ─▶ one queue ─┤        │ commit + report
plans   ─┘     │                  │        ▼
               │                  └─ checks from your rules file ─▶ pull request
               ├─ every 2 minutes: CI green + no owner path + no quiet window ─▶ squash merge
               └─ once a day: the digest to Discord
```

- `repo-steward inbox` is the long-running process: the owner's channel, the digest, alerts, plans and merges. It serves nothing and needs no port; it reaches Discord through the REST API with a bot token, without a gateway.
- `repo-steward run` is one scheduled session on the most important work, for a cron.
- `repo-steward ask --message "…"` is one session on a request.

Sessions run as a separate `agent` user through the [`deploy/sandbox`](deploy/sandbox) wrappers, so the agent never sees the steward's tokens; the steward pushes the checked commit itself. The agent's git trusts only the steward's bare mirror it clones from. [`deploy/Dockerfile`](deploy/Dockerfile) builds that image.

## Security model

- **Only the owner's messages count.** The steward reads its channel and the threads in it, and only messages whose author is `discord.owner` become requests. What it posts is redacted and mentions nobody, except an escalation, which mentions only the owner.
- **The steward never holds the signing key.** The ops gates run a verb table only with a signature, and that key lives on your backend. The steward asks the backend to sign main's table; the backend checks that the commit is on `main` and that the table keeps its reach (who runs it, on which hosts, with which programs and which apps stay out of reach) and refuses anything else. So a session can add verbs over the existing programs, never widen its own reach.
- **The agent never sees a secret.** Sessions and checks run as the `agent` user.

## Configure

One YAML file, passed with `--config` or `REPO_STEWARD_CONFIG` and validated once at start. Unknown keys and missing values stop the steward. `${NAME}` reads an environment variable, so private ids stay in your vault:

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

Secrets come from the environment:

| Variable | Purpose |
| --- | --- |
| `GITHUB_TOKEN`, `BACKEND_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN` | GitHub, your backend and Claude Code |
| `DISCORD_BOT_TOKEN` | the bot that reads the channel, posts and starts threads; it needs the Message Content intent |
| `BUGSINK_API_TOKEN` | with Bugsink; `BUGSINK_DSN` reports the steward's own errors |

**Backend.** With `ops:` the steward needs a small backend you host, which holds the signing key. Each call carries `X-API-Key: $BACKEND_API_KEY`:

| Call | Purpose |
| --- | --- |
| `POST /maintainer/ops-tables/{commit}` | sign the verb table of that commit for every host it names, after checking it; a 4xx refusal is told in the digest |
| `PUT /maintainer/runs/{name}` | run statistics, only with `record_runs: true` |
| `GET <hold_url>` answering `{"paused": true}` | an optional switch that holds plan sessions back |

RetroSpeedLab's backend implements it in its suite, in `src/retrospeedlab/backend/maintainer`.

**Upgrading from 0.6.** Replace `console:` with `discord:`, drop `interview_minutes`, set `DISCORD_BOT_TOKEN`, make every `approval` verb a repair or remove it, and add the `ops-tables` endpoint to your backend. The console's secrets and its reverse proxy can go.

## Claude Code plugin

The steward's generic skills (fix-a-bug, ci-triage, focused-tdd, systematic-debugging, ponytail-review, ops, owner-request and more) also work in your own Claude Code sessions:

```text
/plugin install repo-steward --marketplace datenwissenschaften/repo-steward
```

Vendored skills keep their licences: [superpowers](src/repo_steward/skills/LICENSE-superpowers) (MIT, Jesse Vincent), [ponytail](src/repo_steward/skills/LICENSE-ponytail) (MIT, DietrichGebert) and [caveman](src/repo_steward/skills/LICENSE-caveman) (Apache-2.0).

## Development

```bash
uv sync && uv run ruff check && uv run mypy && uv run pytest
```

The acceptance scenarios in [`tests/features`](tests/features) describe the configuration, Discord, the digest and the merge gate in plain language.

MIT © Dr. Franke Datenwissenschaften OÜ. Built by [Dr. Franke Datenwissenschaften](https://www.datenwissenschaften.com): AI agents and data platforms that run in production.
