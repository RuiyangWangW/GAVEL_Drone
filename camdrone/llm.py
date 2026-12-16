"""OpenAI-compatible client for the local Qwen3.8-27B server, with every prompt and reply logged."""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def endpoint() -> tuple[str, str]:
    return (os.environ.get("CAMDRONE_LLM_BASE_URL", "http://127.0.0.1:18766/v1"),
            os.environ.get("CAMDRONE_LLM_MODEL", "qwen3.8-27b"))


def server_models(base_url: str) -> list[str] | None:
    """The server's model list, or None when no server answers."""
    import openai
    try:
        client = openai.OpenAI(base_url=base_url, api_key="EMPTY", timeout=5.0, max_retries=0)
        return [m.id for m in client.models.list().data]
    except Exception:
        return None


def ensure_server() -> bool:
    """Ask the server for its model list; if none answers, start one with vLLM on the endpoint's port and wait.
    Returns True when this call launched the server (the caller stops it with stop_server())."""
    from urllib.parse import urlparse
    base_url, model = endpoint()
    models = server_models(base_url)
    if models is not None:
        if model not in models:
            raise RuntimeError(f"LLM server at {base_url} serves {models}, not {model}")
        return False
    env = {**os.environ, "LLM_PORT": str(urlparse(base_url).port), "CAMDRONE_LLM_MODEL": model}
    # exit 0: launched and ready; exit 10: a server of ours was already up or starting and is now ready
    rc = subprocess.run(["bash", str(REPO / "scripts" / "llm_server.sh"), "start"], env=env).returncode
    if rc not in (0, 10):
        raise RuntimeError(f"llm_server.sh start failed with exit code {rc}")
    started = rc == 0
    models = server_models(base_url)
    if models is None or model not in models:
        if started:
            stop_server()
        raise RuntimeError(f"LLM server at {base_url} did not come up with {model}")
    return started


def stop_server() -> None:
    subprocess.run(["bash", str(REPO / "scripts" / "llm_server.sh"), "stop"], check=False)


class LLM:
    def __init__(self, log_path=None, temperature: float = 0.0, max_tokens: int = 2048):
        import openai
        self.base_url, self.model = endpoint()
        self.client = openai.OpenAI(base_url=self.base_url, api_key="EMPTY", timeout=600.0, max_retries=1)
        self.log_path = Path(log_path) if log_path else None   # run() sets one per run
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.calls = 0

    def chat_json(self, stage: str, messages: list[dict], schema: dict, schema_name: str) -> str:
        """One chat call constrained to `schema`; returns the reply text (logged with the prompt)."""
        t0 = time.time()
        record = {"stage": stage, "model": self.model, "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
                  "temperature": self.temperature, "messages": messages}
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
                response_format={"type": "json_schema",
                                 "json_schema": {"name": schema_name, "schema": schema, "strict": True}},
                extra_body={"chat_template_kwargs": {"enable_thinking": False}},
            )
            reply = response.choices[0].message.content or ""
            record.update(reply=reply, finish_reason=response.choices[0].finish_reason,
                          usage=response.usage.model_dump() if response.usage else None)
            return reply
        except Exception as e:
            record.update(reply=None, error=f"{type(e).__name__}: {e}")
            raise
        finally:
            self.calls += 1
            record["latency_s"] = round(time.time() - t0, 3)
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a") as f:
                f.write(json.dumps(record) + "\n")
