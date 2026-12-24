"""پروژه‌های «پایش حضور در گوگل» در سئو سیگنال: پیشنهاد سایت برای پروژهٔ تازه و کلمه برای بانک کلمات. سهمیه مصرف نمی‌کند."""
from __future__ import annotations

import re
import threading
import time

import keywords as kw
import mcp_client
import normalize as nz
import workspace as ws

LIST_TTL = 600
MAX_AT_ONCE = 30
_cache: dict = {}
_lock = threading.Lock()


def host(site: str) -> str:
    return re.sub(r"^(sc-domain:|https?://)", "", str(site or "").strip().lower()).split("/")[0].removeprefix("www.")


def _ask(tool: str, args: dict, kind: type):
    reply = mcp_client.call(tool, args, "seosignal")
    if not reply.get("ok", True) or not isinstance(reply.get("data"), kind):
        raise ws.WorkspaceError("سئو سیگنال داده‌ای برنگرداند.")
    return reply["data"]


def projects(force: bool = False) -> list[dict]:
    account = mcp_client.settings("seosignal")
    with _lock:
        if force or _cache.get("account") != account or time.monotonic() - _cache["at"] > LIST_TTL:
            rows = [{"id": str(p["id"]), "name": p.get("name") or host(p.get("site_url")), "site_url": p.get("site_url") or "", "host": host(p.get("site_url")),
                     "keywords": p.get("keywords") or 0, "last_day": p.get("last_data_day"),
                     "country": ",".join(sorted({t["country"] for t in p.get("targets") or [] if t.get("country")}))} for p in _ask("ranktracker_projects", {}, list)]
            _cache.update(account=account, at=time.monotonic(), rows=rows)
        return _cache["rows"]


def sites() -> list[dict]:
    """سایت‌های پایش‌شده‌ای که هنوز در ابزار پروژه ندارند، برای پیشنهاد هنگام ساخت پروژه."""
    have, out = {host(p["site_url"]) for p in ws.list_projects()}, {}
    for p in projects():
        if p["host"] and p["host"] not in have:
            site = out.setdefault(p["host"], {"host": p["host"], "site_url": p["site_url"], "country": p["country"], "projects": 0, "keywords": 0})
            site["projects"] += 1
            site["keywords"] += p["keywords"]
    return sorted(out.values(), key=lambda s: -s["keywords"])


def suggest(slug: str, force: bool = False) -> dict:
    mine = host(ws.load_project(slug)["site_url"])
    rows = projects(force)
    return {"mine": [p for p in rows if p["host"] == mine], "others": [p for p in rows if p["host"] != mine]}


def rows(slug: str, project_id: str) -> list[dict]:
    """کلمه‌های یک پروژهٔ پایش با آخرین جایگاه. نبود جایگاه یعنی آن روز نمایشی نبوده، نه افت."""
    data = _ask("ranktracker_latest", {"project_id": project_id}, dict)
    items = data.get("items") or _ask("ranktracker_project", {"project_id": project_id}, dict).get("keywords") or []
    have, out = kw.load(slug)["keywords"], {}
    for r in items:
        word = kw.tidy(r.get("keyword"))
        if nz.query_key(word):
            out.setdefault(nz.query_key(word), {"keyword": word, "position": r.get("position"), "change": r.get("change"), "impressions": r.get("impressions"),
                                                "page": r.get("page") or r.get("target_page"), "added": nz.query_key(word) in have})
    return list(out.values())


def words(project_id: str) -> list[dict]:
    """کلمه‌های یک پروژهٔ پایش با صفحهٔ هدفی که در سئو سیگنال نوشته شده است؛ بدون عدد."""
    found = _ask("ranktracker_project", {"project_id": project_id}, dict).get("keywords") or []
    return [{"keyword": word, "page": str(w.get("target_page") or "")} for w in found if nz.query_key(word := kw.tidy(w.get("keyword")))]


def add_all(slug: str, ids: list) -> dict:
    known = {p["id"] for p in projects()}
    ids = [str(i) for i in ids if str(i) in known][:MAX_AT_ONCE]
    if not ids:
        raise ws.WorkspaceError("پروژه‌ای انتخاب نشده است.")
    return kw.add(slug, [r for i in ids for r in rows(slug, i)], "tracker")
