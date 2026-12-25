"""سرعت سایت: تجربهٔ کاربران واقعی، آزمایش صفحه‌های مهم، علت مشترک کندی و کار بعدی.

دو نوع داده داریم و با هم مخلوط نمی‌شوند. دادهٔ کاربران واقعی (۲۸ روز Chrome) می‌گوید سایت کند هست یا نه؛ آزمایش صفحه می‌گوید چرا.
آزمایش فقط با کلیک کاربر اجرا می‌شود. همه‌چیز فقط خواندن است و درخواست‌ها از سرور گوگل به سایت می‌روند.
"""
from __future__ import annotations

import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urljoin, urlsplit

import actions
import clusters
import keywords as kw
import links
import normalize as nz
import pagespeed
import sales
import workspace as ws
from speedtext import METRICS, SLOW, TEXT, WHO

LIMITS = {"lcp": (2500, 4000), "inp": (200, 500), "cls": (0.1, 0.25), "ttfb": (800, 1800), "tbt": (200, 600), "fcp": (1800, 3000)}  # مرز خوب و ضعیف گوگل
CORE = ("lcp", "inp", "cls")
TYPES = {"صفحه اصلی": "صفحهٔ اصلی", "سایر": "صفحه‌های دیگر"}
AUTO, PER_TYPE, PAGES = 12, 3, 40   # صفحه‌های انتخاب خودکار، سهم هر نوع، و سقف با اضافه‌های کاربر
TOGETHER, WORKERS, ONCE = 2, 2, 24  # پروژهٔ هم‌زمان، آزمایش هم‌زمان هر پروژه، و سقف آزمایش هر بار
NOISE = 10                          # دو آزمایش یک صفحهٔ بی‌تغییر هم تا همین حد فرق دارند
SHOWN = 8
LEVELS = {"high": "مهم", "mid": "متوسط", "low": "اختیاری"}
_lock = threading.RLock()
_live: dict[str, dict] = {}


def _path(slug: str):
    return ws.project_dir(slug) / "speed" / "state.json"


def load(slug: str) -> dict:
    path = _path(slug)
    return {"site": None, "pages": {}, "added": [], "removed": [], "marks": {}, "tried": "", "error": "", "message": "", **(json.loads(path.read_text("utf-8")) if path.exists() else {})}


def _change(slug: str, edit) -> dict:
    """خواندن، تغییر و نوشتن در یک لحظه؛ آزمایش‌های هم‌زمان نتیجهٔ هم را پاک نکنند."""
    with _lock:
        state = load(slug)
        edit(state)
        ws.write_text(_path(slug), json.dumps(state, ensure_ascii=False, separators=(",", ":")) + "\n")
        return state


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _project(slug: str) -> dict:
    project = ws.load_project(slug)
    if project.get("sample"):
        raise ws.WorkspaceError("پروژهٔ نمونه سایت واقعی ندارد. برای سنجش سرعت، پروژهٔ خودتان را باز کنید.")
    ws.need_domain(project)
    return project


def grade(name: str, value: float | None) -> str:
    if value is None:
        return ""
    good, poor = LIMITS[name]
    return "good" if value <= good else "poor" if value > poor else "mid"


# ---------- صفحه‌های مهم ----------

def _known(slug: str) -> dict[str, dict]:
    """کلیک گوگل و فروش هر صفحه؛ از چیزی که قبلاً گرفته شده، بدون درخواست تازه."""
    out: dict[str, dict] = {}
    snap = next((s for s in ws.list_snapshots(slug) if s["meta"]["kind"] == "pages"), None)
    rows = [(r["page"], r["clicks"]) for r in snap["data"].get("top_rows", [])] if snap else [(p["url"], p["clicks"]) for p in links._strength(kw.load(slug)).values()]
    for url, clicks in rows:
        url = nz.listing(url)
        slot = out.setdefault(actions._key(url), {"url": kw.canonical(url), "clicks": 0, "worth": 0})
        slot["clicks"] += clicks
    earned = sales.earned(slug)
    for page in out.values():
        page["worth"] = earned.get(sales.ga4.path_key(page["url"]), 0)
    return {k: p for k, p in out.items() if not clusters.FILE.search(urlsplit(p["url"]).path)}


def pages(slug: str, state: dict | None = None) -> list[dict]:
    """صفحهٔ اصلی و از هر نوع صفحه چند تا؛ چون کندی معمولاً از قالب همان نوع است. به ترتیب فروش و کلیک."""
    project, state, known = ws.load_project(slug), state or load(slug), _known(slug)
    if project.get("no_domain"):
        return []
    home = next((p["url"] for p in known.values() if clusters.page_section(p["url"]) == "صفحه اصلی" and urlsplit(p["url"]).path in ("", "/")), "") or urljoin(_origin(project, state, known), "/")
    known.setdefault(actions._key(home), {"url": home, "clicks": 0, "worth": 0})
    kind = clusters.kinds_of([p["url"] for p in known.values()])
    # صفحه‌ای که در خوشه‌های تأییدشده هدف است ولی هنوز کلیکی ندارد هم مهم است
    ranked = sorted(known.items(), key=lambda item: (item[1]["url"] != home, -item[1]["worth"], -item[1]["clicks"], item[1]["url"]))
    taken, chosen = {}, []
    for key, page in ranked:
        section = kind(page["url"])
        if key in state["removed"] or taken.get(section, 0) >= PER_TYPE or len(chosen) >= AUTO or (page["url"] != home and not page["clicks"] and not page["worth"]):
            continue
        taken[section] = taken.get(section, 0) + 1
        chosen.append(key)
    for url in state["added"]:
        key = actions._key(url)
        known.setdefault(key, {"url": url, "clicks": 0, "worth": 0})
        if key not in chosen and key not in state["removed"]:
            chosen.append(key)
    return [{"id": key, **known[key], "type": TYPES.get(kind(known[key]["url"]), kind(known[key]["url"])), "label": "صفحهٔ اصلی" if known[key]["url"] == home else nz.short_page(known[key]["url"], project["site_url"]), "mine": known[key]["url"] in state["added"]} for key in chosen[:PAGES]]


def choose(slug: str, add: str = "", remove: str = "") -> dict:
    project = _project(slug)
    if add:
        url = add.strip()
        url = kw.canonical(url if "://" in url else urljoin(kw.home_url(project), url if url.startswith("/") else f"/{url}"))
        if not kw._own_url(project, url):
            raise ws.WorkspaceError(f"این آدرس مال سایت این پروژه نیست ({kw._domain(project)}).")
        if len(pages(slug)) >= PAGES:
            raise ws.WorkspaceError(f"تا {PAGES} صفحه جا هست. یکی را از فهرست بردارید؛ از هر نوع صفحه دو سه نمونه کافی است.")

    def edit(state):
        if add:
            key = actions._key(url)
            state["removed"] = [k for k in state["removed"] if k != key]
            if key not in {p["id"] for p in pages(slug, state)}:
                state["added"].append(url)
        else:
            state["added"] = [u for u in state["added"] if actions._key(u) != remove]
            state["removed"] = [*dict.fromkeys([*state["removed"], remove])]
            state["pages"].pop(remove, None)
    _change(slug, edit)
    return {"ok": True}


# ---------- کاربران واقعی ----------

def _origin(project: dict, state: dict, known: dict[str, dict]) -> str:
    """گوگل www و بی www را دو سایت می‌شمارد؛ همان میزبانی درست است که کلیک می‌گیرد."""
    if state["site"]:
        return state["site"]["origin"]
    hosts: dict[str, int] = {}
    for p in known.values():
        parts = urlsplit(p["url"])
        hosts[f"{parts.scheme}://{parts.netloc}"] = hosts.get(f"{parts.scheme}://{parts.netloc}", 0) + p["clicks"] + 1
    home = urlsplit(kw.home_url(project))
    return max(hosts, key=hosts.get) if hosts else f"{home.scheme}://{home.netloc}"


def _twin(origin: str) -> str:
    scheme, _, host = origin.partition("://")
    return f"{scheme}://{host.removeprefix('www.') if host.startswith('www.') else f'www.{host}'}"


def _real(target: str, device: str, whole: bool = False) -> dict | None:
    try:
        return pagespeed.field(target, device, whole)
    except pagespeed.NoData:
        return None


def _site(origin: str) -> dict | None:
    found = {d: _real(origin, d, True) for d in pagespeed.DEVICES}
    if not any(found.values()):
        return None
    out = {"origin": origin}
    for device, now in found.items():
        try:
            out[device] = {"now": now, "weeks": pagespeed.history(origin, device)} if now else None
        except pagespeed.NoData:
            out[device] = {"now": now, "weeks": []}
    return out


def refresh(slug: str) -> dict:
    """دادهٔ کاربران واقعی برای کل سایت و صفحه‌های مهم. سریع و رایگان است و چیزی روی سایت باز نمی‌شود."""
    project = _project(slug)
    if not pagespeed.configured():
        raise pagespeed.SpeedError("کلید سرعت گوگل هنوز وصل نیست. مدیر آن را در «اتصال‌ها» وصل می‌کند.")
    state = load(slug)
    try:
        origin, mine = _origin(project, state, _known(slug)), pages(slug, state)
        site = _site(origin)
        if not site and not (state["site"] or {}).get("phone"):  # شاید سایت با نسخهٔ دیگر www باز می‌شود
            site = _site(_twin(origin))
        with ThreadPoolExecutor(4) as pool:  # نیم دقیقه برای ۴۰ صفحه؛ خیلی کمتر از سقف دقیقه‌ای گوگل
            found = list(pool.map(lambda p: {d: _real(p["url"], d) for d in pagespeed.DEVICES}, mine))
    except ws.WorkspaceError as exc:
        _change(slug, lambda s: s.update(tried=_now(), error=str(exc)))
        raise

    def edit(state):
        state.update(site={"origin": origin, "phone": None, "desktop": None, **(site or {}), "at": _now()}, tried=_now(), error="")
        for page, real in zip(mine, found):
            state["pages"].setdefault(page["id"], {})["field"] = {**real, "at": _now()}
    _change(slug, edit)
    return {"ok": True, "found": bool(site), "pages": sum(any(f.values()) for f in found)}


# ---------- آزمایش صفحه‌ها ----------

def test(slug: str, ids: list[str] | None, devices: list[str]) -> dict:
    _project(slug)
    if not pagespeed.configured():
        raise pagespeed.SpeedError("کلید سرعت گوگل هنوز وصل نیست. مدیر آن را در «اتصال‌ها» وصل می‌کند.")
    devices = [d for d in pagespeed.DEVICES if d in devices] or ["phone"]
    mine = [p for p in pages(slug) if ids is None or p["id"] in ids]
    if not mine:
        raise ws.WorkspaceError("این صفحه در فهرست نیست. صفحه را تازه کنید.")
    jobs = [(p, d) for d in devices for p in mine][:ONCE]
    with _lock:
        if slug in _live:
            raise ws.WorkspaceError("آزمایش این پروژه همین الان در حال اجراست.")
        if len(_live) >= TOGETHER:
            raise ws.WorkspaceError("الان دو پروژهٔ دیگر در حال آزمایش‌اند. چند دقیقه بعد دوباره بزنید.")
        live = _live[slug] = {"done": 0, "goal": len(jobs), "began": _now(), "stop": threading.Event()}
        _change(slug, lambda s: s.update(message=""))
    threading.Thread(target=_guard, args=(slug, live, jobs), daemon=True).start()
    return {"ok": True, "goal": len(jobs)}


def _guard(slug: str, live: dict, jobs: list) -> None:
    message = ""
    try:
        with ThreadPoolExecutor(WORKERS) as pool:
            for error in pool.map(lambda job: _one(slug, live, *job), jobs):
                message = message or error
        _settle(slug, live["began"])
    except Exception as exc:  # noqa: BLE001 - هر خطایی کار را می‌بندد؛ وگرنه همیشه «در حال اجرا» می‌ماند
        print(f"سرعت {slug}: {exc!r}", file=sys.stderr, flush=True)
        message = f"خطای داخلی ابزار ({type(exc).__name__}). دوباره امتحان کنید."
    finally:
        with _lock:
            _live.pop(slug, None)
            try:
                _change(slug, lambda s: s.update(message=message))
            except ws.WorkspaceError:
                pass  # پروژه وسط آزمایش حذف شده است


def _one(slug: str, live: dict, page: dict, device: str) -> str:
    """خطای کلید یا سقف درخواست بقیه را هم متوقف می‌کند؛ باز نشدن یک صفحه فقط برای همان صفحه ثبت می‌شود."""
    if live["stop"].is_set():
        return ""
    try:
        found, failed = {**pagespeed.lab(page["url"], device), "at": _now()}, None
    except pagespeed.Unreachable as exc:
        found, failed = None, {"text": str(exc), "at": _now()}
    except ws.WorkspaceError as exc:
        live["stop"].set()
        return str(exc)

    def edit(state):
        slot = state["pages"].setdefault(page["id"], {})
        labs, old = slot.setdefault("lab", {}), slot.setdefault("old", {})
        slot.setdefault("failed", {})[device] = failed
        if found:
            if labs.get(device):
                old[device] = {k: labs[device][k] for k in ("score", "metrics", "at")}
            labs[device] = found
    _change(slug, edit)
    live["done"] += 1
    return ""


def stop(slug: str) -> dict:
    if live := _live.get(slug):
        live["stop"].set()
    return {"ok": True}


def progress(slug: str) -> dict:
    live = _live.get(slug)
    return {"run": live and {"done": live["done"], "goal": live["goal"], "stopping": live["stop"].is_set()}}


def _settle(slug: str, since: str) -> None:
    """کاری که «انجام شد» خورده، با آزمایش تازهٔ همان صفحه‌ها تأیید می‌شود یا برمی‌گردد."""
    def edit(state):
        for name, m in state["marks"].items():
            if m.get("state") != "done":
                continue
            labs = [(state["pages"].get(k) or {}).get("lab", {}).get(m["device"]) for k in m["pages"]]
            fresh = [r for r in labs if r and r["at"] >= m["at"]]
            if any(name in r["causes"] for r in fresh if r["at"] >= since):
                m.update(state="", back=_now())
            elif fresh and len(fresh) == len([r for r in labs if r]):
                m.update(state="fixed", at=_now())
    _change(slug, edit)


# ---------- علت و کار ----------

def _felt(page_field: dict | None, site: dict | None, device: str) -> dict:
    """وضعیت سنجه‌ها برای کاربران واقعی: خود صفحه، و اگر داده نداشت کل سایت."""
    real = (page_field or {}).get(device) or ((site or {}).get(device) or {}).get("now")
    return {k: grade(k, m["p75"]) for k, m in real["metrics"].items()} if real else {}


def _impact(name: str, found: dict, lab: dict, felt: dict) -> float:
    """اثر یک علت در یک صفحه. سنجه‌ای که برای کاربران واقعی خوب است، کار فوری نمی‌سازد."""
    metric = TEXT[name][2]
    size = min(found.get("lcp", 0), 5000) / 1000 if metric == "lcp" else min(found.get("tbt", 0), 1500) / 400 if metric == "inp" else found.get("cls", 0) / 0.1 if metric == "cls" else 0
    size = max(size, {"viewport": 3, "server": 1, "dom": 0.5, "compress": 0.4}.get(name, 0.2))
    state = felt.get(metric) or (grade("tbt", lab["metrics"]["tbt"]) if metric == "inp" else grade(metric, lab["metrics"][metric]) if metric else "good")
    return size * {"good": 0.15, "mid": 1, "poor": 1.5}[state]


def _gather(rows: list[tuple[str, dict]]) -> list[dict]:
    """همان فایل یا عنصر در چند صفحه، یک ردیف با تعداد صفحه."""
    out: dict[str, dict] = {}
    for page, r in rows:
        slot = out.setdefault(r.get("url") or r.get("name") or r.get("spot") or "", {**r, "on": []})
        slot["on"].append(page)
        for k in ("waste", "ms", "bytes", "shift"):
            if r.get(k):
                slot[k] = max(slot.get(k) or 0, r[k])
    return sorted((r for k, r in out.items() if k), key=lambda r: (-len(r["on"]), -(r.get("waste") or 0), -(r.get("ms") or 0), -(r.get("shift") or 0)))


def works(slug: str, device: str = "phone", state: dict | None = None, mine: list[dict] | None = None) -> list[dict]:
    """یک کار برای هر علت، نه برای هر صفحه؛ علتی که در همهٔ صفحه‌های یک نوع هست با یک اصلاح قالب رفع می‌شود."""
    state, mine = state or load(slug), mine if mine is not None else pages(slug, state)
    tested = [(p, state["pages"][p["id"]]["lab"][device]) for p in mine if (state["pages"].get(p["id"]) or {}).get("lab", {}).get(device)]
    most = max([p["clicks"] for p, _ in tested] or [0]) or 1
    totals: dict[str, int] = {}
    for p, _ in tested:
        totals[p["type"]] = totals.get(p["type"], 0) + 1
    out = []
    for name, (group, who, metric, title, why, fix, wordpress) in TEXT.items():
        hit = [(p, r, r["causes"][name]) for p, r in tested if name in r["causes"]]
        if not hit:
            continue
        impacts = {p["id"]: _impact(name, c, r, _felt((state["pages"].get(p["id"]) or {}).get("field"), state["site"], device)) for p, r, c in hit}
        peak = max(impacts.values())
        kinds: dict[str, int] = {}
        for p, _, _ in hit:
            kinds[p["type"]] = kinds.get(p["type"], 0) + 1
        whole = [k for k, n in kinds.items() if totals[k] > 1 and n == totals[k]]
        rows = _gather([(p["label"], row) for p, _, c in hit for row in c["rows"]])
        mark = state["marks"].get(name, {})
        out.append({"id": name, "group": group, "who": WHO[who], "metric": metric, "title": title, "why": why, "fix": fix, "wordpress": wordpress, "level": "high" if peak >= 1.5 else "mid" if peak >= 0.5 else "low",
                    "size": sum(v * (0.4 + 0.6 * p["clicks"] / most) for (p, _, _), v in zip(hit, impacts.values())), "kinds": [[k, n, totals[k]] for k, n in kinds.items()], "whole": whole, "everywhere": len(hit) == len(tested) > 2,
                    "pages": [{"id": p["id"], "url": p["url"], "label": p["label"], **{k: c[k] for k in ("lcp", "tbt", "cls", "ms", "bytes", "elements") if c.get(k)}} for p, _, c in sorted(hit, key=lambda h: -impacts[h[0]["id"]])],
                    "rows": rows[:SHOWN], "clicks": sum(p["clicks"] for p, _, _ in hit), "state": mark.get("state", "") if mark.get("device", device) == device else "", "marked": mark.get("at", ""), "back": mark.get("back", "") if not mark.get("state") else ""})
    out.sort(key=lambda w: ({"high": 0, "mid": 1, "low": 2}[w["level"]], -w["size"]))
    for w in out:
        w["evidence"] = _evidence(w)
        w["ticket"] = _ticket(w, device)
        del w["size"]
    return out


def _seconds(ms: float) -> str:
    return f"{round(ms / 1000, 1):g} ثانیه" if ms >= 950 else f"{round(ms)} میلی‌ثانیه"


def _bytes(size: float) -> str:
    return f"{round(size / 1_000_000, 1):g} مگابایت" if size >= 950_000 else f"{max(1, round(size / 1000))} کیلوبایت"


def _evidence(w: dict) -> str:
    """عدد همین سایت، از بدترین صفحه."""
    worst = lambda key: max([p.get(key, 0) for p in w["pages"]])
    if w["id"] == "server":
        return f"تا {_seconds(worst('ms'))} تا اولین پاسخ در آزمایش"
    if w["id"] == "images":
        return f"تا {_bytes(worst('bytes'))} قابل کم شدن در یک صفحه"
    if w["id"] in ("js_unused", "css_unused", "compress", "cache"):
        return f"تا {_bytes(worst('bytes'))} در یک صفحه"
    if w["id"] == "js_work":
        return f"تا {_seconds(worst('tbt'))} قفل بودن صفحه در آزمایش"
    if w["id"] == "third":
        return "، ".join(r["name"] for r in w["rows"][:3] if r.get("name"))
    if w["id"] == "shift":
        return f"امتیاز جابه‌جایی تا {worst('cls'):g}؛ مرز خوب {LIMITS['cls'][0]:g} است"
    if w["id"] == "dom":
        return f"تا {worst('elements')} عنصر در یک صفحه"
    return f"تا {_seconds(worst('lcp'))} تأخیر در آزمایش" if worst("lcp") >= 100 else ""


def _place(w: dict) -> str:
    if w["everywhere"]:
        return f"در همهٔ {len(w['pages'])} صفحهٔ آزمایش‌شده هست؛ پس ریشه به احتمال زیاد قالب یا تنظیم کل سایت است و با یک اصلاح درست می‌شود."
    return f"در همهٔ صفحه‌های آزمایش‌شدهٔ نوع «{'» و «'.join(w['whole'])}» هست؛ پس ریشه به احتمال زیاد قالب همان نوع صفحه است." if w["whole"] else ""


def _row(r: dict) -> str:
    name = nz.display_url(r["url"]) if r.get("url") else r.get("name") or r.get("spot", "")
    facts = [f"{_bytes(r['waste'])} از {_bytes(r['bytes'])} قابل کم شدن" if r.get("waste") and r.get("bytes") else _bytes(r["bytes"]) if r.get("bytes") else "", _seconds(r["ms"]) if r.get("ms") else "", {"size": "عرض و ارتفاع ندارد", "font": "با آمدن فونت می‌پرد", "frame": "iframe یا محتوای اضافه‌شده"}.get(r.get("why", ""), ""),
             f"در {len(r['on'])} صفحه" if len(r["on"]) > 1 else ""]
    return " | ".join(filter(None, [name, *facts]))


def _ticket(w: dict, device: str) -> str:
    lines = [f"{w['title']} (اولویت {LEVELS[w['level']]}، {'موبایل' if device == 'phone' else 'دسکتاپ'})", "", f"چرا: {w['why']}", f"راه‌حل: {w['fix']}"]
    lines += [f"در وردپرس: {w['wordpress']}"] * bool(w["wordpress"]) + [_place(w)] * bool(_place(w)) + [f"عدد: {w['evidence']}"] * bool(w["evidence"])
    lines += ["", "صفحه‌ها:", *(f"- {nz.display_url(p['url'])}" for p in w["pages"][:15])] + (["", "فایل‌ها و عنصرها:", *(f"- {_row(r)}" for r in w["rows"])] if w["rows"] else [])
    return "\n".join([*lines, "", "بعد از انجام: کش سایت را پاک کنید و همین صفحه‌ها را در بخش «سرعت» دوباره آزمایش کنید."])


def mark(slug: str, name: str, state: str, device: str = "phone", by: str = "") -> dict:
    """done با آزمایش بعدی تأیید می‌شود؛ waived یعنی لازم نیست؛ خالی یعنی باز."""
    if name not in TEXT or state not in ("done", "waived", "") or device not in pagespeed.DEVICES:
        raise ws.WorkspaceError("این مورد شناخته نشد.")
    ids = next(([p["id"] for p in w["pages"]] for w in works(slug, device) if w["id"] == name), [])
    _change(slug, lambda s: s["marks"].update({name: {"state": state, "at": _now(), "by": by[:60], "device": device, "pages": ids}}))
    return {"ok": True}


# ---------- نما ----------

def _state(real: dict | None) -> str:
    """قبولی گوگل: سه سنجه در بازهٔ خوب؛ اگر INP داده ندارد همان دو تا."""
    if not real or "lcp" not in real["metrics"] or "cls" not in real["metrics"]:
        return ""
    return "pass" if all(grade(k, real["metrics"][k]["p75"]) == "good" for k in CORE if k in real["metrics"]) else "fail"


def _failing(real: dict | None) -> list[str]:
    """بدترین سنجه اول؛ نسبت به مرز خوب خودش."""
    found = (real or {}).get("metrics", {})
    bad = [k for k in CORE if k in found and grade(k, found[k]["p75"]) != "good"]
    return sorted(bad, key=lambda k: -found[k]["p75"] / LIMITS[k][0])


def _page(p: dict, state: dict, device: str, todo: list[dict], staff: bool) -> dict:
    saved = state["pages"].get(p["id"]) or {}
    real, lab, old = (saved.get("field") or {}).get(device), saved.get("lab", {}).get(device), saved.get("old", {}).get(device)
    failed = (saved.get("failed") or {}).get(device)
    out = {**p, "field": real and {**real, "state": _state(real)}, "asked": bool(saved.get("field"))}
    if not staff:
        return {k: v for k, v in out.items() if k != "worth"}
    causes = [w["id"] for w in todo if any(q["id"] == p["id"] for q in w["pages"])] if lab else []
    next_ = next((w for w in todo if w["id"] in causes and w["state"] == "" and w["level"] != "low"), None)
    return {**out, "lab": lab and {k: lab[k] for k in ("score", "metrics", "parts", "hero", "bytes", "requests", "final", "at")}, "old": old, "failed": failed, "causes": causes, "next": next_ and next_["title"],
            "moved": lab["score"] - old["score"] if lab and old and abs(lab["score"] - old["score"]) > NOISE else 0}


def view(slug: str, device: str = "phone", staff: bool = True) -> dict:
    project, state = ws.load_project(slug), load(slug)
    device = device if device in pagespeed.DEVICES else "phone"
    mine, site = pages(slug, state), state["site"]
    todo = works(slug, device, state, mine)
    real = ((site or {}).get(device) or {}).get("now")
    rows = [_page(p, state, device, todo, staff) for p in mine]
    out = {"sample": bool(project.get("sample")), "no_domain": bool(project.get("no_domain")), "connected": pagespeed.configured() or bool(project.get("sample")), "device": device, "limits": LIMITS, "names": METRICS, "slow": SLOW, "at": (site or {}).get("at", ""),
           "origin": (site or {}).get("origin", ""), "site": site and site.get(device) and {**site[device], "state": _state(real), "failing": _failing(real)}, "pages": rows, "noise": NOISE}
    if staff:
        out |= {"run": progress(slug)["run"], "error": state["error"], "message": state["message"], "works": [{**w, "place": _place(w)} for w in todo], "levels": LEVELS, "tested": sum(bool(r["lab"]) for r in rows), "marks": [{"title": TEXT[k][3], "at": m["at"]} for k, m in state["marks"].items() if m.get("state") == "fixed"]}
    return out


# ---------- برای بقیهٔ بخش‌ها ----------

def ready(slug: str) -> bool:
    state = load(slug)
    return bool((state["site"] or {}).get("phone") or any(p.get("lab") for p in state["pages"].values()))


def alerts(slug: str) -> list[dict]:
    """فقط وقتی کاربران واقعی موبایل بدتر شده‌اند؛ آزمایش تکی هشدار نمی‌سازد."""
    phone, out = (load(slug)["site"] or {}).get("phone"), []
    order = ["good", "mid", "poor"]
    for name in CORE if phone else ():
        # هر نقطه ۲۸ روز است، پس نزدیک‌تر از چهار هفته روی هم می‌افتند؛ سه ماه، افت آهسته را نشان می‌دهد
        for back, when in ((4, "یک ماه"), (12, "سه ماه")):
            if len(phone["weeks"]) <= back:
                break
            now, old = phone["weeks"][-1][name], phone["weeks"][-1 - back][name]
            if now is not None and old is not None and grade(name, now) != "good" and now >= old * 1.1 and (order.index(grade(name, now)) > order.index(grade(name, old)) or now >= old * 1.25):
                out.append({"level": "bad", "tab": "speed", "text": f"سرعت برای کاربران موبایل در {when} بدتر شده: {METRICS[name]} از {say(name, old)} به {say(name, now)}"})
                break
    return out


def say(name: str, value: float) -> str:
    return f"{value:g}" if name == "cls" else _seconds(value)


def fixed(slug: str, since: str) -> list[dict]:
    """کارهای سرعت که از این تاریخ انجام یا تأیید شده؛ برای گزارش کارفرما، هر گروه یک بار در روز."""
    found = {(m["at"][:10], TEXT[k][0]) for k, m in load(slug)["marks"].items() if m.get("state") in ("done", "fixed") and m["at"][:10] >= since}
    return [{"at": at, "work": group} for at, group in sorted(found)]


def summary(slug: str, now: str, before: str) -> dict | None:
    """برای گزارش کارفرما: سه سنجهٔ کاربران واقعی موبایل در پایان هر دو دوره."""
    phone = (load(slug)["site"] or {}).get("phone")
    weeks = (phone or {}).get("weeks") or []
    at = lambda day: next((w for w in reversed(weeks) if w["date"] <= (date.fromisoformat(day) + timedelta(days=3)).isoformat()), None)
    last, old = at(now), at(before)
    if not last or (date.fromisoformat(now) - date.fromisoformat(last["date"])).days > 21 or last["lcp"] is None:
        return None
    old = old if old and (date.fromisoformat(last["date"]) - date.fromisoformat(old["date"])).days >= 21 else None
    return {"date": last["date"], "rows": [{"id": k, "now": last[k], "before": old and old[k], "grade": grade(k, last[k])} for k in CORE if last[k] is not None]}


def brief(slug: str) -> dict | None:
    """برای کانکتور مدل‌ها."""
    if not ready(slug):
        return None
    v = view(slug)
    site = v["site"]
    return {"device": "mobile", "real_users_28d": site and {"passes_core_web_vitals": site["state"] == "pass", **{k: m["p75"] for k, m in site["now"]["metrics"].items()}}, "tested_pages": v["tested"],
            "open": [{"problem": w["title"], "level": w["level"], "who": w["who"], "evidence": w["evidence"], "pages": len(w["pages"])} for w in v["works"] if w["state"] == ""][:10]}


def markdown(slug: str, limit: int = 15) -> str | None:
    """بخش «سرعت» در بستهٔ مدل."""
    import pack_context as pc  # noqa: PLC0415 - آن فایل هم این را می‌خواند
    if not ready(slug):
        return None
    v, parts = view(slug), []
    if v["site"]:
        real = v["site"]["now"]
        parts += [f"کاربران واقعی Chrome در موبایل، ۲۸ روز تا `{real['span'][1] if real['span'] else v['at'][:10]}`. عددها p75 است: ۷۵٪ بازدیدها همین یا بهتر بوده‌اند. نتیجهٔ Core Web Vitals: {'قبول' if v['site']['state'] == 'pass' else 'رد'}.",
                  pc.table(["سنجه", "p75", "مرز خوب", "مرز ضعیف", "خوب / متوسط / ضعیف"], [[METRICS[k] + f" ({k.upper()})", say(k, m["p75"]), say(k, LIMITS[k][0]), say(k, LIMITS[k][1]), " / ".join(f"{s}%" for s in m["share"])] for k, m in real["metrics"].items() if k != "fcp"])]
        if real.get("parts"):
            names = {"server": "پاسخ سرور", "wait": "انتظار تا شروع دانلود تصویر", "load": "دانلود تصویر", "draw": "انتظار تا نمایش"}
            parts.append("سهم هر مرحله در نمایش تصویر اصلی برای کاربران واقعی: " + "، ".join(f"{names[k]} {_seconds(ms)}" for k, ms in real["parts"].items()) + ".")
    else:
        parts.append("گوگل برای این سایت دادهٔ کاربران واقعی ندارد (بازدید Chrome کافی نیست). عددهای زیر فقط آزمایش است؛ قبولی یا ردی Core Web Vitals را از آن نتیجه نگیر.")
    rows = [p for p in v["pages"] if p["lab"]]
    if rows:
        ms = lambda value: _seconds(value)
        parts += ["### آزمایش صفحه‌ها (Lighthouse، موبایل شبیه‌سازی‌شده، از سرور گوگل)", pc.table(["صفحه", "نوع", "کلیک", "LCP آزمایش", "قفل صفحه (TBT)", "CLS", "پاسخ سرور", "حجم", "LCP کاربران واقعی"],
                  [[f"`{p['label']}`".replace("|", "%7C"), p["type"], pc.num(p["clicks"]), ms(p["lab"]["metrics"]["lcp"]), ms(p["lab"]["metrics"]["tbt"]), f"{p['lab']['metrics']['cls']:g}", ms(p["lab"]["metrics"]["ttfb"]), _bytes(p["lab"]["bytes"]), say("lcp", p["field"]["metrics"]["lcp"]["p75"]) if p["field"] and "lcp" in p["field"]["metrics"] else "-"] for p in rows[:limit]])]
    todo = [w for w in v["works"] if w["state"] in ("", "done")]
    for n, w in enumerate(todo, 1):
        parts.append("\n".join([f"**{n}. {w['title']}** (اولویت {LEVELS[w['level']]}، مسئول: {w['who']}{'، انجام شده و منتظر آزمایش' if w['state'] == 'done' else ''})", *([w["evidence"]] if w["evidence"] else []), *([w["place"]] if w["place"] else []), "صفحه‌ها: " + "، ".join(f"`{p['label']}`" for p in w["pages"][:6]), *(f"- `{_row(r).replace('`', '')}`" for r in w["rows"][:6])]))
    away = [w["title"] for w in v["works"] if w["state"] == "waived"]
    return "\n\n".join(parts + ([f"کاربر گفته لازم نیست: {'، '.join(away)}."] if away else []))


# ---------- دور خودکار ----------

def due(project: dict, now: datetime | None = None) -> bool:
    """هفته‌ای یک بار فقط دادهٔ کاربران واقعی؛ تاریخچهٔ گوگل هم هفتگی تازه می‌شود. آزمایش صفحه خودکار نیست."""
    if project.get("sample") or project.get("no_domain") or not project["auto_fetch"] or not pagespeed.configured():
        return False
    state = load(project["slug"])
    return not state["tried"] or (now or datetime.now(timezone.utc)) - datetime.fromisoformat(state["tried"]) >= timedelta(days=1 if state["error"] else 7)
