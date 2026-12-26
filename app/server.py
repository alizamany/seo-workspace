"""سرور داشبورد، فقط با کتابخانهٔ استاندارد. پیش‌فرض 127.0.0.1 و بدون رمز است.

با HOST=0.0.0.0 (روی سرور، پشت پروکسی HTTPS) ورود با حساب کاربری اجباری می‌شود.

    python app/server.py
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import secrets
import sys
import threading
import webbrowser
import zipfile
from base64 import b64decode
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import fetch  # noqa: E402
import followup  # noqa: E402
import ga4  # noqa: E402
import actions  # noqa: E402
import agent  # noqa: E402
import answers  # noqa: E402
import atlas  # noqa: E402
import audit  # noqa: E402
import backup  # noqa: E402
import client_report  # noqa: E402
import connect as connector  # noqa: E402
import content  # noqa: E402
import auto  # noqa: E402
import ideas  # noqa: E402
import intake  # noqa: E402
import keywords  # noqa: E402
import links  # noqa: E402
import mcp_client  # noqa: E402
import models  # noqa: E402
import oauth  # noqa: E402
import pagespeed  # noqa: E402
import normalize  # noqa: E402
import pack_context  # noqa: E402
import ranks  # noqa: E402
import review  # noqa: E402
import reportage  # noqa: E402
import rollout  # noqa: E402
import runs  # noqa: E402
import sales  # noqa: E402
import speed  # noqa: E402
import schedule  # noqa: E402
import structure  # noqa: E402
import tasks  # noqa: E402
import tracker  # noqa: E402
import users  # noqa: E402
import wordpress  # noqa: E402
import workspace as ws  # noqa: E402

STATIC = Path(__file__).resolve().parent / "static"
MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".woff2": "font/woff2", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon", ".webmanifest": "application/manifest+json", ".txt": "text/plain; charset=utf-8", ".md": "text/markdown; charset=utf-8"}
ICONS = (".svg", ".png", ".ico")  # نشان‌ها عمومی‌اند؛ Claude، ChatGPT و مرورگرها از سایت خودشان می‌خوانندشان
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_BODY = 20 * 1024 * 1024
MIN_PASSWORD = 12
ROUTES: list[tuple[str, re.Pattern, object]] = []
REQUEST = threading.local()  # base: نشانی عمومی برنامه، user: کاربر، token: نشست، ip
LOGIN: dict[str, dict] = {}
HELPER = Path(__file__).resolve().parent.parent / "helper" / "seo-workspace-helper.php"


class File:
    """پاسخی که فایل است، نه JSON."""

    def __init__(self, data: bytes, mime: str, name: str = ""):
        self.data, self.mime, self.name = data, mime, name


def route(method: str, pattern: str, role: str = "editor"):
    """role حداقل نقش است؛ public یعنی بدون ورود. مسیرهای پروژه‌ای جدا هم بررسی می‌شوند که پروژه برای کاربر باز باشد."""
    def register(handler):
        ROUTES.append((method, re.compile(f"^{pattern}$"), handler, role, pattern.startswith("/api/projects/([^/]+)")))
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


def mine(projects: list[dict]) -> list[dict]:
    return [p for p in projects if users.can(REQUEST.user, p["slug"])]


@route("GET", "/api/state", "viewer")
def state(_):
    books = [{k: v for k, v in b.items() if k != "task"} for b in pack_context.load_playbooks()]
    return {"user": REQUEST.user, "projects": mine(ws.list_projects()), "playbooks": books, "sections": pack_context.SECTIONS,
            "default_sections": pack_context.DEFAULT_SECTIONS, "jobs": fetch.JOBS, "keyword_jobs": fetch.KEYWORD_JOBS,
            "mcp": mcp_client.configured(), "signal": mcp_client.configured("seosignal"), "triboon": mcp_client.configured("triboon"), "logins": [k for k, v in ws.connections().items() if v.get("grant")], "languages": ws.LANGUAGES,
            "gsc_sections": sorted(pack_context.GSC_ONLY), "scoped_sections": pack_context.SCOPED_SECTIONS, "modes": ws.MODES, "questions": intake.questions(),
            "models": models.connected(), "analytics": ga4.configured(), "pagespeed": pagespeed.configured(), "apps": sorted({k["app"] or "Antigravity" for k in users.keys(REQUEST.user["username"])})}


@route("GET", "/api/sites", "admin")
def sites(_):
    return {"sites": mcp_client.call("gsc_list_sites", {}).get("sites", [])}


@route("POST", "/api/connections/([a-z]+)", "admin")
def connect(params, server):
    try:
        return {"sites": mcp_client.connect(server, str(params.get("url") or ""), str(params.get("header") or ""))}
    except mcp_client.LoginNeeded as need:
        return {"login": oauth.begin(server, need.url, need.challenge, f"{REQUEST.base}/oauth/callback")}


@route("GET", "/api/models", "admin")
def model_list(_):
    return models.listing()


@route("POST", "/api/models/(claude|openai|gemini)", "admin")
def model_change(params, provider):
    if params.get("off"):
        return models.disconnect(provider)
    if params.get("model"):
        return models.choose(provider, str(params["model"]))
    return models.connect(provider, str(params.get("key") or ""))


@route("GET", "/api/analytics", "admin")
def analytics(_):
    return ga4.status()


@route("POST", "/api/analytics", "admin")
def analytics_change(params):
    return ga4.disconnect() if params.get("off") else ga4.connect(str(params.get("key") or ""))


@route("GET", "/api/pagespeed", "admin")
def pagespeed_status(_):
    return pagespeed.status()


@route("POST", "/api/pagespeed", "admin")
def pagespeed_change(params):
    return pagespeed.disconnect() if params.get("off") else pagespeed.connect(str(params.get("key") or ""))


@route("GET", "/api/keys")
def key_list(_):
    """برنامه‌هایی که با حساب همین کاربر به /mcp وصل‌اند."""
    return {"url": f"{REQUEST.base}/mcp", "keys": users.keys(REQUEST.user["username"])}


@route("POST", "/api/keys/(add|drop)")
def key_change(params, action):
    name = REQUEST.user["username"]
    return {"token": users.add_key(name)} if action == "add" else users.drop_key(name, str(params.get("id") or ""))


@route("POST", "/api/connect/(look|allow|deny)", "viewer")
def connect_app(params, action):
    """صفحهٔ «اجازهٔ اتصال» برای کانکتور Claude، ChatGPT و Gemini."""
    if action == "deny":
        return connector.deny(params, REQUEST.base)
    can = users.RANK[REQUEST.user["role"]] >= users.RANK["editor"]
    if action == "look":
        return {**connector.look(params, REQUEST.base), "can": can, "projects": [p["name"] for p in mine(ws.list_projects())]}
    if not can:
        raise users.Denied("نقش شما اجازهٔ این کار را ندارد.")
    return connector.allow(params, REQUEST.base, REQUEST.user["username"])


@route("GET", "/api/login-result", "admin")
def login_result(_):
    """نتیجهٔ آخرین ورود مرورگری، فقط یک بار. در نشانی نمی‌آید تا لینک ساختگی نتواند پیام جعلی نشان دهد."""
    return {"result": LOGIN.pop("result", None)}


# ---------- حساب کاربری ----------

@route("POST", "/api/login", "public")
def login(params):
    REQUEST.set_session(users.login(str(params.get("username") or ""), str(params.get("password") or ""), REQUEST.ip))
    return {"ok": True}


@route("POST", "/api/link", "public")
def open_link(params):
    """لینک دعوت یا رمز تازه. بدون رمز فقط اطلاعات لینک را می‌دهد."""
    token = str(params.get("token") or "")
    if not params.get("password"):
        return users.link_info(token)
    REQUEST.set_session(users.use_link(token, params))
    return {"ok": True}


@route("POST", "/api/logout", "viewer")
def logout(_):
    users.logout(REQUEST.token)
    REQUEST.set_session("")
    return {"ok": True}


@route("POST", "/api/account", "viewer")
def account(params):
    if not REQUEST.user["username"]:
        raise ws.WorkspaceError("در اجرای لوکال حساب کاربری لازم نیست.")
    return users.change(REQUEST.user["username"], params, REQUEST.token)


@route("GET", "/api/users", "admin")
def user_list(_):
    return users.listing()


USER_ACTIONS = {
    "invite": lambda p, name: {"token": users.invite(str(p.get("role") or ""), p.get("projects"), p.get("note"))},
    "cancel": lambda p, name: users.cancel_invite(str(p.get("id") or "")),
    "reset": lambda p, name: {"token": users.reset(name)},
    "access": lambda p, name: users.set_access(name, str(p.get("role") or ""), p.get("projects")),
    "remove": lambda p, name: users.remove(name),
}


@route("POST", "/api/users/(invite|cancel|reset|access|remove)", "admin")
def user_action(params, action):
    name = str(params.get("username") or "")
    if action == "remove" and name == REQUEST.user["username"]:
        raise ws.WorkspaceError("حساب خودتان را نمی‌توانید حذف کنید.")
    return USER_ACTIONS[action](params, name)


@route("GET", "/api/projects/([^/]+)/workflow")
def workflow(_, slug):
    return intake.workflow(slug)


@route("GET", "/api/projects/([^/]+)/briefs")
def briefs(_, slug):
    return {"items": intake.briefs(slug)}


@route("POST", "/api/projects/([^/]+)/workflow")
def pass_step(params, slug):
    return intake.pass_step(slug, str(params.get("step") or ""))


@route("GET", "/api/projects/([^/]+)/intake")
def open_questions(_, slug):
    return {"open": intake.open_questions(slug)}


@route("POST", "/api/projects/([^/]+)/intake")
def answer(params, slug):
    return intake.answer(slug, params)


@route("GET", "/api/overview", "viewer")
def overview(_):
    return {"projects": auto.overview(mine(ws.list_projects()), REQUEST.user["role"] != "viewer")}


@route("GET", "/api/projects/([^/]+)/report", "viewer")
def report_view(params, slug):
    return client_report.view(slug, str(params.get("view") or ""), str(params.get("lang") or ""))


@route("POST", "/api/projects/([^/]+)/report")
def report_save(params, slug):
    return client_report.save(slug, params)


@route("GET", "/api/projects/([^/]+)/report.html", "viewer")
def report_file(params, slug):
    page, name = client_report.download(slug, str(params.get("view") or ""), str(params.get("lang") or ""))
    return File(page, MIME[".html"], name)


@route("GET", "/api/projects/([^/]+)/actions", "viewer")
def action_list(_, slug):
    return actions.view(slug, lambda items: sales.price(slug, items))


@route("POST", "/api/projects/([^/]+)/actions")
def action_change(params, slug):
    return actions.change(slug, params)


@route("POST", "/api/projects/([^/]+)/actions/measure")
def action_measure(params, slug):
    return actions.measure(slug, str(params.get("id") or ""))


LINK_ACTIONS = {
    "check": lambda s, p: links.check(s, bool(p.get("again"))),
    "mark": lambda s, p: links.mark(s, _list(p, "ids"), str(p.get("state") or "")),
}
LINK_ADMIN = {
    "insert": lambda s, p: links.insert(s, str(p.get("id") or ""), p.get("sure") is True),
    "undo": lambda s, p: links.undo(s, str(p.get("id") or "")),
}


@route("GET", "/api/projects/([^/]+)/links")
def link_list(_, slug):
    return links.view(slug)


@route("POST", f"/api/projects/([^/]+)/links/({'|'.join(LINK_ACTIONS)})")
def link_action(params, slug, action):
    return LINK_ACTIONS[action](slug, params)


@route("POST", f"/api/projects/([^/]+)/links/({'|'.join(LINK_ADMIN)})", "admin")
def link_change(params, slug, action):
    return LINK_ADMIN[action](slug, params)


FOLLOW_ACTIONS = {
    "add": lambda s, p: followup.add(s, p),
    "remove": lambda s, p: followup.remove(s, str(p.get("id") or "")),
    "change": lambda s, p: followup.change(s, str(p.get("id") or ""), p),
    "numbers": lambda s, p: followup.numbers(s, _list(p, "ids")),
    "inspect": lambda s, p: followup.inspect(s, _list(p, "ids")),
    "recent": lambda s, p: followup.recent(s),
}


@route("GET", "/api/projects/([^/]+)/follow", "viewer")
def follow_list(_, slug):
    return followup.view(slug)


@route("GET", "/api/projects/([^/]+)/follow/([0-9a-f]{12})", "viewer")
def follow_page(_, slug, key):
    return followup.detail(slug, key)


@route("POST", f"/api/projects/([^/]+)/follow/({'|'.join(FOLLOW_ACTIONS)})")
def follow_action(params, slug, action):
    return FOLLOW_ACTIONS[action](slug, params)


RANK_ACTIONS = {
    "refresh": lambda s, p: ranks.refresh(s, True),
    "add": lambda s, p: ranks.add(s, p),
    "remove": lambda s, p: ranks.remove(s, _list(p, "ids")),
    "restore": lambda s, p: ranks.restore(s),
    "change": lambda s, p: ranks.change(s, p),
    "follow": lambda s, p: ranks.follow(s, str(p.get("id") or ""), p.get("on") is True),
}


@route("GET", "/api/projects/([^/]+)/ranks", "viewer")
def rank_list(params, slug):
    return ranks.view(slug, str(params.get("with") or ""), [p for p in mine(ws.list_projects()) if p["slug"] != slug and not p.get("sample")])


@route("GET", "/api/projects/([^/]+)/ranks/word", "viewer")
def rank_word(params, slug):
    return ranks.detail(slug, str(params.get("id") or ""), str(params.get("with") or ""))


@route("POST", f"/api/projects/([^/]+)/ranks/({'|'.join(RANK_ACTIONS)})")
def rank_action(params, slug, action):
    return RANK_ACTIONS[action](slug, params)


def own_property(params: dict) -> dict:
    """یک کلید همهٔ Propertyها را می‌بیند؛ پس همکار نمی‌تواند با نوشتن شناسه، فروش سایت دیگری را باز کند."""
    if "property" in params and REQUEST.user["role"] != "admin":
        raise ws.WorkspaceError("Property را مدیر انتخاب می‌کند. رویدادها و واحد پول را خودتان می‌توانید عوض کنید.")
    return params


SALES_ACTIONS = {
    "setup": lambda s, p: sales.setup(s, own_property(p)),
    "refresh": lambda s, p: sales.refresh(s, spans=span_from(p)) if p.get("span") else sales.refresh(s, _count(p, "days"), str(p.get("compare") or "previous"), remember=True),
    "import": lambda s, p: sales.bring(s, p),
}


@route("GET", "/api/projects/([^/]+)/sales", "viewer")
def sales_view(params, slug):
    return sales.view(slug, str(params.get("view") or ""), REQUEST.user["role"] != "viewer")


@route("GET", "/api/projects/([^/]+)/sales/properties", "admin")
def sales_properties(_, slug):
    """فقط برای مدیر، چون نام سایت مشتری‌های دیگر هم در آن است."""
    return {"properties": ga4.properties(), "email": ga4.status()["email"], "site": keywords._domain(ws.load_project(slug))}


@route("POST", f"/api/projects/([^/]+)/sales/({'|'.join(SALES_ACTIONS)})")
def sales_action(params, slug, action):
    return SALES_ACTIONS[action](slug, params)


SPEED_ACTIONS = {
    "refresh": lambda s, p: speed.refresh(s),
    "test": lambda s, p: speed.test(s, _list(p, "ids") if p.get("ids") is not None else None, _list(p, "devices")),
    "stop": lambda s, p: speed.stop(s),
    "choose": lambda s, p: speed.choose(s, str(p.get("add") or ""), str(p.get("remove") or "")),
    "mark": lambda s, p: speed.mark(s, str(p.get("id") or ""), str(p.get("state") or ""), str(p.get("device") or "phone"), REQUEST.user["username"]),
}


@route("GET", "/api/projects/([^/]+)/speed", "viewer")
def speed_view(params, slug):
    return speed.view(slug, str(params.get("device") or "phone"), REQUEST.user["role"] != "viewer")


@route("GET", "/api/projects/([^/]+)/speed/progress")
def speed_progress(_, slug):
    return speed.progress(slug)


@route("POST", f"/api/projects/([^/]+)/speed/({'|'.join(SPEED_ACTIONS)})")
def speed_action(params, slug, action):
    return SPEED_ACTIONS[action](slug, params)


AUDIT_ACTIONS = {
    "start": lambda s, p: audit.start(s, _count(p, "limit")),
    "stop": lambda s, p: audit.stop(s),
    "resume": lambda s, p: audit.resume(s, _count(p, "limit")),
    "finish": lambda s, p: audit.finish(s),
    "table": lambda s, p: audit.table(s, str(p.get("text") or "")),
    "console": lambda s, p: audit.console_only(s),
    "recheck": lambda s, p: audit.recheck(s, str(p.get("rule") or "")),
    "mark": lambda s, p: audit.mark(s, str(p.get("rule") or ""), str(p.get("state") or ""), REQUEST.user["username"] or ""),
    "skip": lambda s, p: audit.skip(s, str(p.get("rule") or ""), _list(p, "urls"), p.get("on") is True),
    "watch": lambda s, p: audit.set_watch(s, p.get("on") is True),
}


@route("GET", "/api/projects/([^/]+)/audit")
def audit_view(_, slug):
    return audit.view(slug)


@route("GET", "/api/projects/([^/]+)/audit/progress")
def audit_progress(_, slug):
    return audit.progress(slug)


@route("GET", "/api/projects/([^/]+)/audit/finding")
def audit_finding(params, slug):
    return audit.detail(slug, str(params.get("rule") or ""))


@route("GET", "/api/projects/([^/]+)/audit/excel")
def audit_excel(_, slug):
    return File(audit.excel(slug), XLSX, f"{slug}-technical-audit-{date.today().isoformat()}.xlsx")


@route("POST", f"/api/projects/([^/]+)/audit/({'|'.join(AUDIT_ACTIONS)})")
def audit_action(params, slug, action):
    return AUDIT_ACTIONS[action](slug, params)


@route("GET", "/api/projects/([^/]+)/review", "viewer")
def review_pages(_, slug):
    return review.view(slug)


@route("GET", "/api/projects/([^/]+)/review/detail", "viewer")
def review_detail(params, slug):
    return review.detail(slug, str(params.get("url") or ""))


@route("POST", "/api/projects/([^/]+)/review/(add|remove|fetch|content)")
def review_action(params, slug, action):
    url = str(params.get("url") or "")
    if action == "add":
        return review.add(slug, str(params.get("text") or ""))
    if action == "content":
        return review.read_content(slug, url, str(params.get("text") or ""))
    return review.remove(slug, url) if action == "remove" else review.fetch_page(slug, url, str(params.get("baseline") or "previous"))


@route("GET", "/api/projects/([^/]+)/keywords")
def keyword_map(_, slug):
    data = keywords.view(slug)
    have = {k["key"] for c in data["clusters"] for k in c["keywords"]} | {k["key"] for k in data["junk"]}
    return {**data, **atlas.view(slug, data), "ideas": ideas.view(slug, have)}


@route("GET", "/api/projects/([^/]+)/map.xlsx")
def map_excel(_, slug):
    return File(atlas.excel(slug), XLSX, f"{slug}-keyword-map-{date.today().isoformat()}.xlsx")


def _list(params: dict, name: str) -> list:
    if not isinstance(params.get(name), list):
        raise ws.WorkspaceError("فهرستی فرستاده نشده است.")
    return params[name]


def _count(params: dict, name: str) -> int:
    value = params.get(name) or 0
    if not isinstance(value, int):
        raise ws.WorkspaceError("تعداد باید عدد باشد.")
    return value


def own_tracker(slug: str, project_id: str) -> bool:
    """پایش سایت‌های دیگر حساب سئو سیگنال فقط برای مدیر باز است."""
    return REQUEST.user["role"] == "admin" or any(p["id"] == project_id for p in tracker.suggest(slug)["mine"])


KEYWORD_ACTIONS = {
    "research": lambda s, p: keywords.research(s, str(p.get("seed") or ""), str(p.get("kind") or ""), bool(p.get("force"))),
    "add": lambda s, p: keywords.add(s, _list(p, "items"), "tracker" if p.get("source") == "tracker" else "seosignal"),
    "remove": lambda s, p: keywords.remove(s, _list(p, "keys")),
    "move": lambda s, p: keywords.move(s, _list(p, "keys"), str(p.get("cluster") or "")),
    "gsc": lambda s, p: keywords.from_gsc(s),
    "volumes": lambda s, p: keywords.fill_volumes(s),
    "import": lambda s, p: (structure.import_answer if structure.fits(str(p.get("text") or "")) else keywords.import_text)(s, str(p.get("text") or "")),
    "sitemap": lambda s, p: keywords.read_sitemap(s, str(p.get("url") or "")),
    "pagesgsc": lambda s, p: keywords.pages_from_gsc(s),
    "pagestext": lambda s, p: keywords.pages_from_text(s, str(p.get("text") or "")),
    "tracker": lambda s, p: tracker.add_all(s, [i for i in _list(p, "ids") if own_tracker(s, str(i))]),
    "approve": lambda s, p: keywords.approve(s, _list(p, "ids")),
    "group": lambda s, p: keywords.categorise(s, _list(p, "ids"), str(p.get("name") or "")),
    "describe": lambda s, p: ideas.describe(s, str(p.get("about") or ""), str(p.get("products") or "")),
    "pick": lambda s, p: ideas.add(s, _list(p, "items")),
    "merge": lambda s, p: keywords.merge(s, _list(p, "ids"), str(p.get("name") or "")),
    "cluster": lambda s, p: keywords.edit_cluster(s, str(p.get("id") or ""), p),
}


@route("POST", "/api/projects/([^/]+)/keywords/([a-z]+)")
def keyword_action(params, slug, action):
    if action not in KEYWORD_ACTIONS:
        raise ws.WorkspaceError("این کار شناخته نشد.")
    return KEYWORD_ACTIONS[action](slug, params)


STRUCTURE_ACTIONS = {
    "import": lambda s, p: structure.import_answer(s, str(p.get("text") or "")),
    "save": lambda s, p: structure.save(s, p),
    "place": lambda s, p: structure.place(s, _list(p, "ids")),
    "skip": lambda s, p: structure.skip(s, _list(p, "ids"), bool(p.get("on"))),
    "add": lambda s, p: structure.add_page(s, p),
    "drop": lambda s, p: structure.drop_page(s, str(p.get("key") or "")),
    "approve": lambda s, p: structure.approve(s),
}


@route("GET", "/api/projects/([^/]+)/structure")
def site_structure(_, slug):
    return structure.view(slug)


@route("POST", "/api/projects/([^/]+)/structure/([a-z]+)")
def structure_action(params, slug, action):
    if action not in STRUCTURE_ACTIONS:
        raise ws.WorkspaceError("این کار شناخته نشد.")
    return STRUCTURE_ACTIONS[action](slug, params)


SITE_ACTIONS = {
    "answer": lambda s, p: rollout.answer(s, p),
    "confirm": lambda s, p: rollout.confirm(s, bool(p.get("on"))),
    "attributes": lambda s, p: rollout.set_attributes(s, _list(p, "items")),
    # فقط باز کردن صفحه‌های عمومی سایت، مثل یک بازدیدکننده
    "survey": lambda s, p: rollout.survey(s),
    "check": lambda s, p: rollout.check(s, _list(p, "keys")),
    "same": lambda s, p: rollout.same(s, str(p.get("key") or ""), str(p.get("url") or "")),
}
# این‌ها به سایت کارفرما وصل می‌شوند یا چیزی در آن می‌سازند
SITE_ADMIN = {
    "connect": lambda s, p: wordpress.connect(s, *(str(p.get(k) or "") for k in ("url", "user", "password"))),
    "begin": lambda s, p: {"go": wordpress.begin(s, str(p.get("url") or ""), REQUEST.user["username"], REQUEST.base + "/site-login")},
    "refresh": lambda s, p: wordpress.refresh(s),
    "forget": lambda s, p: wordpress.forget(s),
    "plan": lambda s, p: rollout.plan(s),
    "build": lambda s, p: rollout.build(s, str(p.get("key") or "")),
    "attribute": lambda s, p: rollout.build_attribute(s, str(p.get("name") or "")),
}


@route("GET", "/api/projects/([^/]+)/site")
def site_view(_, slug):
    return {**rollout.view(slug), "login": LOGIN.pop(f"site:{slug}", None), "helper": re.search(r"Version: ([\d.]+)", HELPER.read_text("utf-8"))[1]}


@route("POST", f"/api/projects/([^/]+)/site/({'|'.join(SITE_ACTIONS)})")
def site_action(params, slug, action):
    return SITE_ACTIONS[action](slug, params)


@route("POST", f"/api/projects/([^/]+)/site/({'|'.join(SITE_ADMIN)})", "admin")
def site_change(params, slug, action):
    return SITE_ADMIN[action](slug, params)


@route("GET", "/api/projects/([^/]+)/pages.xlsx")
def site_file(_, slug):
    return File(rollout.excel(slug), XLSX, f"{slug}-site-pages-{date.today().isoformat()}.xlsx")


@route("GET", "/api/backup.zip", "admin")
def backup_file(params):
    """همهٔ پروژه‌ها، یا فقط پروژهٔ خواسته‌شده؛ بدون رمز، کلید و کاربران."""
    wanted = str(params.get("project") or "")
    chosen = [p["slug"] for p in ws.list_projects() if not p.get("sample") and wanted in ("", p["slug"])]
    if not chosen:
        raise ws.WorkspaceError("پروژه‌ای برای پشتیبان گرفتن نیست.")
    return File(backup.make(chosen), "application/zip", f"seo-workspace-{wanted or 'backup'}-{date.today().isoformat()}.zip")


@route("POST", "/api/backup/restore", "admin")
def backup_restore(params):
    try:
        return backup.restore(b64decode(str(params.get("data") or ""), validate=True))
    except ValueError:
        raise ws.WorkspaceError("فایل درست فرستاده نشد؛ دوباره امتحان کنید.") from None


@route("GET", "/api/helper.zip")
def helper_zip(_):
    """افزونهٔ کمکی وردپرس، آمادهٔ «افزودن افزونه ← بارگذاری»."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as pack:
        pack.writestr("seo-workspace-helper/seo-workspace-helper.php", HELPER.read_bytes())
    return File(out.getvalue(), "application/zip", "seo-workspace-helper.zip")


@route("GET", "/api/projects/([^/]+)/calendar")
def calendar_view(_, slug):
    return schedule.view(slug)


@route("POST", "/api/projects/([^/]+)/calendar")
def calendar_change(params, slug):
    return schedule.change(slug, params)


@route("GET", "/api/projects/([^/]+)/calendar.xlsx")
def calendar_file(_, slug):
    return File(schedule.excel(slug), XLSX, f"{slug}-content-calendar-{date.today().isoformat()}.xlsx")


CONTENT_ACTIONS = {
    "save": lambda s, p, i: content.save(s, i, p),
    "approve": lambda s, p, i: content.approve(s, _list(p, "ids"), p.get("on") is not False),
    "image": lambda s, p, i: content.add_image(s, i, *(str(p.get(k) or "") for k in ("name", "data", "alt"))),
    "drop": lambda s, p, i: content.drop_image(s, i, str(p.get("name") or "")),
    "mark": lambda s, p, i: content.mark(s, i, str(p.get("url") or "")),
}
CONTENT_ADMIN = {
    "publish": lambda s, p, i: content.publish(s, i, str(p.get("how") or "draft"), bool(p.get("replace"))),
    "restore": lambda s, p, i: content.restore(s, i),
}


@route("GET", "/api/projects/([^/]+)/content")
def content_view(params, slug):
    if params.get("id"):
        earlier = tasks.pending(slug, {"playbook": content.PLAYBOOK, "cluster": str(params["id"])})
        return {**content.detail(slug, str(params["id"])), "feedback": earlier and earlier["feedback"]["text"]}
    return {"items": content.queue(slug), "states": content.STATES, "site": wordpress.info(slug), "platform": rollout.platform(slug)}


@route("POST", f"/api/projects/([^/]+)/content/({'|'.join(CONTENT_ACTIONS)})")
def content_action(params, slug, action):
    return CONTENT_ACTIONS[action](slug, params, str(params.get("id") or ""))


@route("POST", f"/api/projects/([^/]+)/content/({'|'.join(CONTENT_ADMIN)})", "admin")
def content_publish(params, slug, action):
    return CONTENT_ADMIN[action](slug, params, str(params.get("id") or ""))


@route("GET", "/api/projects/([^/]+)/media/([a-z0-9.-]+)")
def content_media(_, slug, name):
    return File(*content.media(slug, name))


@route("GET", "/api/projects/([^/]+)/handover.zip")
def handover(_, slug):
    return File(content.handover(slug), "application/zip", f"{slug}-content-{date.today().isoformat()}.zip")


@route("POST", "/api/projects/([^/]+)/tables/([a-z-]+)")
def table_import(params, slug, playbook):
    return tasks.import_table(slug, playbook, str(params.get("text") or ""), chosen=True)


REPORTAGE_ACTIONS = {
    "match": lambda s, p, i: reportage.match(s, str(p.get("text") or "")),
    "create": lambda s, p, i: reportage.create(s, str(p.get("url") or ""), str(p.get("keyword") or ""), p.get("targets"), p.get("types"), str(p.get("brand") or ""), str(p.get("note") or "")),
    "setup": lambda s, p, i: reportage.setup(s, i, p.get("targets"), p.get("types"), str(p.get("brand") or ""), str(p.get("note") or "")),
    "policy": lambda s, p, i: reportage.set_policy(s, str(p.get("text") or "")),
    "themes": lambda s, p, i: reportage.themes(s, i),
    "suggest": lambda s, p, i: reportage.suggest_anchors(s, i, str(p.get("host") or "")),
    "anchors": lambda s, p, i: reportage.set_anchors(s, i, str(p.get("host") or ""), p.get("anchors")),
    "title": lambda s, p, i: reportage.set_title(s, i, str(p.get("host") or ""), str(p.get("title") or "")),
    "ideas": lambda s, p, i: reportage.import_ideas(s, i, str(p.get("text") or "")),
    "rules": lambda s, p, i: reportage.set_rules(s, str(p.get("host") or ""), str(p.get("text") or "")),
    "refresh": lambda s, p, i: reportage.refresh_rules(s, i),
    "brief": lambda s, p, i: reportage.brief_text(s, i, str(p.get("host") or "")),
    "approve": lambda s, p, i: reportage.approve(s, i, str(p.get("host") or ""), str(p.get("answer") or "")),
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


@route("GET", "/api/tracker", "admin")
def tracked_sites(_):
    return {"sites": tracker.sites() if mcp_client.configured("seosignal") else []}


@route("GET", "/api/projects/([^/]+)/answers")
def kept_answers(params, slug):
    return {"answers": tasks.kept(slug, str(params.get("playbook") or ""))}


@route("GET", "/api/projects/([^/]+)/news")
def news(_, slug):
    return {"last": answers.news(slug)}


@route("POST", "/api/projects/([^/]+)/answers/(add|remove|feedback|use)")
def keep_answer(params, slug, action):
    if action == "remove":
        return answers.remove(slug, str(params.get("id") or ""))
    if action == "use":
        return tasks.use(slug, str(params.get("id") or ""))
    if action == "feedback":
        return tasks.feedback(slug, *(str(params.get(k) or "") for k in ("text", "id", "cluster")), keep_rule=params.get("keep") is True)
    return tasks.keep(slug, *(str(params.get(k) or "") for k in ("playbook", "subject", "text", "cluster")))


@route("GET", "/api/projects/([^/]+)/runs")
def run_list(params, slug):
    return {"runs": runs.view(slug, str(params.get("playbook") or ""))}


@route("POST", "/api/projects/([^/]+)/runs/(start|stop|drop|imported)")
def run_change(params, slug, action):
    """start بسته را با API مدل اجرا می‌کند و هزینه دارد؛ فقط با کلیک کاربر صدا زده می‌شود."""
    if action != "start":
        return runs.change(slug, action, str(params.get("id") or ""))
    text = pack_context.build_pack(slug, params)["markdown"]
    return runs.start(slug, str(params.get("provider") or ""), text, *(str(params.get(k) or "") for k in ("playbook", "subject", "cluster")))


@route("GET", "/api/projects/([^/]+)/tracker")
def tracked(params, slug):
    found = tracker.suggest(slug, bool(params.get("force")))
    return found if REQUEST.user["role"] == "admin" else {**found, "others": []}


@route("GET", "/api/projects/([^/]+)/tracker/([0-9]+)")
def tracked_rows(_, slug, project_id):
    if not own_tracker(slug, project_id):
        raise users.Denied("این پایش برای سایت دیگری است.")
    return {"rows": tracker.rows(slug, project_id)}


@route("POST", "/api/projects/check", "admin")
def check(params):
    ws.check_new(params)
    return {"ok": True}


@route("POST", "/api/projects", "admin")
def create(params):
    project = ws.create_project(params)
    answers = params.get("answers")
    result = intake.answer(project["slug"], answers) if isinstance(answers, dict) else {}
    if project["mode"]:
        intake.pass_step(project["slug"], "context")  # همین حالا پرسیده شد؛ بی‌جواب‌ها در همان مرحله می‌مانند
    auto.wake.set()
    return {**project, **result}


@route("PUT", "/api/projects/([^/]+)", "admin")
def update(params, slug):
    project = ws.update_project(slug, params)
    auto.wake.set()  # سرچ کنسولی که تازه وصل شده منتظر دور بعد نمی‌ماند
    return project


@route("GET", "/api/projects/([^/]+)/dashboard", "viewer")
def dashboard(params, slug):
    data = normalize.build_dashboard(slug, params.get("view", ""))
    view = data.get("view") or {}
    return {**data, "ranks": ranks.digest(slug, view.get("current"), view.get("previous")), "sales": sales.digest(slug, view["current"], view["previous"]) if view else None}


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


# سندهای معرفی و درهای ورود کانکتورها؛ مقدار DOORS نوع محتوای لازم است
ABOUT = {path + tail: made for path, made in (("/.well-known/oauth-protected-resource", connector.resource), ("/.well-known/oauth-authorization-server", connector.described)) for tail in ("", "/mcp")}
DOORS = {"/oauth/register": "application/json", "/oauth/token": "application/x-www-form-urlencoded", "/oauth/revoke": "application/x-www-form-urlencoded"}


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
            if not self.trusted(method, parts.path):
                return self.reply(403, {"error": "درخواست از خارج از برنامه رد شد."})
            self.extra = {}
            if method == "GET" and parts.path in ABOUT:
                return self.reply(200, ABOUT[parts.path](self.base()))
            if method == "GET" and parts.path == "/oauth/authorize":
                return self.send(303, b"", MIME[".txt"], {"Location": f"/#/connect?{parts.query}"})
            if method == "POST" and parts.path in DOORS:
                return self.door(parts.path)
            if parts.path == "/mcp":
                return self.agent(method)
            REQUEST.base, REQUEST.token, REQUEST.ip, REQUEST.set_session = self.base(), self.token(), self.address(), self.set_session
            user = REQUEST.user = users.who(REQUEST.token) if getattr(self.server, "login", False) else users.LOCAL
            query = {k: v[0] for k, v in parse_qs(parts.query).items()} if method == "GET" else {}
            if method == "GET" and parts.path == "/oauth/callback":
                return self.login_done(query)
            if method == "GET" and parts.path == "/site-login":
                return self.site_login(query)
            if method == "GET" and not parts.path.startswith("/api/"):
                return self.static(unquote(parts.path))
            for verb, pattern, handler, role, scoped in ROUTES:
                match = pattern.match(parts.path)
                if match and verb == method:
                    if role != "public":
                        refused = self.refusal(user, role, match[1] if scoped else "", parts.path)
                        if refused:
                            return self.reply(*refused)
                    return self.reply(200, handler(query if method == "GET" else self.body(), *match.groups()))
            self.reply(404, {"error": "مسیر پیدا نشد."})
        except ws.WorkspaceError as exc:
            self.reply(getattr(exc, "status", 0) if isinstance(exc, (users.Denied, users.TooMany)) else 400, {"error": str(exc)})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:  # noqa: BLE001 - خطای پیش‌بینی‌نشده باید در ترمینال دیده شود
            self.log_error("%s: %r", self.path, exc)
            self.reply(500, {"error": f"خطای داخلی: {type(exc).__name__}. جزئیات در ترمینال."})

    def trusted(self, method: str, path: str) -> bool:
        """جلوی سایت‌های دیگر را می‌گیرد که از مرورگر کاربر به این سرور درخواست بفرستند."""
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        public = {h.strip() for h in ws.env("ALLOWED_HOSTS").split(",") if h.strip()}
        origins = {f"http://{h}" for h in hosts} | {f"https://{h}" for h in public}
        if path == "/mcp" or path in DOORS:  # کوکی اینجا پذیرفته نمی‌شود، پس درخواست از این سایت‌ها خطری ندارد
            origins |= connector.ORIGINS
        origin = self.headers.get("Origin")
        if self.headers.get("Host") not in hosts | public:
            return False
        if method == "GET" and (path == "/favicon.ico" or path.startswith("/icons/")):
            return True
        if origin and origin not in origins:
            return False
        return method == "GET" or self.headers.get("Content-Type", "").startswith(DOORS.get(path, "application/json"))

    def door(self, path: str) -> None:
        """ثبت، توکن و قطع اتصال کانکتورها. پاسخ خطا شکل استاندارد OAuth را دارد."""
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 <= size <= 65536:
                raise connector.Refused("invalid_request", "The request is too large.")
            raw = self.rfile.read(size)
            if path == "/oauth/register":
                try:
                    given = json.loads(raw)
                except ValueError:
                    given = None
                if not isinstance(given, dict):
                    raise connector.Refused("invalid_client_metadata", "The body must be a JSON object.")
                return self.reply(201, connector.register(given))
            try:
                form = {k: v[0] for k, v in parse_qs(raw.decode(), max_num_fields=40).items()}
            except ValueError:
                raise connector.Refused("invalid_request", "The form is not valid.") from None
            answer = connector.token if path == "/oauth/token" else connector.revoke
            return self.reply(200, answer(form, self.headers.get("Authorization") or ""))
        except connector.Refused as exc:
            self.log_error("%s: %s (%s)", path, exc.body["error"], str(self.headers.get("User-Agent") or "")[:80].encode("unicode_escape").decode())
            return self.reply(exc.status, exc.body)

    def agent(self, method: str) -> None:
        """MCP برای برنامه‌ها، فقط با کلید یا توکن کانکتور؛ کوکی مرورگر اینجا پذیرفته نمی‌شود."""
        kind, _, token = (self.headers.get("Authorization") or "").partition(" ")
        user = users.who_key(token.strip(), getattr(self.server, "login", False)) if kind.lower() == "bearer" and token else None
        if not user:
            self.extra["WWW-Authenticate"] = connector.challenge(self.base(), bool(token))
            return self.reply(401, {"error": "کلید اتصال درست نیست یا باطل شده است."})
        if users.RANK[user["role"]] < users.RANK["editor"]:
            return self.reply(403, {"error": "نقش شما اجازهٔ این کار را ندارد."})
        if method != "POST":
            self.extra["Allow"] = "POST"
            return self.reply(405, {"error": "فقط POST."})
        answer = agent.handle(self.body(), user, self.base())
        return self.reply(200, answer) if answer else self.send(202, b"", MIME[".txt"])

    def refusal(self, user: dict | None, role: str, slug: str, path: str) -> tuple | None:
        if not user:
            return 401, {"error": "وارد حساب خود شوید."}
        if user["must_change"] and path not in ("/api/state", "/api/account", "/api/logout"):
            return 403, {"error": "اول نام کاربری و رمز خودتان را بگذارید."}
        if users.RANK[user["role"]] < users.RANK[role]:
            return 403, {"error": "نقش شما اجازهٔ این کار را ندارد."}
        if slug and not users.can(user, slug):
            return 403, {"error": "این پروژه برای حساب شما باز نیست."}
        return None

    def cookie_name(self) -> str:
        return "__Host-sid" if self.base().startswith("https") else "sid"

    def token(self) -> str:
        pairs = (part.strip().partition("=") for part in (self.headers.get("Cookie") or "").split(";"))
        return next((value for name, _, value in pairs if name == self.cookie_name()), "")

    def set_session(self, token: str) -> None:
        safe = "; Secure" if self.cookie_name().startswith("__Host-") else ""
        self.extra["Set-Cookie"] = f"{self.cookie_name()}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={users.SESSION_DAYS * 86400 if token else 0}{safe}"

    def address(self) -> str:
        """پشت Traefik، آخرین نشانی X-Forwarded-For را خود پراکسی می‌نویسد."""
        return (self.headers.get("X-Forwarded-For") or "").split(",")[-1].strip() or self.client_address[0]

    def base(self) -> str:
        host = self.headers.get("Host")  # در trusted بررسی شده است
        public = {h.strip() for h in ws.env("ALLOWED_HOSTS").split(",")}
        return f"{'https' if host in public else 'http'}://{host}"

    def login_done(self, params: dict) -> None:
        if self.refusal(REQUEST.user, "admin", "", ""):
            return self.send(303, b"", MIME[".txt"], {"Location": "/"})
        try:
            LOGIN["result"] = {"ok": True, "server": mcp_client.finish_login(params)}
        except ws.WorkspaceError as exc:
            LOGIN["result"] = {"ok": False, "message": str(exc)}
        self.send(303, b"", MIME[".txt"], {"Location": "/#/connections"})

    def site_login(self, params: dict) -> None:
        """برگشت از صفحهٔ «تأیید برنامه» وردپرس. رمز برنامه در آدرس است، پس فوراً به صفحه‌ای بدون آن می‌رویم."""
        place = "/"
        if not self.refusal(REQUEST.user, "admin", "", ""):
            try:
                result = wordpress.finish(params, REQUEST.user["username"])
                LOGIN[f"site:{result['slug']}"] = result
                place = f"/#/{result['slug']}/site"
            except ws.WorkspaceError as exc:
                self.log_error("site-login: %s", exc)
        self.send(303, b"", MIME[".txt"], {"Location": place})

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
        """فایل‌های برنامه عمومی‌اند و داده‌ای ندارند؛ خروجی‌ها فقط برای کسی که پروژه‌اش را می‌بیند."""
        if path.startswith("/exports/"):
            made = re.fullmatch(r"/exports/([a-z0-9-]+)-\d{8}-\d{6}\.(md|html)", path)
            books = {b["id"] for b in pack_context.load_playbooks()} | {"custom"}
            # نام فایل برای پروژه‌هایی مثل shop و shop-category شاید دوپهلو باشد؛ همهٔ صاحب‌های ممکن بررسی می‌شوند
            owners = [p["slug"] for p in ws.list_projects() if made and made[1].startswith(p["slug"] + "-") and made[1][len(p["slug"]) + 1:] in books]
            refused = next(filter(None, (self.refusal(REQUEST.user, "editor", slug, path) for slug in owners or [""])), None)
            if refused or not owners:
                return self.reply(*(refused or (404, {"error": "فایل پیدا نشد."})))
        base, name, download = (ws.EXPORTS, path[9:], True) if path.startswith("/exports/") else (STATIC, path.lstrip("/") or "index.html", False)
        target = (base / name).resolve()
        if not target.is_relative_to(base.resolve()) or not target.is_file() or target.suffix not in MIME:
            return self.reply(404, {"error": "فایل پیدا نشد."})
        extra = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(target.name)}"} if download else {"Cache-Control": "public, max-age=86400", "Access-Control-Allow-Origin": "*"} if target.suffix in ICONS else {}
        self.send(200, target.read_bytes(), MIME[target.suffix], extra)

    def reply(self, status: int, data: dict | File) -> None:
        if isinstance(data, File):
            name = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(data.name)}"} if data.name else {}
            return self.send(status, data.data, data.mime, {**getattr(self, "extra", {}), **name})
        self.send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8", getattr(self, "extra", None))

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
    """رمز اولین ورود با نام کاربری admin: از APP_PASSWORD، یا تصادفی که فقط بار اول در لاگ چاپ می‌شود."""
    password = ws.env("APP_PASSWORD")
    path = ws.ROOT / ".password"
    if not password and path.exists():
        password = path.read_text("utf-8").strip()
    if not password:
        password = secrets.token_urlsafe(18)
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as handle:
            handle.write(password)
        print(f"رمز اولین ورود ساخته شد (نام کاربری admin): {password}", flush=True)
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
        users.ensure_first(server_password())
        server.login = True
        options.no_browser = True
    if ws.env("AUTO_FETCH", "1") != "0":
        threading.Thread(target=auto.loop, daemon=True).start()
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
