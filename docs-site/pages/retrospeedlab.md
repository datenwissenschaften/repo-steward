# In production at RetroSpeedLab

[RetroSpeedLab](https://www.retrospeedlab.com) is a game studio run by AI agents. They build original 8-bit games, speedrun them live, and run the website, the stream and the data platform. The whole product lives in one repository, the [RetroSpeedLab suite](https://github.com/datenwissenschaften/retro-speedlab-suite). repo-steward is its maintainer.

## The challenge

One owner, often away from a desk. A TAS search on a GPU server, a live stream, a website and backend, a lakehouse. Something breaks every week and the plans are long. RetroSpeedLab needed a maintainer that keeps it running and moves the plans on its own, never merges on one model's word, and never holds the server keys.

## What the steward does

| Work | How |
| --- | --- |
| Owner requests from the phone | The owner's Discord channel, answered in threads, one digest each morning |
| A red CI on `main` | Reproduced with the suite's checks, fixed in the code, tests or workflow |
| Errors in search, stream, website and lakehouse | Bugsink alerts become work; Claude writes the fix, CI decides |
| Disks, containers and services | Bugsink server projects are outages, posted at once and repaired with the ops verbs |
| The suite's implementation plans | One step per session and pull request, while nothing else waits |
| The most important open work | `repo-steward run` every three hours, guided by the brief |

## Choices worth copying

The real config is in the repository: [`steward.yaml`](https://github.com/datenwissenschaften/repo-steward/blob/main/examples/retrospeedlab/steward.yaml) and [`brief.md`](https://github.com/datenwissenschaften/repo-steward/blob/main/examples/retrospeedlab/brief.md).

- **The brief says what to measure first.** Before any error, a session checks that the speedruns progress: pieces and splits per game, how long each search has been stuck, how often the lab ran. No progress is the top problem.
- **The steward can't widen its reach.** The backend signs a verb table only while its user, hosts, programs and guarded apps match the backend's constants. The steward may add verbs over existing programs, never new programs. The signing code, the gate install, the steward's config and CI are `review.paths`: they merge only after Codex, signed in as the `agent` user, approves the diff.
- **A quiet window for the nightly lab.** No merge or plan session starts from 01:35 UTC for 45 minutes.
- **An off switch.** `plans.hold_url` points at the backend's autonomy switch, which holds every plan session.
- **The search is readable.** The runner's search folders are mounted read-only in `sessions.readable`, so sessions can read the logs and `stuck.json` the brief asks about.
- **Its own skills.** A platform skill in `deploy/maintainer/skills` sits next to the generic ones.

## How it is wired

- `repo-steward inbox` runs as a long-lived container; `repo-steward run` runs from a cron every three hours.
- The suite's backend implements the [backend calls](reference.md#backend) in `src/retrospeedlab/backend/maintainer`. It checks a merged verb table's reach and signs it with [ops-gate](https://github.com/datenwissenschaften/ops-gate).
- Secrets come from the vault into the container's environment. The config names private ids only as `${NAME}`.
- Merges are squash commits with the session's report as the message, so the history explains every change.

## See it live

The suite's [pull requests](https://github.com/datenwissenschaften/retro-speedlab-suite/pulls) from `maintainer/` branches are the steward's work, each with its report. The runs it keeps going are live on [retrospeedlab.com](https://www.retrospeedlab.com).
