"""ورود OAuth برای کانکتورها: Claude، ChatGPT، Gemini و برنامه‌های MCP روی کامپیوتر خود کاربر (بخش Authorization استاندارد MCP).

برنامه خودش را ثبت می‌کند (RFC 7591)، کاربر در صفحهٔ «اجازهٔ اتصال» تأیید می‌کند و برنامه با PKCE توکن می‌گیرد. توکن‌ها در scripts/users.py هستند.
client_id امضاشده است و خود ثبت ذخیره نمی‌شود، پس ثبت‌های ناشناس سرور را پر نمی‌کند. آدرس بازگشت فقط برای برنامه‌های شناخته‌شده پذیرفته می‌شود.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import re
import secrets
import threading
import time
from urllib.parse import unquote, urlencode, urlsplit

import users
from workspace import WorkspaceError

SCOPE = "projects"
WAIT = 300  # ثانیه‌ای که برنامه برای تبدیل کد به توکن وقت دارد
MARK = 9
KNOWN = {
    "Claude": r"https://claude\.(ai|com)/api/mcp/auth_callback",
    "ChatGPT": r"https://chatgpt\.com/(connector_platform_oauth_redirect|connector/oauth/[\w-]{1,200})",
    # Gemini شش آدرس را یکجا ثبت می‌کند؛ شناسهٔ user_bound_custom-mcp آن را از پروژه‌های دیگر گوگل جدا می‌کند
    "Gemini": r"https://oauth-redirect(-sandbox|-test)?\.googleusercontent\.com/[ra]/user_bound_custom-mcp-[\w-]{1,200}",
}
LOCAL = r"http://(127\.0\.0\.1|localhost|\[::1\])(:\d{1,5})?(/[\w./~%?&=+-]{0,300})?"
ORIGINS = {"https://claude.ai", "https://claude.com", "https://chatgpt.com", "https://gemini.google.com"}
METHODS = ["none", "client_secret_post", "client_secret_basic"]
_codes: dict[str, dict] = {}
_lock = threading.Lock()


class Refused(Exception):
    """پاسخ خطا به خود برنامه، به شکل RFC 6749 و 7591."""

    def __init__(self, code: str, text: str, status: int = 400):
        super().__init__(text)
        self.status, self.body = status, {"error": code, "error_description": text}


def resource(base: str) -> dict:
    return {"resource": f"{base}/mcp", "authorization_servers": [base], "scopes_supported": [SCOPE], "bearer_methods_supported": ["header"], "resource_name": "SEO Workspace"}


def described(base: str) -> dict:
    return {"issuer": base, "authorization_endpoint": f"{base}/oauth/authorize", "token_endpoint": f"{base}/oauth/token", "registration_endpoint": f"{base}/oauth/register",
            "revocation_endpoint": f"{base}/oauth/revoke", "response_types_supported": ["code"], "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"], "token_endpoint_auth_methods_supported": METHODS, "revocation_endpoint_auth_methods_supported": METHODS,
            "scopes_supported": [SCOPE, "offline_access"], "authorization_response_iss_parameter_supported": True}


def challenge(base: str, wrong: bool) -> str:
    return f'Bearer resource_metadata="{base}/.well-known/oauth-protected-resource/mcp", scope="{SCOPE}"' + (', error="invalid_token"' if wrong else "")


def _app(uri: str) -> str | None:
    """نام برنامه از روی آدرس بازگشت، نه از روی ادعای خودش. رشتهٔ خالی یعنی برنامه‌ای روی کامپیوتر کاربر."""
    return next((name for name, shape in KNOWN.items() if re.fullmatch(shape, uri, re.A)), "" if re.fullmatch(LOCAL, uri, re.A) else None)


def _mark(uri: str) -> bytes:
    if _app(uri) == "":  # پورت برنامهٔ لوکال هر بار فرق می‌کند (RFC 8252)
        uri = re.sub(r"^(http://(?:[\w.]+|\[::1\])):\d+", r"\1", uri)
    return hashlib.sha256(uri.encode()).digest()[:MARK]


def _sign(kind: bytes, value: bytes) -> bytes:
    return hmac.new(users.seal(), kind + value, hashlib.sha256).digest()


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def _client(client_id: str) -> tuple[str, list[bytes]] | None:
    try:
        raw = base64.urlsafe_b64decode(client_id + "=" * (-len(client_id) % 4))
    except (binascii.Error, ValueError):
        return None
    value, sign = raw[:-16], raw[-16:]
    if len(value) < 1 + MARK or not hmac.compare_digest(sign, _sign(b"client:", value)[:16]):
        return None
    marks = value[1 + value[0]:]
    return value[1:1 + value[0]].decode("utf-8", "ignore"), [marks[i:i + MARK] for i in range(0, len(marks), MARK)]


def register(given: dict) -> dict:
    asked = given.get("redirect_uris")
    if not isinstance(asked, list) or not 1 <= len(asked) <= 20 or not all(isinstance(u, str) and len(u) < 600 for u in asked):
        raise Refused("invalid_redirect_uri", "redirect_uris is required.")
    uris = [u for u in asked if _app(u) is not None]
    if not uris or len({_app(u) for u in uris}) > 1:
        raise Refused("invalid_redirect_uri", "This redirect URI is not allowed. Supported: Claude, ChatGPT, Gemini and apps on localhost.")
    name = re.sub(r"[^\w .()-]", "", str(given.get("client_name") or "")).strip()[:30]
    label = name.encode()[:60]
    value = bytes([len(label)]) + label + b"".join(_mark(u) for u in uris)
    client_id = _encode(value + _sign(b"client:", value)[:16])
    method = given.get("token_endpoint_auth_method") or "client_secret_basic"
    if method not in METHODS:
        method = "none"
    secret = {} if method == "none" else {"client_secret": _secret(client_id), "client_secret_expires_at": 0}
    return {"client_id": client_id, "client_id_issued_at": int(time.time()), "client_name": name or _app(uris[0]) or "MCP client", "redirect_uris": uris, "token_endpoint_auth_method": method,
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"], "scope": f"{SCOPE} offline_access", **secret}


def _secret(client_id: str) -> str:
    return _encode(_sign(b"secret:", client_id.encode()))


# ---------- صفحهٔ «اجازهٔ اتصال» ----------

def look(params: dict, base: str) -> dict:
    """درخواست اتصال را پیش از نشان دادن به کاربر و دوباره هنگام تأیید بررسی می‌کند."""
    given = {k: str(params.get(k) or "") for k in ("client_id", "redirect_uri", "response_type", "code_challenge", "code_challenge_method", "resource", "state")}
    uri, client = given["redirect_uri"], _client(given["client_id"])
    app = _app(uri)
    if not client or app is None or _mark(uri) not in client[1]:
        raise WorkspaceError("این درخواست اتصال معتبر نیست. اتصال را دوباره از داخل خود برنامه شروع کنید.")
    if given["response_type"] != "code" or given["code_challenge_method"] != "S256" or not re.fullmatch(r"[\w-]{43,128}", given["code_challenge"], re.A):
        raise WorkspaceError("این برنامه روش ورود امنی را که این ابزار لازم دارد (PKCE) نفرستاده است.")
    if given["resource"] and given["resource"].rstrip("/") not in (base, f"{base}/mcp"):
        raise WorkspaceError(f"این درخواست برای آدرس دیگری است. در برنامه همین آدرس را بگذارید: {base}/mcp")
    if len(given["state"]) > 4000:
        raise WorkspaceError("این درخواست اتصال معتبر نیست.")
    return {"app": app or client[0] or "MCP", "local": app == "", "host": urlsplit(uri).netloc}


def _back(params: dict, base: str, **answer) -> dict:
    uri = params["redirect_uri"]
    return {"url": f"{uri}{'&' if '?' in uri else '?'}{urlencode({**answer, **({'state': params['state']} if params.get('state') else {}), 'iss': base})}"}


def allow(params: dict, base: str, username: str) -> dict:
    app, code = look(params, base)["app"], secrets.token_urlsafe(32)
    with _lock:
        for old in [k for k, v in _codes.items() if v["until"] < time.time()]:
            del _codes[old]
        _codes[users.digest(code)] = {"user": username, "app": app, "client": str(params["client_id"]), "uri": params["redirect_uri"], "challenge": params["code_challenge"], "until": time.time() + WAIT}
    return _back(params, base, code=code)


def deny(params: dict, base: str) -> dict:
    look(params, base)
    return _back(params, base, error="access_denied")


# ---------- توکن ----------

def _caller(form: dict, header: str) -> str:
    """client_secret اگر بیاید باید درست باشد؛ امنیت اصلی با PKCE است چون ثبت برنامه برای همه باز است."""
    client_id, secret = form.get("client_id", ""), form.get("client_secret", "")
    if header[:6].lower() == "basic ":
        try:
            client_id, _, secret = (unquote(p) for p in base64.b64decode(header[6:]).decode().partition(":"))
        except (binascii.Error, ValueError):
            client_id = ""
    if not _client(client_id) or (secret and not hmac.compare_digest(secret.encode(), _secret(client_id).encode())):
        raise Refused("invalid_client", "Unknown client. Register again.", 401)
    return client_id


def token(form: dict, header: str) -> dict:
    client_id, kind = _caller(form, header), form.get("grant_type")
    if kind == "authorization_code":
        with _lock:
            code = _codes.pop(users.digest(form.get("code", "")), None)
        proof = _encode(hashlib.sha256(form.get("code_verifier", "").encode()).digest())
        if not code or code["until"] < time.time() or code["client"] != client_id or code["uri"] != form.get("redirect_uri", code["uri"]) or not hmac.compare_digest(proof, code["challenge"]):
            raise Refused("invalid_grant", "The code is not valid or has expired. Connect again.")
        pair = users.grant(code["user"], code["app"], client_id)
    elif kind == "refresh_token":
        pair = users.renew(form.get("refresh_token", ""), client_id)
    else:
        raise Refused("unsupported_grant_type", "Use authorization_code or refresh_token.")
    if not pair:
        raise Refused("invalid_grant", "This connection was removed or has expired. Connect again.")
    return {"access_token": pair[0], "token_type": "Bearer", "expires_in": users.ACCESS_SECONDS, "refresh_token": pair[1], "scope": f"{SCOPE} offline_access"}


def revoke(form: dict, header: str) -> dict:
    users.cut(form.get("token", ""), _caller(form, header))
    return {}
