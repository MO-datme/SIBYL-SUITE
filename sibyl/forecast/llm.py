"""A client for a local, OpenAI-compatible model server (LM Studio by default; Ollama and llama.cpp work too)."""
from __future__ import annotations

import json
import re
import urllib.parse

from sibyl.core import net
from sibyl.core.store import Settings

prefs = Settings("forecast_model", {"server": "http://127.0.0.1:1234/v1", "model": "", "context": 8192, "runs": 3,
                                    "temperature": 0.4, "timeout": 600, "max_tokens": 2500})


class ModelError(Exception):
    pass


def _local_only(url: str) -> str:
    host = urllib.parse.urlparse(url).hostname or ""
    if host not in ("127.0.0.1", "localhost", "::1") and not host.endswith(".local") and \
            not re.match(r"^(10|192\.168|172\.(1[6-9]|2\d|3[01]))\.", host):
        raise ModelError("For privacy the forecast desk only talks to a model server on your own computer or "
                         "local network.")
    return url.rstrip("/")


def list_models() -> list[str]:
    base = _local_only(prefs.get("server"))
    try:
        data = net.get_json(f"{base}/models", timeout=8)
    except net.NetError as e:
        raise ModelError(f"No model server at {base}. In LM Studio, load a model and start the local server. ({e})")
    return [m.get("id") for m in data.get("data", []) if m.get("id")]


def chat(system: str, user: str, schema: dict | None = None, temperature: float | None = None) -> dict:
    base = _local_only(prefs.get("server"))
    model = prefs.get("model")
    if not model:
        models = list_models()
        if not models:
            raise ModelError("The server has no model loaded.")
        model = models[0]
    payload = {"model": model, "temperature": prefs.get("temperature") if temperature is None else temperature,
               "max_tokens": int(prefs.get("max_tokens")),
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if schema:
        payload["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "strict": True,
                                                                             "schema": schema}}
    try:
        data = net.post_json(f"{base}/chat/completions", payload, timeout=float(prefs.get("timeout")))
    except net.NetError as e:
        msg = str(e)
        if e.status == 400:
            msg += ". The prompt may exceed the model's context: lower Context in Settings, or reload the model " \
                   "with a longer context."
        raise ModelError(msg)
    try:
        choice = data["choices"][0]
        text = choice["message"].get("content") or ""
    except (KeyError, IndexError, TypeError):
        raise ModelError(f"Unexpected reply from the server: {str(data)[:200]}")
    if choice.get("finish_reason") == "length":
        raise ModelError("The model ran out of its reply budget. Use an instruct model, or turn its thinking off.")
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    return {"model": data.get("model", model), "text": text, "json": _json(text) if schema else None}


def _json(text: str):
    t = text.strip()
    t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.M).strip()
    try:
        return json.loads(t)
    except ValueError:
        m = re.search(r"\{.*\}", t, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except ValueError:
                pass
    raise ModelError("The model's answer was not valid JSON. Try a stronger instruct model.")
