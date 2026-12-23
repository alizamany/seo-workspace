"""اتصال به وردپرس کارفرما با «رمز برنامه» (Application Password) خود کاربر.

فقط خواندن، ساختن و به‌روزرسانی: Wp.call جز GET و POST را رد می‌کند و هیچ مسیری برای حذف وجود ندارد.
چه چیزی نوشته شود در rollout.py و content.py تصمیم گرفته می‌شود و هر دو فقط با کلیک مدیر اجرا می‌شوند.
"""
from __future__ import annotations

import base64
import json
import re
import secrets
import socket
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from urllib.parse import quote, urlencode, urljoin, urlsplit

import keywords as kw
import normalize as nz
import oauth
import workspace as ws

APP = "SEO Workspace"
APP_ID = str(uuid.uuid5(uuid.NAMESPACE_URL, "https://github.com/alizamany/seo-workspace"))
TIMEOUT = 60
MAX_REPLY = 20 * 1024 * 1024
LOGIN_MINUTES = 10
PATHS = {"page": "wp/v2/pages", "post": "wp/v2/posts", "product": "wp/v2/product", "product_cat": "wp/v2/product_cat", "category": "wp/v2/categories"}
TERMS = ("product_cat", "category")
TITLES = {"page": "برگه", "post": "نوشته", "product": "محصول", "product_cat": "دستهٔ محصول", "category": "دستهٔ نوشته"}
# چیزی که برای ساختن هر نوع لازم است
NEEDS = {"page": "publish_pages", "post": "publish_posts", "product": "publish_products", "product_cat": "edit_product_terms"}
_lock = threading.RLock()
_logins: dict[str, dict] = {}


class WpError(ws.WorkspaceError):
    def __init__(self, message: str, code: str = "", status: int = 0, data: dict | None = None):
        super().__init__(message)
        self.code, self.status, self.data = code, status, data or {}


# ---------- ذخیره ----------

def _load() -> dict:
    path = ws.ROOT / ".sites.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else {}


def _store(slug: str, entry: dict | None) -> None:
    with _lock:
        data = _load()
        data.pop(slug, None)
        if entry:
            data[slug] = entry
        ws.write_secret(ws.ROOT / ".sites.json", data)


def info(slug: str) -> dict | None:
    """مشخصات اتصال برای نمایش؛ رمز هیچ‌وقت از این فایل بیرون نمی‌رود."""
    entry = _load().get(slug)
    return entry and {**entry["site"], "user": entry["user"], "url": entry["url"]}


def client(slug: str) -> "Wp":
    entry = _load().get(slug)
    if not entry:
        raise WpError("سایت این پروژه هنوز وصل نیست. در «پیاده‌سازی» وصلش کنید.")
    return Wp(ws.load_project(slug), entry["api"], entry["user"], entry["password"])


# ---------- درخواست ----------

def _local(url: str) -> bool:
    return url.startswith(("http://127.0.0.1:", "http://localhost:"))


def _allowed(project: dict, url: str) -> None:
    """فقط دامنهٔ خود پروژه، فقط https و فقط نشانی عمومی؛ وگرنه رمز سایت جای دیگری می‌رود."""
    if not kw._own_url(project, url):
        raise WpError("این آدرس از دامنهٔ همین پروژه نیست.")
    if _local(url):
        return
    if not url.startswith("https://"):
        raise WpError("سایت باید با https باز شود؛ وردپرس بدون آن رمز برنامه را قبول نمی‌کند.")
    kw._check_public(project, url)


def _own_ip() -> str:
    try:
        return socket.gethostbyname(ws.env("ALLOWED_HOSTS").split(",")[0].strip()) if ws.env("ALLOWED_HOSTS") else ""
    except OSError:
        return ""


def _blocked(status: int) -> WpError:
    ip = _own_ip()
    return WpError(f"سایت درخواست این ابزار را رد کرد (کد {status}). معمولاً فایروال هاست، CDN یا افزونهٔ امنیتی است؛ از مدیر هاست بخواهید "
                   f"{f'IP سرور یعنی {ip}' if ip else 'IP سرور این ابزار'} را مجاز کند و مسیر /wp-json/ را نبندد.", "blocked", status)


KNOWN = {
    "incorrect_password": "رمز برنامه درست نیست یا در وردپرس باطل شده است.", "invalid_username": "این نام کاربری در وردپرس نیست.", "invalid_email": "این نام کاربری در وردپرس نیست.",
    "rest_not_logged_in": "وردپرس ورود را ندید. نام کاربری و رمز برنامه را بررسی کنید؛ اگر درست‌اند، هاست هدر Authorization را حذف می‌کند و پشتیبانی هاست باید آن را باز کند.",
    "application_passwords_disabled": "رمز برنامه در این سایت خاموش است؛ معمولاً یک افزونهٔ امنیتی مثل Wordfence آن را بسته است.",
    "application_passwords_disabled_for_user": "رمز برنامه برای این کاربر خاموش است.",
}


def _read(response) -> bytes:
    body = response.read(MAX_REPLY + 1)
    if len(body) > MAX_REPLY:
        raise WpError("پاسخ سایت بیش از اندازه بزرگ است.")
    return body


def _json(body: bytes):
    """بعضی سایت‌ها پیش از JSON هشدار PHP یا BOM می‌نویسند."""
    text = body.decode("utf-8", "replace").lstrip("\ufeff \r\n\t")
    try:
        return json.loads(text)
    except ValueError:
        start = min((i for i in (text.find('{"'), text.find("[{"), text.find("[]")) if i >= 0), default=-1)
        try:
            return json.JSONDecoder().raw_decode(text[start:])[0] if start >= 0 else None
        except ValueError:
            return None


class Wp:
    def __init__(self, project: dict, api: str, user: str = "", password: str = ""):
        self.project, self.api = project, api
        self.key = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode() if user else ""

    def _url(self, path: str, query: dict) -> str:
        """ریشهٔ API یا ‎/wp-json/‎ است یا ‎/?rest_route=/‎ وقتی پیوند یکتای ساده روشن است."""
        tail = urlencode({k: v for k, v in query.items() if v is not None})
        return self.api + path + (("&" if "?" in self.api else "?") + tail if tail else "")

    def call(self, method: str, path: str, data: dict | None = None, raw: bytes | None = None, headers: dict | None = None, **query):
        if method not in ("GET", "POST"):
            raise WpError("این ابزار چیزی را در سایت حذف نمی‌کند.")
        url = self._url(path, query)
        _allowed(self.project, url)
        body = raw if raw is not None else json.dumps(data, ensure_ascii=False).encode() if data is not None else None
        sent = {"Accept": "application/json", "User-Agent": "Mozilla/5.0 (compatible; seo-workspace/1.0)", **({"Content-Type": "application/json"} if body is not None else {}), **(headers or {})}
        if self.key:
            sent["Authorization"] = self.key
        try:
            # ریدایرکت دنبال نمی‌شود تا رمز به میزبان دیگری نرسد
            with oauth.OPENER.open(urllib.request.Request(url, body, sent, method=method), timeout=TIMEOUT) as response:
                found = _json(_read(response))
        except urllib.error.HTTPError as exc:
            raise self._refused(exc) from None
        except (urllib.error.URLError, OSError):
            raise WpError("سایت پاسخ نداد. چند دقیقه بعد دوباره امتحان کنید.", "network") from None
        if found is None:
            raise WpError("پاسخ سایت JSON نبود؛ شاید مسیر /wp-json/ بسته است یا صفحهٔ دیگری به‌جایش باز می‌شود.", "not_json")
        return found

    @staticmethod
    def _refused(exc: urllib.error.HTTPError) -> WpError:
        if 300 <= exc.code < 400:
            return WpError(f"آدرس سایت به {exc.headers.get('Location') or 'جای دیگری'} منتقل می‌شود؛ همان آدرس نهایی را بنویسید.", "moved", exc.code)
        found = _json(_read(exc))
        if not isinstance(found, dict) or "code" not in found:
            return _blocked(exc.code) if exc.code in (401, 403, 405, 406, 409, 415, 418, 429, 503) else WpError(f"سایت خطای {exc.code} داد.", "http", exc.code)
        code = str(found["code"])
        message = KNOWN.get(code) or (f"کاربر وردپرس اجازهٔ این کار را ندارد: {found.get('message')}" if exc.code in (401, 403) else f"وردپرس گفت: {re.sub('<[^>]+>', '', str(found.get('message')))}")
        return WpError(message, code, exc.code, found.get("data") if isinstance(found.get("data"), dict) else {})

    def all(self, path: str, limit: int = 2000, **query) -> list:
        out: list = []
        for page in range(1, limit // 100 + 1):
            try:
                rows = self.call("GET", path, per_page=100, page=page, **query)
            except WpError as exc:
                if exc.code == "rest_post_invalid_page_number":
                    break
                raise
            out += rows
            if len(rows) < 100:
                break
        return out


# ---------- اتصال ----------

def discover(project: dict, address: str) -> tuple[str, str]:
    """(آدرس سایت، ریشهٔ API) از روی آدرسی که کاربر نوشته است. رمزی فرستاده نمی‌شود."""
    url = address.strip()
    url = url if re.match(r"https?://", url, re.I) else f"https://{url}"
    url = url.split("/wp-admin")[0].split("/wp-login")[0].rstrip("/") + "/"
    links = ""
    for _ in range(4):
        _allowed(project, url)
        try:
            with oauth.OPENER.open(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; seo-workspace/1.0)"}), timeout=TIMEOUT) as response:
                links = ", ".join(response.headers.get_all("Link") or [])
            break
        except urllib.error.HTTPError as exc:
            if 300 <= exc.code < 400 and exc.headers.get("Location"):
                url = urljoin(url, exc.headers["Location"]).split("#")[0]
                continue
            if exc.code in (401, 403, 406, 418, 429):
                raise _blocked(exc.code) from None
            break  # صفحهٔ اصلی خراب است ولی شاید API کار کند
        except (urllib.error.URLError, OSError):
            raise WpError("سایت باز نشد. آدرس را بررسی کنید.") from None
    url = url.split("?")[0]
    said = re.search(r'<([^>]+)>;\s*rel="https://api\.w\.org/"', links)
    for api in dict.fromkeys(filter(None, (said and said[1], urljoin(url, "wp-json/"), url + "?rest_route=/"))):
        if not kw._own_url(project, api):
            continue
        try:
            found = Wp(project, api).call("GET", "", _fields="namespaces")
        except WpError as exc:
            if exc.code == "blocked":
                raise
            continue
        if isinstance(found, dict) and "wp/v2" in found.get("namespaces", []):
            return url, api
    raise WpError("در این آدرس وردپرسی با REST API باز پیدا نشد. اگر سایت وردپرسی است، افزونهٔ امنیتی شاید /wp-json/ را بسته باشد؛ اگر نیست، «سایت اختصاصی» را انتخاب کنید.")


def _base_of(wp: Wp) -> str:
    """پیشوند آدرس دسته‌ها، از روی یک دستهٔ موجود؛ ووکامرس همیشه دست‌کم یکی دارد."""
    rows = wp.call("GET", PATHS["product_cat"], per_page=1, parent=0, _fields="slug,link")
    if not rows or "?" in rows[0]["link"]:
        return "/product-category/"
    path = nz.display_url(urlsplit(rows[0]["link"]).path).rstrip("/")
    return path.rsplit("/", 1)[0] + "/"


def look(wp: Wp) -> dict:
    """سایت چه دارد و این کاربر چه می‌تواند بکند."""
    index = wp.call("GET", "", _fields="name,namespaces")
    me = wp.call("GET", "wp/v2/users/me", context="edit", _fields="name,roles,capabilities")
    spaces, caps = set(index["namespaces"]), me.get("capabilities") or {}
    helper = wp.call("GET", "seo-workspace/v1/status") if "seo-workspace/v1" in spaces else {}
    shop = "wc/v3" in spaces
    return {"name": index.get("name") or "", "person": me.get("name") or "", "roles": me.get("roles") or [], "shop": shop, "can": sorted(k for k in {*NEEDS.values(), "upload_files"} if caps.get(k)),
            "helper": helper.get("version") or "", "seo": helper.get("seo") or ("yoast" if "yoast/v1" in spaces else "rankmath" if any(s.startswith("rankmath/") for s in spaces) else ""),
            "hidden": bool(helper.get("hidden")), "plain": helper.get("permalinks") == "", "permalinks": helper.get("permalinks") or "", "base": _base_of(wp) if shop else "", "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def connect(slug: str, address: str, user: str, password: str) -> dict:
    """اول آزمایش، بعد ذخیره."""
    project = ws.load_project(slug)
    if project.get("sample"):
        raise WpError("پروژهٔ نمونه به سایتی وصل نمی‌شود.")
    user, password = user.strip(), re.sub(r"\s+", " ", password.strip())
    if not user or not password:
        raise WpError("نام کاربری و رمز برنامه را بنویسید.")
    url, api = discover(project, address)
    site = look(Wp(project, api, user, password))
    if not {"publish_pages", "edit_product_terms"} & set(site["can"]):
        raise WpError("این کاربر فقط نویسنده است و نمی‌تواند برگه یا دسته بسازد. با نقش مدیر، مدیر فروشگاه یا ویرایشگر وصل شوید.")
    _store(slug, {"url": url, "api": api, "user": user, "password": password, "site": site})
    return info(slug)


def refresh(slug: str) -> dict:
    """دوباره دیدن سایت، مثلاً بعد از نصب افزونهٔ کمکی."""
    site, entry = look(client(slug)), _load()[slug]
    _store(slug, {**entry, "site": site})
    return info(slug)


def forget(slug: str) -> dict:
    ws.project_dir(slug)
    _store(slug, None)
    return {"ok": True}


def begin(slug: str, address: str, who: str, callback: str) -> str:
    """صفحهٔ تأیید خود وردپرس؛ کاربر آنجا وارد می‌شود و رمز سایت به این ابزار نمی‌رسد، فقط رمز برنامه."""
    project = ws.load_project(slug)
    if project.get("sample"):
        raise WpError("پروژهٔ نمونه به سایتی وصل نمی‌شود.")
    url, api = discover(project, address)
    offered = (Wp(project, api).call("GET", "", _fields="authentication").get("authentication") or {})
    page = ((offered.get("application-passwords") or {}).get("endpoints") or {}).get("authorization") if isinstance(offered, dict) else ""
    if not page or not kw._own_url(project, page):
        raise WpError("رمز برنامه در این سایت خاموش است. معمولاً یک افزونهٔ امنیتی مثل Wordfence آن را بسته است؛ روشنش کنید و دوباره بزنید.", "application_passwords_disabled")
    with _lock:
        now = time.time()
        for old in [k for k, v in _logins.items() if v["until"] < now]:
            del _logins[old]
        state = secrets.token_urlsafe(24)
        _logins[state] = {"slug": slug, "url": url, "who": who, "until": now + LOGIN_MINUTES * 60}
    back = f"{callback}?state={state}"
    return page + ("&" if "?" in page else "?") + urlencode({"app_name": APP, "app_id": APP_ID, "success_url": back, "reject_url": back}, quote_via=quote)


def finish(params: dict, who: str) -> dict:
    """برگشت از وردپرس. {slug, ok, message}"""
    with _lock:
        login = _logins.pop(str(params.get("state") or ""), None)
    if not login or login["until"] < time.time() or login["who"] != who:
        raise WpError("این ورود معتبر نیست یا زمانش گذشته است. دوباره از «پیاده‌سازی» شروع کنید.")
    try:
        if not params.get("password"):
            raise WpError("در وردپرس اجازه داده نشد؛ چیزی عوض نشد.")
        connect(login["slug"], login["url"], str(params.get("user_login") or ""), str(params["password"]))
        return {"slug": login["slug"], "ok": True, "message": "سایت وصل شد."}
    except ws.WorkspaceError as exc:
        return {"slug": login["slug"], "ok": False, "message": str(exc)}


# ---------- پیدا کردن ----------

def leaf(url: str) -> str:
    """اسلاگ: آخرین بخش مسیر، به شکل خوانا."""
    return nz.display_url(urlsplit(url).path).strip("/").split("/")[-1]


FIELDS = "id,slug,link,status,parent,name,title,description,content,excerpt,permalink_template,generated_slug,seo_workspace,date"


def one(wp: Wp, kind: str, ident: int) -> dict | None:
    try:
        return wp.call("GET", f"{PATHS[kind]}/{ident}", context="edit", _fields=FIELDS)
    except WpError as exc:
        if exc.status in (404, 410):
            return None
        raise


def locate(wp: Wp, kind: str, url: str, parent: int | None = None, others: tuple = ()) -> tuple[str, dict] | None:
    """چیزی که همین حالا در این آدرس هست. پیش‌نویس هنوز آدرس نهایی ندارد و با اسلاگ و والدش شناخته می‌شود."""
    import structure
    slug, wanted = leaf(url), structure.path_key(url)
    if not slug:
        return None
    for each in dict.fromkeys((kind, *others)):
        rows = wp.call("GET", PATHS[each], slug=slug, context="edit", _fields=FIELDS, **({} if each in TERMS else {"status": "any"}))
        exact = next((r for r in rows if structure.path_key(r["link"]) == wanted and "?" not in r["link"]), None)
        near = next((r for r in rows if each == kind and (each in TERMS or r.get("status") != "publish") and (parent is None or r.get("parent", 0) == parent)), None)
        if exact or near:
            return each, exact or near
    return None


def words(item: dict) -> int:
    text = item.get("description") if isinstance(item.get("description"), str) else (item.get("content") or {}).get("raw", "")
    return len(re.sub(r"<[^>]+>|\[[^\]]+\]", " ", text or "").split())
