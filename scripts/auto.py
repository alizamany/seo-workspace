"""به‌روزرسانی خودکار روزانهٔ سرچ کنسول، سنجش اثر اقدام‌ها، پیگیری صفحه‌های منتشرشده، رتبهٔ کلمه‌های هدف، سر زدن به صفحه‌های مهم و هشدارها.

فقط ابزارهای خواندنی صدا زده می‌شوند. سهمیهٔ سئو سیگنال هرگز خودکار مصرف نمی‌شود؛ از آن فقط فهرست کلمه‌های پایش خوانده می‌شود که سهمیه ندارد.
"""
from __future__ import annotations

import json
import sys
import threading
from datetime import date, datetime, timedelta, timezone

import actions
import audit
import fetch
import followup
import mcp_client
import normalize as nz
import ranks
import sales
import speed
import workspace as ws

CHECK_EVERY = 900           # ثانیه
RETRY_HOURS = 4
KEEP_RUNS = 2               # آخرین واکشی‌های خودکار؛ به‌علاوهٔ اولین واکشی هر ماه برای گزارش
WEEK_DROP, WEEK_MIN = -25, 40
PERIOD_DROP, PERIOD_MIN = -20, 100
wake = threading.Event()    # پروژهٔ تازه منتظر دور بعد نمی‌ماند


def _status(slug: str) -> dict:
    path = ws.project_dir(slug) / "auto.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else {}


def due(project: dict, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    if project.get("sample") or not project["gsc"] or not project["auto_fetch"]:
        return False
    last = _status(project["slug"])
    if not last:
        return True
    at = datetime.fromisoformat(last["at"])
    return at.date() < now.date() if last["ok"] else now - at > timedelta(hours=RETRY_HOURS)


def run(slug: str) -> dict:
    """یک دور کامل برای یک پروژه. خطای یک واکشی بقیه را متوقف نمی‌کند."""
    errors = []
    for job in fetch.JOBS:
        try:
            fetch.fetch(slug, job, fetch.periods(28), auto=True)
        except ws.WorkspaceError as exc:
            errors.append(f"{fetch.JOBS[job]}: {exc}")
    for step in (actions.measure, followup.refresh, ranks.refresh):
        try:
            errors += step(slug)["errors"]
        except ws.WorkspaceError as exc:
            errors.append(str(exc))
    prune(slug)
    return _note(slug, errors)


def _note(slug: str, errors: list[str]) -> dict:
    result = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "ok": not errors, "errors": errors[:5]}
    ws.write_text(ws.project_dir(slug) / "auto.json", json.dumps(result, ensure_ascii=False) + "\n")
    return result


def round_all() -> None:
    """خطای پیش‌بینی‌نشدهٔ یک پروژه نوبت بقیه را نمی‌گیرد و همان پروژه هم تا چند ساعت بعد تکرار نمی‌شود."""
    for project in ws.list_projects():
        try:
            if audit.watching(project):  # سرچ کنسول لازم ندارد
                audit.watch(project["slug"])
        except Exception as exc:  # noqa: BLE001
            print(f"سر زدن به {project['slug']}: {exc!r}", file=sys.stderr, flush=True)
        try:
            if sales.due(project):  # Google Analytics از سرچ کنسول جداست
                sales.daily(project["slug"])
        except ws.WorkspaceError:
            pass  # خطا در خود «فروش و لید» و هشدارها دیده می‌شود
        except Exception as exc:  # noqa: BLE001
            print(f"فروش و لید {project['slug']}: {exc!r}", file=sys.stderr, flush=True)
        try:
            if speed.due(project):
                speed.refresh(project["slug"])
        except ws.WorkspaceError:
            pass  # در خود «سرعت» دیده می‌شود
        except Exception as exc:  # noqa: BLE001
            print(f"سرعت {project['slug']}: {exc!r}", file=sys.stderr, flush=True)
        # رتبه‌ها برای اولین بار منتظر دور روز بعد نمی‌مانند
        job = run if due(project) else ranks.refresh if ranks.waiting(project) and _status(project["slug"]).get("ok", True) else None
        if not job or not mcp_client.configured():
            continue
        try:
            job(project["slug"])
        except Exception as exc:  # noqa: BLE001
            print(f"به‌روزرسانی خودکار {project['slug']}: {exc!r}", file=sys.stderr, flush=True)
            _note(project["slug"], [f"خطای داخلی: {type(exc).__name__}"])


def prune(slug: str) -> int:
    """فقط اسنپ‌شات‌هایی که همین بخش ساخته پاک می‌شوند؛ واکشی و ورود دستی کاربر هرگز."""
    base, groups, removed = ws.project_dir(slug) / "snapshots", {}, 0
    for snap in ws.list_snapshots(slug):  # تازه‌ترین اول
        if snap["meta"].get("auto"):
            kind = snap["meta"]["kind"]
            if kind == "daily":  # دورهٔ فعلی و قبل، هر دو از یک واکشی
                end = date.fromisoformat(snap["data"]["range"][1])
                kind += "_old" if (datetime.fromisoformat(snap["meta"]["fetched_at"]).date() - end).days > 7 else ""
            groups.setdefault(kind, []).append(snap)
    for snaps in groups.values():
        monthly = {}
        for snap in snaps:
            monthly[snap["meta"]["fetched_at"][:7]] = snap["file"]  # آخرین نوشته، قدیمی‌ترین همان ماه است
        for snap in snaps[KEEP_RUNS:]:
            if snap["file"] not in monthly.values():
                (base / snap["file"]).unlink(missing_ok=True)
                removed += 1
    return removed


def loop() -> None:
    while True:
        try:
            round_all()
        except Exception as exc:  # noqa: BLE001 - یک خطا نباید به‌روزرسانی روزهای بعد را از کار بیندازد
            print(f"به‌روزرسانی خودکار: {exc!r}", file=sys.stderr, flush=True)
        wake.wait(CHECK_EVERY)
        wake.clear()


# ---------- هشدار و نمای همهٔ پروژه‌ها ----------

def alerts(data: dict) -> list[dict]:
    """فقط تغییرهایی که ارزش دیدن دارند؛ سایت کم‌ترافیک هشدار نمی‌گیرد."""
    out, daily, totals = [], data["daily"]["current"], data["totals"]
    week = _week(daily)
    if week and week["previous"] >= WEEK_MIN and week["pct"] <= WEEK_DROP:
        out.append({"level": "bad", "text": f"کلیک هفتهٔ اخیر {abs(week['pct'])}٪ کمتر از هفتهٔ قبل است ({week['previous']} به {week['current']})"})
    if totals:
        cur, prev = totals["current"]["clicks"], totals["previous"]["clicks"]
        pct = nz.pct_change(cur, prev)
        if prev >= PERIOD_MIN and pct <= PERIOD_DROP:
            out.append({"level": "bad", "text": f"کلیک دوره {abs(pct)}٪ افت کرده است ({prev} به {cur})"})
    gone = [r for r in data["pages"]["losers"] if r["status"] == "lost" and r["clicks_prev"] >= 10]
    if gone:
        out.append({"level": "bad", "text": f"{len(gone)} صفحهٔ کلیک‌دار دیگر در گوگل دیده نمی‌شود: " + "، ".join(nz.short_page(r["url"], data["project"]["site_url"]) for r in gone[:3])})
    return out


def _week(daily: list[dict]) -> dict | None:
    rows = sorted(daily, key=lambda r: r["date"])
    if len(rows) < 14 or (date.fromisoformat(rows[-1]["date"]) - date.fromisoformat(rows[-14]["date"])).days != 13:
        return None
    now, before = sum(r["clicks"] for r in rows[-7:]), sum(r["clicks"] for r in rows[-14:-7])
    return {"current": now, "previous": before, "pct": nz.pct_change(now, before) or 0}


def overview(projects: list[dict], staff: bool = True) -> list[dict]:
    """هشدارهای فنی برای کارفرما (نقش فقط دیدن) نمی‌آید."""
    out = []
    for project in projects:
        slug = project["slug"]
        broken = (audit.alerts(slug) + speed.alerts(slug) if staff else []) + sales.alerts(slug)
        if staff and (stuck := sales.load(slug)["error"]):
            broken.append({"level": "bad", "tab": "sales", "text": f"فروش و لید به‌روز نشد: {stuck}"})
        item = {"slug": slug, "alerts": broken}
        out.append(item)
        if not project["gsc"]:
            continue
        data = nz.build_dashboard(slug)
        kept, found, status = actions.load(slug), actions.suggest(slug, data), _status(slug)
        fetched = [s["fetched_at"] for s in data["sources"].values()]
        top = [f for f in found if kept.get(f["id"], {}).get("status", "todo") == "todo"]
        item.update(totals=data["totals"], daily=[r["clicks"] for r in sorted(data["daily"]["current"], key=lambda r: r["date"])], view=data["view"], week=_week(data["daily"]["current"]), alerts=broken + alerts(data) + followup.alerts(slug) + ranks.alerts(slug), words=ranks.headline(slug),
                    fetched_at=max(fetched) if fetched else None, open=len(top), doing=sum(i["status"] == "doing" for i in kept.values()),
                    top=[{k: t[k] for k in ("url", "label", "kinds", "gain")} for t in top[:2]], auto_error=status["errors"][0] if status.get("errors") else "")
    return out
