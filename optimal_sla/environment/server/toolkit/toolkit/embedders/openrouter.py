"""OpenRouter embedding provider."""

from __future__ import annotations

import os

from toolkit import config


class OpenRouterEmbedder:
    """Embed texts via OpenRouter's API.

    Args:
        model: Embedding model ID (e.g. "openai/text-embedding-3-small").
        api_key: OpenRouter API key. Falls back to OPENROUTER_API_KEY env var.
        timeout: Request timeout in seconds.
    """

    def __init__(
        self,
        model: str = config.DEFAULT_EMBEDDING_MODEL,
        api_key: str | None = None,
        timeout: float = config.EMBEDDING_TIMEOUT_S,
    ):
        self.model = model
        self.timeout = timeout
        self._api_key = api_key or os.environ.get(config.ENV_OPENROUTER_API_KEY)
        self.last_usage: dict[str, int | float] | None = None

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a list of texts, return a list of vectors.

        Raises:
            ValueError: If no API key is configured.
            requests.HTTPError: If the API returns an error.
        """
        import requests

        if not self._api_key:
            raise ValueError(
                f"{config.ENV_OPENROUTER_API_KEY} not set. "
                "Pass api_key= or set the env var. "
                f"Get one at {config.OPENROUTER_KEYS_URL}"
            )

        response = requests.post(
            f"{config.OPENROUTER_BASE_URL}/embeddings",
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            json={"model": self.model, "input": texts},
            timeout=self.timeout,
        )
        response.raise_for_status()
        data = response.json()
        self.last_usage = _parse_usage(data.get("usage"))

        return _embeddings_by_input_index(data["data"], input_count=len(texts))


def _embeddings_by_input_index(
    items: list[dict],
    *,
    input_count: int,
) -> list[list[float]]:
    if len(items) != input_count:
        raise ValueError(
            f"embedding response returned {len(items)} items for {input_count} inputs"
        )
    return [item["embedding"] for item in sorted(items, key=lambda item: item["index"])]


def _parse_usage(raw: object) -> dict[str, int | float] | None:
    if not isinstance(raw, dict):
        return None
    usage: dict[str, int | float] = {}
    for key in ("prompt_tokens", "total_tokens"):
        value = raw.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            usage[key] = value
    cost = raw.get("cost")
    if isinstance(cost, int | float) and not isinstance(cost, bool):
        usage["cost"] = float(cost)
    return usage or None
