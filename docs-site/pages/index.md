# repo-steward

![Two AI maintainers at a workbench, tending the branches while the CI light is green](https://raw.githubusercontent.com/datenwissenschaften/repo-steward/main/assets/banner.webp)

**An autonomous AI maintainer that runs your repository, and tells you in Discord what it did.**

You write a request in your Discord channel, it opens a pull request and answers in a thread of your message. Between requests it works your implementation plans one pull request at a time. Claude Code writes, CI decides what merges, and no step waits for an approval.

- **One Discord channel is all you see.** Requests go in, answers come back in their threads, and one digest a day says what it merged, fixed and decided, and what is open.
- **It pings you only when it must.** An outage it works on is posted at once; a session mentions you only through its `escalate` tool, for an outage it cannot fix, money or accounts, and security incidents.
- **Claude builds, CI decides.** Every commit passes your repository's own checks again before its pull request opens. A commit that fails one is dropped, and its reason goes to the next session. The pull request merges once its CI is green; a red one is closed and its failed steps' logs go into the retry.
- **It respects your limits.** A Claude usage limit pauses the sessions until the reset, and quiet windows hold merges and plan sessions while other jobs run.
- **Optional:** [Bugsink](https://www.bugsink.com) alerts become work it fixes, and server repairs run through [ops-gate](https://github.com/datenwissenschaften/ops-gate), with a verb table your backend signs after checking its reach.

It is the maintainer of [RetroSpeedLab](retrospeedlab.md), a game studio run by AI agents.

## Quickstart

repo-steward runs as one container: the long-running `repo-steward inbox`, which needs no port, and its sessions as a separate `agent` user that never sees the steward's tokens.

```bash
git clone https://github.com/datenwissenschaften/repo-steward
cd repo-steward
docker build --file deploy/Dockerfile --build-arg PRODUCT_PACKAGES="" --tag repo-steward .
```

Write a `steward.yaml` (see [Getting started](getting-started.md)), set the secrets, start the container and write in your channel:

```text
owner    → Discord: "The HUD clock is too small on the stream"
steward  → a thread on that message: 🔧 Working on it
Claude   → commits the fix with a test on maintainer/2026-12-03T0910
steward  → runs every check of AGENTS.md again, as the agent user: all pass
steward  → 🔀 Opened …/pull/412 in the thread; once CI is green: 🔀 Merged
```

Next: [Getting started](getting-started.md) takes you from an empty server to the first merged pull request, and [The maintainer loop](maintainer-loop.md) explains how a request becomes a merge.

## Project

- [Changelog](https://github.com/datenwissenschaften/repo-steward/blob/main/CHANGELOG.md): what changed in each release, including the upgrade from 0.1.
- [Security policy](https://github.com/datenwissenschaften/repo-steward/blob/main/SECURITY.md): how to report a vulnerability.
- [Contributing](https://github.com/datenwissenschaften/repo-steward/blob/main/CONTRIBUTING.md): the checks and conventions for a pull request.
- [PyPI](https://pypi.org/project/repo-steward/): `pip install repo-steward` installs the package and the `repo-steward` command.
