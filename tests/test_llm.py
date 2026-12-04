import pytest

from observatory import llm


def test_validate_base_url_accepts_internal_http():
    assert llm.validate_base_url("http://llm:11434") == "http://llm:11434"
    assert llm.validate_base_url("http://127.0.0.1:11434/") == "http://127.0.0.1:11434"


@pytest.mark.parametrize(
    "url",
    ["https://llm:11434", "http://evil.example", "http://user:pass@llm:11434", "http://llm:11434/api"],
)
def test_validate_base_url_rejects_non_internal(url):
    with pytest.raises(ValueError, match="internal HTTP"):
        llm.validate_base_url(url)


def test_ollama_llm_posts_and_returns_text():
    seen = {}

    def post(url, payload, timeout):
        seen.update(url=url, payload=payload, timeout=timeout)
        return {"response": "hello"}

    call = llm.ollama_llm(model="m", base_url="http://llm:11434", post=post)
    assert call("hi") == "hello"
    assert seen["url"] == "http://llm:11434/api/generate"
    assert seen["payload"] == {"model": "m", "prompt": "hi", "stream": False}


def test_ollama_llm_validates_model_and_prompt():
    with pytest.raises(ValueError, match="model"):
        llm.ollama_llm(model="  ")
    call = llm.ollama_llm(post=lambda *args: {"response": "x"})
    with pytest.raises(ValueError, match="prompt"):
        call("   ")
    with pytest.raises(RuntimeError, match="no text"):
        llm.ollama_llm(post=lambda *args: {"response": ""})("hi")


def test_build_llm_from_env_is_opt_in():
    assert llm.build_llm_from_env(env={}) is None
    call = llm.build_llm_from_env(
        env={"OBSERVATORY_LLM_URL": "http://llm:11434", "OBSERVATORY_LLM_MODEL": "m"},
        post=lambda *args: {"response": "y"},
    )
    assert call("q") == "y"
