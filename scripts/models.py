"""اتصال اختیاری به API مدل‌ها (Claude، GPT و Gemini) تا بستهٔ زمینه همین‌جا اجرا شود.

بدون کلید هم ابزار کامل کار می‌کند: متن کپی و در اشتراک خود کاربر اجرا می‌شود. درخواست فقط با کلیک کاربر فرستاده می‌شود
و هزینه‌اش از حساب API خودش کم می‌شود. کلیدها در .models.json می‌مانند و به مرورگر برنمی‌گردند.
"""
from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.request
from urllib.parse import quote

import oauth
import workspace as ws

WAIT = 600  # مدل‌های استدلالی گاهی چند دقیقه پیش از اولین واژه فکر می‌کنند
MAX_OUT = 64_000
CLAUDE_VERSION = "2026-10-21"
PROVIDERS = {
    "claude": {"title": "Claude", "base": "https://api.anthropic.com/v1", "default": "claude-opus-5-6"},
    "openai": {"title": "GPT", "base": "https://api.openai.com/v1", "default": "gpt-6.3-astra"},
    "gemini": {"title": "Gemini", "base": "https://generativelanguage.googleapis.com/v1beta", "default": "gemini-flash-latest"},
}
# این مدل‌ها پارامتر fallbacks را می‌پذیرند: اگر درخواستی به‌اشتباه رد شود، خود Anthropic آن را با مدل دیگری تمام می‌کند
FALLBACK = {"claude-opus-5-6", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-6", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1"}
# فهرست OpenAI و Gemini مدل‌های صدا، تصویر و embedding را هم دارد
NOT_TEXT = re.compile(r"audio|realtime|image|transcribe|tts|search|codex|instruct|embedding|live|robotics|computer|banana|vision|-\d{4}-\d{2}-\d{2}$|-\d{4}$")
_lock = threading.RLock()


class ModelError(ws.WorkspaceError):
    pass


# ---------- ذخیره ----------

def _load() -> dict:
    path = ws.ROOT / ".models.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else {}


def _change(provider: str, entry: dict | None) -> None:
    with _lock:
        data = _load()
        data.pop(provider, None)
        if entry:
            data[provider] = entry
        ws.write_secret(ws.ROOT / ".models.json", data)


def _entry(provider: str) -> dict:
    entry = _load().get(provider)
    if not entry:
        raise ModelError(f"کلید API برای {PROVIDERS[provider]['title']} ثبت نشده است. مدیر آن را در «اتصال‌ها» می‌گذارد.")
    return entry


def connected() -> dict:
    """برای صفحه‌ها: کدام سرویس وصل است و با کدام مدل. کلید هیچ‌وقت در آن نیست."""
    return {p: {"model": e["model"], "name": next((m["name"] for m in e["models"] if m["id"] == e["model"]), e["model"])} for p, e in _load().items() if p in PROVIDERS}


def listing() -> dict:
    data = _load()
    return {p: {"title": s["title"], "connected": p in data, "model": data.get(p, {}).get("model", ""), "models": [{"id": m["id"], "name": m["name"]} for m in data.get(p, {}).get("models", [])]} for p, s in PROVIDERS.items()}


def connect(provider: str, key: str) -> dict:
    """کلید را با گرفتن فهرست مدل‌ها آزمایش می‌کند؛ این کار هزینه‌ای ندارد. فقط اگر درست بود ذخیره می‌شود."""
    key = key.strip()
    if not re.fullmatch(r"[\x21-\x7e]{12,500}", key):
        raise ModelError("کلید API را کامل و بدون فاصله وارد کنید.")
    models = _models(provider, key)
    if not models:
        raise ModelError("کلید پذیرفته شد ولی هیچ مدل متنی برای آن فعال نیست.")
    ids, wanted = [m["id"] for m in models], (_load().get(provider, {}).get("model"), PROVIDERS[provider]["default"])
    model = next((m for m in wanted if m in ids), ids[0])
    _change(provider, {"key": key, "model": model, "models": models})
    return listing()[provider]


def choose(provider: str, model: str) -> dict:
    entry = _entry(provider)
    if model not in [m["id"] for m in entry["models"]]:
        raise ModelError("این مدل در فهرست حساب شما نیست.")
    _change(provider, {**entry, "model": model})
    return listing()[provider]


def disconnect(provider: str) -> dict:
    _change(provider, None)
    return listing()[provider]


# ---------- HTTP ----------

def _headers(provider: str, key: str) -> dict:
    return {"claude": {"x-api-key": key, "anthropic-version": CLAUDE_VERSION}, "openai": {"Authorization": f"Bearer {key}"}, "gemini": {"x-goog-api-key": key}}[provider]


def _open(provider: str, key: str, path: str, body: dict | None = None, extra: dict | None = None, wait: int = 30):
    request = urllib.request.Request(PROVIDERS[provider]["base"] + path, None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "User-Agent": "seo-workspace", **_headers(provider, key), **(extra or {})})
    try:
        return oauth.OPENER.open(request, timeout=wait)  # ریدایرکت دنبال نمی‌شود تا کلید به میزبان دیگری نرسد
    except urllib.error.HTTPError as exc:
        with exc:
            raise ModelError(_problem(provider, exc.code, exc.read(20_000), key)) from None
    except OSError:
        raise ModelError(f"ارتباط با {PROVIDERS[provider]['title']} برقرار نشد. چند دقیقه بعد دوباره امتحان کنید.") from None


def _problem(provider: str, status: int, raw: bytes, key: str = "") -> str:
    """خطای هر سرویس به زبان ساده؛ متن خود سرویس فقط وقتی می‌آید که علت شناخته نشده باشد."""
    title = PROVIDERS[provider]["title"]
    try:
        data = json.loads(raw)
        error = (data[0] if isinstance(data, list) else data)["error"]
    except (ValueError, KeyError, IndexError, TypeError):
        error = {}
    error = error if isinstance(error, dict) else {"message": str(error)}
    message = str(error.get("message") or "")
    text = f"{json.dumps(error)} {message}".lower()
    has = lambda *words: any(w in text for w in words)  # noqa: E731
    if has("unsupported_country", "unsupported countr", "location is not supported", "region, or territory"):
        return f"{title} از کشوری که سرور برنامه در آن است درخواست نمی‌پذیرد. متن را کپی و در خود {title} اجرا کنید."
    if status == 401 or has("api_key_invalid", "api key not valid"):
        return f"کلید API برای {title} درست نیست یا باطل شده است."
    if status == 402 or has("insufficient_quota", "credit balance") or (status != 429 and has("billing")):
        return f"اعتبار حساب API در {title} کافی نیست. این اعتبار از اشتراک ماهانه جداست و در پنل API شارژ می‌شود."
    if status == 429 or has("rate_limit"):
        return f"سقف درخواست {title} برای این کلید پر شده است. کمی بعد دوباره امتحان کنید یا مدل دیگری انتخاب کنید."
    if status == 404 or has("model_not_found"):
        return "این مدل برای کلید شما در دسترس نیست. در «اتصال‌ها» مدل دیگری انتخاب کنید."
    if status == 413 or has("context_length", "context window", "prompt is too long", "input token count"):
        return "متن بسته از ظرفیت این مدل بیشتر است. چند بخش را از بسته بردارید یا مدل دیگری انتخاب کنید."
    if status >= 500 or has("overloaded"):
        return f"{title} الان جواب نمی‌دهد. چند دقیقه بعد دوباره امتحان کنید."
    detail = re.sub(r"\s+", " ", message.replace(key, "…") if key else message)[:240]
    return f"{title} درخواست را نپذیرفت{f' (کد {status})' if status else ''}{f': {detail}' if detail else '.'}"


def _version(model: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", model)[:3])


def _models(provider: str, key: str) -> list[dict]:
    """مدل‌های متنی همین حساب، تازه‌ترین اول. نام مدل‌ها مدام عوض می‌شود، پس از خود سرویس خوانده می‌شود."""
    path = {"claude": "/models?limit=1000", "openai": "/models", "gemini": "/models?pageSize=1000"}[provider]
    with _open(provider, key, path) as response:
        try:
            data = json.loads(response.read(5_000_000))
        except ValueError:
            raise ModelError("پاسخ سرویس خوانده نشد.") from None
    if provider == "claude":
        return [{"id": m["id"], "name": m.get("display_name") or m["id"], "out": m.get("max_tokens")} for m in data.get("data", [])]
    if provider == "openai":
        rows = [m for m in data.get("data", []) if re.match(r"gpt-|o\d", m["id"]) and not NOT_TEXT.search(m["id"])]
        return [{"id": m["id"], "name": m["id"], "out": None} for m in sorted(rows, key=lambda m: m.get("created") or 0, reverse=True)]
    rows = [{"id": m["name"].removeprefix("models/"), "name": m.get("displayName") or m["name"], "out": m.get("outputTokenLimit")}
            for m in data.get("models", []) if "generateContent" in m.get("supportedGenerationMethods", [])]
    rows = [m for m in rows if m["id"].startswith("gemini-") and not NOT_TEXT.search(m["id"])]
    return sorted(rows, key=lambda m: (m["id"].endswith("-latest"), _version(m["id"])), reverse=True)


# ---------- اجرا ----------

def _events(response):
    """رویدادهای SSE، هرکدام یک JSON."""
    lines: list[str] = []
    for raw in response:
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        if line.startswith("data:"):
            lines.append(line[5:].strip())
        elif not line and lines:
            text, lines = "\n".join(lines), []
            if text != "[DONE]":
                yield json.loads(text)
    if lines and lines != ["[DONE]"]:
        yield json.loads("\n".join(lines))


def ask(provider: str, prompt: str):
    """جواب مدل را تکه‌تکه می‌دهد: ("text", متن)، ("usage", ورودی، خروجی) و در پایان ("end", "ok" | "cut" | "refused")."""
    entry = _entry(provider)
    known = next((m for m in entry["models"] if m["id"] == entry["model"]), {})
    return {"claude": _claude, "openai": _openai, "gemini": _gemini}[provider](entry["key"], entry["model"], known.get("out"), prompt)


def _claude(key: str, model: str, limit: int | None, prompt: str):
    body, extra = {"model": model, "max_tokens": min(MAX_OUT, limit or MAX_OUT), "stream": True, "messages": [{"role": "user", "content": prompt}]}, {}
    if model in FALLBACK:
        body["fallbacks"], extra["anthropic-beta"] = "default", "server-side-fallback-2026-07-01"
    sent = made = 0
    with _open("claude", key, "/messages", body, extra, WAIT) as response:
        for event in _events(response):
            kind = event.get("type")
            if kind == "message_start":
                sent = sum(event["message"]["usage"].get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
            elif kind == "content_block_delta" and event["delta"].get("type") == "text_delta":
                yield "text", event["delta"]["text"]
            elif kind == "message_delta":
                made = event.get("usage", {}).get("output_tokens") or made
                reason = event["delta"].get("stop_reason")
                if reason:
                    yield "usage", sent, made
                    yield "end", {"end_turn": "ok", "stop_sequence": "ok", "refusal": "refused"}.get(reason, "cut")
            elif kind == "error":
                raise ModelError(_problem("claude", 0, json.dumps(event).encode(), key))


def _openai(key: str, model: str, _, prompt: str):
    # store=False: متن مشتری در حساب OpenAI به‌عنوان گفت‌وگو نگه داشته نمی‌شود
    body, refused = {"model": model, "input": prompt, "stream": True, "store": False}, False
    with _open("openai", key, "/responses", body, None, WAIT) as response:
        for event in _events(response):
            kind = event.get("type")
            if kind == "response.output_text.delta":
                yield "text", event["delta"]
            elif kind == "response.refusal.delta":
                refused = True
            elif kind in ("response.completed", "response.incomplete"):
                done = event["response"]
                usage = done.get("usage") or {}
                yield "usage", usage.get("input_tokens") or 0, usage.get("output_tokens") or 0
                filtered = (done.get("incomplete_details") or {}).get("reason") == "content_filter"
                yield "end", "refused" if refused or filtered else "ok" if kind == "response.completed" else "cut"
            elif kind == "response.failed":
                raise ModelError(_problem("openai", 0, json.dumps({"error": event["response"].get("error") or {}}).encode(), key))
            elif kind == "error":
                raise ModelError(_problem("openai", 0, json.dumps({"error": event}).encode(), key))


def _gemini(key: str, model: str, limit: int | None, prompt: str):
    body: dict = {"contents": [{"role": "user", "parts": [{"text": prompt}]}]}
    if limit:
        body["generationConfig"] = {"maxOutputTokens": limit}
    end, usage = "", {}
    with _open("gemini", key, f"/models/{quote(model, safe='')}:streamGenerateContent?alt=sse", body, None, WAIT) as response:
        for event in _events(response):
            if event.get("error"):
                raise ModelError(_problem("gemini", 0, json.dumps(event).encode(), key))
            usage = event.get("usageMetadata") or usage
            if (event.get("promptFeedback") or {}).get("blockReason"):
                end = "refused"
            for candidate in (event.get("candidates") or [])[:1]:
                for part in (candidate.get("content") or {}).get("parts") or []:
                    if part.get("text") and not part.get("thought"):
                        yield "text", part["text"]
                reason = candidate.get("finishReason")
                if reason:
                    end = {"STOP": "ok", "MAX_TOKENS": "cut"}.get(reason, "refused" if reason in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION") else "cut")
    if end:
        yield "usage", usage.get("promptTokenCount") or 0, (usage.get("candidatesTokenCount") or 0) + (usage.get("thoughtsTokenCount") or 0)
        yield "end", end
