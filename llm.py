"""One function to ask a Groq model for JSON. Every reply is saved, so a stopped run
can be started again with the same command and carries on without repeating calls."""
import hashlib
import json
import os
import time
import urllib.error
import urllib.request

from news import HERE, load_env

URL = "https://api.groq.com/openai/v1/chat/completions"
CACHE = HERE / "data" / "llm_cache"
CREATOR_MODEL = "openai/gpt-oss-120b"
PLAYER_MODEL = "openai/gpt-oss-20b"
LONGEST_WAIT = 180  # seconds; a longer wait means the daily limit is used up


def obj(**fields):
    """JSON schema for an object in which every field is required."""
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def arr(item):
    return {"type": "array", "items": item}


STR, INT = {"type": "string"}, {"type": "integer"}


def ask(model, system, user, schema, effort="low", max_tokens=3000, temperature=0.0):
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": temperature,
        "seed": 7,
        "reasoning_effort": effort,
        "max_completion_tokens": max_tokens,
        "response_format": {"type": "json_schema", "json_schema": {"name": "reply", "strict": True, "schema": schema}},
    }
    data = json.dumps(body).encode()
    saved = CACHE / f"{hashlib.sha256(data).hexdigest()[:24]}.json"
    if saved.exists():
        return json.loads(saved.read_text(encoding="utf-8"))
    reply = json.loads(send(data))
    CACHE.mkdir(parents=True, exist_ok=True)
    saved.write_text(json.dumps(reply, ensure_ascii=False), encoding="utf-8")
    return reply


def send(data):
    load_env()
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise SystemExit("GROQ_API_KEY is missing. Copy .env.example to .env and fill it in.")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "crossword-engine/1.0"}
    problem = ""
    for attempt in range(8):
        try:
            with urllib.request.urlopen(urllib.request.Request(URL, data, headers), timeout=120) as reply:
                choice = json.load(reply)["choices"][0]
            if choice["finish_reason"] == "stop":
                json.loads(choice["message"]["content"])
                return choice["message"]["content"]
            problem = f"reply ended early ({choice['finish_reason']})"
        except urllib.error.HTTPError as err:
            problem = f"{err.code}: {err.read().decode(errors='replace')[:400]}"
            if err.code == 429:
                wait = float(err.headers.get("retry-after") or 20)
                if wait > LONGEST_WAIT:
                    raise SystemExit(f"Groq daily limit reached. Run the same command again in about "
                                     f"{wait / 60:.0f} minutes; finished work is saved.") from None
                print(f"    (Groq per-minute limit, waiting {wait:.0f}s)", flush=True)
                time.sleep(wait + 1)
                continue
            if err.code not in (400, 500, 502, 503):  # 400 can be a one-off JSON generation failure
                break
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as err:
            problem = str(err)
        if attempt >= 3:
            break
        time.sleep(2 ** attempt)
    raise SystemExit(f"Groq request failed: {problem}")
