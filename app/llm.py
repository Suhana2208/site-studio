"""The two model providers behind one small interface.

Claude writes the whole site in one request. Local models are far smaller, so the agent gives
them one part at a time (`whole_site` tells it which way to go).
"""

import json
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from functools import lru_cache
from math import sqrt
from time import monotonic
from typing import Protocol, TypeVar

import anthropic
import httpx
from pydantic import BaseModel, ValidationError

from app import config
from app.schema import strict_schema

T = TypeVar("T", bound=BaseModel)
Messages = list[dict[str, str]]


class LLMError(Exception):
    """The message is shown to the user."""


class LLM(Protocol):
    label: str
    whole_site: bool  # can write all the content in one request
    source_chars: int  # how much document text fits in one request
    passages: int  # how many retrieved passages to give it per question

    def structured(self, system: str, prompt: str, schema: type[T]) -> T: ...

    def stream(self, system: str, messages: Messages) -> Iterator[str]: ...


# Claude --------------------------------------------------------------------


class ClaudeLLM:
    whole_site = True
    source_chars = 1_500_000
    passages = 8

    def __init__(self, client: anthropic.Anthropic | None = None):
        self.client = client or anthropic.Anthropic()
        self.label = config.CLAUDE_MODEL

    def _request(self, system: str, messages: Messages, max_tokens: int, output_config: dict):
        return self.client.beta.messages.stream(
            model=config.CLAUDE_MODEL,
            max_tokens=max_tokens,
            system=system,
            messages=messages,
            output_config=output_config,
            # If a safety classifier declines a request, retry it on the recommended model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )

    def structured(self, system: str, prompt: str, schema: type[T]) -> T:
        output_format = {"type": "json_schema", "schema": strict_schema(schema)}
        for _ in range(2):  # A reply that missed the schema can succeed when sent again.
            with _claude_errors():
                with self._request(
                    system,
                    [{"role": "user", "content": prompt}],
                    max_tokens=32_000,
                    output_config={"effort": "medium", "format": output_format},
                ) as stream:
                    message = stream.get_final_message()
            if message.stop_reason != "schema_enforcement_failed":
                break
        if message.stop_reason == "refusal":
            raise LLMError("Claude declined to work with this document.")
        if message.stop_reason != "end_turn":
            raise LLMError("Claude couldn't finish writing the content. Try again.")
        text = next(b.text for b in reversed(message.content) if b.type == "text")
        return schema.model_validate_json(text)

    def stream(self, system: str, messages: Messages) -> Iterator[str]:
        with _claude_errors():
            with self._request(system, messages, 4_000, {"effort": "low"}) as stream:
                yield from stream.text_stream
                if stream.get_final_message().stop_reason == "refusal":
                    yield "I can't help with that question."


@contextmanager
def _claude_errors():
    try:
        yield
    except anthropic.AuthenticationError as error:
        raise LLMError("Claude didn't accept the credentials. Check the API key or sign in again.") from error
    except anthropic.PermissionDeniedError as error:
        raise LLMError("These Claude credentials don't have permission to do this.") from error
    except anthropic.NotFoundError as error:
        raise LLMError(f"The model {config.CLAUDE_MODEL} isn't available to this account.") from error
    except anthropic.RateLimitError as error:
        raise LLMError("Claude's rate limit was reached. Wait a minute and try again.") from error
    except anthropic.APIStatusError as error:
        raise LLMError(f"Claude returned an error: {error.message}") from error
    except anthropic.APIConnectionError as error:
        raise LLMError("Claude couldn't be reached. Check the internet connection.") from error


def _has_claude_credentials() -> bool:
    client = anthropic.Anthropic()
    return bool(client.api_key or client.auth_token or client.credentials)


# Ollama --------------------------------------------------------------------


class OllamaLLM:
    whole_site = False
    source_chars = 15_000
    passages = 5

    def __init__(self):
        self.label = config.OLLAMA_MODEL
        self.client = httpx.Client(base_url=config.OLLAMA_URL, timeout=httpx.Timeout(300, connect=5))

    def warm_up(self) -> None:
        """Load the model ahead of the first question, which would otherwise wait for it."""
        with suppress(httpx.HTTPError):  # With no messages at all, Ollama loads the model and stops.
            self.client.post("/api/chat", json=self._body([]))

    def _body(self, messages: Messages, temperature: float = 0.1, longest: int = 500) -> dict:
        return {
            "model": config.OLLAMA_MODEL,
            "messages": messages,
            "keep_alive": "30m",
            "options": {"num_ctx": 8192, "temperature": temperature, "num_predict": longest},
        }

    def structured(self, system: str, prompt: str, schema: type[T]) -> T:
        for temperature in (0.1, 0.5):  # Loosen up once if the first try runs off the rails.
            body = self._body(
                [{"role": "system", "content": system}, {"role": "user", "content": prompt}], temperature, 2400
            )
            with _ollama_errors():
                response = self.client.post(
                    "/api/chat", json=body | {"stream": False, "format": strict_schema(schema)}
                )
                response.raise_for_status()
            try:
                return schema.model_validate_json(response.json()["message"]["content"])
            except ValidationError:
                continue
        raise LLMError(f"{self.label} couldn't fill in this part of the site. Try again.")

    def stream(self, system: str, messages: Messages) -> Iterator[str]:
        body = self._body([{"role": "system", "content": system}, *messages])
        with _ollama_errors():
            with self.client.stream("POST", "/api/chat", json=body) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if text := json.loads(line).get("message", {}).get("content"):
                        yield text


@contextmanager
def _ollama_errors():
    try:
        yield
    except httpx.HTTPStatusError as error:
        raise LLMError(f"Ollama returned an error (status {error.response.status_code}).") from error
    except httpx.TimeoutException as error:
        raise LLMError("The local model took too long to answer. Try again.") from error
    except httpx.HTTPError as error:
        raise LLMError("Ollama isn't running. Start Ollama and try again.") from error


def _ollama_models() -> list[str] | None:
    """Names of the downloaded models, or None when Ollama isn't running."""
    try:
        response = httpx.get(f"{config.OLLAMA_URL}/api/tags", timeout=3)
        return [model["name"] for model in response.raise_for_status().json()["models"]]
    except httpx.HTTPError:
        return None


def _is_downloaded(name: str, models: list[str] | None) -> bool:
    return bool(models) and (name if ":" in name else f"{name}:latest") in models


# Choosing a provider -------------------------------------------------------


@lru_cache(maxsize=1)
def _claude() -> ClaudeLLM:
    return ClaudeLLM()


@lru_cache(maxsize=1)
def _ollama() -> OllamaLLM:
    return OllamaLLM()


def get_llm() -> LLM:
    if config.LLM_PROVIDER in ("auto", "claude") and _has_claude_credentials():
        return _claude()
    if config.LLM_PROVIDER == "claude":
        raise LLMError("No Claude credentials were found. The README explains how to add them.")
    models = _ollama_models()
    if models is None:
        raise LLMError("No model is available. Start Ollama, or add Claude credentials (see the README).")
    if not _is_downloaded(config.OLLAMA_MODEL, models):
        raise LLMError(f"Ollama is running but doesn't have {config.OLLAMA_MODEL}. "
                       f"Run: ollama pull {config.OLLAMA_MODEL}")
    return _ollama()


def warm_up() -> None:
    """Get a local model into memory before the first question arrives."""
    try:
        llm = get_llm()
    except LLMError:
        return
    if isinstance(llm, OllamaLLM):
        llm.warm_up()


def status() -> dict:
    """What the studio shows about the model in use."""
    semantic = _is_downloaded(config.EMBED_MODEL, _ollama_models())
    try:
        llm = get_llm()
    except LLMError as error:
        return {"ready": False, "problem": str(error), "semantic_search": semantic}
    return {
        "ready": True,
        "model": llm.label,
        "local": isinstance(llm, OllamaLLM),
        "semantic_search": semantic,
    }


# Embeddings ----------------------------------------------------------------


_embedding_pause_until = 0.0


def embed(texts: list[str], purpose: str) -> list[list[float]] | None:
    """Unit-length vectors for `texts`, or None when no embedding model is available.

    `purpose` is "document" or "query"; nomic-embed-text is trained with these prefixes.
    After a failure, skip trying for a while: a refused connection takes seconds on Windows.
    """
    global _embedding_pause_until
    if monotonic() < _embedding_pause_until:
        return None
    vectors: list[list[float]] = []
    try:
        for start in range(0, len(texts), 32):
            batch = [f"search_{purpose}: {text}" for text in texts[start : start + 32]]
            response = httpx.post(
                f"{config.OLLAMA_URL}/api/embed",
                json={"model": config.EMBED_MODEL, "input": batch, "keep_alive": "30m"},
                timeout=httpx.Timeout(120, connect=3),
            )
            vectors += response.raise_for_status().json()["embeddings"]
    except httpx.HTTPError:
        _embedding_pause_until = monotonic() + 30
        return None
    return [[x / (sqrt(sum(v * v for v in vector)) or 1) for x in vector] for vector in vectors]
