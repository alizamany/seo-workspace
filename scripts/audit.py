"""ممیزی فنی کل سایت: شروع و ادامهٔ خزش، ساختن نتیجه، مقایسه با دفعهٔ قبل و خروجی برنامه‌نویس.

نتیجه از سه جا می‌آید: خواندن سایت (crawl.py)، سرچ کنسول، و قاعده‌ها (findings.py). اگر سایت این سرور را راه ندهد، خروجی Screaming Frog
یا فقط دادهٔ سرچ کنسول هم کار می‌کند. همه‌چیز فقط خواندن است؛ در سایت چیزی عوض نمی‌شود و سهمیهٔ سئو سیگنال مصرف نمی‌شود.
"""
from __future__ import annotations

import json
import math
import secrets
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import clusters
import crawl
import fetch
import findings
import followup
import keywords as kw
import mcp_client
import normalize as nz
import remedies
import review
import schedule
import wordpress as wp
import workspace as ws
from findings import LEVELS, RULES, same
from robots import Robots

SIZES = (500, 2500, 7500)    # سقف صفحه‌ای که کاربر انتخاب می‌کند
TOGETHER = 2                 # ممیزی هم‌زمان روی کل سرور
FEW = 5                      # کمتر از این یعنی چیزی برای سنجیدن نیست
INSPECT, LOST, ALONE = 30, 10, 200  # پرسش وضعیت ایندکس در هر ممیزی، سهم صفحه‌های ازدست‌رفته، و همین سهم وقتی سایت خوانده نشده؛ سقف گوگل روزی ۲۰۰۰ است
SAMPLE = 60                  # صفحه در هر «بررسی دوباره»
WATCHED = 12                 # صفحه‌ای که هر روز سر زده می‌شود
KEEP, PREVIEW, IN_PACK = 12, 6, 25
SAVE_EVERY = 10
DAYS = 90
# با باز کردن دوبارهٔ همان صفحه معلوم نمی‌شود؛ ممیزی بعدی یا گذشت زمان لازم است
LATER = {"orphans", "deep", "unseen", "vanished", "map_missing"}
_lock = threading.RLock()
_judging = threading.Lock()  # تحلیل سایت بزرگ حافظه می‌گیرد؛ یکی‌یکی
_live: dict[str, dict] = {}


def _folder(slug: str) -> Path:
    return ws.project_dir(slug) / "audit"


def _read(path: Path):
    return json.loads(path.read_text("utf-8")) if path.exists() else None


def _write(path: Path, data) -> None:
    ws.write_text(path, json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")


def load(slug: str) -> dict:
    return {"run": None, "marks": {}, "history": [], "digest": None, "watch": {"on": True, "pages": [], "alarms": [], "at": "", "blocked": ""}, **(_read(_folder(slug) / "state.json") or {})}


def _change(slug: str, **changes) -> dict:
    with _lock:
        state = {**load(slug), **changes}
        _write(_folder(slug) / "state.json", state)
        return state


def result(slug: str) -> dict | None:
    return _read(_folder(slug) / "result.json")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _project(slug: str) -> dict:
    project = ws.load_project(slug)
    if project.get("sample"):
        raise ws.WorkspaceError("پروژهٔ نمونه سایت واقعی ندارد. برای ممیزی، پروژهٔ خودتان را باز کنید.")
    ws.need_domain(project)
    return project


# ---------- کار پس‌زمینه ----------

def _new(source: str, limit: int, home: str = "") -> dict:
    return {"id": f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{secrets.token_hex(2)}", "source": source, "status": "running", "stage": "survey", "started": _now(), "ended": "", "home": home, "limit": limit,
            "read": 0, "errors": 0, "left": 0, "filters": [], "survey": {}, "stopped": "", "message": "", "columns": []}


def _begin(slug: str, run: dict, work, *args, rule: str = "") -> dict:
    with _lock:
        if slug in _live:
            raise ws.WorkspaceError("ممیزی این پروژه همین الان در حال اجراست.")
        if len(_live) >= TOGETHER:
            raise ws.WorkspaceError(f"الان {len(_live)} ممیزی دیگر روی سرور در حال اجراست. یکی که تمام شد دوباره بزنید.")
        if not rule:
            _change(slug, run=run)
        live = _live[slug] = {"run": run, "crawl": None, "stop": threading.Event(), "rule": rule, "done": 0, "goal": 0}
    threading.Thread(target=_guard, args=(slug, live, work, args), daemon=True).start()
    return {"ok": True}


def _guard(slug: str, live: dict, work, args) -> None:
    """هر خطایی کار را می‌بندد؛ وگرنه برای همیشه «در حال اجرا» می‌ماند."""
    run, rule = live["run"], live["rule"]
    try:
        work(slug, live, *args)
    except crawl.Refused as exc:
        run.update(status="done" if rule else "blocked", message=str(exc))
    except ws.WorkspaceError as exc:
        run.update(status="done" if rule else "failed", message=str(exc))
    except Exception as exc:  # noqa: BLE001
        print(f"ممیزی {slug}: {exc!r}", file=sys.stderr, flush=True)
        run.update(status="done" if rule else "failed", message=f"خطای داخلی ابزار ({type(exc).__name__}). دوباره امتحان کنید.")
    finally:
        with _lock:
            _live.pop(slug, None)
            run.update(stage="", ended=run["ended"] if rule else _now())
            _change(slug, run=run)


def _shown(slug: str, state: dict) -> dict | None:
    """وضعیت اجرا برای صفحه. اجرایی که با خاموش شدن سرور نیمه مانده، «متوقف» است و ادامه پیدا می‌کند."""
    live = _live.get(slug)
    run = live["run"] if live else state["run"]
    if not run:
        return None
    out = {k: run[k] for k in ("id", "source", "status", "stage", "started", "ended", "limit", "read", "errors", "left", "stopped", "message")}
    if not live:
        return {**out, "status": "paused", "stopped": "restart"} if out["status"] == "running" else out
    # «بررسی دوباره» روی ممیزی تمام‌شده کار می‌کند؛ تا نتیجه‌اش نوشته نشده، در حال اجراست
    out.update(status="running", rule=live["rule"], done=live["done"], goal=live["goal"], stopping=live["stop"].is_set())
    if live["crawl"]:
        goal = min(run["limit"], run["read"] + live["crawl"].waiting())
        seconds, read = time.monotonic() - live["began"][0], run["read"] - live["began"][1]
        out.update(done=run["read"], goal=goal, minutes=math.ceil((goal - run["read"]) * seconds / read / 60) if read >= 10 else None)
    return out


def _snapshot(slug: str) -> tuple[dict, dict | None]:
    """(وضعیت ذخیره‌شده، اجرا) در یک لحظه؛ جدا خوانده شوند، کاری که همین الان تمام شده «نیمه‌کاره» دیده می‌شود."""
    with _lock:
        state = load(slug)
        return state, _shown(slug, state)


def progress(slug: str) -> dict:
    return {"run": _snapshot(slug)[1]}


def start(slug: str, limit: int) -> dict:
    project = _project(slug)
    if limit not in SIZES:
        raise ws.WorkspaceError("تعداد صفحه را از گزینه‌ها انتخاب کنید.")
    return _begin(slug, _new("crawl", limit, kw.canonical(kw.home_url(project))), _crawl)


def stop(slug: str) -> dict:
    with _lock:
        live = _live.get(slug)
        if live:
            live["stop"].set()
            if live["crawl"]:
                live["run"]["stopped"] = "user"
                live["crawl"].stop.set()
    return {"ok": True}


def _unfinished(slug: str) -> dict:
    run = load(slug)["run"]
    if not run or run["source"] != "crawl" or not (_folder(slug) / f"{run['id']}.jsonl").exists():
        raise ws.WorkspaceError("خزش نیمه‌کاره‌ای برای ادامه نیست. ممیزی را از نو شروع کنید.")
    return run


def resume(slug: str, limit: int = 0) -> dict:
    """ادامه از همان‌جا؛ با limit بزرگ‌تر، صفحه‌های بیشتری از همان سایت خوانده می‌شود."""
    _project(slug)
    run = _unfinished(slug)
    if limit and limit not in SIZES:
        raise ws.WorkspaceError("تعداد صفحه را از گزینه‌ها انتخاب کنید.")
    run.update(status="running", stage="crawl", stopped="", message="", limit=max(limit, run["limit"]))
    return _begin(slug, run, _crawl)


def finish(slug: str) -> dict:
    """نتیجه از همان صفحه‌هایی که تا اینجا خوانده شده."""
    _project(slug)
    run = _unfinished(slug)
    if run["read"] < FEW:
        raise ws.WorkspaceError("هنوز صفحهٔ کافی خوانده نشده است.")
    run.update(status="running", stage="judge", stopped=run["stopped"] or "user")
    return _begin(slug, run, lambda slug, live: _finish(slug, live, crawl.Store(_folder(slug), run["id"]), _known(slug, run)))


# ---------- دادهٔ سرچ کنسول و پروژه ----------

def _known(slug: str, run: dict) -> dict:
    return _read(_folder(slug) / f"{run['id']}.known.json") or {}


def _fold(rows: list[dict], home: str) -> dict[str, list]:
    """یک ردیف برای هر آدرس. لینک‌های # مال همان صفحه‌اند: کلیکشان جمع می‌شود، نمایششان همان نمایش صفحه است."""
    out: dict[str, list] = {}
    for r in rows:
        url = crawl.address(home, r["page"])
        slot = out.setdefault(url, [0, 0, 0.0])
        slot[0] += r["clicks"]
        if r["impressions"] > slot[1]:
            slot[1:] = r["impressions"], r["position"]
    out.pop("", None)
    return out


def _console(project: dict) -> list[dict]:
    reply = mcp_client.call("gsc_sitemaps", {"site_url": project["site_url"]})
    return [{"path": str(m.get("path") or ""), "last_downloaded": str(m.get("last_downloaded") or ""), **{k: int(m.get(k) or 0) for k in ("errors", "warnings", "submitted")}} for m in reply.get("sitemaps") or []]


def _targets(slug: str, project: dict, home: str) -> list[str]:
    """صفحه‌هایی که پروژه رویشان کار می‌کند: خوشه‌های تأییدشده و صفحه‌های زیر نظر."""
    mine = [c["target_url"] for c in kw.build(project, kw.load(slug))["clusters"] if c["target_url"] and c["status"] != clusters.STATUSES[0]]
    return list(dict.fromkeys(filter(None, (crawl.address(home, u) for u in [*mine, *(p["url"] for p in followup.tracked(slug).values())]))))


def _google(slug: str, project: dict, run: dict) -> tuple[dict, list[dict] | None]:
    """(صفحه‌های ۹۰ روز و ۱۶ ماه، نقشه‌های ثبت‌شده). قطع بودن سرچ کنسول ممیزی را متوقف نمی‌کند."""
    known, console = {"pages": {}, "old": {}, "map": [], "targets": _targets(slug, project, run["home"])}, None
    if not project["gsc"] or not mcp_client.configured():
        return known, console
    last, everywhere = date.today() - timedelta(days=fetch.GSC_LAG_DAYS), {**project, "country": ""}
    try:
        known["pages"] = _fold(followup._ask(everywhere, ["page"], last - timedelta(days=DAYS - 1), last), run["home"])
        known["old"] = _fold(followup._ask(everywhere, ["page"], last - timedelta(days=review.GSC_HISTORY - 1), last, sort_by="clicks"), run["home"])
        console = _console(project)
    except ws.WorkspaceError as exc:
        run["message"] = f"دادهٔ سرچ کنسول کامل گرفته نشد: {exc}"
    return known, console


def _worth(project: dict, site: findings.Site) -> list[str]:
    """صفحه‌هایی که ارزش پرسیدن از گوگل دارند: پرکلیک‌های مشکل‌دار، هدف‌های دیده‌نشده، ازدست‌رفته‌ها و بعد پرکلیک‌ها."""
    top = sorted(site.known.get("pages", {}), key=lambda u: -site.clicks(u))
    lost, most = {}, LOST if site.pages else ALONE
    for url in sorted((u for u in site.known.get("old", {}) if site.lost(u) and (not site.pages or site.indexable(u))), key=lambda u: -site.before(u)):
        lost.setdefault(same(url), url)
    if len(lost) > most and not site.pages:
        site.run["message"] = f"وضعیت {most} صفحهٔ پرکلیک‌ترِ ازدست‌رفته از گوگل پرسیده شد؛ {len(lost) - most} صفحهٔ کم‌کلیک‌تر در نتیجه نیامده است."
    picks = [site.home, *[u for u in top[:200] if site.pages and u in site.pages and not site.indexable(u)][:5], *[u for u in site.known.get("targets", []) if not site.known_to_google(u) and (not site.pages or site.indexable(u))][:8], *list(lost.values())[:most], *top[:12]]
    inside, out = "" if project["site_url"].startswith("sc-domain:") else project["site_url"], {}
    for url in picks:
        if url.startswith(inside):
            out.setdefault(same(url), url)
    return list(out.values())[:INSPECT - LOST + most]


def _inspect(project: dict, live: dict, store: crawl.Store, urls: list[str]) -> None:
    live.update(done=0, goal=len(urls))
    for url in urls:
        if live["stop"].is_set():
            return
        try:
            store.write({"said": url, **followup._index(project, url)})
        except ws.WorkspaceError as exc:
            live["run"]["message"] = f"وضعیت ایندکس کامل پرسیده نشد: {exc}"
            return
        live["done"] += 1


# ---------- خواندن سایت ----------

def _crawl(slug: str, live: dict) -> None:
    run, project = live["run"], ws.load_project(slug)
    store, path = crawl.Store(_folder(slug), run["id"]), _folder(slug) / f"{run['id']}.known.json"
    if not run["survey"]:
        known, console = _google(slug, project, run)
        line = crawl.Line(project)
        try:
            survey, known["map"] = crawl.survey(line, run["home"], [m["path"] for m in console or []])
        finally:
            line.close()
        run.update(home=survey["home"], survey=survey if console is None else {**survey, "console": console})
        _write(path, known)
    known, root = _known(slug, run), urlsplit(kw.home_url(project)).path or "/"
    crawler = crawl.Crawl(project, run, store, Robots(run["survey"]["robots"]["text"]), run["home"], root if root.endswith("/") else "/")
    crawler.recall()
    _seed(crawler, known)
    with _lock:
        run["stage"] = "crawl"
        live.update(crawl=crawler, began=(time.monotonic(), run["read"]))
        if live["stop"].is_set():
            run["stopped"] = "user"
            crawler.stop.set()
    over = threading.Event()
    threading.Thread(target=_keep_saving, args=(slug, run, over), daemon=True).start()
    try:
        crawler.read()
    finally:
        over.set()
        live["crawl"] = None
    if run["stopped"]:
        run["status"] = "blocked" if run["stopped"] == "blocked" and run["read"] < FEW else "paused"
        run["message"] = str(crawl.Refused(crawler.refusal)) if run["stopped"] == "blocked" else run["message"]
        return
    _finish(slug, live, store, known)


def _keep_saving(slug: str, run: dict, over: threading.Event) -> None:
    while not over.wait(SAVE_EVERY):
        with _lock:
            if slug in _live:
                _change(slug, run=dict(run))


def _seed(crawler: crawl.Crawl, known: dict) -> None:
    """سایت بزرگ‌تر از سقف باشد، صفحه‌های باارزش زودتر خوانده شده‌اند."""
    crawler.push(crawler.home, 0)
    for url, (clicks, shown, _) in known["pages"].items():
        crawler.push(url, 1 if clicks else 4, clicks or shown)
    for url in known["targets"]:
        crawler.push(url, 3)
    for url, (clicks, *_) in known["old"].items():
        crawler.push(url, 22, clicks)
    for url in known["map"]:
        crawler.push(url, 25)


def _finish(slug: str, live: dict, store: crawl.Store, known: dict) -> None:
    run, project = live["run"], ws.load_project(slug)
    run["stage"] = "google"
    with _judging:
        site = findings.Site(project, run, store, known)
        asks = _worth(project, site) if project["gsc"] and mcp_client.configured() else []
        twins = _twins(site)
        del site
    if run["source"] == "crawl" and not run["stopped"] and twins:
        line = crawl.Line(project)
        try:
            run["survey"]["slash"] = crawl.slash(line, twins)
        finally:
            line.close()
    _inspect(project, live, store, asks)
    run.update(stage="judge", status="done")
    _judge(slug, run, store, known)
    _sweep(slug)


def _twins(site: findings.Site) -> list[str]:
    """یک صفحه از هر نوع، برای امتحان / پایانی."""
    return list({site.kind(u): u for u, _ in site.alive() if u != site.home and not urlsplit(u).path.rsplit("/", 1)[-1].count(".")}.values())[:3]


def _sweep(slug: str) -> None:
    """فایل خزش‌های قبلی همین ابزار؛ نتیجهٔ آن‌ها در تاریخچه مانده است."""
    keep = {(load(slug)["run"] or {}).get("id"), ((result(slug) or {}).get("run") or {}).get("id")}
    for path in _folder(slug).glob("*-*.*"):
        if path.name.split(".")[0] not in keep and path.suffix in (".jsonl", ".urls", ".json"):
            path.unlink(missing_ok=True)


# ---------- ورود فایل، و فقط سرچ کنسول ----------

def table(slug: str, text: str) -> dict:
    """خروجی CSV تب Internal در Screaming Frog؛ برای سایتی که این سرور را راه نمی‌دهد."""
    project = _project(slug)
    home = kw.canonical(kw.home_url(project))
    rows, columns, strange = crawl.from_table(home, text)
    run = _new("table", len(rows), next((r["url"] for r in rows if r["code"] == 200 and urlsplit(r["url"]).path == urlsplit(home).path and not urlsplit(r["url"]).query), home))
    run.update(columns=columns, read=sum("file" not in r and "closed" not in r for r in rows), errors=sum(r["code"] >= 400 for r in rows), message=f"{strange} ردیف مال دامنهٔ دیگری بود و کنار گذاشته شد." if strange else "")
    return _begin(slug, run, _imported, rows)


def console_only(slug: str) -> dict:
    project = _project(slug)
    if not project["gsc"] or not mcp_client.configured():
        raise ws.WorkspaceError("این پروژه به سرچ کنسول وصل نیست.")
    return _begin(slug, _new("console", 0, kw.canonical(kw.home_url(project))), _imported, [])


def _imported(slug: str, live: dict, rows: list[dict]) -> None:
    run, project, store = live["run"], ws.load_project(slug), crawl.Store(_folder(slug), live["run"]["id"])
    known, console = _google(slug, project, run)
    if run["source"] == "console" and not known["pages"] and not known["old"]:
        raise ws.WorkspaceError(run["message"] or "سرچ کنسول برای این سایت داده‌ای ندارد.")
    run["survey"] = {} if console is None else {"console": console}
    _write(_folder(slug) / f"{run['id']}.known.json", known)
    for row in rows:
        store.write(row)
    _finish(slug, live, store, known)


# ---------- نتیجه ----------

def _judge(slug: str, run: dict, store: crawl.Store, known: dict) -> dict:
    with _judging:
        site = findings.Site(ws.load_project(slug), run, store, known)
        with _lock:
            state, old = load(slug), result(slug)
            marks = state["marks"]
            cleared = {rule: m["cleared"][1] for rule, m in marks.items() if m.get("cleared", [""])[0] == run["id"]}
            out = findings.examine(site, {rule: m["skip"] for rule, m in marks.items() if m.get("skip")}, cleared)
            again = bool(old) and old["run"]["id"] == run["id"]
            base = old["base"] if again else old and {"at": old["run"]["started"], "healthy": old["healthy"], "found": {f["id"]: [f["count"], [same(r["url"]) for r in f["rows"]]] for f in old["found"] if f["count"]}}
            _compare(site, out, base, marks, {f["id"]: f["count"] for f in (old or {}).get("found", []) if f["count"]})
            out.update(run={**{k: run[k] for k in ("id", "source", "started", "ended", "limit", "read", "errors", "left", "stopped")}, "ended": run["ended"] if again and run["ended"] else _now()}, home=run["home"], base=base,
                       signs={k: run["survey"].get(k, "") for k in ("home", "system", "plugin", "shop")}, sections=findings.sections(site), facts=_facts(site), filters=run["filters"])
            _write(_folder(slug) / "result.json", out)
            if not again or not state["history"]:
                state["history"] = [*state["history"], {"at": run["started"], "source": run["source"], "read": run["read"]}][-KEEP:]
            state["history"][-1]["levels"] = _levels(out, marks)
            state["digest"] = _digest(out, marks)
            if run["source"] == "crawl":
                top = sorted((u for u, _ in site.alive() if site.clicks(u)), key=lambda u: -site.clicks(u))
                state["watch"].update(pages=list(dict.fromkeys([site.home, *top]))[:WATCHED], alarms=[], blocked="", at=_now())
            _write(_folder(slug) / "state.json", {**state, "run": run})
        return out


def _facts(site: findings.Site) -> dict:
    plain = [u for u in site.everything if site.plain(u)]
    return {"html": sum(site.html(p) for p in site.pages.values()), "indexable": len(site.alive()), "mapped": len(site.mapped), "seen": site.seen(), "clicks": site.total, "connected": site.connected, "asked": len(site.said),
            "submitted": max((m["submitted"] for m in site.survey.get("console") or []), default=0)}


def _compare(site: findings.Site, out: dict, base: dict | None, marks: dict, last: dict[str, int]) -> None:
    """چه چیزی از دفعهٔ قبل تازه است و چه چیزی رفع شده. فقط چیزی که هر دو بار سنجیده شده مقایسه می‌شود.

    last تعداد هر یافته در آخرین نتیجه است؛ یافته‌ای که در آن بوده و حالا سالم است رفع شده، چه در ممیزی تازه چه در «بررسی دوباره».
    """
    now = _now()
    for f in out["found"]:
        mark = marks.get(f["id"], {})
        if mark.get("state") == "fixed" and f["count"]:
            mark.update(state="", back=mark.get("at", ""))
        if not base:
            continue
        was = base["found"].get(f["id"])
        if was and was[0] <= findings.MAX_ROWS and f["count"] <= findings.MAX_ROWS:
            before = set(was[1])
            f["fresh"] = sum(same(r["url"]) not in before for r in f["rows"])
            f["less"] = len(before - {same(r["url"]) for r in f["rows"]})
        elif was:
            f["fresh"], f["less"] = max(0, f["count"] - was[0]), max(0, was[0] - f["count"])
        elif f["id"] in base["healthy"]:
            f["fresh"], f["less"] = f["count"], 0
    for rule in out["healthy"]:
        mark = marks.get(rule, {})
        if mark.get("state") in ("done", "waived") or rule in last and mark.get("state") != "fixed":
            marks[rule] = {**mark, "state": "fixed", "at": now, "count": last.get(rule) or mark.get("count", 0)}


def _state_of(f: dict, marks: dict) -> str:
    return marks.get(f["id"], {}).get("state") or ("open" if f["count"] else "waived")


def _levels(out: dict, marks: dict) -> dict:
    return {level: sum(f["level"] == level and _state_of(f, marks) == "open" for f in out["found"]) for level in LEVELS}


def _digest(out: dict, marks: dict) -> dict:
    """خلاصه‌ای کوچک برای صفحهٔ همهٔ پروژه‌ها، تا نتیجهٔ کامل هر بار خوانده نشود."""
    mine = [f for f in out["found"] if _state_of(f, marks) == "open"]
    return {"at": out["run"]["started"], "levels": _levels(out, marks), "critical": [f["id"] for f in mine if f["level"] == "critical"][:5]}


# ---------- بررسی دوباره بعد از رفع ----------

def recheck(slug: str, rule: str) -> dict:
    _project(slug)
    out, state = result(slug), load(slug)
    found = next((f for f in (out or {}).get("found", []) if f["id"] == rule and f["count"]), None)
    if not found or not state["run"] or state["run"]["id"] != out["run"]["id"]:
        raise ws.WorkspaceError("این مورد در نتیجهٔ فعلی نیست. صفحه را تازه کنید.")
    if out["run"]["source"] != "crawl" or not (_folder(slug) / f"{out['run']['id']}.jsonl").exists():
        raise ws.WorkspaceError("این نتیجه از فایل یا سرچ کنسول آمده است؛ برای بررسی دوباره، فایل تازه وارد کنید یا ممیزی را از نو بزنید.")
    if rule in LATER:
        raise ws.WorkspaceError("این مورد با باز کردن دوبارهٔ صفحه معلوم نمی‌شود و در ممیزی بعدی سنجیده می‌شود.")
    return _begin(slug, {**state["run"], "message": ""}, _again, found, rule=rule)


def _again(slug: str, live: dict, found: dict) -> None:
    run, project, rule = live["run"], ws.load_project(slug), found["id"]
    store, known = crawl.Store(_folder(slug), run["id"]), _known(slug, run)
    with _judging:
        site = findings.Site(project, run, store, known)
        menus = _menus(site, found["rows"]) if rule in ("gone_linked", "moved_linked") else {}
        home, size = site.home, max(site.lines.values(), default=0) + 1
        del site
    line, sampled = crawl.Line(project), []
    try:
        if RULES[rule][3] or rule in ("map_bad", "robots_pages"):
            survey, known["map"] = crawl.survey(line, home, [m["path"] for m in run["survey"].get("console") or []])
            kept = {k: run["survey"][k] for k in ("console", "slash") if k in run["survey"]}
            if rule == "map_google":
                kept["console"] = _console(project)
            if rule == "slashes":
                kept["slash"] = crawl.slash(line, [s["url"] for s in kept["slash"]])
            run["survey"] = {**survey, **kept}
            _write(_folder(slug) / f"{run['id']}.known.json", known)
        plan = [] if RULES[rule][3] else [(r["url"], [r["url"], *([r["to"]] if r.get("to") and rule != "gone_traffic" else []), *(u for u, _ in r.get("from", []))]) for r in found["rows"]]
        urls = dict.fromkeys(p for pages in menus.values() for p in pages)
        for url, needed in plan:
            if sampled and len({*urls, *needed}) > SAMPLE:
                break
            urls.update(dict.fromkeys(needed))
            sampled.append(url)
        live["goal"], seen = len(urls), {}
        for url in urls:
            if live["stop"].is_set():
                break
            if url not in seen:
                _reread(line, store, home, url, seen)
            live["done"] += 1
            time.sleep(crawl.GAP)
        for menu, pages in menus.items():  # منو در همهٔ صفحه‌ها یکی است؛ دو نمونهٔ اصلاح‌شده یعنی همه اصلاح شده‌اند
            fresh = [seen[p] for p in pages if p in seen]
            if fresh and all(nav is not None and nav != menu for nav, _ in fresh):
                store.write({"nav": menu, "links": fresh[0][1]})
    finally:
        line.close()
    if rule in ("google_out", "google_canonical"):
        _inspect(project, live, store, [r["url"] for r in found["rows"][:20]])
    run.update(status="done")
    left = {same(r["url"]) for f in _judge(slug, run, store, known)["found"] if f["id"] == rule for r in f["rows"]}
    if found["count"] > len(sampled) >= 10 and not left & {same(u) for u in sampled}:
        # از یک مشکل قالب، همهٔ نمونه‌ها درست شده‌اند؛ بقیه هم تا ممیزی بعدی رفع‌شده حساب می‌شوند
        with _lock:
            marks = load(slug)["marks"]
            marks[rule] = {**marks.get(rule, {}), "cleared": [run["id"], size]}
            _change(slug, marks=marks)
        _judge(slug, run, store, known)
        run["message"] = f"{len(sampled)} نمونه بررسی شد و همه درست شده بودند؛ بقیه در ممیزی بعدی سنجیده می‌شوند."


def _menus(site: findings.Site, rows: list[dict]) -> dict[int, list[str]]:
    """منوهایی که این لینک در آن‌هاست، هر کدام با دو صفحهٔ نمونه."""
    wanted = {site.store.ids[r["url"]] for r in rows if "frame" in r and r["url"] in site.store.ids}
    menus = {nav for nav, links in site.navs.items() if site.used[nav] and wanted.intersection(links)}
    out: dict[int, list[str]] = {nav: [] for nav in sorted(menus, key=lambda n: -site.used[n])[:20]}
    for url, _ in sorted(((u, p) for u, p in site.pages.items() if p.get("nav") in out), key=lambda t: (t[0] != site.home, -site.clicks(t[0]))):
        if len(out[site.pages[url]["nav"]]) < 2:
            out[site.pages[url]["nav"]].append(url)
    return out


def _reread(line: crawl.Line, store: crawl.Store, home: str, url: str, seen: dict) -> None:
    """یک صفحه و هر جا که ریدایرکت شود؛ برای هر کدام (شمارهٔ منوی تازه، لینک‌های منو) در seen می‌ماند."""
    while url and url not in seen and crawl.bare(url) == crawl.bare(home):
        record, found, got = crawl.look(line, url)
        if got["code"] in (401, 403, 406, 418, 429):
            raise crawl.Refused(got["code"])
        kept = [link for link in found if crawl.bare(link[0]) == crawl.bare(home)]
        store.keep(record, kept)
        frame = [[store.number(u), label] for u, label, chrome in kept if chrome]
        seen[url] = store.nav_of(frame), frame
        url = record.get("to", "")


# ---------- علامت‌های کاربر ----------

def mark(slug: str, rule: str, state: str, by: str = "") -> dict:
    """done یعنی رفع شد (ممیزی بعد یا «بررسی دوباره» تأییدش می‌کند)، waived یعنی لازم نیست، خالی یعنی باز."""
    if rule not in RULES or state not in ("done", "waived", ""):
        raise ws.WorkspaceError("این مورد شناخته نشد.")
    with _lock:
        saved, out = load(slug), result(slug)
        count = next((f["count"] for f in (out or {}).get("found", []) if f["id"] == rule), 0)
        saved["marks"][rule] = {**saved["marks"].get(rule, {}), "state": state, "at": _now(), "by": by[:60], "count": count}
        if out:
            saved["digest"] = _digest(out, saved["marks"])
        _change(slug, marks=saved["marks"], digest=saved["digest"])
    return {"ok": True}


def skip(slug: str, rule: str, urls: list, on: bool) -> dict:
    """یک آدرس در یک قاعده عمدی است، مثل noindex صفحهٔ تشکر؛ در ممیزی‌های بعد هم حساب نمی‌شود."""
    keys = {same(str(u)) for u in urls}
    with _lock:
        saved, out = load(slug), result(slug)
        found = next((f for f in (out or {}).get("found", []) if f["id"] == rule), None)
        if not found or not keys:
            raise ws.WorkspaceError("این مورد در نتیجهٔ فعلی نیست. صفحه را تازه کنید.")
        source, target = (found["rows"], found["aside"]) if on else (found["aside"], found["rows"])
        moved = [r for r in source if same(r["url"]) in keys]
        source[:] = [r for r in source if same(r["url"]) not in keys]
        target.extend(moved)
        found["count"] += -len(moved) if on else len(moved)
        found["clicks"] = max(0, found["clicks"] + sum(r["clicks"] for r in moved) * (-1 if on else 1))
        old = saved["marks"].get(rule, {})
        kept = set(old.get("skip", [])) | keys if on else set(old.get("skip", [])) - keys
        saved["marks"][rule] = {**old, "skip": sorted(kept)}
        _write(_folder(slug) / "result.json", out)
        _change(slug, marks=saved["marks"], digest=_digest(out, saved["marks"]))
    return {"ok": True}


# ---------- نما ----------

def _effort(f: dict) -> str:
    if f["site"] or f["whole"] or any("frame" in r for r in f["rows"][:50]):
        return "کم: یک اصلاح"
    return "کم" if f["count"] <= 10 else "متوسط" if f["count"] <= 100 else "زیاد"


def _cause(f: dict) -> str:
    if f["whole"]:
        return f"تقریباً همهٔ صفحه‌های نوع «{f['whole']}» همین را دارند؛ پس ریشه به احتمال زیاد قالب یا تنظیم همان نوع صفحه است و با یک اصلاح درست می‌شود."
    if any("frame" in r for r in f["rows"][:50]):
        return "دست‌کم یکی از این لینک‌ها در منو یا فوتر است و در همهٔ صفحه‌ها تکرار شده؛ اول همان را اصلاح کنید."
    return ""


def _card(f: dict, out: dict, marks: dict) -> dict:
    saved = marks.get(f["id"], {})
    return {**{k: f[k] for k in ("id", "level", "count", "clicks", "past", "kinds", "site")}, "fresh": f.get("fresh"), "less": f.get("less"), **remedies.describe(f["id"], out["signs"]), "cause": _cause(f), "effort": _effort(f), "aside": len(f["aside"]),
            "state": _state_of(f, marks), "marked": saved.get("at", "") if saved.get("state") else "", "by": saved.get("by", ""), "back": saved.get("back", ""), "later": f["id"] in LATER, "rows": f["rows"][:PREVIEW]}


def view(slug: str) -> dict:
    project, (state, run) = ws.load_project(slug), _snapshot(slug)
    out = result(slug)  # بعد از وضعیت؛ «تمام شد» یعنی نتیجه نوشته شده است
    marks, since = state["marks"], ((out or {}).get("base") or {}).get("at", "")
    shown = out and {**{k: out[k] for k in ("run", "home", "signs", "sections", "facts", "filters")}, "found": [_card(f, out, marks) for f in out["found"]], "healthy": [remedies.TEXT[r][2] for r in out["healthy"]],
                     "unchecked": [[remedies.TEXT[r][2], why] for r, why in out["unchecked"]], "since": since, "files": (_folder(slug) / f"{out['run']['id']}.jsonl").exists(),
                     "fixed": sorted(({"id": r, "title": remedies.TEXT[r][2], "at": m["at"], "count": m.get("count", 0)} for r, m in marks.items() if m.get("state") == "fixed" and r in RULES and m["at"] >= since), key=lambda r: r["at"], reverse=True)}
    return {"run": run, "result": shown, "history": state["history"], "watch": state["watch"], "sizes": SIZES, "levels": remedies.LEVELS, "groups": remedies.GROUPS, "gsc": bool(project["gsc"]) and mcp_client.configured(),
            "sample": bool(project.get("sample")), "ip": wp._own_ip(), "home": kw.home_url(project)}


def _finding(slug: str, rule: str) -> tuple[dict, dict]:
    out = result(slug)
    found = next((f for f in (out or {}).get("found", []) if f["id"] == rule), None)
    if not found:
        raise ws.WorkspaceError("این مورد در نتیجهٔ فعلی نیست. صفحه را تازه کنید.")
    return out, found


def detail(slug: str, rule: str) -> dict:
    out, found = _finding(slug, rule)
    return {**_card(found, out, load(slug)["marks"]), "rows": found["rows"], "aside_rows": found["aside"], "ticket": ticket(out, found)}


def _line(r: dict) -> str:
    parts = [nz.display_url(r["url"]), followup.plain(r["note"]) if r["note"] else ""]
    parts += [f"مقصد: {nz.display_url(r['to'])}"] if r.get("to") else []
    parts += [f"لینک در منو یا فوتر: «{r['frame']}»"] if r.get("frame") else []
    parts += [f"لینک در {nz.display_url(u)}{f' با متن «{label}»' if label else ''}" for u, label in r.get("from", [])[:3]]
    return " | ".join(filter(None, parts))


def ticket(out: dict, f: dict, limit: int = 40) -> str:
    """متن آمادهٔ فرستادن برای کسی که مشکل را رفع می‌کند."""
    text = remedies.describe(f["id"], out["signs"])
    lines = [f"{text['title']} ({f['count']} مورد، اولویت {remedies.LEVELS[f['level']]})" if not f["site"] else f"{text['title']} (اولویت {remedies.LEVELS[f['level']]})", "", f"چرا: {text['why']}", f"راه‌حل: {text['fix']}"]
    lines += [text["place"]] * bool(text["place"]) + [_cause(f)] * bool(_cause(f)) + ["", "آدرس‌ها:"]
    lines += [f"- {_line(r)}" for r in f["rows"][:limit]]
    lines += [f"… و {f['count'] - limit} مورد دیگر در فایل Excel ممیزی"] * (f["count"] > limit)
    return "\n".join([*lines, *(["", f"بعد از انجام: {text['check']}"] if text["check"] else [])])


# ---------- خروجی Excel ----------

def excel(slug: str) -> bytes:
    out, marks = result(slug), load(slug)["marks"]
    if not out:
        raise ws.WorkspaceError("هنوز ممیزی‌ای نیست.")
    names, todo = {"open": "باز", "done": "انجام شد، بررسی نشده", "waived": "لازم نیست"}, [f for f in out["found"] if f["count"]]
    tasks, places, moves = [], [], []
    for f in todo:
        text, state = remedies.describe(f["id"], out["signs"]), _state_of(f, marks)
        tasks.append([remedies.LEVELS[f["level"]], text["title"], f["count"], f["clicks"] or None, text["who"], _effort(f), names[state], text["why"], " ".join(filter(None, [text["fix"], text["place"]])), _cause(f), text["check"], nz.display_url(f["rows"][0]["url"]) if f["rows"] else ""])
        for r in f["rows"]:
            if len(places) < 20_000:
                source = r.get("from") or [["", r.get("frame", "")]]
                places.append([text["title"], nz.display_url(r["url"]), followup.plain(r["note"]), r.get("group", ""), nz.display_url(r["to"]) if r.get("to") else "", r["clicks"] or None, r["impressions"] or None, r.get("past") or None, "منو یا فوتر" if r.get("frame") and not source[0][0] else nz.display_url(source[0][0]), source[0][1], sum(r["in"]) if "in" in r else None])
        if f["id"] == "gone_traffic":
            moves += [[nz.display_url(r["url"]), nz.display_url(r["to"]) if r.get("to") else "", r.get("past") or None, "پیشنهاد از روی شباهت نام؛ پیش از اعمال ببینید" if r.get("to") else "جایگزین را خودتان انتخاب کنید یا ۴۰۴ بماند"] for r in f["rows"]]
        elif f["id"] in ("chains", "moved_linked"):
            moves += [[nz.display_url(r["url"]), nz.display_url(r["to"]), r["clicks"] or None, "مستقیم به مقصد نهایی" if f["id"] == "chains" else "لینک داخلی به این مقصد عوض شود"] for r in f["rows"] if r.get("to")]
    sheets = [{"title": "کارها", "head": ["اولویت", "مشکل", "تعداد", "کلیک ۹۰ روز", "مسئول", "حجم کار", "وضعیت", "چرا مهم است", "راه‌حل", "ریشه", "روش بررسی", "نمونه"], "rows": tasks},
              {"title": "آدرس‌ها", "head": ["مشکل", "آدرس", "توضیح", "گروه", "مقصد", "کلیک ۹۰ روز", "نمایش ۹۰ روز", "کلیک ۱۶ ماه", "لینک در صفحهٔ", "متن لینک", "تعداد لینک داخلی"], "rows": places},
              {"title": "ریدایرکت و لینک", "head": ["از", "به", "کلیک", "توضیح"], "rows": moves},
              {"title": "بخش‌های سایت", "head": ["نوع صفحه", "تعداد", "در نقشهٔ سایت", "قابل ایندکس", "دیده‌شده در گوگل ۹۰ روز", "کلیک ۹۰ روز", "میانهٔ واژه"], "rows": [[s["label"], s["pages"], s["mapped"], s["indexable"], s["seen"], s["clicks"], s["words"]] for s in out["sections"]]}]
    pages = _all_pages(slug, out)
    if pages:
        sheets.append({"title": "همهٔ صفحه‌ها", "head": ["آدرس", "کد", "نوع", "قابل ایندکس", "Title", "H1", "واژه", "فاصله از صفحهٔ اصلی", "لینک داخلی در متن", "canonical یا مقصد", "کلیک ۹۰ روز", "نمایش ۹۰ روز"], "rows": pages})
    return schedule.workbook([s for s in sheets if s["rows"]], True)


def _all_pages(slug: str, out: dict) -> list[list]:
    run, known = {**(load(slug)["run"] or {}), **out["run"], "status": "done"}, _known(slug, out["run"])
    if not known or not (_folder(slug) / f"{run['id']}.jsonl").exists() or "survey" not in run:
        return []
    with _judging:
        site = findings.Site(ws.load_project(slug), run, crawl.Store(_folder(slug), run["id"]), known)
        rows = [[nz.display_url(u), p["code"] or p.get("error") or "بسته در robots.txt", site.label(site.kind(u)), "بله" if site.indexable(u) else "خیر", p.get("title", ""), " | ".join(p.get("h1", [])), p.get("words"), site.depth.get(u), site.into(u)[0],
                 nz.display_url(p.get("to") or p.get("canonical", "")), site.clicks(u) or None, site.shown(u) or None] for u, p in site.pages.items() if "file" not in p]
    return sorted(rows, key=lambda r: -(r[10] or 0))[:10_000]


# ---------- برای بقیهٔ بخش‌ها ----------

def ready(slug: str) -> bool:
    return bool(load(slug)["digest"])


def headline(slug: str) -> dict:
    """مرحلهٔ «ممیزی فنی» وقتی تمام است که ممیزی انجام شده و مشکل بحرانی بازی نمانده باشد."""
    state = load(slug)
    if not state["digest"]:
        return {"done": False, "started": bool(state["run"]), "text": "هنوز نتیجه‌ای نیست" if state["run"] else "هنوز اجرا نشده"}
    levels = state["digest"]["levels"]
    return {"done": not levels["critical"], "started": True, "text": "، ".join(f"{levels[k]} مشکل {remedies.LEVELS[k]}" for k in ("critical", "high") if levels[k]) or "مشکل بحرانی یا مهمی باز نیست"}


def alerts(slug: str) -> list[dict]:
    """برای صفحهٔ همهٔ پروژه‌ها: خرابی تازهٔ صفحه‌های مهم، و مشکل بحرانی که باز مانده."""
    state = load(slug)
    out = [{"level": "bad", "tab": "audit", "text": f"{nz.short_page(a['url'], ws.load_project(slug)['site_url'])}: {a['what']}"} for a in state["watch"]["alarms"][:3]]
    critical = (state["digest"] or {}).get("critical", [])
    return out + ([{"level": "bad", "tab": "audit", "text": f"ممیزی فنی: {remedies.TEXT[critical[0]][2]}" + (f" و {len(critical) - 1} مشکل بحرانی دیگر" if len(critical) > 1 else "")}] if critical else [])


def fixed(slug: str, since: str) -> list[dict]:
    """کارهای فنی که از این تاریخ انجام یا تأیید شده؛ برای گزارش کارفرما. چند یافته‌ای که برای کارفرما یک کارند یکی می‌شوند."""
    out: dict[tuple, int] = {}
    for rule, m in load(slug)["marks"].items():
        if rule in RULES and m.get("state") in ("fixed", "done") and m["at"][:10] >= since:
            key = m["at"][:10], remedies.work(rule)
            out[key] = out.get(key, 0) + (0 if RULES[rule][3] else m.get("count", 0))
    return [{"at": at, "work": work, "count": count} for (at, work), count in sorted(out.items())]


def brief(slug: str, limit: int = 10) -> dict | None:
    """برای مدل: مشکل‌های باز، مهم‌ترین اول."""
    out, marks = result(slug), load(slug)["marks"]
    if not out:
        return None
    mine = [f for f in out["found"] if _state_of(f, marks) == "open"]
    return {"at": out["run"]["started"][:10], "pages_read": out["run"]["read"], "whole_site": out["run"]["source"] == "crawl" and not out["run"]["left"] and not out["run"]["stopped"],
            "open": [{"problem": remedies.TEXT[f["id"]][2], "level": f["level"], "count": f["count"], "clicks_90d": f["clicks"], "example": nz.display_url(f["rows"][0]["url"])} for f in mine[:limit]], "more": max(0, len(mine) - limit)}


def _cell(text) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def markdown(slug: str) -> str | None:
    """بخش ممیزی در بستهٔ زمینه."""
    out, marks = result(slug), load(slug)["marks"]
    if not out:
        return None
    run, facts, mine = out["run"], out["facts"], [f for f in out["found"] if _state_of(f, marks) == "open"]
    scope = {"crawl": f"{run['read']} صفحه خوانده شد" + (f"؛ {run['left']} آدرس شناخته‌شده خوانده نشده، پس این نمونه است" if run["left"] else "؛ خزش نیمه‌کاره ماند، پس این نمونه است" if run["stopped"] else "؛ همهٔ آدرس‌های پیداشده"),
             "table": f"از خروجی Screaming Frog با {run['read']} صفحه", "console": "فقط از دادهٔ سرچ کنسول؛ خود صفحه‌ها باز نشده‌اند"}[run["source"]]
    lines = [f"- تاریخ: {run['started'][:10]}", f"- دامنهٔ بررسی: {scope}", f"- سیستم سایت: {', '.join(filter(None, [out['signs']['system'], out['signs']['plugin'], 'woocommerce' if out['signs']['shop'] else ''])) or 'نامشخص'}"]
    lines += [f"- {facts['indexable']} صفحهٔ قابل ایندکس، {facts['mapped'] or facts['submitted']} آدرس در نقشهٔ سایت، {facts['seen']} صفحه با نمایش در گوگل در ۹۰ روز، {facts['clicks']} کلیک"] if run["source"] != "console" else [f"- {facts['submitted']} آدرس ثبت‌شده در نقشهٔ سایت، {facts['seen']} صفحه با نمایش در ۹۰ روز، {facts['clicks']} کلیک"]
    lines += ["", "### مشکل‌ها", "| شناسه | اولویت | مشکل | تعداد | کلیک ۹۰ روز | نوع صفحه | ریشهٔ احتمالی |", "|---|---|---|---|---|---|---|"]
    for n, f in enumerate(mine, 1):
        kinds = "، ".join(f"{label} {count} از {total}" if total else label for label, count, total in f["kinds"][:3]) if not f["site"] else "کل سایت"
        lines.append(f"| {n} | {remedies.LEVELS[f['level']]} | {remedies.TEXT[f['id']][2]} | {f['count']} | {f['clicks']} | {_cell(kinds)} | {_cell(_cause(f)) or '—'} |")
    lines += ["", "### شواهد و راه‌حل"]
    for n, f in enumerate(mine[:IN_PACK], 1):
        text = remedies.describe(f["id"], out["signs"])
        lines += [f"**{n}. {text['title']}**", f"راه‌حل استاندارد: {' '.join(filter(None, [text['fix'], text['place']]))}", *(f"- {_line(r)}" + (f" | {r['clicks']} کلیک" if r["clicks"] else "") + (f" | {r['past']} کلیک در ۱۶ ماه" if r.get("past") else "") for r in f["rows"][:8 if n <= 10 else 4]), ""]
    lines += ["### بخش‌های سایت", "| نوع صفحه | تعداد | در نقشه | قابل ایندکس | دیده‌شده در گوگل | کلیک | میانهٔ واژه |", "|---|---|---|---|---|---|---|"]
    lines += [f"| {_cell(s['label'])} | {s['pages']} | {s['mapped']} | {s['indexable'] if s['read'] else '—'} | {s['seen']} | {s['clicks']} | {'—' if s['words'] is None else s['words']} |" for s in out["sections"]]
    lines += ["", "سنجیده شد و سالم بود: " + ("، ".join(remedies.TEXT[r][2] for r in out["healthy"]) or "هیچ") + ".", "سنجیده نشد: " + ("؛ ".join(f"{remedies.TEXT[r][2]} ({why})" for r, why in out["unchecked"]) or "هیچ") + "."]
    away = [remedies.TEXT[f["id"]][2] for f in out["found"] if _state_of(f, marks) == "waived"]
    return "\n".join(lines + ([f"کاربر گفته لازم نیست: {'، '.join(away)}."] if away else []))


# ---------- سر زدن روزانه ----------

def set_watch(slug: str, on: bool) -> dict:
    with _lock:
        _change(slug, watch={**load(slug)["watch"], "on": on, **({} if on else {"alarms": []})})
    return {"ok": True}


def watching(project: dict, now: datetime | None = None) -> bool:
    """وقت سر زدن بعدی رسیده است؛ روزی یک بار."""
    if project.get("sample") or project["slug"] in _live:
        return False
    mine = load(project["slug"])["watch"]
    return bool(mine["on"] and mine["pages"]) and (not mine["at"] or (now or datetime.now(timezone.utc)) - datetime.fromisoformat(mine["at"]) >= timedelta(hours=20))


def watch(slug: str) -> dict:
    """هر روز صفحهٔ اصلی و پرکلیک‌ها: اگر noindex، خطا، canonical یا robots.txt یکی‌شان را از گوگل بیرون کند، همان روز معلوم می‌شود."""
    state, project = load(slug), ws.load_project(slug)
    mine = state["watch"]
    refused = mine["blocked"] and (date.today() - date.fromisoformat(mine["blocked"][:10])).days < followup.BLOCK_DAYS
    if not mine["on"] or not mine["pages"] or project.get("sample") or refused or slug in _live:
        return {"errors": []}
    line, alarms, blocked = crawl.Line(project), [], ""
    try:
        got = crawl.follow(line, urljoin(mine["pages"][0], "/robots.txt"), limit=500_000, any_kind=True)
        rules = Robots(got["body"].decode("utf-8", "replace") if got["code"] == 200 and not got["body"].lstrip().startswith(b"<") else "")
        for url in mine["pages"]:
            record, _, got = crawl.look(line, url)
            if not record["code"] or record["code"] >= 500:  # خطای لحظه‌ای هشدار نمی‌شود
                time.sleep(5)
                record, _, got = crawl.look(line, url)
            if got["code"] in (401, 403, 406, 418, 429):
                blocked = _now()
                break
            what = _wrong(url, record, rules)
            if what:
                old = next((a for a in mine["alarms"] if a["url"] == url and a["what"] == what), None)
                alarms.append(old or {"url": url, "what": what, "since": date.today().isoformat()})
            time.sleep(crawl.GAP)
    finally:
        line.close()
    with _lock:
        now = load(slug)["watch"]
        if now["on"]:
            _change(slug, watch={**now, "alarms": now["alarms"] if blocked else alarms, "blocked": blocked, "at": _now()})
    return {"errors": []}


def _wrong(url: str, record: dict, rules: Robots) -> str:
    if not record["code"]:
        return "باز نمی‌شود"
    if record.get("to"):
        return "" if same(record["to"]) == same(url) else f"به {nz.display_url(urlsplit(record['to']).path)} ریدایرکت می‌شود"
    if record["code"] != 200:
        return f"کد {record['code']} می‌دهد"
    if findings.Site.hidden(record):
        return "noindex شده است"
    if rules.closes(url):
        return "در robots.txt بسته شده است"
    away = record.get("canonical", "")
    return f"canonical آن به {nz.display_url(urlsplit(away).path)} رفته است" if away and same(away) != same(url) else ""
