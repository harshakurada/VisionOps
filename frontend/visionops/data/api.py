"""HTTP client for the VisionOps backend. Paths follow docs/api-contract.md."""
import httpx

from .provider import ApiError

UNREADABLE = "The server sent a reply this page could not read."
KINDS = ("inspections", "incidents", "agent_runs", "automation_runs", "approvals")


class ApiProvider:
    live = True

    def __init__(self, base_url: str, token: str | None = None, transport=None):
        self._options = {
            "base_url": base_url.rstrip("/") + "/",
            "headers": {"Authorization": f"Bearer {token}"} if token else {},
            "timeout": httpx.Timeout(150, connect=15),
            "follow_redirects": True,
            "transport": transport,
        }

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            with httpx.Client(**self._options) as client:
                response = client.request(method, path, **kwargs)
        except httpx.TimeoutException:
            raise ApiError("The server took too long to answer. It may be starting up, so try again.") from None
        except httpx.HTTPError:
            raise ApiError("The server could not be reached. Check your connection and try again.") from None
        if response.is_error:
            try:
                body = response.json()
            except ValueError:
                raise ApiError(UNREADABLE) from None
            error = body.get("error") if isinstance(body, dict) else None
            error = error if isinstance(error, dict) else {}
            raise ApiError(
                error.get("message", f"The request failed (status {response.status_code})."),
                error.get("request_id"),
            )
        return response

    def _send(self, method: str, path: str, **kwargs):
        response = self._request(method, path, **kwargs)
        try:
            body = response.json() if response.content else {}
        except ValueError:
            raise ApiError(UNREADABLE) from None
        if not isinstance(body, dict):
            raise ApiError(UNREADABLE)
        return body

    def _items(self, path: str) -> list[dict]:
        items = self._send("GET", path).get("items")
        if not isinstance(items, list):
            raise ApiError(UNREADABLE)
        return items

    # Reads
    def dashboard(self):
        return self._send("GET", "dashboard/summary")

    def assets(self):
        return self._items("assets")

    def inspections(self):
        return self._items("inspections")

    def inspection(self, inspection_id):
        return self._send("GET", f"inspections/{inspection_id}")

    def anomalies(self):
        return self._items("anomalies")

    def users(self):
        return self._items("users")

    def check_system(self, part):
        return self._send("POST", f"system/checks/{part}")

    def backup(self) -> bytes:
        return self._request("GET", "backup").content

    def api_endpoints(self):
        """What the running backend offers, from its own description."""
        paths = self._send("GET", "openapi.json").get("paths", {})
        return [{"method": method.upper(), "path": path, "what": facts.get("description") or facts.get("summary", "")}
                for path, methods in paths.items() for method, facts in methods.items()]

    def inspection_picture(self, inspection_id, view="original") -> bytes:
        return self._request("GET", f"inspections/{inspection_id}/file", params={"view": view}).content

    def frames(self, inspection_id):
        return self._items(f"inspections/{inspection_id}/frames")

    def frame_picture(self, inspection_id, timestamp_ms) -> bytes:
        return self._request("GET", f"inspections/{inspection_id}/frames/{timestamp_ms}/file").content

    def videos(self):
        return self._items("videos")

    def video_file(self, video_id) -> bytes:
        return self._request("GET", f"videos/{video_id}/file").content

    def models(self):
        return self._items("models")

    def documents(self):
        return self._items("documents")

    def agent_runs(self):
        return self._items("agent/runs")

    def agent_run(self, run_id):
        return self._send("GET", f"agent/runs/{run_id}")

    def notifications(self):
        return self._items("notifications")

    def approvals(self):
        return self._items("approvals")

    def incidents(self):
        return self._items("incidents")

    def incident(self, incident_id):
        return self._send("GET", f"incidents/{incident_id}")

    def technicians(self):
        return self._items("technicians")

    def priority_rules(self):
        return self._items("priority-rules")

    def automations(self):
        return self._items("automations")

    def automation_runs(self, rule_id):
        return self._items(f"automations/{rule_id}/runs")

    def experiments(self):
        return self._items("experiments")

    def analytics(self, start, end, asset_ids=()):
        body = self._send("GET", "analytics", params={"start": start.isoformat(), "end": end.isoformat(),
                                                       "asset_id": list(asset_ids)})
        if not all(isinstance(body.get(k), list) for k in KINDS):
            raise ApiError(UNREADABLE)
        return body

    def audit_logs(self):
        return self._items("audit-logs")

    def datasets(self):
        return self._items("datasets")

    def dataset_stats(self, dataset_id):
        return self._items(f"datasets/{dataset_id}/stats")

    def dataset_images(self, dataset_id, limit=25, offset=0, **filters):
        """One page of image records, as {"items": [...], "total": n}."""
        params = {"limit": limit, "offset": offset, **{k: v for k, v in filters.items() if v}}
        return self._send("GET", f"datasets/{dataset_id}/images", params=params)

    def dataset_picture(self, image_id, view="original", size=512) -> bytes:
        return self._request("GET", f"dataset-images/{image_id}/file", params={"view": view, "size": size}).content

    # Writes
    def load_dataset(self, dataset_id):
        return self._send("POST", f"datasets/{dataset_id}/load")

    def load_results(self):
        return self._send("POST", "experiments/import")

    def create_asset(self, payload):
        return self._send("POST", "assets", json=payload)

    def create_incident(self, payload):
        return self._send("POST", "incidents", json=payload)

    def update_incident(self, incident_id, payload):
        return self._send("PATCH", f"incidents/{incident_id}", json=payload)

    def verify_inspection(self, inspection_id, verdict):
        return self._send("POST", f"inspections/{inspection_id}/verdict", json={"verdict": verdict})

    def propose_ticket(self, incident_id, description):
        return self._send("POST", f"incidents/{incident_id}/proposal", json={"description": description})

    def update_user(self, user_id, payload):
        return self._send("PATCH", f"users/{user_id}", json=payload)

    def create_technician(self, payload):
        return self._send("POST", "technicians", json=payload)

    def update_technician(self, technician_id, payload):
        return self._send("PATCH", f"technicians/{technician_id}", json=payload)

    def decide(self, approval_id, decision, reason):
        return self._send(
            "POST", f"approvals/{approval_id}/decision", json={"decision": decision, "reason": reason}
        )

    def create_automation(self, payload):
        return self._send("POST", "automations", json=payload)

    def set_automation(self, rule_id, enabled):
        return self._send("PATCH", f"automations/{rule_id}", json={"is_enabled": enabled})

    # Model-backed actions
    def inspect_image(self, name, content, mime, asset_id, source):
        return self._send(
            "POST", "inspections/image",
            files={"file": (name, content, mime)}, data={"asset_id": asset_id, "source": source},
        )

    def inspect_dataset_image(self, image_id):
        return self._send("POST", f"dataset-images/{image_id}/inspect")

    def check_frame(self, content, asset_id):
        """One live camera frame. The backend does not save it."""
        return self._send("POST", "inspections/check", files={"file": ("frame.jpg", content, "image/jpeg")},
                          data={"asset_id": asset_id})

    def inspect_video(self, asset_id, settings, video_id=None, upload=None):
        """Starts a check of a replay video, or of an uploaded (name, content, type)."""
        data = {"asset_id": asset_id, **settings, **({"video_id": video_id} if video_id else {})}
        return self._send("POST", "inspections/video", data=data, files={"file": upload} if upload else None)

    def upload_document(self, name, content, title, license_name):
        return self._send(
            "POST", "documents",
            files={"file": (name, content, "application/pdf")}, data={"title": title, "license": license_name},
        )

    def delete_document(self, document_id):
        return self._send("DELETE", f"documents/{document_id}")

    def search(self, query, document_id=None, limit=5):
        """Passages from the manuals, closest in meaning first."""
        found = self._send("POST", "search", json={"query": query, "document_id": document_id, "limit": limit})
        return found.get("items", [])

    def ask(self, question, conversation_id=None, asset_id=None):
        return self._send("POST", "assistant/ask", json={
            "question": question, "conversation_id": conversation_id, "asset_id": asset_id})

    def conversations(self):
        return self._items("conversations")

    def conversation(self, conversation_id):
        return self._send("GET", f"conversations/{conversation_id}")

    def start_agent_run(self, incident_id):
        return self._send("POST", "agent/runs", json={"incident_id": incident_id})

    def cancel_agent_run(self, run_id):
        return self._send("POST", f"agent/runs/{run_id}/cancel")
