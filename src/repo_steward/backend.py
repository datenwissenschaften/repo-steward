import httpx

TABLES = "/maintainer/ops-tables/{commit}"
TIMEOUT_SECONDS = 30.0


# the backend holds the signing key: it signs a merged ops table only after it checked the table's reach itself
class Backend:
    def __init__(self, api: str, key: str) -> None:
        self.api = api
        self.headers = {"X-API-Key": key}

    def sign_table(self, commit: str) -> None:
        with httpx.Client(base_url=self.api, headers=self.headers, timeout=TIMEOUT_SECONDS) as backend:
            backend.post(TABLES.format(commit=commit)).raise_for_status()
