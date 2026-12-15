"""Database access through Supabase's REST interface, using the secret key."""
import logging

import httpx

from .errors import Problem

log = logging.getLogger("visionops")


class Database:
    def __init__(self, rest_url: str, secret_key: str):
        # Supabase secret keys go in the apikey header, never in Authorization.
        self._client = httpx.Client(
            base_url=rest_url.rstrip("/") + "/", headers={"apikey": secret_key}, timeout=20
        )

    def _send(self, method: str, path: str, **kwargs):
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.HTTPError as error:
            log.error("Database unreachable: %s", type(error).__name__)
            raise Problem(503, "database_unavailable", "The database could not be reached. Try again.") from None
        if response.is_success:
            return response.json() if response.content else None
        try:
            detail = response.json()
        except ValueError:
            detail = {}
        # Our SQL functions raise PT404 and PT409 with messages written for users.
        if str(detail.get("code", "")).startswith("PT"):
            raise Problem(response.status_code, "rejected", detail["message"])
        log.error("Database error %s: %s", response.status_code, detail.get("message"))
        code = {401: "database_key_rejected", 403: "database_key_rejected",
                404: "database_not_set_up"}.get(response.status_code, "database_error")
        raise Problem(503, code, "The database could not complete this. Try again shortly.")

    def select(self, table: str, **params) -> list[dict]:
        return self._send("GET", table, params=params)

    def one(self, table: str, what: str, **params) -> dict:
        rows = self.select(table, limit=1, **params)
        if not rows:
            raise Problem(404, "not_found", f"That {what} does not exist.")
        return rows[0]

    def call(self, function: str, **args):
        return self._send("POST", f"rpc/{function}", json=args)
