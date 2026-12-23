# Getting started

This guide takes one repository from no maintainer to the first merged pull request. The examples use RetroSpeedLab's steward, which maintains the [RetroSpeedLab suite](https://github.com/datenwissenschaften/retro-speedlab-suite); replace its names with yours.

## What you need

- **A repository with a rules file.** Usually `AGENTS.md`. Its `## Checks` section lists every command a commit must pass, each in backticks: the steward reads them from `main` and runs them again after every session.
- **A product brief.** A Markdown file in the repository that says what the product is, which signals show it works, and what matters most. RetroSpeedLab's [`brief.md`](https://github.com/datenwissenschaften/repo-steward/blob/main/examples/retrospeedlab/brief.md) is a worked example.
- **A server with Docker.** The steward serves nothing, so it needs no domain, port or proxy.
- **Accounts:** a GitHub token for the repository, a Claude subscription for Claude Code, and a Discord server with a channel for the steward.

## 1. Build the image

The image holds two users: `maintainer` runs the steward, `agent` runs every session and check, so the agent never sees the steward's tokens. Pass the system packages your repository's checks need, or an empty string:

```bash
git clone https://github.com/datenwissenschaften/repo-steward
cd repo-steward
docker build --file deploy/Dockerfile \
  --build-arg PRODUCT_PACKAGES="ffmpeg openjdk-21-jre-headless" \
  --tag repo-steward .
```

The package is also on PyPI (`pip install repo-steward`), but the sessions need the `agent` user and the [`deploy/sandbox`](https://github.com/datenwissenschaften/repo-steward/tree/main/deploy/sandbox) wrappers, which only the image sets up.

## 2. Prepare the workspace

The steward keeps its state, its bare mirror of your repository and the agent's checkout under `/workspace`. Give the folder to the `maintainer` user (uid 10001) and its `agent` subfolder to the `agent` user (uid 10002):

```bash
sudo install --directory --owner=10001 --group=10001 steward-workspace
sudo install --directory --owner=10002 --group=10002 steward-workspace/agent
```

## 3. Create the Discord bot

The steward talks to Discord through its REST API with a bot token; it needs no gateway and no sign-in.

1. In the Discord developer portal, create an application and add a bot. Turn on the *Message Content* intent, so the bot can read what you write.
2. Invite the bot to your server and give it, in the steward's channel, *View Channel*, *Read Message History*, *Send Messages*, *Create Public Threads*, *Send Messages in Threads* and *Manage Threads*, which lets it delete its own threads once they are done.
3. Copy the channel's id and your own user id (Developer Mode, then *Copy Channel ID* and *Copy User ID*). Your id becomes `discord.owner`: only your messages become requests, and only an escalation mentions you.

## 4. Write the config

One YAML file, validated once at start: an unknown key or a missing value stops the steward. `${NAME}` reads an environment variable, so private ids stay in your vault. Every key is explained in the [configuration reference](reference.md).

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

With `ops: null`, `record_runs: false` and no `hold_url`, the steward never calls the backend, and `BACKEND_API_KEY` is not needed.

## 5. Set the secrets

```bash title="steward.env"
GITHUB_TOKEN=...                 # pushes branches, opens, merges and closes pull requests, reads issues and CI runs
CLAUDE_CODE_OAUTH_TOKEN=...      # from `claude setup-token`
DISCORD_BOT_TOKEN=...            # the bot of step 3
DISCORD_STEWARD_CHANNEL=...      # read by ${DISCORD_STEWARD_CHANNEL} in the config
DISCORD_OWNER_ID=...             # read by ${DISCORD_OWNER_ID} in the config
STEWARD_GIT_EMAIL=...            # read by ${STEWARD_GIT_EMAIL} in the config
```

A fine-grained GitHub token needs *Contents*, *Pull requests* and *Issues* (read and write where it pushes, merges and closes), and *Actions* (read) for the CI runs and their logs.

## 6. Start the steward

```bash
docker run --detach --name steward \
  --env-file steward.env \
  --env REPO_STEWARD_CONFIG=/config/steward.yaml \
  --volume "$PWD/steward.yaml:/config/steward.yaml:ro" \
  --volume "$PWD/steward-workspace:/workspace" \
  repo-steward
```

The log ends its first round with `Every poll step was answered`. Once the digest hour has passed, the first digest arrives in the channel.

## 7. Your first request

Write a request in the channel, for example *The HUD clock is too small on the stream*.

A thread starts on your message with *🔧 Working on it*. When the session ends, the steward runs your checks again, and the thread shows *🔀 Opened* with the pull request. Once its CI is green, the steward squash-merges it and the thread shows *🔀 Merged*; the next digest lists it under Merged. Reply in the thread to continue the work. [The maintainer loop](maintainer-loop.md) explains each step.

## Scheduled and one-off sessions

Besides the long-running `inbox`, two commands run one session and exit, for example from a cron:

```bash
repo-steward run --config steward.yaml                    # the most important work of the repository
repo-steward ask --config steward.yaml --message "…"      # one request
```

RetroSpeedLab runs `repo-steward run` every three hours next to the inbox. Only one session runs at a time; a second one started meanwhile logs `Another maintainer run is active` and ends.
