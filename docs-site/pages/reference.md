# Configuration reference

Every dial on the machine. Nothing has a default.

## Commands

| Command | What it does |
| --- | --- |
| `repo-steward inbox` | The steward: channel, digest, alerts, plans, sessions and merges |
| `repo-steward run` | One session on the most important work, for a cron; a usage limit skips it |
| `repo-steward ask --message "…"` | One session on a request |

Each takes `--config <file>` or reads `REPO_STEWARD_CONFIG`.

## The config file

One YAML file, validated at start. Every key is required; there are no defaults and unknown keys are refused. Write a section marked *or `null`* as `null` to turn it off. `${NAME}` in a string is replaced with the environment variable `NAME`; an unset name stops the steward.

### `repository`

| Key | Type | Meaning |
| --- | --- | --- |
| `name` | `owner/repo` | The GitHub repository the steward maintains |
| `owner` | string | A GitHub login whose open issues with `issue_label` become instructions every session reads first |
| `issue_label` | string | The label on those issues, e.g. `maintainer` |
| `branch_prefix` | string ending in `/` | Prefix of the steward's branches, e.g. `maintainer/`. The merge gate also merges green pull requests from other repository branches, never from forks |
| `rules` | path | The rules file on `main`, usually `AGENTS.md`. Its `## Checks` section lists, in backticks, every command a commit must pass |
| `brief` | path | The product brief: what the product is, its signals, what matters most |
| `skills` | path or `null` | A folder of your product's own skills, installed next to the shipped ones |
| `north_star` | string or `null` | The goal metric, e.g. `game plays per week`. Sessions put user-visible changes behind a variant measured on it where possible and name the test in their report |

### `git`

| Key | Type | Meaning |
| --- | --- | --- |
| `name` | string | Author and committer name of the steward's commits |
| `email` | string | Their email |

### `sessions`

| Key | Type | Meaning |
| --- | --- | --- |
| `model` | string | The sessions' Claude model, e.g. `opus` |
| `summary_model` | string | Summarises Bugsink issues and words the digest, e.g. `haiku` |
| `minutes` | integer > 0 | Time limit of one session |
| `poll_seconds` | integer > 0 | Wait between two rounds of polls |
| `readable` | list of paths | Extra container folders sessions may read, e.g. mounted logs; `[]` for none |

### `quiet`

| Key | Type | Meaning |
| --- | --- | --- |
| `starts` | list of quoted times | Daily window starts in UTC, e.g. `["01:35"]`; `[]` for none. Quote them: YAML reads an unquoted `1:35` as a number |
| `minutes` | integer ≥ 0 | Length of each window. No merge or plan session starts inside one |

### `backend`

| Key | Type | Meaning |
| --- | --- | --- |
| `url` | URL | Your backend, which holds the ops-table signing key (see [Backend](#backend)) |
| `record_runs` | boolean | `true` sends each session's statistics to the backend |

### `plans`

| Key | Type | Meaning |
| --- | --- | --- |
| `hold_url` | URL or `null` | Asked before each plan session; while it answers `{"paused": true}`, plans wait |

### `discord`

| Key | Type | Meaning |
| --- | --- | --- |
| `channel` | Discord id | The owner's channel: requests, their threads, the digest, outages and escalations |
| `owner` | Discord id | The only user whose messages become requests, and the one an escalation mentions |
| `time_zone` | IANA name | The owner's zone, e.g. `Africa/Johannesburg`, for the digest hour and the times shown |
| `digest_hour` | 0 to 23 | Local hour of the daily digest |

### `bugsink` (or `null`)

| Key | Type | Meaning |
| --- | --- | --- |
| `url` | URL | Base URL of your Bugsink API |
| `team` | string | The Bugsink team for projects a session creates |
| `projects` | list | Short-id prefixes, e.g. `RETRO-SPEEDLAB-`, of the projects the steward works on. It polls, lists and resolves only these; its Bugsink tools refuse the team's other projects. At least one |
| `server_projects` | list | Short-id prefixes, e.g. `RETRO-SPEEDLAB-OPS-`, whose cause is on a server. No stack trace, no pull request names them; they are outages, posted at once, and their threads go when the signal clears |

### `ops` (or `null`)

| Key | Type | Meaning |
| --- | --- | --- |
| `table` | path | The [ops-gate](https://github.com/datenwissenschaften/ops-gate) verb table, read from `main`, e.g. `deploy/ops/verbs.toml` |

### `review` (or `null`)

| Key | Type | Meaning |
| --- | --- | --- |
| `paths` | list | Path prefixes, e.g. `.github/` or `deploy/ops/`. A green pull request touching one merges only after the reviewer approves its diff |
| `command` | list | The reviewer, e.g. `codex exec … -`. It reads the question and diff on stdin and answers `APPROVE` or `OBJECT` on its first line, then why |

## Environment

| Variable | Needed | Purpose |
| --- | --- | --- |
| `REPO_STEWARD_CONFIG` | Unless `--config` is given | Path of the config file |
| `GITHUB_TOKEN` | Always | Pushes checked branches, opens, merges and closes pull requests, reads issues and CI runs |
| `CLAUDE_CODE_OAUTH_TOKEN` | Always | Claude Code sessions, passed to the `agent` user |
| `DISCORD_BOT_TOKEN` | Always | The bot that reads the channel, posts, starts threads, sends escalations and deletes its finished messages; needs the Message Content intent and Manage Threads |
| `BACKEND_API_KEY` | With `ops`, `record_runs: true` or a `hold_url` | Sent as `X-API-Key` on every call to the backend |
| `BUGSINK_API_TOKEN` | With `bugsink` | Reads Bugsink issues and comments on them |
| `BUGSINK_DSN` | Optional | Reports the steward's own errors to Bugsink or Sentry, secrets scrubbed |

Other variables are read only where the config names them with `${NAME}`, such as `DISCORD_OWNER_ID`.

## Backend

With `ops` you host a small backend that holds the verb-table signing key. Each call sends `X-API-Key: $BACKEND_API_KEY`:

| Call | Purpose |
| --- | --- |
| `POST /maintainer/ops-tables/{commit}` | Check the reach of that `main` commit's verb table and sign it for every host it names. 2xx when signed or already signed; 4xx with a reason when refused, which the digest reports; 5xx to have the steward ask again ten minutes later |
| `PUT /maintainer/runs/{name}` | A session's statistics, only with `record_runs: true` |
| `GET <hold_url>` answering `{"paused": true}` | The optional switch that holds plan sessions back |

RetroSpeedLab's backend implements it in its suite, in `src/retrospeedlab/backend/maintainer`.

## Container

| Path | What lives there |
| --- | --- |
| `/workspace` | The steward's state, owned by the `maintainer` user (uid 10001) |
| `/workspace/agent` | The agent's checkout, reports and caches, owned by the `agent` user (uid 10002) |
| `/workspace/mirrors` | The bare mirror of the repository, the only one the agent's git trusts |
| `/workspace/logs` | `inbox.log` and one log per session |
| `/workspace/inbox.json` | Threads, queued requests and the plans' progress |
| `/workspace/digest.json` | What the next digest tells, and the day of the last one |
| `/workspace/discord.json` | The newest message the steward read in the channel and in each thread |
| `/workspace/ops-tables.json` | The signed ops tables it waits for the gates to install |
| `/ops/ssh_config` | The SSH config the ops verbs use, mounted when `ops` is set |

Build the image with `--build-arg PRODUCT_PACKAGES="…"`: the system packages your checks need, or an empty string. The steward needs no port.
