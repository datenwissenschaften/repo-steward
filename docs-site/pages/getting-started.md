# Getting started

Seven levels from an empty server to your first merge while you sleep. The examples use RetroSpeedLab's steward for the [RetroSpeedLab suite](https://github.com/datenwissenschaften/retro-speedlab-suite); swap in your names.

## What you need

- **A rules file**, usually `AGENTS.md`. Its `## Checks` section lists every command a commit must pass, each in backticks. The steward reads them from `main` and reruns them after every session.
- **A product brief**: a Markdown file saying what the product is, which signals show it works, and what matters most. See RetroSpeedLab's [`brief.md`](https://github.com/datenwissenschaften/repo-steward/blob/main/examples/retrospeedlab/brief.md).
- **A server with Docker.** No domain, port or proxy needed.
- **Accounts:** a GitHub token, a Claude subscription, and a Discord server with a channel for the steward.

## Level 1: Build the image

The image has two users: `maintainer` runs the steward, `agent` runs every session and check, so the agent never sees the tokens. Pass the system packages your checks need, or an empty string:

```bash
git clone https://github.com/datenwissenschaften/repo-steward
cd repo-steward
docker build --file deploy/Dockerfile \
  --build-arg PRODUCT_PACKAGES="ffmpeg openjdk-21-jre-headless" \
  --tag repo-steward .
```

The package is on PyPI too (`pip install repo-steward`), but sessions need the `agent` user and the [`deploy/sandbox`](https://github.com/datenwissenschaften/repo-steward/tree/main/deploy/sandbox) wrappers, which only the image sets up.

## Level 2: Prepare the workspace

State, the bare mirror and the agent's checkout live under `/workspace`. Give the folder to `maintainer` (uid 10001) and its `agent` subfolder to `agent` (uid 10002):

```bash
sudo install --directory --owner=10001 --group=10001 steward-workspace
sudo install --directory --owner=10002 --group=10002 steward-workspace/agent
```

## Level 3: Create the Discord bot

The steward uses Discord's REST API with a bot token. No gateway, no sign-in.

1. In the Discord developer portal, create an application and add a bot. Turn on the *Message Content* intent.
2. Invite the bot. In the steward's channel, give it *View Channel*, *Read Message History*, *Send Messages*, *Create Public Threads*, *Send Messages in Threads* and *Manage Threads* (to delete its own finished threads).
3. With Developer Mode on, copy the channel id and your user id. Your id becomes `discord.owner`: only your messages become requests, and only an escalation mentions you.

## Level 4: Write the config

One YAML file. An unknown key or a missing value stops the steward. `${NAME}` reads an environment variable, so private ids stay in your vault. Every key is in the [configuration reference](reference.md).

```yaml title="steward.yaml"
repository:
  name: datenwissenschaften/retro-speedlab-suite
  owner: datenwissenschaften        # open issues by this login with the label become instructions
  issue_label: maintainer
  branch_prefix: maintainer/
  rules: AGENTS.md
  brief: deploy/maintainer/brief.md
  skills: null
  north_star: game plays per week
git: {name: Speedlab maintainer, email: "${STEWARD_GIT_EMAIL}"}
sessions: {model: opus, summary_model: haiku, minutes: 90, poll_seconds: 30, readable: []}
quiet: {starts: [], minutes: 0}
backend: {url: https://api.retrospeedlab.com, record_runs: false}
plans: {hold_url: null}
discord:
  channel: "${DISCORD_STEWARD_CHANNEL}"
  owner: "${DISCORD_OWNER_ID}"
  time_zone: Africa/Johannesburg
  digest_hour: 8
bugsink: null
ops: null
review: null
```

With `ops: null`, `record_runs: false` and no `hold_url`, the steward never calls the backend and needs no `BACKEND_API_KEY`.

## Level 5: Set the secrets

```bash title="steward.env"
GITHUB_TOKEN=...                 # pushes branches, opens, merges and closes pull requests, reads issues and CI runs
CLAUDE_CODE_OAUTH_TOKEN=...      # from `claude setup-token`
DISCORD_BOT_TOKEN=...            # the bot of level 3
DISCORD_STEWARD_CHANNEL=...      # read by ${DISCORD_STEWARD_CHANNEL} in the config
DISCORD_OWNER_ID=...             # read by ${DISCORD_OWNER_ID} in the config
STEWARD_GIT_EMAIL=...            # read by ${STEWARD_GIT_EMAIL} in the config
```

A fine-grained GitHub token needs *Contents*, *Pull requests* and *Issues* (read and write) and *Actions* (read, for CI runs and logs).

## Level 6: Start the steward

```bash
docker run --detach --name steward \
  --env-file steward.env \
  --env REPO_STEWARD_CONFIG=/config/steward.yaml \
  --volume "$PWD/steward.yaml:/config/steward.yaml:ro" \
  --volume "$PWD/steward-workspace:/workspace" \
  repo-steward
```

The log ends its first round with `Every poll step was answered`. The first digest arrives after the digest hour.

## Level 7: Your first request

Write in the channel, for example *The HUD clock is too small on the stream*.

A thread opens on your message: *🔧 Working on it*. After the session the steward reruns your checks and posts *🔀 Opened* with the pull request. When CI is green it squash-merges and posts *🔀 Merged*; the next digest lists it. Reply in the thread to continue. [The maintainer loop](maintainer-loop.md) explains each step.

Unlocked: your first merge while you sleep.

## Bonus level: scheduled and one-off sessions

Two commands run one session and exit, for example from a cron:

```bash
repo-steward run --config steward.yaml                    # the most important work of the repository
repo-steward ask --config steward.yaml --message "…"      # one request
```

RetroSpeedLab runs `repo-steward run` every three hours next to the inbox. One session runs at a time; a second one logs `Another maintainer run is active` and ends.
