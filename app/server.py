"""سرور داشبورد، فقط با کتابخانهٔ استاندارد. پیش‌فرض 127.0.0.1 و بدون رمز است.

با HOST=0.0.0.0 (روی سرور، پشت پروکسی HTTPS) ورود با رمز اجباری می‌شود.

    python app/server.py
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
import webbrowser
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import fetch  # noqa: E402
import answers  # noqa: E402
import intake  # noqa: E402
import keywords  # noqa: E402
import mcp_client  # noqa: E402
import oauth  # noqa: E402
import normalize  # noqa: E402
import pack_context  # noqa: E402
import review  # noqa: E402
import reportage  # noqa: E402
import tracker  # noqa: E402
import workspace as ws  # noqa: E402

STATIC = Path(__file__).resolve().parent / "static"
MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8", ".md": "text/markdown; charset=utf-8"}
MAX_BODY = 20 * 1024 * 1024
MIN_PASSWORD = 12
ROUTES: list[tuple[str, re.Pattern, object]] = []
REQUEST = threading.local()  # base: نشانی عمومی برنامه در همین درخواست
LOGIN: dict[str, dict] = {}


def route(method: str, pattern: str):
    def register(handler):
        ROUTES.append((method, re.compile(f"^{pattern}$"), handler))
        return handler
    return register


def span_from(params: dict) -> dict:
    """بازه از روی نمای باز داشبورد، یا از تعداد روز."""
    if params.get("view"):
        parts = str(params["view"]).split("_")
        try:
            if len(parts) != 4:
                raise ValueError
            parts = [date.fromisoformat(p).isoformat() for p in parts]
        except ValueError:
            raise ws.WorkspaceError("بازهٔ انتخاب‌شده معتبر نیست.") from None
        return {"current": parts[:2], "previous": parts[2:]}
    try:
        days = int(params.get("days") or 28)
    except (TypeError, ValueError):
        raise ws.WorkspaceError("بازه باید عدد باشد.") from None
    return fetch.periods(days, params.get("compare") or "previous")


@route("GET", "/api/state")
def state(_):
    books = [{k: v for k, v in b.items() if k != "task"} for b in pack_context.load_playbooks()]
    return {"projects": ws.list_projects(), "playbooks": books, "sections": pack_context.SECTIONS,
            "default_sections": pack_context.DEFAULT_SECTIONS, "jobs": fetch.JOBS, "keyword_jobs": fetch.KEYWORD_JOBS,
            "mcp": mcp_client.configured(), "signal": mcp_client.configured("seosignal"), "triboon": mcp_client.configured("triboon"), "logins": [k for k, v in ws.connections().items() if v.get("grant")], "languages": ws.LANGUAGES,
            "gsc_sections": sorted(pack_context.GSC_ONLY), "scoped_sections": pack_context.SCOPED_SECTIONS, "modes": ws.MODES, "questions": intake.questions()}


@route("GET", "/api/sites")
def sites(_):
    return {"sites": mcp_client.call("gsc_list_sites", {}).get("sites", [])}


@route("POST", "/api/connections/([a-z]+)")
def connect(params, server):
    try:
        return {"sites": mcp_client.connect(server, str(params.get("url") or ""), str(params.get("header") or ""))}
    except mcp_client.LoginNeeded as need:
        return {"login": oauth.begin(server, need.url, need.challenge, f"{REQUEST.base}/oauth/callback")}


@route("GET", "/api/login-result")
def login_result(_):
    """نتیجهٔ آخرین ورود مرورگری، فقط یک بار. در نشانی نمی‌آید تا لینک ساختگی نتواند پیام جعلی نشان دهد."""
    return {"result": LOGIN.pop("result", None)}


@route("GET", "/api/projects/([^/]+)/workflow")
def workflow(_, slug):
    return intake.workflow(slug)


@route("GET", "/api/projects/([^/]+)/intake")
def open_questions(_, slug):
    return {"open": intake.open_questions(slug)}


@route("POST", "/api/projects/([^/]+)/intake")
def answer(params, slug):
    return intake.answer(slug, params)


@route("GET", "/api/projects/([^/]+)/review")
def review_pages(_, slug):
    return review.view(slug)


@route("GET", "/api/projects/([^/]+)/review/detail")
def review_detail(params, slug):
    return review.detail(slug, str(params.get("url") or ""))


@route("POST", "/api/projects/([^/]+)/review/(add|remove|fetch)")
def review_action(params, slug, action):
    url = str(params.get("url") or "")
    if action == "add":
        return review.add(slug, str(params.get("text") or ""))
    return review.remove(slug, url) if action == "remove" else review.fetch_page(slug, url, str(params.get("baseline") or "previous"))


@route("GET", "/api/projects/([^/]+)/keywords")
def keyword_map(_, slug):
    return keywords.view(slug)


def _list(params: dict, name: str) -> list:
    if not isinstance(params.get(name), list):
        raise ws.WorkspaceError("فهرستی فرستاده نشده است.")
    return params[name]


KEYWORD_ACTIONS = {
    "research": lambda s, p: keywords.research(s, str(p.get("seed") or ""), str(p.get("kind") or ""), bool(p.get("force"))),
    "add": lambda s, p: keywords.add(s, _list(p, "items"), "tracker" if p.get("source") == "tracker" else "seosignal"),
    "remove": lambda s, p: keywords.remove(s, _list(p, "keys")),
    "move": lambda s, p: keywords.move(s, _list(p, "keys"), str(p.get("cluster") or "")),
    "gsc": lambda s, p: keywords.from_gsc(s),
    "volumes": lambda s, p: keywords.fill_volumes(s),
    "import": lambda s, p: keywords.import_text(s, str(p.get("text") or "")),
    "sitemap": lambda s, p: keywords.read_sitemap(s, str(p.get("url") or "")),
    "pagesgsc": lambda s, p: keywords.pages_from_gsc(s),
    "pagestext": lambda s, p: keywords.pages_from_text(s, str(p.get("text") or "")),
    "tracker": lambda s, p: tracker.add_all(s, _list(p, "ids")),
    "cluster": lambda s, p: keywords.edit_cluster(s, str(p.get("id") or ""), p),
}


@route("POST", "/api/projects/([^/]+)/keywords/([a-z]+)")
def keyword_action(params, slug, action):
    if action not in KEYWORD_ACTIONS:
        raise ws.WorkspaceError("این کار شناخته نشد.")
    return KEYWORD_ACTIONS[action](slug, params)


REPORTAGE_ACTIONS = {
    "create": lambda s, p, i: reportage.create(s, str(p.get("url") or ""), str(p.get("keyword") or "")),
    "remove": lambda s, p, i: reportage.remove(s, i),
    "budget": lambda s, p, i: reportage.set_budget(s, i, p.get("budget")),
    "search": lambda s, p, i: reportage.search(s, i, p),
    "topical": lambda s, p, i: reportage.topical(s, i, bool(p.get("force"))),
    "choose": lambda s, p, i: reportage.choose(s, i, p.get("medium")),
    "drop": lambda s, p, i: reportage.drop(s, i, str(p.get("host") or "")),
    "publish": lambda s, p, i: reportage.publish(s, i, str(p.get("host") or ""), str(p.get("url") or "")),
    "import": lambda s, p, i: reportage.import_media(s, i, str(p.get("text") or "")),
}


@route("GET", "/api/projects/([^/]+)/reportage")
def reportages(_, slug):
    return reportage.view(slug)


@route("POST", "/api/projects/([^/]+)/reportage/([a-z]+)")
def reportage_action(params, slug, action):
    if action not in REPORTAGE_ACTIONS:
        raise ws.WorkspaceError("این کار شناخته نشد.")
    return REPORTAGE_ACTIONS[action](slug, params, str(params.get("id") or ""))


@route("GET", "/api/media-categories")
def media_categories(_):
    return {"categories": reportage.categories()}


@route("GET", "/api/tracker")
def tracked_sites(_):
    return {"sites": tracker.sites() if mcp_client.configured("seosignal") else []}


@route("GET", "/api/projects/([^/]+)/answers")
def kept_answers(params, slug):
    return {"answers": answers.view(slug, str(params.get("playbook") or ""))}


@route("POST", "/api/projects/([^/]+)/answers/(add|remove)")
def keep_answer(params, slug, action):
    if action == "remove":
        return answers.remove(slug, str(params.get("id") or ""))
    return answers.add(slug, *(str(params.get(k) or "") for k in ("playbook", "subject", "text")))


@route("GET", "/api/projects/([^/]+)/tracker")
def tracked(params, slug):
    return tracker.suggest(slug, bool(params.get("force")))


@route("GET", "/api/projects/([^/]+)/tracker/([0-9]+)")
def tracked_rows(_, slug, project_id):
    return {"rows": tracker.rows(slug, project_id)}


@route("POST", "/api/projects/check")
def check(params):
    ws.check_new(params)
    return {"ok": True}


@route("POST", "/api/projects")
def create(params):
    project = ws.create_project(params)
    answers = params.get("answers")
    result = intake.answer(project["slug"], answers) if isinstance(answers, dict) else {}
    return {**project, **result}


@route("PUT", "/api/projects/([^/]+)")
def update(params, slug):
    return ws.update_project(slug, params)


@route("GET", "/api/projects/([^/]+)/dashboard")
def dashboard(params, slug):
    return normalize.build_dashboard(slug, params.get("view", ""))


@route("GET", "/api/projects/([^/]+)/docs")
def docs(_, slug):
    return {name: ws.read_doc(slug, name) for name in ws.EDITABLE}


@route("PUT", "/api/projects/([^/]+)/docs/([^/]+)")
def save_doc(params, slug, name):
    if not isinstance(params.get("text"), str):
        raise ws.WorkspaceError("متن فایل فرستاده نشده است.")
    ws.write_doc(slug, name, params["text"])
    return {"ok": True}


@route("GET", "/api/projects/([^/]+)/snapshots")
def snapshots(_, slug):
    return {"snapshots": [{**s["meta"], "file": s["file"], "range": s["data"].get("range") or s["data"].get("current")}
                          for s in ws.list_snapshots(slug)]}


@route("POST", "/api/projects/([^/]+)/fetch")
def fetch_job(params, slug):
    return fetch.fetch(slug, str(params.get("job", "")), span_from(params), str(params.get("query") or ""), bool(params.get("force")))


@route("POST", "/api/projects/([^/]+)/import")
def import_data(params, slug):
    return fetch.import_text(slug, str(params.get("text", "")))


@route("GET", "/api/projects/([^/]+)/claude-prompt")
def claude_prompt(params, slug):
    return {"prompt": fetch.claude_prompt(slug, span_from(params))}


@route("POST", "/api/projects/([^/]+)/pack")
def pack(params, slug):
    return pack_context.build_pack(slug, params)


@route("POST", "/api/projects/([^/]+)/export")
def export(params, slug):
    return pack_context.export_pack(slug, params)


# با هر نسخهٔ تازه عوض می‌شود تا تب‌های باز خودشان را تازه کنند
VERSION = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(STATIC.rglob("*")) if p.suffix in (".js", ".css", ".html"))).hexdigest()[:12]


class Handler(BaseHTTPRequestHandler):
    server_version = "SeoWorkspace"

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def do_PUT(self):
        self.dispatch("PUT")

    def dispatch(self, method: str) -> None:
        parts = urlsplit(self.path)
        try:
            if method == "GET" and parts.path == "/healthz":
                return self.reply(200, {"ok": True})
            if not self.trusted(method):
                return self.reply(403, {"error": "درخواست از خارج از برنامه رد شد."})
            if not self.authorized():
                return self.send(401, "رمز لازم است.".encode(), MIME[".txt"], {"WWW-Authenticate": 'Basic realm="SEO Workspace", charset="UTF-8"'})
            REQUEST.base = self.base()
            if method == "GET" and parts.path == "/oauth/callback":
                return self.login_done({k: v[0] for k, v in parse_qs(parts.query).items()})
            if method == "GET" and not parts.path.startswith("/api/"):
                return self.static(unquote(parts.path))
            params = {k: v[0] for k, v in parse_qs(parts.query).items()} if method == "GET" else self.body()
            for verb, pattern, handler in ROUTES:
                match = pattern.match(parts.path)
                if match and verb == method:
                    return self.reply(200, handler(params, *match.groups()))
            self.reply(404, {"error": "مسیر پیدا نشد."})
        except ws.WorkspaceError as exc:
            self.reply(400, {"error": str(exc)})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:  # noqa: BLE001 - خطای پیش‌بینی‌نشده باید در ترمینال دیده شود
            self.log_error("%s: %r", self.path, exc)
            self.reply(500, {"error": f"خطای داخلی: {type(exc).__name__}. جزئیات در ترمینال."})

    def trusted(self, method: str) -> bool:
        """جلوی سایت‌های دیگر را می‌گیرد که از مرورگر کاربر به این سرور درخواست بفرستند."""
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        public = {h.strip() for h in ws.env("ALLOWED_HOSTS").split(",") if h.strip()}
        origins = {f"http://{h}" for h in hosts} | {f"https://{h}" for h in public}
        origin = self.headers.get("Origin")
        if self.headers.get("Host") not in hosts | public or (origin and origin not in origins):
            return False
        return method == "GET" or self.headers.get("Content-Type", "").startswith("application/json")

    def base(self) -> str:
        host = self.headers.get("Host")  # در trusted بررسی شده است
        public = {h.strip() for h in ws.env("ALLOWED_HOSTS").split(",")}
        return f"{'https' if host in public else 'http'}://{host}"

    def login_done(self, params: dict) -> None:
        try:
            LOGIN["result"] = {"ok": True, "server": mcp_client.finish_login(params)}
        except ws.WorkspaceError as exc:
            LOGIN["result"] = {"ok": False, "message": str(exc)}
        self.send(303, b"", MIME[".txt"], {"Location": "/#/connections"})

    def authorized(self) -> bool:
        expected = getattr(self.server, "password", "")
        if not expected:
            return True
        scheme, _, token = self.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "basic":
            return False
        try:
            given = base64.b64decode(token, validate=True).partition(b":")[2]
        except ValueError:
            given = b""
        if hmac.compare_digest(given, expected.encode()):
            return True
        time.sleep(1)  # کند کردن حدس رمز
        return False

    def body(self) -> dict:
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if size > MAX_BODY:
                raise ws.WorkspaceError("حجم داده بیش از ۲۰ مگابایت است.")
            data = json.loads(self.rfile.read(size) or b"{}")
        except ValueError:
            raise ws.WorkspaceError("بدنهٔ درخواست JSON معتبر نیست.") from None
        if not isinstance(data, dict):
            raise ws.WorkspaceError("بدنهٔ درخواست باید یک شیء JSON باشد.")
        return data

    def static(self, path: str) -> None:
        base, name, download = (ws.EXPORTS, path[9:], True) if path.startswith("/exports/") else (STATIC, path.lstrip("/") or "index.html", False)
        target = (base / name).resolve()
        if not target.is_relative_to(base.resolve()) or not target.is_file() or target.suffix not in MIME:
            return self.reply(404, {"error": "فایل پیدا نشد."})
        extra = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(target.name)}"} if download else {}
        self.send(200, target.read_bytes(), MIME[target.suffix], extra)

    def reply(self, status: int, data: dict) -> None:
        self.send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def send(self, status: int, content: bytes, mime: str, extra: dict | None = None) -> None:
        self.send_response(status)
        headers = {"Content-Type": mime, "Content-Length": str(len(content)), "Cache-Control": "no-store", "X-App-Version": VERSION,
                   "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                   "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'", **(extra or {})}
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *_):
        pass

    def log_error(self, fmt, *args):
        sys.stderr.write(fmt % args + "\n")


def server_password() -> str:
    """رمز از APP_PASSWORD، یا یک رمز تصادفی که بار اول ساخته و فقط همان بار در لاگ چاپ می‌شود."""
    password = ws.env("APP_PASSWORD")
    path = ws.ROOT / ".password"
    if not password and path.exists():
        password = path.read_text("utf-8").strip()
    if not password:
        password = secrets.token_urlsafe(18)
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as handle:
            handle.write(password)
        print(f"رمز ورود ساخته شد (نام کاربری دلخواه): {password}", flush=True)
    if len(password) < MIN_PASSWORD:
        sys.exit(f"APP_PASSWORD باید حداقل {MIN_PASSWORD} نویسه باشد.")
    return password


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="داشبورد لوکال SEO Workspace")
    parser.add_argument("--port", type=int, default=int(ws.env("PORT", "8765")))
    parser.add_argument("--no-browser", action="store_true")
    options = parser.parse_args()
    host = ws.env("HOST", "127.0.0.1")
    ws.seed()
    try:
        server = ThreadingHTTPServer((host, options.port), Handler)
    except OSError:
        sys.exit(f"پورت {options.port} در حال استفاده است. با --port عدد دیگری بدهید.")
    if host not in ("127.0.0.1", "localhost"):
        server.password = server_password()
        options.no_browser = True
    url = f"http://127.0.0.1:{options.port}/"
    print(f"SEO Workspace: {url}\nبرای توقف Ctrl+C", flush=True)
    if not options.no_browser:
        threading.Timer(0.5, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
