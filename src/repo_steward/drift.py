import re
import tomllib
from datetime import UTC, datetime, timedelta

from loguru import logger

from repo_steward.enablings import GATE_TABLE, Enablings, changed_verbs, digest_of
from repo_steward.github import file_at, head_commit, path_commits
from repo_steward.ops import Ops

DIGEST = re.compile(r"\b[0-9a-f]{64}\b")
RETRY_AFTER = timedelta(minutes=10)


class Drift:
    """Once at start and after every merge: the gates that do not run main's ops table get it signed."""

    def __init__(self, token: str, where: tuple[str, str], ops: Ops, enablings: Enablings) -> None:
        self.token = token
        self.repository, self.path = where
        self.ops = ops
        self.enablings = enablings
        self.due: datetime | None = datetime.now(UTC)

    def soon(self) -> None:
        self.due = datetime.now(UTC)

    def poll(self) -> None:
        now = datetime.now(UTC)
        if self.due is None or now < self.due:
            return
        self.due = now + RETRY_AFTER
        commit = head_commit(self.token, self.repository)
        table = file_at(self.token, self.repository, self.path, commit)
        if table is None:
            raise RuntimeError(f"{self.repository} has no {self.path} on main")
        running = {host: self.running(host) for host in tomllib.loads(table)["hosts"]}
        if None in running.values():
            return
        stale = [host for host, digest in running.items() if digest != digest_of(table)]
        if stale and digest_of(table) not in self.enablings.digests():
            logger.info(f"The ops table of {commit[:7]} is not the one {', '.join(stale)} run yet")
            self.enablings.enable(commit, table, stale, changed_verbs(self.version(running[stale[0]]), table))
        self.due = None

    def running(self, host: str) -> str | None:
        code, output = self.ops.call(host, GATE_TABLE)
        found = DIGEST.search(output)
        return found[0] if code == 0 and found is not None else None

    def version(self, digest: str | None) -> str | None:
        for commit in path_commits(self.token, self.repository, self.path):
            table = file_at(self.token, self.repository, self.path, commit)
            if table is not None and digest_of(table) == digest:
                return table
        return None
