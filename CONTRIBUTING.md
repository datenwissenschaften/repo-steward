# Contributing

Issues and pull requests are welcome.

## Checks

Run the checks CI runs before you open a pull request:

```bash
uv sync --locked
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked mypy
uv run --locked pytest --cov --cov-report=term-missing
gitleaks dir . --redact
```

## Conventions

repo-steward follows [Kanso](https://github.com/datenwissenschaften/kanso):

- Small pull requests, one change each.
- Tests first: describe the changed behaviour as a Gherkin scenario in [`tests/features`](tests/features) with pytest-bdd, see it fail, make it pass, then refactor.
- [Conventional Commits](https://www.conventionalcommits.org/), for example `feat: …` or `fix(merges): …`.
- Note user-facing changes in [CHANGELOG.md](CHANGELOG.md) under Unreleased.
