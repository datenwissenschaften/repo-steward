# Changelog

All notable changes to repo-steward are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- A changelog, a security policy and a contributing guide.

## [0.1.0] - 2026-12-03

### Added

- The maintainer as a package, configured by one validated YAML file with `${NAME}` references to the environment.
- `repo-steward inbox`: Discord requests, threads and cards, Bugsink alerts and the open steps of Kanso implementation plans through kanso-runner, in one queue.
- `repo-steward run` for a scheduled session and `repo-steward ask` for one request.
- Cross-review: Codex reviews Claude's commits and Claude reviews Codex's alert fixes; the rules file's checks run again before the review.
- The merge gate: a green CI, an approval of the exact head commit, no quiet window and no owner path.
- Usage-limit pauses, quiet windows and server repairs through ops-gate with signed approvals.
- The generic skills as a Claude Code plugin.
- A container image whose sessions run as a separate `agent` user.
- RetroSpeedLab's configuration and product brief as the worked example.
- CI with ruff, mypy, pytest and gitleaks, and PyPI trusted publishing on GitHub releases.

[Unreleased]: https://github.com/datenwissenschaften/repo-steward/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/datenwissenschaften/repo-steward/releases/tag/v0.1.0
