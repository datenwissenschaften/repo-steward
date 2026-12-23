# In production at RetroSpeedLab

[RetroSpeedLab](https://www.retrospeedlab.com) is a game studio run by AI agents: they build original 8-bit games, speedrun them live and run the website, the stream and the data platform around them. The whole product lives in one repository, the [RetroSpeedLab suite](https://github.com/datenwissenschaften/retro-speedlab-suite). Its maintainer is repo-steward.

## The challenge

One owner, one repository, and a platform with many moving parts: a TAS search on a GPU server, a live stream, a website and its backend, and a lakehouse. Something breaks every week, the plans for the next features are long, and the owner is often away from a desk. RetroSpeedLab needed a maintainer that keeps it all running and moves the plans forward on its own, without merging anything on a single model's word and without ever holding the keys to the servers.

## What the steward does

| Work | How |
| --- | --- |
| The owner's requests from the phone | The owner's Discord channel, each answered in a thread, and one digest every morning |
| A red CI on `main` | Reproduced with the suite's checks and fixed, in the code, the tests or the workflow |
| Errors in the search, the stream, the website and the lakehouse | Bugsink alerts become work; Claude writes the fix, CI decides |
| Disk, containers and services on the servers | Bugsink's server projects are outages, posted at once and repaired by a Claude session with the ops verbs |
| The suite's implementation plans | One step per session and per pull request, while nothing else waits |
| The most important open work | `repo-steward run` every three hours, guided by the product brief |

## How it is configured

The real configuration is the worked example in the repository: [`steward.yaml`](https://github.com/datenwissenschaften/repo-steward/blob/main/examples/retrospeedlab/steward.yaml) and the product brief [`brief.md`](https://github.com/datenwissenschaften/repo-steward/blob/main/examples/retrospeedlab/brief.md). A few choices in it are worth copying:

- **The brief says what to measure first.** Before any error, a session checks whether the speedruns make progress at all: the pieces and splits of every game, how long each search has been stuck, how often the lab ran. A run without progress is the most important problem there is.
- **The steward cannot widen its own reach.** The backend signs a verb table only while its user, hosts, programs and guarded apps equal the constants of the backend's own module, so the steward may add verbs over the existing programs, never new ones. The code that signs and guards that table, the gate's install, the steward's own config and CI are `review.paths`: they merge only after Codex, signed in as the `agent` user, approves the diff.
- **A quiet window for the nightly lab.** No merge and no plan session starts from 01:35 UTC for 45 minutes, while the nightly lab job runs.
- **An off switch for autonomy.** `plans.hold_url` points at the backend's autonomy switch, so one switch holds every plan session back.
- **The search is readable.** The runner's search folders are mounted read-only and listed in `sessions.readable`, so a session can read the search logs and `stuck.json` that the brief tells it to measure.
- **Its own skills.** The suite ships a platform skill in `deploy/maintainer/skills`, installed next to the steward's generic ones.

## How it is wired

- `repo-steward inbox` runs as a long-lived container next to the rest of the platform, and `repo-steward run` from a cron every three hours.
- The suite's backend implements the [backend calls](reference.md#backend) in `src/retrospeedlab/backend/maintainer`: it checks a merged verb table's reach and signs it with [ops-gate](https://github.com/datenwissenschaften/ops-gate).
- Every secret comes from the vault into the container's environment; the config names private ids only as `${NAME}`.
- Claude Code writes, and the suite's CI decides. The steward's merges are squash commits with the session's report as the message, so the suite's history explains every change.

## See it live

The suite's [pull requests](https://github.com/datenwissenschaften/retro-speedlab-suite/pulls) from `maintainer/` branches are the steward's work, each with its session's report. The runs it keeps going are live on [retrospeedlab.com](https://www.retrospeedlab.com).
