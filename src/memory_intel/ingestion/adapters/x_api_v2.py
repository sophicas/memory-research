"""Official X API v2 adapter — strictly gated behind approval_status AND X_BEARER_TOKEN."""

from __future__ import annotations

import json
from typing import Any

from memory_intel.ingestion.base import BaseSourceAdapter, FetchResult, utc_now_rfc3339
from memory_intel.ingestion.errors import AdapterFetchError, BlockedSourceError


class XApiV2Adapter(BaseSourceAdapter):
    """Official X API v2 adapter for recent search and user timelines.

    This adapter enforces a strict dual gate before ANY HTTP call:
    1. ``config.approval_status != "blocked"`` (and ``config.status != "blocked"``)
    2. ``X_BEARER_TOKEN`` environment variable must be present and non-empty.

    Offline response parsing via :meth:`parse` is always available for mocked tests.
    """

    source_id = "qual_x_api_v2"
    default_min_interval_s = 2.0
    requires_api_key_env = "X_BEARER_TOKEN"
    default_ext = "json"
    base_url = "https://api.x.com/2"

    def _enforce_x_guards(self) -> str:
        if self.config.is_blocked:
            raise BlockedSourceError(
                self.config.source_id,
                "X API v2 is blocked in config (paid tier approval and handle list required).",
            )
        token = self._require_env_var(
            "X_BEARER_TOKEN",
            "X_BEARER_TOKEN is not set in environment; X API v2 calls are blocked.",
        )
        return token

    def fetch(
        self,
        vintage: str,
        *,
        mode: str = "recent_search",
        query: str | None = None,
        user_id: str | None = None,
        max_results: int = 10,
        **kwargs: Any,
    ) -> FetchResult:
        token = self._enforce_x_guards()
        if mode == "recent_search":
            if not query:
                raise ValueError("query is required for recent_search mode")
            url = f"{self.base_url}/tweets/search/recent"
            params: dict[str, Any] = {
                "query": query,
                "max_results": max(10, min(100, int(max_results))),
                "tweet.fields": "created_at,author_id,public_metrics,lang",
                "expansions": "author_id",
                "user.fields": "username,name,verified",
            }
        elif mode == "user_timeline":
            if not user_id:
                raise ValueError("user_id is required for user_timeline mode")
            url = f"{self.base_url}/users/{user_id}/tweets"
            params = {
                "max_results": max(5, min(100, int(max_results))),
                "tweet.fields": "created_at,author_id,public_metrics,lang",
                "expansions": "author_id",
                "user.fields": "username,name,verified",
            }
        else:
            raise ValueError(f"Unsupported X API v2 mode: {mode!r}")

        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        }
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content)
        return FetchResult(
            source_id=self.config.source_id,
            vintage=vintage,
            url=url,
            params=params,
            http_status=response.status_code,
            content_type=response.headers.get("Content-Type"),
            body=response.content,
            retrieved_at=utc_now_rfc3339(),
            is_synthetic=self.is_mocked_or_synthetic,
            records=records,
        )

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        """Parse an X API v2 JSON response into isolated qualitative lead dicts."""
        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AdapterFetchError(self.config.source_id, f"Invalid JSON payload: {exc}") from exc

        if not isinstance(payload, dict):
            raise AdapterFetchError(self.config.source_id, "Expected JSON object response")

        users_by_id: dict[str, dict[str, Any]] = {}
        includes = payload.get("includes") or {}
        for user in includes.get("users") or []:
            if isinstance(user, dict) and user.get("id"):
                users_by_id[str(user["id"])] = user

        records: list[dict[str, Any]] = []
        for tweet in payload.get("data") or []:
            if not isinstance(tweet, dict):
                continue
            tweet_id = str(tweet.get("id", ""))
            author_id = str(tweet.get("author_id", "")) if tweet.get("author_id") else None
            author = users_by_id.get(author_id or "", {})
            username = author.get("username")
            post_url = (
                f"https://x.com/{username}/status/{tweet_id}"
                if username and tweet_id
                else (f"https://x.com/i/web/status/{tweet_id}" if tweet_id else None)
            )
            records.append(
                {
                    "source_id": self.config.source_id,
                    "source_tier": "qualitative_lead",
                    "tag": "UNVERIFIED_LEAD",
                    "post_id": tweet_id,
                    "author_id": author_id,
                    "username": username,
                    "author_name": author.get("name"),
                    "text": tweet.get("text"),
                    "created_at": tweet.get("created_at"),
                    "lang": tweet.get("lang"),
                    "public_metrics": tweet.get("public_metrics") or {},
                    "url": post_url,
                }
            )
        return records
