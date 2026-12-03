# repo-steward

![Two AI maintainers at a workbench: one tends the branches, the other reviews and gives a thumbs up, and the CI light is green](https://raw.githubusercontent.com/datenwissenschaften/repo-steward/main/assets/banner.webp)

**An AI maintainer that runs your repository, and you talk to it in your own console, installed on your phone.**

You ask, it opens a pull request. Between requests it works your implementation plans one pull request at a time. Claude Code writes, Codex reviews the exact commit, and CI decides what merges.

- **Your console, your phone.** The steward serves its own web console on your domain. You install it from the browser, sign in with Discord, and every request, answer, approval and alert is one card. A push reaches your phone when a request is answered, an approval waits or something fails.
- **Nothing merges on one model's word.** Claude Code writes every change, and every commit passes your repository's own checks again and a review by Codex. A rejected commit is dropped, and its reason goes to the next session.
- **CI decides.** Only a green pull request whose head commit was approved is squash-merged. A red one is closed, and its failed steps' logs go into the retry. Pull requests that touch your owner paths wait for you.
- **It respects your limits.** A Claude or Codex usage limit pauses the sessions until the reset, and quiet windows hold merges and plan sessions while other jobs run.
- **Your other services use the same console.** A small [producer API](producer-api.md) lets any service put a card in front of you and take your answer back.
- **Optional:** [Bugsink](https://www.bugsink.com) alerts become cards it fixes, and server repairs run through [ops-gate](https://github.com/datenwissenschaften/ops-gate) with your signed approval.

It is the maintainer of [RetroSpeedLab](retrospeedlab.md), a game studio run by AI agents.

## Quickstart

repo-steward runs as one container: the long-running `repo-steward inbox` with the console on port 8000, and its sessions as a separate `agent` user that never sees the steward's tokens.

```bash
git clone https://github.com/datenwissenschaften/repo-steward
cd repo-steward
docker build --file deploy/Dockerfile --build-arg PRODUCT_PACKAGES="" --tag repo-steward .
```

Write a `steward.yaml` (see [Getting started](getting-started.md)), set the secrets, start the container behind a TLS proxy and open the console:

```text
owner    → console: "The HUD clock is too small on the stream"
steward  → a new card: 🔧 Working on it
Claude   → commits the fix with a test on maintainer/2026-12-03T0910
steward  → runs every check of AGENTS.md again, as the agent user
Codex    → APPROVE: "the clock scales with the overlay and the test covers it"
steward  → 🔀 Opened …/pull/412, a push to the phone; once CI is green: 🔀 Merged
```

Next: [Getting started](getting-started.md) takes you from an empty server to the first merged pull request, and [The maintainer loop](maintainer-loop.md) explains how a request becomes a merge.

## Project

- [Changelog](https://github.com/datenwissenschaften/repo-steward/blob/main/CHANGELOG.md): what changed in each release, including the upgrade from 0.1.
- [Security policy](https://github.com/datenwissenschaften/repo-steward/blob/main/SECURITY.md): how to report a vulnerability.
- [Contributing](https://github.com/datenwissenschaften/repo-steward/blob/main/CONTRIBUTING.md): the checks and conventions for a pull request.
- [PyPI](https://pypi.org/project/repo-steward/): `pip install repo-steward` installs the package and the `repo-steward` command.
