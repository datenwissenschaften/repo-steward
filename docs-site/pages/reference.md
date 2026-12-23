# Configuration reference

## Commands

| Command | What it does |
| --- | --- |
| `repo-steward inbox` | Runs the steward: the owner's Discord channel and digest, the alerts, the plans, the sessions and the merges |
| `repo-steward run` | Runs one session on the most important work of the repository, for a cron; a usage limit skips it |
| `repo-steward ask --message "…"` | Runs one session on a request |

Each takes `--config <file>`, or reads the path from `REPO_STEWARD_CONFIG`.

## The config file

One YAML file, validated once at start. Every key below is required: there are no defaults, an unknown key is refused, and a section marked *or `null`* is written as `null` to turn it off. `${NAME}` anywhere in a string is replaced with the environment variable `NAME`, and a name the environment does not set stops the steward.

### `repository`

| Key | Type | Meaning |
| --- | --- | --- |
| `name` | `owner/repo` | The GitHub repository the steward maintains |
| `owner` | string | A GitHub login: its open issues with `issue_label` become instructions every session reads first |
| `issue_label` | string | The label that marks those issues, for example `maintainer` |
| `branch_prefix` | string ending in `/` | The prefix of the steward's branches, for example `maintainer/`. The steward's own pull requests come from these branches; the merge gate also merges green pull requests from the repository's other branches, never from forks |
| `rules` | path | The rules file on `main`, usually `AGENTS.md`. Its `## Checks` section lists every command in backticks that a commit must pass |
| `brief` | path | The product brief in the repository: what the product is, its signals, and what matters most |
| `skills` | path or `null` | A folder in the repository with your product's own skills, installed next to the shipped ones |
| `north_star` | string or `null` | The product's goal metric, for example `game plays per week`. Sessions put changes users see behind a variant measured on it wherever possible and name the test in their report |

### `git`

| Key | Type | Meaning |
| --- | --- | --- |
| `name` | string | The author and committer name of the steward's commits |
| `email` | string | Their email |

### `sessions`

| Key | Type | Meaning |
| --- | --- | --- |
| `model` | string | The Claude model of the sessions, for example `opus` |
| `summary_model` | string | The model that summarises Bugsink issues for their threads and words the daily digest, for example `haiku` |
| `minutes` | integer > 0 | How long one session may take |
| `poll_seconds` | integer > 0 | How long the steward waits between two rounds of polls |
| `readable` | list of paths | Folders in the container the sessions may read in addition to the checkout, for example mounted logs; `[]` for none |

### `quiet`

| Key | Type | Meaning |
| --- | --- | --- |
| `starts` | list of quoted times | Daily starts of the quiet windows in UTC, such as `["01:35"]`; `[]` for none. Quote them: YAML reads an unquoted `1:35` as a number |
| `minutes` | integer ≥ 0 | How long each window lasts. No merge and no plan session starts inside one |

### `backend`

| Key | Type | Meaning |
| --- | --- | --- |
| `url` | URL | Your backend, which holds the key that signs the ops table (see [Backend](#backend)) |
| `record_runs` | boolean | `true` sends each session's statistics to the backend |

### `plans`

| Key | Type | Meaning |
| --- | --- | --- |
| `hold_url` | URL or `null` | A switch on your backend asked before each plan session; while it answers `{"paused": true}`, plans wait |

### `discord`

| Key | Type | Meaning |
| --- | --- | --- |
| `channel` | Discord id | The owner's channel: the owner's messages there are requests, answered in a thread of the message, and the digest, outages and escalations go there |
| `owner` | Discord id | The only user whose messages become requests, and the one an escalation mentions |
| `time_zone` | IANA name | The owner's zone, such as `Africa/Johannesburg`: the digest's hour and the times it says |
| `digest_hour` | 0 to 23 | The local hour of the daily digest |

### `bugsink` (or `null`)

| Key | Type | Meaning |
| --- | --- | --- |
| `url` | URL | The base URL of your Bugsink's API |
| `team` | string | The Bugsink team that projects a session creates belong to |
| `projects` | list | Prefixes of issue short ids, such as `RETRO-SPEEDLAB-`, of the projects the steward works on; it polls, lists and resolves only their issues, and its Bugsink tools refuse every other project of the team. At least one |
| `server_projects` | list | Prefixes of issue short ids, such as `RETRO-SPEEDLAB-OPS-`, whose cause is on a server: their session gets no stack trace and its pull request does not name them, and their alerts are outages, posted in the channel at once, whose threads go when the signal clears |

### `ops` (or `null`)

| Key | Type | Meaning |
| --- | --- | --- |
| `table` | path | The [ops-gate](https://github.com/datenwissenschaften/ops-gate) verb table in the repository, read from `main`, for example `deploy/ops/verbs.toml` |

### `review` (or `null`)

| Key | Type | Meaning |
| --- | --- | --- |
| `paths` | list | Path prefixes, such as `.github/` or `deploy/ops/`: a green pull request that touches one merges only after the reviewer approves its diff |
| `command` | list | The reviewer, for example `codex exec … -`. It gets the question and the diff on stdin and answers `APPROVE` or `OBJECT` on its first line, then why |

## Environment

| Variable | Needed | Purpose |
| --- | --- | --- |
| `REPO_STEWARD_CONFIG` | Unless `--config` is given | The path of the config file |
| `GITHUB_TOKEN` | Always | Pushes the checked branches, opens, merges and closes pull requests, reads issues and CI runs |
| `CLAUDE_CODE_OAUTH_TOKEN` | Always | Claude Code's sessions, passed through to the `agent` user |
| `DISCORD_BOT_TOKEN` | Always | The bot that reads the owner's channel, posts and starts threads there, sends a session's escalation and deletes its own messages and threads once they are done; it needs the Message Content intent and Manage Threads in the channel |
| `BACKEND_API_KEY` | With `ops`, `record_runs: true` or a `hold_url` | Sent as `X-API-Key` on every call to the backend |
| `BUGSINK_API_TOKEN` | With `bugsink` | Reads Bugsink issues and comments on them |
| `BUGSINK_DSN` | Optional | Reports the steward's own errors to Bugsink or Sentry, with every secret scrubbed |

Any other variable is read only where the config names it with `${NAME}`, such as `DISCORD_OWNER_ID` and `DISCORD_STEWARD_CHANNEL`.

## Backend

With `ops` the backend holds the key that signs the verb table, so the steward needs a small one you host. The steward sends `X-API-Key: $BACKEND_API_KEY` with each call:

| Call | Purpose |
| --- | --- |
| `POST /maintainer/ops-tables/{commit}` | Sign the verb table of that commit of `main` for every host it names, after the backend's own checks of its reach; answer 2xx when signed or already signed, and 4xx with the reason when refused, which the digest tells |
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

Build the image with `--build-arg PRODUCT_PACKAGES="…"`, the system packages your checks need, or an empty string. The steward serves nothing and needs no port.
