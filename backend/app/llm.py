"""Gemini API (google-genai SDK): generate() writes text, embed() turns texts into vectors.

The rest of the backend only calls these two methods, so the tests replace Gemini
with a fake object. Free-tier models are often overloaded or out of their daily
quota, so generate() asks the models of MODELS in turn: a model that fails is
skipped for SKIP_SECONDS and the same request goes to the next one.
"""
import logging
import time

from . import config

log = logging.getLogger(__name__)

MODELS = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite"]
EMBEDDING_MODEL = "gemini-embedding-2"
TIMEOUT_SECONDS = 60
SKIP_SECONDS = 300


class LLMError(RuntimeError):
    """Gemini returned an error (HTTP 502 for the browser)."""


class LLMRateLimit(LLMError):
    """The free-tier quota is used up for now (HTTP 429)."""


class GeminiLLM:
    def __init__(self, api_key: str, model: str = "", embedding_model: str = ""):
        from google import genai
        from google.genai import types

        # without a timeout the SDK would wait for an overloaded model forever
        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=TIMEOUT_SECONDS * 1000))
        self.models = [model] if model else MODELS  # a model set in backend/.env is used alone
        self.embedding_model = embedding_model or EMBEDDING_MODEL
        self._failed_at: dict[str, float] = {}

    @classmethod
    def from_config(cls) -> "GeminiLLM":
        return cls(config.GEMINI_API_KEY, config.GEMINI_MODEL, config.GEMINI_EMBEDDING_MODEL)

    def _order(self) -> list[str]:
        """MODELS in order, but the ones that failed in the last SKIP_SECONDS go last."""
        now = time.monotonic()
        return sorted(self.models, key=lambda m: now - self._failed_at.get(m, float("-inf")) < SKIP_SECONDS)

    @property
    def model(self) -> str:
        """The model the next question goes to."""
        return self._order()[0]

    def generate(self, system: str, prompt: str, temperature: float = 0.0) -> str:
        from google.genai import types

        settings = types.GenerateContentConfig(system_instruction=system, temperature=temperature)
        error = None
        for model in self._order():
            try:
                response = self._client.models.generate_content(model=model, contents=prompt, config=settings)
                return (response.text or "").strip()
            except Exception as exc:  # overloaded, out of quota, not allowed for this key, network error...
                log.warning("Gemini model %s failed: %s", model, exc)
                self._failed_at[model] = time.monotonic()
                error = exc
        raise _llm_error(error)

    def embed(self, texts: list[str], task: str) -> list[list[float]]:
        """task: RETRIEVAL_DOCUMENT for stories and passages, RETRIEVAL_QUERY for a question."""
        from google.genai import types

        # one Content per text: a plain list of strings would be read as ONE text and give one vector
        contents = [types.Content(parts=[types.Part(text=t)]) for t in texts]
        try:
            response = self._client.models.embed_content(
                model=self.embedding_model, contents=contents, config=types.EmbedContentConfig(task_type=task))
        except Exception as exc:
            raise _llm_error(exc) from None
        vectors = [e.values for e in response.embeddings or []]
        if len(vectors) != len(texts):
            raise LLMError(f"{self.embedding_model} returned {len(vectors)} vectors for {len(texts)} texts.")
        return vectors


def _llm_error(exc: Exception) -> LLMError:
    code = getattr(exc, "code", None)
    message = getattr(exc, "message", None) or str(exc)
    if code == 429:
        return LLMRateLimit("The Gemini free-tier limit is reached for now. Wait a minute and ask again.")
    if code in (401, 403):
        return LLMError(f"Gemini refused the request ({code} {message}). Check GEMINI_API_KEY in backend/.env.")
    return LLMError(f"Gemini returned an error: {code or ''} {message}".strip())
