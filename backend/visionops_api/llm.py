"""The language model, behind one small class so that the provider can change without touching the assistant."""
import json
import logging

import httpx

from .errors import Problem

log = logging.getLogger("visionops")
LARGE, SMALL = "openai/gpt-oss-120b", "openai/gpt-oss-20b"


class Groq:
    def __init__(self, key: str, transport=None):
        self._client = httpx.Client(base_url="https://api.groq.com/openai/v1/", timeout=60, transport=transport,
                                    headers={"Authorization": f"Bearer {key}"})

    def ask(self, system: str, user: str, name: str, schema: dict, models=(LARGE, SMALL),
            max_tokens: int = 1500) -> tuple[dict, str, int]:
        """Returns the reply in the given shape, the model that wrote it and the tokens used.

        Each model has its own free limit, so when one is used up the next is tried.
        """
        for model in models:
            body = {
                "model": model, "temperature": 0, "reasoning_effort": "low", "include_reasoning": False,
                "max_completion_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "response_format": {"type": "json_schema",
                                    "json_schema": {"name": name, "strict": True, "schema": schema}},
            }
            try:
                response = self._client.post("chat/completions", json=body)
            except httpx.HTTPError as error:
                log.error("Language model unreachable: %s", type(error).__name__)
                raise Problem(503, "llm_unavailable", "The language model could not be reached. Try again.") from None
            if response.status_code in (413, 429):  # the free limit of this model
                log.warning("Limit reached for %s", model)
                continue
            if response.status_code in (401, 403):
                raise Problem(503, "llm_key_rejected", "Groq refused the key. Check GROQ_API_KEY in the app's secrets.")
            if response.is_error:
                log.error("Language model error %s: %s", response.status_code, response.text[:300])
                raise Problem(503, "llm_error", "The language model could not answer. Try again.")
            try:
                reply = response.json()
                content = json.loads(reply["choices"][0]["message"]["content"])
                return content, model, (reply.get("usage") or {}).get("total_tokens", 0)
            except (ValueError, KeyError, IndexError, TypeError):
                log.error("Unreadable reply from %s", model)
                raise Problem(503, "llm_error", "The language model gave an unreadable answer. Try again.") from None
        raise Problem(503, "llm_limit", "The free limit of the language model is used up for now. Try again in a "
                                        "minute. If that does not help, try again tomorrow.")
