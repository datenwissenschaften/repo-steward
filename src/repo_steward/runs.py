from datetime import UTC, datetime

import httpx
from loguru import logger

TIMEOUT_SECONDS = 30.0


def publish_run(api: str, upload_key: str, name: str, pull_requests: int, resolved_issues: int) -> None:
    run = {
        "finished_at": datetime.now(UTC).isoformat(),
        "pull_requests": pull_requests,
        "resolved_issues": resolved_issues,
    }
    try:
        response = httpx.put(
            f"{api}/maintainer/runs/{name}", json=run, headers={"X-API-Key": upload_key}, timeout=TIMEOUT_SECONDS
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        logger.warning(f"Run {name} was not recorded by the backend: {error!r}")
        return
    logger.info(f"Run {name} published: {pull_requests} pull requests, {resolved_issues} issues resolved")
