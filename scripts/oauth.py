"""ورود مرورگری (OAuth 2.1 با PKCE) برای سرورهای MCP، طبق بخش Authorization استاندارد MCP.

کاربر در صفحهٔ خود سرویس وارد می‌شود و رمزش هیچ‌وقت به این برنامه نمی‌رسد؛ فقط توکن در .connections.json می‌ماند.
"""
from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import re
import secrets
import socket
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlencode, urlsplit

from workspace import WorkspaceError

WAIT = 600  # ثانیه‌ای که کاربر برای تمام کردن ورود وقت دارد
LIMIT = 200_000


class LoginError(WorkspaceError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """توکن و کد ورود نباید با ریدایرکت به میزبان دیگری برسد."""

    def redirect_request(self, *_):
        return None


OPENER = urllib.request.build_opener(_NoRedirect)
_pending: dict[str, dict] = {}
_lock = threading.Lock()


def _is_local(url: str) -> bool:
    return url.startswith(("http://127.0.0.1:", "http://localhost:"))


def _check(url: str, local: bool) -> str:
    """نشانی‌ها از پاسخ سرور دیگری می‌آیند؛ فقط https عمومی پذیرفته می‌شود تا به شبکهٔ داخلی درخواست نرود."""
    if local and _is_local(url):
        return url
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or re.search(r"\s", url):
        raise LoginError("نشانی ورود این سرور معتبر نیست.")
    try:
        found = {info[4][0] for info in socket.getaddrinfo(parts.hostname, parts.port or 443)}
    except OSError:
        raise LoginError("میزبان صفحهٔ ورود پیدا نشد.") from None
    if not all(ipaddress.ip_address(ip).is_global for ip in found):
        raise LoginError("نشانی ورود این سرور به شبکهٔ داخلی اشاره می‌کند.")
    return url


def _request(url: str, local: bool, form: dict | None = None, body: dict | None = None, headers: dict | None = None) -> tuple[int, dict]:
    data = urlencode(form).encode() if form is not None else json.dumps(body).encode() if body is not None else None
    kind = {"Content-Type": "application/x-www-form-urlencoded" if form is not None else "application/json"} if data is not None else {}
    request = urllib.request.Request(_check(url, local), data, {"Accept": "application/json", "User-Agent": "seo-workspace/1.0", **kind, **(headers or {})})
    for last in ((True,) if data is not None else (False, True)):  # فقط خواندن مشخصات تکرار می‌شود؛ کد ورود یک‌بارمصرف است
        try:
            with OPENER.open(request, timeout=30 if data is not None else 12) as response:
                status, raw = response.status, response.read(LIMIT)
            break
        except urllib.error.HTTPError as exc:
            with exc:
                status, raw = exc.code, exc.read(LIMIT)
            break
        except (urllib.error.URLError, OSError) as exc:
            if last:
                raise LoginError(f"سرور ورود پاسخ نداد ({type(exc).__name__}). کمی بعد دوباره امتحان کنید.") from None
    try:
        reply = json.loads(raw)
    except ValueError:
        reply = {}
    return status, reply if isinstance(reply, dict) else {}


def _code(reply: dict) -> str:
    """کد خطای استاندارد؛ متن آزاد سرور نشان داده نمی‌شود."""
    text = str(reply.get("error") or "")
    return f" ({text})" if re.fullmatch(r"[a-z_]{3,60}", text) else ""


def _origin(url: str) -> str:
    return "{0.scheme}://{0.netloc}".format(urlsplit(url))


def discover(url: str, challenge: str) -> dict:
    """از پاسخ 401 تا نشانی صفحهٔ ورود: اول فرادادهٔ منبع، بعد فرادادهٔ سرور ورود."""
    local = _is_local(url)
    link = re.search(r'resource_metadata="?([^",\s]+)', challenge)
    if not link:
        raise LoginError("این سرور نشانی ورود را اعلام نکرد.")
    root = _origin(url) + "/.well-known/oauth-protected-resource"
    # بعضی سرورها (از جمله تریبون) در پاسخ 401 نشانی‌ای می‌دهند که وجود ندارد؛ نشانی‌های استاندارد هم امتحان می‌شوند
    for place in dict.fromkeys((link[1], root + urlsplit(url).path.rstrip("/"), root)):
        status, resource = _request(place, local)
        if status == 200 and resource.get("resource") and isinstance(resource.get("authorization_servers"), list) and resource["authorization_servers"]:
            break
    else:
        raise LoginError("مشخصات ورود این سرور خوانده نشد.")
    name = str(resource["resource"])
    if _origin(name) != _origin(url) or not urlsplit(url).path.startswith(urlsplit(name).path.rstrip("/")):
        raise LoginError("مشخصات ورود با آدرس MCP یکی نیست.")
    issuer = str(resource["authorization_servers"][0])
    path = urlsplit(issuer).path.rstrip("/")
    for place in (f"/.well-known/oauth-authorization-server{path}", f"/.well-known/openid-configuration{path}", f"{path}/.well-known/openid-configuration"):
        status, meta = _request(_origin(issuer) + place, local)
        if status == 200 and str(meta.get("issuer", "")).rstrip("/") == issuer.rstrip("/"):
            break
    else:
        raise LoginError("سرور ورود مشخصات معتبری نداد.")
    if "S256" not in (meta.get("code_challenge_methods_supported") or []):
        raise LoginError("سرور ورود از PKCE پشتیبانی نمی‌کند و ورود امن ممکن نیست.")
    for key in ("authorization_endpoint", "token_endpoint"):
        _check(str(meta.get(key) or ""), local)
    scope = re.search(r'(?<![a-z_])scope="([^"]*)"', challenge)
    return {"resource": name, "issuer": issuer, "meta": meta, "local": local,
            "scope": scope[1] if scope else " ".join(map(str, resource.get("scopes_supported") or []))}


def _register(found: dict, callback: str) -> dict:
    endpoint = found["meta"].get("registration_endpoint")
    if not endpoint:
        raise LoginError("این سرور ثبت خودکار برنامه را نمی‌پذیرد.")
    status, client = _request(str(endpoint), found["local"], body={
        "client_name": "SEO Workspace", "redirect_uris": [callback], "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"], "token_endpoint_auth_method": "none", **({"scope": found["scope"]} if found["scope"] else {})})
    if status not in (200, 201) or not client.get("client_id"):
        raise LoginError(f"سرور ورود این برنامه را ثبت نکرد. کد {status}{_code(client)}")
    return client


def begin(server: str, url: str, challenge: str, callback: str) -> str:
    """نشانی صفحهٔ ورود را می‌سازد. state یک‌بارمصرف است و ده دقیقه اعتبار دارد."""
    found = discover(url, challenge)
    client = _register(found, callback)
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    with _lock:
        for old in [k for k, v in _pending.items() if v["until"] < time.time()]:
            del _pending[old]
        _pending[state] = {"server": server, "url": url, "verifier": verifier, "callback": callback, "until": time.time() + WAIT, "issuer": found["issuer"],
                           "local": found["local"], "iss": bool(found["meta"].get("authorization_response_iss_parameter_supported")),
                           "grant": {"token_endpoint": found["meta"]["token_endpoint"], "resource": found["resource"], "client_id": str(client["client_id"]),
                                     "client_secret": str(client.get("client_secret") or ""), "method": str(client.get("token_endpoint_auth_method") or "")}}
    query = {"response_type": "code", "client_id": client["client_id"], "redirect_uri": callback, "state": state, "resource": found["resource"],
             "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode(), "code_challenge_method": "S256",
             **({"scope": found["scope"]} if found["scope"] else {})}
    endpoint = found["meta"]["authorization_endpoint"]
    return f"{endpoint}{'&' if urlsplit(endpoint).query else '?'}{urlencode(query)}"


def finish(params: dict) -> dict:
    """کد برگشتی از صفحهٔ ورود را با توکن عوض می‌کند."""
    with _lock:
        wait = _pending.pop(str(params.get("state") or ""), None)
    if not wait or wait["until"] < time.time():
        raise LoginError("این ورود منقضی شده یا از این برنامه شروع نشده است. دوباره از بخش «اتصال‌ها» وارد شوید.")
    if (wait["iss"] or params.get("iss")) and str(params.get("iss") or "").rstrip("/") != wait["issuer"].rstrip("/"):
        raise LoginError("پاسخ ورود از سرور دیگری آمده است و پذیرفته نشد.")
    if params.get("error") == "access_denied":
        raise LoginError("ورود لغو شد یا اجازه داده نشد.")
    if params.get("error") or not params.get("code"):
        raise LoginError(f"صفحهٔ ورود خطا داد{_code(params)}.")
    grant = _token(wait["grant"], wait["local"], {"grant_type": "authorization_code", "code": params["code"], "redirect_uri": wait["callback"], "code_verifier": wait["verifier"]})
    return {"server": wait["server"], "url": wait["url"], "grant": grant}


def refresh(grant: dict) -> dict:
    if not grant.get("refresh"):
        raise LoginError("ورود منقضی شده است. در بخش «اتصال‌ها» دوباره وارد شوید.")
    return _token(grant, _is_local(grant["token_endpoint"]), {"grant_type": "refresh_token", "refresh_token": grant["refresh"]})


def _token(grant: dict, local: bool, form: dict) -> dict:
    headers, form = {}, {**form, "client_id": grant["client_id"], "resource": grant["resource"]}
    if grant["client_secret"] and grant["method"] in ("", "client_secret_basic"):
        pair = urlencode({"i": grant["client_id"]})[2:] + ":" + urlencode({"s": grant["client_secret"]})[2:]
        headers["Authorization"] = "Basic " + base64.b64encode(pair.encode()).decode()
    elif grant["client_secret"] and grant["method"] == "client_secret_post":
        form["client_secret"] = grant["client_secret"]
    status, reply = _request(grant["token_endpoint"], local, form=form, headers=headers)
    access = str(reply.get("access_token") or "")
    if status in (400, 401) and form["grant_type"] == "refresh_token":
        raise LoginError("ورود منقضی شده است. در بخش «اتصال‌ها» دوباره وارد شوید.")
    if status != 200 or not re.fullmatch(r"[\x21-\x7e]+", access) or str(reply.get("token_type", "bearer")).lower() != "bearer":
        raise LoginError(f"سرور ورود توکن نداد. کد {status}{_code(reply)}")
    try:
        until = int(time.time() + float(reply["expires_in"]))
    except (KeyError, TypeError, ValueError):
        until = 0
    return {**grant, "access": access, "refresh": str(reply.get("refresh_token") or grant.get("refresh") or ""), "until": until}
