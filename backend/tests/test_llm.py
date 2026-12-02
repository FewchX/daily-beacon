"""GeminiLLM asks the next model when one fails (no network: the Gemini client is a fake)."""
from types import SimpleNamespace

import httpx
import pytest

from app import llm as llm_module
from app.llm import GeminiLLM, LLMError, LLMRateLimit


class ApiError(Exception):
    def __init__(self, code: int):
        super().__init__(f"error {code}")
        self.code = code


class FakeModels:
    def __init__(self, failures: dict):
        self.failures = failures      # model -> HTTP code it fails with, or an exception
        self.calls: list[str] = []

    def generate_content(self, model, contents, config):
        self.calls.append(model)
        failure = self.failures.get(model)
        if isinstance(failure, Exception):
            raise failure
        if failure:
            raise ApiError(failure)
        return SimpleNamespace(text=f"answer from {model}")


def make_llm(failures: dict, models=("best", "second", "third")) -> GeminiLLM:
    llm = GeminiLLM.__new__(GeminiLLM)   # skip __init__: it would create a real Gemini client
    llm._client = SimpleNamespace(models=FakeModels(failures))
    llm.models = list(models)
    llm.embedding_model = "embed"
    llm._failed_at = {}
    return llm


def test_the_first_model_answers_when_it_works():
    llm = make_llm({})
    assert llm.generate("system", "question") == "answer from best"
    assert llm._client.models.calls == ["best"]


@pytest.mark.parametrize("failure", [503, 504, 429, 403, 404,
                                     httpx.RemoteProtocolError("Server disconnected without sending a response.")])
def test_a_failing_model_is_skipped_for_a_while(failure):
    llm = make_llm({"best": failure})
    assert llm.generate("system", "q1") == "answer from second"
    assert llm.generate("system", "q2") == "answer from second"
    assert llm._client.models.calls == ["best", "second", "second"]  # "best" is not asked again at once
    assert llm.model == "second"


def test_a_failed_model_is_tried_first_again_later(monkeypatch):
    llm = make_llm({"best": 503})
    llm.generate("system", "q1")
    later = llm_module.time.monotonic() + llm_module.SKIP_SECONDS + 1
    monkeypatch.setattr(llm_module.time, "monotonic", lambda: later)
    assert llm.model == "best"


def test_rate_limit_on_every_model():
    llm = make_llm({"best": 429, "second": 429, "third": 429})
    with pytest.raises(LLMRateLimit):
        llm.generate("system", "q")


def test_other_errors_on_every_model():
    llm = make_llm({"best": 500, "second": 500, "third": 400})
    with pytest.raises(LLMError, match="400"):
        llm.generate("system", "q")
