"""Keeps inspected photos and heatmaps in a private Supabase storage bucket."""
import logging

import httpx

from .errors import Problem

log = logging.getLogger("visionops")
BUCKET = "inspections"  # created by database/migrations/003_vision.sql


class FileStore:
    def __init__(self, supabase_url: str, secret_key: str, transport=None):
        self._client = httpx.Client(base_url=f"{supabase_url}/storage/v1/object/{BUCKET}/",
                                    headers={"apikey": secret_key}, timeout=30, transport=transport)

    def _request(self, method: str, name: str, **kwargs) -> httpx.Response:
        try:
            return self._client.request(method, name, **kwargs)
        except httpx.HTTPError as error:
            log.error("File storage unreachable: %s", type(error).__name__)
            raise Problem(503, "storage_unavailable", "The file storage could not be reached. Try again.") from None

    def save(self, contents: dict[str, bytes]) -> None:
        for name, content in contents.items():
            response = self._request("POST", name, content=content, headers={"Content-Type": "image/jpeg"})
            if response.is_error:
                log.error("File storage error %s: %s", response.status_code, response.text[:300])
                raise Problem(503, "storage_error", "The photo could not be saved. Check that the newest database "
                                                    "script from the setup guide has been run.")

    def read(self, name: str) -> bytes:
        response = self._request("GET", name)
        if response.is_error:
            log.error("File storage error %s: %s", response.status_code, response.text[:300])
            raise Problem(404, "not_found", "That picture could not be found.")
        return response.content
