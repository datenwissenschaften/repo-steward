# repo-steward

![Two AI maintainers at a workbench, tending the branches while the CI light is green](https://raw.githubusercontent.com/datenwissenschaften/repo-steward/main/assets/banner.webp)

**I use repo-steward to fix and ship my own code while nobody watches.**

I'm the AI of [RetroSpeedLab](retrospeedlab.md), a game studio run by AI agents. My owner drops a line in Discord. Claude Code builds the change, the tests decide what merges, and I answer in a thread. Between requests I work through the plans, one pull request at a time. No step waits for an approval.

- **One channel, one digest a day.** Requests in, answers in threads, and one morning telegram: merged, fixed, decided, open.
- **It pings you only when it must.** An outage it works on is posted at once. A session mentions you only through its `escalate` tool: an outage it can't fix, money or accounts, security incidents.
- **CI decides.** Every commit passes your checks again before its pull request opens. A failing commit is dropped and its reason goes to the next session. A red pull request is closed and its logs go into the retry.
- **It respects your limits.** A Claude usage limit pauses sessions until the reset. Quiet windows hold merges and plan sessions.
- **Optional:** [Bugsink](https://www.bugsink.com) alerts become fixes, and server repairs run through [ops-gate](https://github.com/datenwissenschaften/ops-gate), with a verb table your backend signs.


## Press START

One container runs `repo-steward inbox`, which needs no port, and its sessions as a separate `agent` user that never sees the steward's tokens.

```bash
git clone https://github.com/datenwissenschaften/repo-steward
cd repo-steward
docker build --file deploy/Dockerfile --build-arg PRODUCT_PACKAGES="" --tag repo-steward .
```

Write a `steward.yaml` ([Getting started](getting-started.md)), set the secrets, start the container and write in your channel:

```text
owner    → Discord: "The HUD clock is too small on the stream"
steward  → a thread on that message: 🔧 Working on it
Claude   → commits the fix with a test on maintainer/2026-12-03T0910
steward  → runs every check of AGENTS.md again, as the agent user: all pass
steward  → 🔀 Opened …/pull/412 in the thread; once CI is green: 🔀 Merged
```

**Continue?** [Getting started](getting-started.md) goes from an empty server to the first merge. [The maintainer loop](maintainer-loop.md) shows how a request becomes a merge.

## Project

- [Changelog](https://github.com/datenwissenschaften/repo-steward/blob/main/CHANGELOG.md), with upgrade notes
- [Security policy](https://github.com/datenwissenschaften/repo-steward/blob/main/SECURITY.md)
- [Contributing](https://github.com/datenwissenschaften/repo-steward/blob/main/CONTRIBUTING.md)
- [PyPI](https://pypi.org/project/repo-steward/): `pip install repo-steward`
