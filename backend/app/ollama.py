"""Async client for the local Ollama server: installed models and streaming chat."""

import json
from urllib.parse import urlparse

import httpx


class OllamaError(Exception):
    """Ollama answered with an error or broke off mid-answer."""


class OllamaUnavailable(OllamaError):
    """Ollama is not running or not reachable."""


class OllamaClient:
    def __init__(self, host: str, timeout: float = 600.0):
        if urlparse(host).hostname not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError(f"refusing non-local Ollama host {host!r}")
        self.host = host.rstrip("/")
        # Generous read timeout: a big model on a slow laptop can pause before its first word.
        self.timeout = httpx.Timeout(timeout, connect=5.0)

    async def installed_models(self) -> set:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.get(f"{self.host}/api/tags")
                resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise OllamaUnavailable(str(exc)) from exc
        return {m.get("name", "") for m in resp.json().get("models", [])}

    async def loaded_models(self) -> list:
        """Models currently in memory: [{name, size, size_vram}]. size_vram > 0 means the graphics card is used."""
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0)) as client:
                resp = await client.get(f"{self.host}/api/ps")
                resp.raise_for_status()
        except httpx.ConnectError as exc:
            raise OllamaUnavailable(str(exc)) from exc
        except httpx.HTTPError as exc:
            raise OllamaError(str(exc)) from exc
        return resp.json().get("models", [])

    async def pull(self, model: str):
        """Downloads a model, yielding Ollama's progress events ({status, digest, total, completed})."""
        # No overall limit (big models take a while), but fail if no progress arrives for 2 minutes.
        timeout = httpx.Timeout(120.0, connect=5.0)
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream("POST", f"{self.host}/api/pull", json={"model": model, "stream": True}) as resp:
                    if resp.status_code != 200:
                        body = (await resp.aread()).decode("utf-8", "replace")
                        raise OllamaError(f"Ollama returned {resp.status_code}: {body[:200]}")
                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        event = json.loads(line)
                        if event.get("error"):
                            raise OllamaError(event["error"])
                        yield event
        except httpx.ConnectError as exc:
            raise OllamaUnavailable(str(exc)) from exc
        except httpx.TimeoutException as exc:
            raise OllamaError("timeout: the download stopped making progress") from exc
        except (httpx.HTTPError, json.JSONDecodeError) as exc:
            raise OllamaError(str(exc)) from exc

    async def delete(self, model: str):
        """Removes a downloaded model. Deleting one that isn't there is not an error."""
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.request("DELETE", f"{self.host}/api/delete", json={"model": model})
        except httpx.ConnectError as exc:
            raise OllamaUnavailable(str(exc)) from exc
        except httpx.HTTPError as exc:
            raise OllamaError(str(exc)) from exc
        if resp.status_code not in (200, 404):
            raise OllamaError(f"Ollama returned {resp.status_code}: {resp.text[:200]}")

    async def stream_chat(self, model: str, messages: list, options: dict):
        """Yields the reply's text pieces as Ollama produces them."""
        payload = {"model": model, "messages": messages, "options": options, "stream": True}
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream("POST", f"{self.host}/api/chat", json=payload) as resp:
                    if resp.status_code != 200:
                        body = (await resp.aread()).decode("utf-8", "replace")
                        raise OllamaError(f"Ollama returned {resp.status_code}: {body[:200]}")
                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        chunk = json.loads(line)
                        if chunk.get("error"):
                            raise OllamaError(chunk["error"])
                        piece = (chunk.get("message") or {}).get("content") or ""
                        if piece:
                            yield piece
                        if chunk.get("done"):
                            return
        except httpx.ConnectError as exc:
            raise OllamaUnavailable(str(exc)) from exc
        except (httpx.HTTPError, json.JSONDecodeError) as exc:
            raise OllamaError(str(exc)) from exc
