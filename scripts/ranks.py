"""رتبهٔ کلمه‌های هدف: هر کلمه در گوگل کجاست، نسبت به قبل چه شده، کدام صفحه برایش رتبه گرفته و کار بعدی چیست.

فهرست کلمه‌ها خودکار از «پایش حضور در گوگل» سئو سیگنال می‌آید (سهمیه مصرف نمی‌کند) و کاربر هم می‌تواند از کیورد مپ یا دستی اضافه کند.
جایگاه از سرچ کنسول است، همان منبع بقیهٔ داشبورد: میانگین بالاترین نتیجهٔ سایت با وزن نمایش. سئو سیگنال جایگاه همهٔ صفحه‌های سایت را
با هم میانگین می‌گیرد و فقط از روز ساخت پایش داده دارد؛ برای همین عددش کمی فرق می‌کند و اینجا فقط فهرست کلمه‌هایش خوانده می‌شود.
"""
from __future__ import annotations

import json
import threading
from bisect import bisect_left
from datetime import date, datetime, timedelta, timezone
from statistics import median
from urllib.parse import urljoin

import actions
import fetch
import followup
import keywords as kw
import mcp_client
import nextstep
import normalize as nz
import review
import tracker
import workspace as ws

MAX_WORDS = 300
PER_ASK, REGEX = 50, 3500     # کلمه و نویسه در هر پرس‌وجو؛ سقف سرچ کنسول برای regex ۴۰۹۶ نویسه است
ROWS = 10000                  # ردیف «کلمه × روز» در هر پرس‌وجو؛ ۱۶ ماه تاریخچهٔ چند صد کلمه یک‌جا در حافظهٔ سرور کوچک جا نمی‌شود
HISTORY, WINDOW = review.GSC_HISTORY, 28
OVERLAP = 10                  # روز؛ عددهای چند روز اخیر سرچ کنسول هنوز عوض می‌شوند
WEEKS, SPARK = 52, 12
FEW, MANY = nextstep.FEW, 30  # نمایش: کمتر از FEW برای جایگاه کافی نیست، و از MANY به بعد نبودنش معنا دارد
SHIFT, SHARE = 1, 0.1         # تغییر جایگاه از یک پله و از ۱۰٪ جایگاه قبلی به بالا حساب می‌شود
LESS, MORE = 0.6, 1.7         # نسبت نمایش؛ بیرون از این بازه، میانگین جایگاه به‌تنهایی گمراه‌کننده است
SPLIT, BOTH = 25, 1.5         # درصد نمایش صفحهٔ دوم؛ و نسبتی که یعنی گوگل هر دو صفحه را هم‌زمان نشان می‌دهد
JUMP, ALONG = 0.25, 3         # تغییر شمار کلمه‌های صفحهٔ اول که باید در کلیک هم دیده شود: دست‌کم یک‌سومِ همان تغییر، یا ۲۵٪
BLANK, THIN = 0.1, 1 / 3      # هفته‌ای که نمایشش کمتر از این سهم هفتهٔ معمول است: داده ندارد؛ یا دارد ولی برای پیدا کردن تغییر ماندگار کم است
SIDE, TURN = 4, 0.15          # هفتهٔ دو طرف نقطهٔ چرخش، و سهمی از کلمه‌ها که جابه‌جایی‌شان گفتنی است
SUDDEN, DEEP = 0.6, 30        # سهمی از تغییر چهارهفته‌ای که اگر در همان یک هفته رخ داده باشد یعنی یک‌باره؛ و جایگاهی که پایین‌تر از آن فرقی ندارد
SUGGEST = 12
SLACK = 3                     # روز؛ داشبورد و رتبه‌ها جدا تازه می‌شوند و چند روز عقب‌تر بودن رتبه‌ها عیبی ندارد
EPOCH = date(2024, 1, 1)      # روزها در فایل عدد صحیح‌اند تا حجمش کم بماند
BANDS = ("سه نتیجهٔ اول", "بقیهٔ صفحهٔ اول", "صفحهٔ دوم", "پایین‌تر", "دیده نشد")
LIMITS = (nextstep.TOP, nextstep.FIRST, nextstep.SECOND)
SHIFTS = {"previous": 28, "quarter": 84, "half": 182, "year": 364}
MOVES = {"up": "بهتر", "down": "بدتر", "less": "نمایش کمتر، بدون افت جایگاه", "more": "نمایش بیشتر، جایگاه میانگین پایین‌تر", "same": "ثابت", "new": "تازه دیده شد", "lost": "تقریباً از نتیجه‌ها رفت", "few": "دادهٔ کم"}
BASELINES = {"previous": "۲۸ روز قبل", "quarter": "۳ ماه قبل", "half": "۶ ماه قبل", "year": "سال قبل", "start": "پیش از شروع کار"}
_lock = threading.RLock()
_known: dict[str, tuple] = {}  # تغییرهای ماندگار هر پروژه، تا وقتی فایل‌هایش عوض نشده


# ---------- فهرست کلمه‌ها ----------

def load(slug: str) -> dict:
    path = ws.project_dir(slug) / "ranks.json"
    return {"words": {}, "off": {}, "trackers": [], "skip": [], **(json.loads(path.read_text("utf-8")) if path.exists() else {})}


def _save(slug: str, store: dict) -> None:
    ws.write_text(ws.project_dir(slug) / "ranks.json", json.dumps(store, ensure_ascii=False, indent=1) + "\n")


def _data(slug: str) -> dict:
    path = ws.project_dir(slug) / "ranks-data.json"
    return {"at": "", "country": "", "span": [], "days": {}, "pages": {}, "error": "", **(json.loads(path.read_text("utf-8")) if path.exists() else {})}


def _real(slug: str) -> dict:
    project = ws.load_project(slug)
    if project.get("sample"):
        raise ws.WorkspaceError("پروژهٔ نمونه دادهٔ ساختگی دارد؛ فهرست کلمه‌هایش عوض نمی‌شود.")
    return project


def _page(project: dict, text) -> str:
    text = str(text or "").strip()
    return review.resolve(project, [], text).split("#")[0] if text else ""


def _aim(project: dict, text: str) -> str:
    """صفحهٔ هدفی که در سئو سیگنال نوشته شده؛ آدرس نادرست فهرست را متوقف نمی‌کند."""
    try:
        return _page(project, text)
    except ws.WorkspaceError:
        return ""


def _sync(slug: str, force: bool = False) -> str:
    """کلمه‌های پایش همین سایت را هم‌زمان می‌کند. اگر سئو سیگنال جواب ندهد، فهرست قبلی می‌ماند و متن خطا برمی‌گردد."""
    if not mcp_client.configured("seosignal"):
        return ""
    try:
        mine = tracker.suggest(slug, force)["mine"]
        skip = set(load(slug)["skip"])
        found = {p["id"]: tracker.words(p["id"]) for p in mine if p["id"] not in skip}
    except ws.WorkspaceError as exc:
        return f"کلمه‌های سئو سیگنال خوانده نشد: {exc}"
    project = ws.load_project(slug)
    with _lock:
        store = load(slug)
        seen: dict[str, dict] = {}
        for tid, words in found.items():
            for w in words:
                item = seen.setdefault(nz.query_key(w["keyword"]), {"keyword": w["keyword"], "from": [], "aim": ""})
                item["from"].append(tid)
                item["aim"] = item["aim"] or _aim(project, w["page"])
        for key, old in list(store["words"].items()):
            if key not in seen:
                if old["from"] and not mine:  # خود پایش در سئو سیگنال پاک شده؛ کلمه‌ها و تاریخچه‌شان اینجا می‌ماند
                    old["hand"] = True
                old["from"] = []
                if not old.get("hand"):
                    del store["words"][key]
        for key, new in seen.items():
            if key in store["words"]:
                store["words"][key].update(new)
            elif key not in store["off"] and len(store["words"]) < MAX_WORDS:
                store["words"][key] = new
        store["trackers"] = [{k: p[k] for k in ("id", "name", "keywords", "country")} for p in mine]
        _save(slug, store)
    return ""


def add(slug: str, given: dict) -> dict:
    """افزودن دستی، هر سطر «کلمه | صفحهٔ هدف»، یا از پیشنهادهای کیورد مپ."""
    project, added = _real(slug), 0
    lines = given["items"] if isinstance(given.get("items"), list) else [dict(zip(("keyword", "page"), line.split("|", 1))) for line in str(given.get("text") or "").splitlines()]
    with _lock:
        store = load(slug)
        for line in lines[:MAX_WORDS]:
            word = kw.tidy(line.get("keyword")) if isinstance(line, dict) else ""
            key = nz.query_key(word)
            if not key:
                continue
            page = _page(project, line.get("page"))
            if key not in store["words"]:
                if len(store["words"]) >= MAX_WORDS:
                    raise ws.WorkspaceError(f"سقف کلمه‌های هدف {MAX_WORDS} کلمه است. اول کلمه‌هایی را که دیگر مهم نیستند بردارید.")
                store["words"][key] = {"keyword": word, "from": [], "aim": ""}
                added += 1
            store["off"].pop(key, None)
            store["words"][key].update(hand=True, **({"page": page} if page else {}))
        _save(slug, store)
    return {"added": added}


def remove(slug: str, keys: list) -> dict:
    """کلمهٔ برداشته‌شده با هم‌زمانی بعدی سئو سیگنال برنمی‌گردد."""
    _real(slug)
    with _lock:
        store = load(slug)
        gone = {k: store["words"].pop(k) for k in map(str, keys) if k in store["words"]}
        store["off"].update({k: w["keyword"] for k, w in gone.items() if w["from"]})
        _save(slug, store)
    return {"removed": len(gone)}


def restore(slug: str) -> dict:
    with _lock:
        store = load(slug)
        store["off"] = {}
        _save(slug, store)
    return {"ok": True}


def change(slug: str, given: dict) -> dict:
    """صفحهٔ هدف یک کلمه؛ خالی یعنی همان که کیورد مپ یا سئو سیگنال می‌گوید."""
    project = _real(slug)
    with _lock:
        store = load(slug)
        word = store["words"].get(str(given.get("id") or ""))
        if not word:
            raise ws.WorkspaceError("این کلمه دیگر در فهرست نیست.")
        page = _page(project, given.get("page"))
        word.pop("page", None)
        if page:
            word["page"] = page
        _save(slug, store)
    return {"ok": True}


def follow(slug: str, tid: str, on: bool) -> dict:
    """یک پروژهٔ پایش را به فهرست وصل یا از آن جدا می‌کند. در سئو سیگنال چیزی عوض نمی‌شود."""
    _real(slug)
    with _lock:
        store = load(slug)
        store["skip"] = [t for t in store["skip"] if t != tid] + ([] if on else [tid])
        _save(slug, store)
    if error := _sync(slug):
        raise ws.WorkspaceError(error)
    return {"ok": True}


# ---------- خواندن از سرچ کنسول ----------

def _n(day: date | str) -> int:
    return ((date.fromisoformat(day) if isinstance(day, str) else day) - EPOCH).days


def _iso(n: int) -> str:
    return (EPOCH + timedelta(days=n)).isoformat()


# نام کشور به فارسی، آلمانی (بعد از «aus») و انگلیسی (بعد از «from»)؛ کد دیگر همان‌طور نوشته می‌شود
LANDS = {"irn": ("ایران", "dem Iran", "Iran"), "deu": ("آلمان", "Deutschland", "Germany"), "aut": ("اتریش", "Österreich", "Austria"), "che": ("سوئیس", "der Schweiz", "Switzerland"), "usa": ("آمریکا", "den USA", "the USA"),
         "gbr": ("بریتانیا", "Großbritannien", "the UK"), "tur": ("ترکیه", "der Türkei", "Turkey"), "are": ("امارات", "den VAE", "the UAE"), "can": ("کانادا", "Kanada", "Canada"), "afg": ("افغانستان", "Afghanistan", "Afghanistan")}


def lands(codes: str, lang: str = "fa") -> str:
    return {"fa": " و ", "de": " und ", "en": " and "}[lang].join(LANDS[c][("fa", "de", "en").index(lang)] if c in LANDS else c.upper() for c in codes.split(",") if c)


def only(slug: str, data: dict | None = None) -> str:
    """کشوری که فقط رتبه‌ها به آن محدودند. بقیهٔ بخش‌ها بدون فیلتر پروژه همهٔ کشورها را می‌شمارند، پس عدد یک عبارت در آن‌ها فرق دارد."""
    return "" if ws.load_project(slug)["country"] else (data or _data(slug))["country"]


def _country(project: dict, store: dict) -> str:
    """فیلتر کشور پروژه، وگرنه کشورهایی که در پایش سئو سیگنال انتخاب شده‌اند."""
    return project["country"] or ",".join(sorted({c for t in store["trackers"] if t["id"] not in store["skip"] for c in t["country"].split(",") if c}))


def _batches(words: dict[str, str], most: int = PER_ASK) -> list[dict[str, str]]:
    out, size = [{}], 0
    for key, word in words.items():
        text = followup._loose(word)
        if out[-1] and (len(out[-1]) >= most or size + len(text) >= REGEX):
            out.append({})
            size = 0
        out[-1][key] = text
        size += len(text) + 1
    return [b for b in out if b]


def _read(project: dict, words: dict[str, str], by: str, first: date, last: date) -> dict[str, dict]:
    """عدد هر کلمه به تفکیک روز یا صفحه. املاهای مختلف یک کلمه جمع می‌شوند، ولی لینک‌های # یک صفحه همان نمایش صفحه‌اند."""
    out: dict[str, dict] = {key: {} for key in words}
    for batch in _batches(words, min(PER_ASK, max(1, ROWS // ((last - first).days + 1))) if by == "date" else PER_ASK):
        folded: dict[tuple, list] = {}
        for r in followup._ask(project, ["query", by], first, last, query_regex=f"(?i)^({'|'.join(batch.values())})$", max_rows=100000):
            slot = folded.setdefault((r["query"], _n(r["date"]) if by == "date" else kw.canonical(nz.listing(r["page"]))), [0, 0, 0.0])
            slot[0] += r["clicks"]
            if r["impressions"] > slot[1]:
                slot[1:] = r["impressions"], r["position"]
        keys = {query: nz.query_key(query) for query, _ in folded}
        for (query, at), (clicks, views, place) in folded.items():
            if keys[query] in out:
                slot = out[keys[query]].setdefault(at, [0, 0, 0.0])
                slot[0] += clicks
                slot[1] += views
                slot[2] += views * place
    return {key: {at: [c, i, round(s / i, 1) if i else None] for at, (c, i, s) in found.items()} for key, found in out.items()}


def refresh(slug: str, force: bool = False, today: date | None = None) -> dict:
    """فهرست را هم‌زمان و عددها را تازه می‌کند. کلمهٔ تازه ۱۶ ماه تاریخچه می‌گیرد و بقیه فقط روزهای اخیر."""
    project = _real(slug)
    if not project["gsc"]:
        raise ws.WorkspaceError("رتبه‌ها از سرچ کنسول خوانده می‌شوند. اول سرچ کنسول را به این پروژه وصل کنید.")
    errors = [e for e in [_sync(slug, force)] if e]
    store, data = load(slug), _data(slug)
    country, words = _country(project, store), {k: w["keyword"] for k, w in store["words"].items()}
    last = (today or date.today()) - timedelta(days=fetch.GSC_LAG_DAYS)
    first = last - timedelta(days=HISTORY - 1)
    days = data["days"] if data["country"] == country and data["span"] and _n(data["span"][1]) > _n(first) else {}
    old, new = {k: w for k, w in words.items() if k in days}, {k: w for k, w in words.items() if k not in days}
    asked = {**project, "country": country}
    if words:
        try:
            since = max(first, date.fromisoformat(data["span"][1]) - timedelta(days=OVERLAP)) if old else first
            fresh = {**_read(asked, new, "date", first, last), **_read(asked, old, "date", min(since, last), last)}
            start = last - timedelta(days=WINDOW - 1)
            pages = {name: {"span": [a.isoformat(), b.isoformat()], "rows": _top(_read(asked, words, "page", a, b))} for name, a, b in
                     (("now", start, last), ("before", start - timedelta(days=WINDOW), start - timedelta(days=1)))}
        except ws.WorkspaceError as exc:
            errors.append(f"رتبهٔ کلمه‌ها: {exc}")
        else:
            kept = {k: [d for d in days.get(k, []) if _n(first) <= d[0] < _n(since)] if k in old else [] for k in words}
            data = {"country": country, "span": [first.isoformat(), last.isoformat()], "days": {k: kept[k] + [[n, *v] for n, v in sorted(fresh[k].items()) if v[1]] for k in words}, "pages": pages}
    data.update(at=datetime.now(timezone.utc).isoformat(timespec="seconds"), error=errors[0] if errors else "")
    with _lock:
        ws.write_text(ws.project_dir(slug) / "ranks-data.json", json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
    return {"words": len(words), "errors": errors}


def _top(found: dict[str, dict]) -> dict[str, list]:
    return {key: sorted(([url, *v] for url, v in pages.items() if v[1]), key=lambda p: (-p[1], -p[2]))[:5] for key, pages in found.items()}


def waiting(project: dict) -> bool:
    """پروژه‌ای که هنوز یک بار هم رتبه‌هایش گرفته نشده است."""
    return bool(project["gsc"] and project["auto_fetch"] and not project.get("sample") and (mcp_client.configured("seosignal") or load(project["slug"])["words"]) and not _data(project["slug"])["at"])


# ---------- محاسبه ----------

def band(position: float | None) -> int:
    return 4 if position is None else sum(position > limit for limit in LIMITS)


def _measure(days: list, span: list[str]) -> dict:
    a, b = _n(span[0]), _n(span[1])
    clicks = views = 0
    total = 0.0
    for _, c, i, p in days[bisect_left(days, [a]):bisect_left(days, [b + 1])]:
        clicks += c
        views += i
        total += i * (p or 0)
    return {"clicks": clicks, "impressions": views, "ctr": nz.ctr(clicks, views), "position": round(total / views, 1) if views else None}


def _move(now: dict, before: dict) -> tuple[str, float | None]:
    """چه شده است؛ عدد مثبت یعنی جایگاه بهتر.

    جایگاه سرچ کنسول میانگین دفعه‌هایی است که سایت نشان داده شده. وقتی نمایش نصف شود، میانگین می‌تواند بدون هیچ پیشرفتی بهتر شود (less)
    و وقتی سایت برای آدم‌های بیشتری نشان داده شود، بدون هیچ افتی بدتر (more). این دو را بهتر و بدتر حساب نمی‌کنیم.
    """
    a, b = now["impressions"], before["impressions"]
    if a < FEW or b < FEW:
        return "lost" if b >= MANY else "new" if a >= MANY else "few", None
    delta = round(before["position"] - now["position"], 1)
    real = abs(delta) >= max(SHIFT, before["position"] * SHARE)
    if real and delta < 0:
        return "more" if a > b * MORE and now["clicks"] >= before["clicks"] else "down", delta
    return "less" if a < b * LESS else "up" if real else "same", delta


def compare(slug: str, now: list[str], before: list[str], store: dict | None = None, data: dict | None = None) -> dict:
    """همهٔ کلمه‌ها در دو بازهٔ دلخواه. داشبورد، گزارش کارفرما و بسته‌ها از همین می‌خوانند."""
    store, data = store or load(slug), data or _data(slug)
    rows, span, pages = [], data["span"], data["pages"].get("now") or {"span": ["9999", ""], "rows": {}}
    covered = bool(span) and span[0] <= now[0] and _n(span[1]) >= _n(now[1]) - SLACK
    for key, word in store["words"].items():
        if not covered or key not in data["days"]:
            continue
        a, b = _measure(data["days"][key], now), _measure(data["days"][key], before)
        move, delta = _move(a, b)
        rows.append({"key": key, "keyword": word["keyword"], "now": a, "before": b, "move": move, "delta": delta, "band": band(a["position"]), "was": band(b["position"]),
                     "page": pages["rows"].get(key, [[""]])[0][0] if pages["rows"].get(key) and now[1] > pages["span"][0] else ""})
    rows.sort(key=lambda r: (-r["now"]["impressions"], -r["before"]["impressions"], r["keyword"]))
    quiet = _quiet(rows, data["days"], before)
    known = bool(rows) and span[0] <= before[0] and quiet != "before" and any(r["before"]["impressions"] for r in rows)
    if not known:  # بدون دورهٔ مقایسه، «تازه دیده شد» و «بهتر شد» معنا ندارد
        for r in rows:
            r.update(move="few", delta=None)
    count = lambda field: [sum(r[field] == i for r in rows) for i in range(len(BANDS))]
    clicks = {when: sum(r[when]["clicks"] for r in rows) for when in ("now", "before")}
    return {"rows": rows, "now": count("band"), "before": count("was") if known else None, "clicks": clicks if known else {**clicks, "before": None}, "moves": {m: sum(r["move"] == m for r in rows) for m in MOVES}, "spans": {"now": now, "before": before}, "quiet": quiet, "only": only(slug, data)}


def _quiet(rows: list[dict], days: dict, before: list[str]) -> str:
    """دوره‌ای که نمایش همهٔ کلمه‌ها با هم تقریباً صفر شده؛ قطعی اینترنت، سایت یا داده است، نه افت رتبهٔ تک‌تک کلمه‌ها."""
    a, b = (sum(r[when]["impressions"] for r in rows) for when in ("now", "before"))
    if b >= MANY and a < BLANK * b:
        return "now"
    start = date.fromisoformat(before[0])
    usual = sum(_measure(days[r["key"]], [(start - timedelta(days=3 * WINDOW)).isoformat(), (start - timedelta(days=1)).isoformat()])["impressions"] for r in rows) / 3
    return "before" if b < BLANK * a and b < BLANK * usual else ""


def first_page(counts: list[int] | None) -> int | None:
    return None if counts is None else counts[0] + counts[1]


def _along(words: tuple[float, float], clicks: tuple[int, int]) -> bool | None:
    """کلیک هم با شمار کلمه‌های صفحهٔ اول عوض شده است؟ None یعنی کلیک کمتر از آن است که حرفی داشته باشد."""
    (a, b), (c, d) = words, clicks
    if max(c, d) < MANY:
        return None
    return (d - c) / max(c, 1) * (1 if b > a else -1) >= min(JUMP, abs(b - a) / max(a, 1) / ALONG)


def _flat(table: dict) -> str:
    """کلمه‌های صفحهٔ اول خیلی بیشتر (up) یا کمتر (down) شده‌اند ولی کلیکشان نه؛ شاید شمارش گوگل عوض شده باشد و باید پیش از گزارش بررسی شود."""
    now, before, clicks = first_page(table["now"]), first_page(table["before"]), table["clicks"]
    if before is None or abs(now - before) < max(3, before * JUMP) or _along((before, now), (clicks["before"], clicks["now"])) is not False:
        return ""
    return "up" if now > before else "down"


def _fewer(rows: list[dict]) -> dict | None:
    """کلمه‌هایی که نمایششان خیلی کم شده ولی جایگاهشان نه. اگر کلیک هم کم شده، تقاضا کم شده؛ وگرنه گوگل نمایش‌های پایین نتیجه‌ها را دیگر نمی‌شمارد."""
    found = [r for r in rows if r["move"] == "less"]
    if len(found) < 3:
        return None
    clicks, views = ([sum(r[when][key] for r in found) for when in ("before", "now")] for key in ("clicks", "impressions"))
    asked = None if clicks[0] < MANY else (clicks[0] - clicks[1]) / clicks[0] >= (views[0] - views[1]) / views[0] / 2
    return {"words": len(found), "clicks": clicks, "demand": asked}


def _end(project: dict, data: dict) -> date:
    return date.fromisoformat(data["span"][1]) if data["span"] else followup._today(project) - timedelta(days=fetch.GSC_LAG_DAYS)


def _spans(project: dict, data: dict) -> dict[str, list[str]]:
    """دوره‌ای که تاریخچه پوشش نمی‌دهد پیشنهاد نمی‌شود."""
    end = _end(project, data)
    first = data["span"][0] if data["span"] else ""
    make = lambda last: [(last - timedelta(days=WINDOW - 1)).isoformat(), last.isoformat()]
    out = {name: make(end - timedelta(days=shift)) for name, shift in SHIFTS.items()}
    if project["work_started"] and (start := date.fromisoformat(project["work_started"])) <= end - timedelta(days=WINDOW - 1):
        out["start"] = make(start - timedelta(days=1))
    return {name: span for name, span in out.items() if name == "previous" or first <= span[0]}


def _weekly(data: dict, end: date, weeks: int = WEEKS) -> list[list[str]]:
    first = date.fromisoformat(data["span"][0]) if data["span"] else end
    out = [[(end - timedelta(days=7 * i + 6)).isoformat(), (end - timedelta(days=7 * i)).isoformat()] for i in range(weeks)]
    return [w for w in reversed(out) if w[0] >= first.isoformat()]


# ---------- کار بعدی ----------

def _shares(rows: list) -> list[dict]:
    whole = sum(r[2] for r in rows)
    return [{"url": url, "label": nz.display_url(url), "clicks": c, "impressions": i, "position": p, "share": round(i / whole * 100)} for url, c, i, p in rows]


def _gain(f: dict) -> int:
    """کلیکی که در ۲۸ روز می‌شود به دست آورد؛ همان برآوردی که «اقدام‌ها» دارد: نمایش فعلی با CTR معمول جایگاه بعدی."""
    now, spot = f["now"], f["now"]["position"]
    lost = f["before"]["clicks"] - now["clicks"] if f["move"] in ("down", "lost") else 0
    if now["impressions"] < FEW:
        return max(lost, round((f["volume"] or 0) * f["usual"](5)))
    goal = 5 if spot > nextstep.FIRST else 3 if spot > nextstep.TOP else max(1, round(spot))
    return max(0, lost, round(now["impressions"] * f["usual"](goal) - now["clicks"]))


def _step(f: dict) -> dict:
    """یک کار بعدی برای یک کلمه: اول گم‌شدن و صفحهٔ اشتباه، بعد افت، بعد فرصت رشد."""
    return _absent(f) if f["now"]["impressions"] < FEW else _ranked(f)


def _absent(f: dict) -> dict:
    """کلمه‌ای که در ۲۸ روز اخیر تقریباً نمایشی نداشته است."""
    say, path, now, cluster = nextstep._say, lambda url: nextstep._path(url, f), f["now"]["impressions"], f["cluster"]
    page = f["target"] or (f["pages"][0]["url"] if f["pages"] else "")
    if f["move"] == "lost":
        last = f" پیش‌تر {path(f['earlier'])} برایش دیده می‌شد." if f["earlier"] else ""
        return say("bad", "lost", "تقریباً از نتیجه‌ها بیرون رفته", f"در دورهٔ مقایسه {f['before']['impressions']} نمایش داشت و در ۲۸ روز اخیر {now}.{last} اول ببینید صفحه‌اش هنوز ایندکس است.", ["review", "drop"])
    if step := f["followed"]:  # صفحهٔ تازه‌منتشرشده؛ علت دیده نشدنش را «پیگیری» دقیق‌تر می‌داند
        return {**step, "code": "page", "page": actions._key(page), "level": "wait" if step["level"] == "wait" else "todo", "why": f"صفحه‌اش {path(page)} در «پیگیری» است. {step['why']}", "do": ["follow"]}
    if cluster and cluster["url_status"] != "موجود" and not f["target"]:
        return say("todo", "unbuilt", "صفحه‌اش هنوز ساخته نشده", f"کیورد مپ برای «{cluster['name']}» یک صفحهٔ تازه پیشنهاد داده است. تا آن صفحه نباشد، رتبه‌ای هم نیست.", ["brief"])
    if page:
        main = cluster and nz.query_key(cluster["primary"]) == f["key"]
        fix = f"Title، H1 و پاراگراف اول {path(page)} را با همین کلمه هماهنگ کنید" if main else f"در {path(page)} یک تیتر فرعی با جواب کوتاه برای همین کلمه بگذارید"
        return say("todo", "unseen", "هنوز دیده نمی‌شود", f"{now or 'بدون'} نمایش در ۲۸ روز. {fix} و به آن لینک داخلی بدهید.", ["review", "links"])
    if f["dropped"]:
        return say("todo", "dropped", "در کیورد مپ کنار گذاشته شده", "قرار نیست صفحه‌ای برایش ساخته شود. اگر دیگر مهم نیست، از رتبه‌ها هم بردارید؛ اگر مهم است، در کیورد مپ یا ساختار سایت برش گردانید.", ["unlist", "open_map"])
    return say("todo", "unmapped", "صفحه‌ای برایش مشخص نیست", "این کلمه در کیورد مپ نیست. به بانک کلمات اضافه‌اش کنید تا معلوم شود کدام صفحه باید برایش رتبه بگیرد.", ["map"])


def _ranked(f: dict) -> dict:
    say, path, spot = nextstep._say, lambda url: nextstep._path(url, f), nextstep._place
    now, before, move, target, pages, cluster = f["now"], f["before"], f["move"], f["target"], f["pages"], f["cluster"]
    main, place = pages[0] if pages else None, now["position"]
    build = bool(cluster) and cluster["url_status"] != "موجود" and not target
    note = f" نمایشش هم از {before['impressions']} به {now['impressions']} رسیده است." if move == "less" else ""
    if move == "more":
        note = f" نمایشش از {before['impressions']} به {now['impressions']} بیشتر شده است؛ برای همین میانگین جایگاه از {spot(before['position'])} به {spot(place)} رسیده و به‌تنهایی نشانهٔ افت نیست."
    if target and main and actions._key(main["url"]) != actions._key(target):
        own = next((p["share"] for p in pages if actions._key(p["url"]) == actions._key(target)), 0)
        if own < main["share"]:
            return say("todo", "wrong", "صفحهٔ دیگری برایش رتبه گرفته", f"صفحهٔ هدف {path(target)} است ولی {main['share']}٪ نمایش را {path(main['url'])} می‌گیرد. صفحهٔ هدف را تقویت کنید و از آن یکی به آن لینک بدهید؛ اگر همین صفحه مناسب‌تر است، آن را هدف کنید.", ["cannibal", "accept"])
    if move == "down":
        title = "از صفحهٔ اول خارج شد" if before["position"] <= nextstep.FIRST < place else "از سه نتیجهٔ اول پایین آمد" if before["position"] <= nextstep.TOP < place else "پایین‌تر رفته است"
        switched = f" صفحهٔ رتبه‌دار هم عوض شده است: پیش‌تر {path(f['earlier'])} بود و حالا {path(main['url'])}." if f["earlier"] and main and actions._key(f["earlier"]) != actions._key(main["url"]) else ""
        return say("bad" if before["position"] <= nextstep.FIRST else "todo", "down", title, f"از جایگاه {spot(before['position'])} به {spot(place)} رسیده است.{switched}", ["drop", "review"])
    rise = f"از جایگاه {spot(before['position'])} به {spot(place)} رسیده است" if move == "up" else f"جایگاه {spot(place)}"
    if place > nextstep.TOP and len(pages) > 1 and pages[1]["share"] >= SPLIT and pages[1]["impressions"] >= FEW and sum(p["impressions"] for p in pages) < now["impressions"] * BOTH:
        return say("todo", "split", "گوگل بین دو صفحه جابه‌جا می‌شود", f"{path(main['url'])} {main['share']}٪ و {path(pages[1]['url'])} {pages[1]['share']}٪ نمایش این کلمه را می‌گیرند. یکی را صفحهٔ اصلی کنید و از دیگری به آن لینک بدهید.{note}", ["cannibal", "links"])
    if place > nextstep.SECOND:
        if build or main and not target and not f["dropped"] and nz.short_page(main["url"], f["site"]) == "/":
            why = f"کیورد مپ برای «{cluster['name']}» یک صفحهٔ تازه پیشنهاد داده است." if build else "اگر این کلمه مهم است، برایش یک صفحهٔ جدا بسازید."
            return say("todo", "alone", "صفحهٔ مخصوص خودش را ندارد", f"{rise} و گوگل {path(main['url']) if main else 'صفحهٔ دیگری'} را نشان می‌دهد. {why}{note}", ["brief" if cluster else "map", "review"])
        return say("todo", "far", "از صفحهٔ اول دور است", f"{rise}. متن صفحه را با نتیجه‌های بالاتر مقایسه و کامل کنید و به آن لینک داخلی بدهید.{note}", ["review", "links", "reportage"])
    if place > nextstep.FIRST:
        return say("todo", "near", "نزدیک صفحهٔ اول است", f"{rise}، با {now['impressions']} نمایش. لینک داخلی بدهید و جواب این کلمه را در متن کامل‌تر کنید؛ اگر رقابت سنگین است، رپورتاژ کمک می‌کند.{note}", ["links", "review", "reportage"])
    usual = f["usual"](max(1, round(place))) * 100
    if now["impressions"] >= nextstep.CTR_MIN and now["ctr"] < usual * nextstep.CTR_SHARE:
        return say("todo", "ctr", "دیده می‌شود ولی کم کلیک می‌گیرد", f"جایگاه {spot(place)} با {now['impressions']} نمایش و CTR {now['ctr']}٪؛ معمول این جایگاه حدود {spot(usual)}٪ است. Title و Meta را ببینید. اگر نتیجه‌های گوگل نیت دیگری دارند، این کلمه شاید هدف خوبی نباشد.{note}", ["title", "review"])
    where = "در سه نتیجهٔ اول است" if place <= nextstep.TOP else "در صفحهٔ اول است"
    if move == "less":
        return say("wait", "demand", f"{where}؛ نمایشش کم شده", f"جایگاه {spot(place)}، ولی نمایش از {before['impressions']} به {now['impressions']} رسیده است. وقتی جایگاه نیفتاده، علت معمولاً فصل یا تقاضاست؛ با «سال قبل» مقایسه کنید.", ["year", "review"])
    if place <= nextstep.TOP:
        return say("good", "top", where, f"{rise}. فعلاً فقط زیر نظر بماند.", [])
    title = "به صفحهٔ اول رسید" if move == "up" and before["position"] > nextstep.FIRST else where
    if f["gain"] < actions.MIN_GAIN:
        return say("good", "first", title, f"{rise}. برای سه نتیجهٔ اول، لینک داخلی بدهید.", ["links"])
    return say("todo", "climb", f"{title}؛ سه نتیجهٔ اول نزدیک است", f"{rise}، با {now['impressions']} نمایش. بیشتر کلیک‌ها به سه نتیجهٔ اول می‌رسد: لینک داخلی بدهید و متن را با همان سه نتیجه مقایسه کنید.{note}", ["links", "review"])


def _works(slug: str, live: dict) -> dict[str, list[tuple[str, str]]]:
    """کارهای ثبت‌شده روی هر صفحه، تازه‌ترین آخر: اقدام انجام‌شده و انتشار متن."""
    out: dict[str, list] = {}
    for key, act in actions.load(slug).items():
        if act.get("status") == "done" and act.get("done_at"):
            out.setdefault(key, []).append((act["done_at"], act.get("note") or "کاری ثبت شد"))
    for key, page in live.items():
        if page.get("version") and page.get("about", "") == "":
            out.setdefault(key, []).append((page["version"], "نسخهٔ تازهٔ متن منتشر شد" if page["version"] > (page["since"] or "") else "انتشار صفحه"))
    return {key: sorted(set(items)) for key, items in out.items()}


class _Context:
    """چیزهایی که برای همهٔ کلمه‌ها یک بار خوانده می‌شود."""

    def __init__(self, slug: str, baseline: str = "previous"):
        self.slug, self.project = slug, ws.load_project(slug)
        self.store, self.data = load(slug), _data(slug)
        self.spans = _spans(self.project, self.data)
        self.baseline = baseline if baseline in self.spans else "previous"
        self.end, self.today = _end(self.project, self.data), followup._today(self.project)
        self.now = [(self.end - timedelta(days=WINDOW - 1)).isoformat(), self.end.isoformat()]
        self.table = compare(slug, self.now, self.spans[self.baseline], self.store, self.data)
        found = kw.build(self.project, kw.load(slug))
        self.map = found["clusters"]
        self.clusters = {k["key"]: (c, k["volume"]) for c in self.map for k in c["keywords"]}
        self.dropped = {k["key"] for k in found["junk"]} | {k["key"] for c in self.map if c["skip"] for k in c["keywords"]}  # کاربر کنارش گذاشته و صفحه نمی‌گیرد
        self.live, self.fresh, self.steps = followup.tracked(slug), {}, None
        for page in self.live.values():  # صفحهٔ منتشرشدهٔ هر عبارت و خوشه، حتی اگر کیورد مپ هنوز آن را نشناسد
            for name in (nz.query_key(page["primary"] or ""), page.get("cluster")):
                self.fresh.setdefault(name, page["url"])
        self.works = _works(slug, self.live)
        brands = [nz.query_key(b) for b in self.project["brand_terms"] if b]
        self.usual = actions._ctr_at(nz.build_dashboard(slug)["query_page"], brands)

    def pages(self, key: str, when: str = "now") -> list[dict]:
        return _shares((self.data["pages"].get(when) or {}).get("rows", {}).get(key, []))

    def target(self, key: str, word: dict, cluster: dict | None) -> str:
        """صفحه‌ای که باید رتبه بگیرد: نوشتهٔ کاربر، سئو سیگنال، صفحهٔ منتشرشده، بعد کیورد مپ تأییدشده. پیشنهاد تأییدنشده معیار نیست."""
        settled = cluster and cluster["status"] != "پیشنهادی" and cluster["url_status"] == "موجود"
        return word.get("page") or word["aim"] or self.fresh.get(key) or cluster and self.fresh.get(cluster["id"]) or (urljoin(kw.home_url(self.project), cluster["target_url"]) if settled else "")

    def followed(self, url: str) -> dict | None:
        """کار بعدی همین صفحه در «پیگیری»؛ فقط وقتی لازم شد حساب می‌شود."""
        key = actions._key(url) if url else ""
        if key not in self.live:
            return None
        if self.steps is None:
            self.steps = {r["key"]: r["step"] for r in followup.view(self.slug)["rows"]}
        step = self.steps.get(key)
        return step if step and step["level"] != "good" else None

    def card(self, row: dict) -> dict:
        key, word = row["key"], self.store["words"][row["key"]]
        (cluster, volume), pages, earlier = self.clusters.get(key, (None, None)), self.pages(key), self.pages(key, "before")
        cluster = None if key in self.dropped else cluster
        target = self.target(key, word, cluster)
        done = [w for url in dict.fromkeys(filter(None, [pages[0]["url"] if pages else "", target])) for w in self.works.get(actions._key(url), [])]
        last = max(done, default=None)
        acted = {"date": last[0], "note": last[1], "age": (self.today - date.fromisoformat(last[0])).days} if last else None
        facts = {**row, "site": self.project["site_url"], "target": target, "pages": pages, "earlier": earlier[0]["url"] if earlier and self.baseline == "previous" else "", "cluster": cluster, "dropped": key in self.dropped, "volume": volume, "usual": self.usual, "today": self.today, "acted": acted, "indexed": True,
                 "followed": self.followed(target) if row["now"]["impressions"] < FEW else None}
        facts["gain"] = _gain(facts)
        if self.table["quiet"] == "now" and row["now"]["impressions"] < FEW:
            step = nextstep._say("wait", "blackout", "فعلاً داده‌ای نیست", "در ۲۸ روز اخیر نمایش همهٔ کلمه‌ها با هم تقریباً صفر شده است؛ مشکل از این کلمه نیست.", [])
        else:
            step = _step(facts)
            step = step if step["code"] == "page" else nextstep._cooled(facts, step)
        page = pages[0] if pages else earlier[0] if earlier else None
        return {**row, "page": page and {k: page[k] for k in ("url", "label", "share")}, "pages": len(pages), "target": target, "home": target or (page or {}).get("url", ""), "step": step, "gain": facts["gain"], "volume": volume,
                "cluster": cluster and {k: cluster[k] for k in ("id", "name", "section", "url_status")}, "from": word["from"], "hand": bool(word.get("hand"))}


ORDER = {"bad": 0, "todo": 0, "wait": 1, "good": 2}  # بین کارها، کلیک در دسترس مهم‌تر از نوع مشکل است


def view(slug: str, baseline: str = "", peers: list[dict] = ()) -> dict:
    """peers پروژه‌های دیگری است که همین کاربر می‌بیند؛ تغییری که همان روز آنجا هم رخ داده، از این سایت نیست."""
    c = _Context(slug, baseline)
    rows = [c.card(r) for r in c.table["rows"]]
    rows.sort(key=lambda r: (ORDER[r["step"]["level"]], -r["gain"], r["step"]["level"] != "bad", -max(r["now"]["impressions"], r["before"]["impressions"])))
    chart, lines = _chart(c.store, c.data, c.end)
    return {"rows": [{**r, "trend": lines[r["key"]][-SPARK:]} for r in rows], "turns": _shared(c.project, peers), "bands": BANDS, "now": c.table["now"], "before": c.table["before"], "moves": c.table["moves"], "clicks": c.table["clicks"], "flat": _flat(c.table), "fewer": _fewer(c.table["rows"]), "quiet": c.table["quiet"], "spans": c.table["spans"], "baseline": c.baseline, "baselines": {k: BASELINES[k] for k in c.spans}, "weeks": chart,
            "counts": {level: sum(r["step"]["level"] == level for r in rows) for level in nextstep.LEVELS}, "today": c.today.isoformat(), "at": c.data["at"], "error": c.data["error"], "land": lands(c.data["country"]), "only": bool(c.table["only"]), "started": c.project["work_started"],
            "trackers": [{**t, "on": t["id"] not in c.store["skip"]} for t in c.store["trackers"]], "off": len(c.store["off"]), "waiting": len(c.store["words"]) - len(rows), "suggest": _suggest(c), "signal": mcp_client.configured("seosignal"),
            "gsc": c.project["gsc"], "sample": bool(c.project.get("sample")), "auto": bool(c.project["auto_fetch"])}


def _chart(store: dict, data: dict, end: date) -> tuple[list[dict], dict[str, list]]:
    """شمار کلمه‌ها در هر جایگاه و کلیک همه با هم، هفته به هفته، و جایگاه هفتگی هر کلمه. هفتهٔ بی‌داده جدا علامت می‌خورد تا افت رتبه دیده نشود."""
    weeks = _weekly(data, end)
    every = {key: [_measure(days, w) for w in weeks] for key, days in data["days"].items() if key in store["words"]}
    views = [sum(line[i]["impressions"] for line in every.values()) for i in range(len(weeks))]
    usual = median([v for v in views if v] or [0])
    blank = [v <= usual * BLANK for v in views]
    chart = []
    for i, week in enumerate(weeks):
        spots = [band(line[i]["position"]) for line in every.values()]
        chart.append({"date": week[0], "counts": [spots.count(b) for b in range(4)], "clicks": sum(line[i]["clicks"] for line in every.values()), "blank": blank[i], "thin": views[i] <= usual * THIN})
    while chart and chart[0]["blank"]:
        chart.pop(0)
    return chart, {key: [None if blank[i] else week["position"] for i, week in enumerate(line)] for key, line in every.items()}


def _turn(chart: list[dict], against: dict | None = None) -> dict | None:
    """هفته‌ای که از آنجا به بعد، شمار کلمه‌های صفحهٔ اول بیشترین تغییر ماندگار را داشته است؛ با against، تغییری در جهت عکس آن که دست‌کم نصفش باشد."""
    around = lambda i: (chart[i - SIDE:i], chart[i:i + SIDE])
    first = lambda i: [sum(first_page(week["counts"]) for week in side) / SIDE for side in around(i)]
    change, at = 0, None
    for i in range(SIDE, len(chart) - SIDE + 1):
        if any(week["thin"] for side in around(i) for week in side):  # چند روز قطعی اینترنت، شمار کلمه‌ها را بی‌دلیل کم و زیاد می‌کند
            continue
        a, b = first(i)
        if abs(b - a) > abs(change) and not (against and (b - a) * against["change"] >= 0):
            change, at = b - a, i
    if at is None or abs(change) < max(3, max(sum(week["counts"]) for week in chart) * TURN, abs(against["change"]) / 2 if against else 0):
        return None
    words, clicks = first(at), [sum(week["clicks"] for week in side) for side in around(at)]
    return {"date": chart[at]["date"], "before": round(words[0]), "after": round(words[1]), "change": change, "clicks": [round(n / SIDE) for n in clicks], "along": _along(words, clicks)}


def _shift(lines: list[list], day: date, width: int) -> float:
    """جایگاه کلمه‌ها در این تعداد روز از این روز به بعد، روی هم چند پله بهتر از همین تعداد روز پیش از آن بوده است."""
    make = lambda first: [first.isoformat(), (first + timedelta(days=width - 1)).isoformat()]
    pairs = ([_measure(days, span)["position"] for span in (make(day - timedelta(days=width)), make(day))] for days in lines)
    return sum(min(a, DEEP) - min(b, DEEP) for a, b in pairs if a is not None and b is not None)


def _day(lines: list[list], turn: dict) -> str:
    """روز تغییر، اگر یک‌باره بوده است؛ تغییر کم‌کم روز مشخصی ندارد."""
    sign, start = 1 if turn["change"] > 0 else -1, date.fromisoformat(turn["date"])
    day = max((start + timedelta(days=i) for i in range(-6, 8)), key=lambda d: sign * _shift(lines, d, 7))
    whole = sign * _shift(lines, day, 7 * SIDE)
    return day.isoformat() if whole > 0 and sign * _shift(lines, day, 7) >= SUDDEN * whole else ""


def turning(slug: str) -> list[dict]:
    """بزرگ‌ترین تغییر ماندگار شمار کلمه‌های صفحهٔ اول و بزرگ‌ترین تغییر در جهت عکسش، قدیمی‌تر اول. تا فایل‌ها عوض نشده‌اند دوباره حساب نمی‌شود."""
    files = [ws.project_dir(slug) / name for name in ("ranks.json", "ranks-data.json")]
    stamp = [(f.stat().st_mtime_ns, f.stat().st_size) for f in files if f.exists()]
    if _known.get(slug, (None,))[0] != stamp:
        store, data = load(slug), _data(slug)
        chart = _chart(store, data, date.fromisoformat(data["span"][1]))[0] if data["span"] else []
        most = _turn(chart)
        found = sorted(filter(None, (most, most and _turn(chart, most))), key=lambda t: t["date"])
        lines = [days for key, days in data["days"].items() if key in store["words"]]
        _known[slug] = (stamp, [{**t, "day": _day(lines, t)} for t in found])
    return [dict(t) for t in _known[slug][1]]


def _shared(project: dict, peers: list[dict]) -> list[dict]:
    """هر تغییر ماندگار و برداشت از آن: google (همان روز در سایت‌های دیگر هم)، count (کلیک همراهش عوض نشده) یا check (باید در همین سایت دنبالش گشت)."""
    turns, site, others = turning(project["slug"]), tracker.host(project["site_url"]), {}
    for peer in peers if any(t["day"] for t in turns) else ():
        if tracker.host(peer["site_url"]) != site:
            others.setdefault(tracker.host(peer["site_url"]), []).extend(t for t in turning(peer["slug"]) if t["day"])
    near = lambda a, b: a["change"] * b["change"] > 0 and abs((date.fromisoformat(a["day"]) - date.fromisoformat(b["day"])).days) <= 1
    for turn in turns:
        turn["same"] = [host for host, found in others.items() if turn["day"] and any(near(turn, t) for t in found)]
        turn["reading"] = "google" if turn["same"] else "count" if turn["along"] is False else "check"
    return turns


def _suggest(c: _Context) -> list[dict]:
    """عبارت اصلی خوشه‌هایی که هیچ عبارتشان زیر نظر نیست؛ پرنمایش‌ترین اول."""
    out = []
    for item in sorted(c.map, key=lambda i: (-i["priority"], -i["impressions"], -(i["volume"] or 0))):
        if item["bucket"] == "brand" or item["skip"] or not (item["impressions"] or item["volume"]) or any(k["key"] in c.store["words"] or k["key"] in c.store["off"] for k in item["keywords"]):
            continue
        out.append({"keyword": item["primary"], "impressions": item["impressions"], "volume": item["volume"], "position": item["position"]})
    return out[:SUGGEST]


def detail(slug: str, key: str, baseline: str = "") -> dict:
    """یک کلمه: مسیر هفتگی، صفحه‌هایی که برایش دیده می‌شوند و کارهایی که روی آن‌ها انجام شده است."""
    c = _Context(slug, baseline)
    row = next((r for r in c.table["rows"] if r["key"] == key), None)
    if not row:
        raise ws.WorkspaceError("این کلمه دیگر در فهرست نیست.")
    card, days = c.card(row), c.data["days"][key]
    weeks = [{"date": w[0], **_measure(days, w)} for w in _weekly(c.data, c.end)]
    while weeks and not weeks[0]["impressions"]:
        weeks.pop(0)
    now, before = c.pages(key), c.pages(key, "before")
    urls = dict.fromkeys([p["url"] for p in (*now, *before)] + ([card["target"]] if card["target"] else []))
    marks = sorted({(at, f"{text}، {nz.short_page(url, c.project['site_url'])}") for url in urls for at, text in c.works.get(actions._key(url), [])})
    if c.project["work_started"]:
        marks = sorted([*marks, (c.project["work_started"], "شروع کار سئو")])
    old = {p["url"]: p for p in before}
    pages = [{**p, "before": old.get(p["url"])} for p in now] + [{"url": p["url"], "label": p["label"], "clicks": 0, "impressions": 0, "position": None, "share": 0, "before": p} for p in before if p["url"] not in {n["url"] for n in now}]
    known = [w for w in weeks if w["impressions"] >= FEW]
    return {**card, "weeks": weeks, "marks": [{"date": at, "text": text} for at, text in marks if weeks and at >= weeks[0]["date"]], "found": pages, "turns": [t for t in turning(slug) if t["day"] and weeks and t["day"] >= weeks[0]["date"]], "best": min(known, key=lambda w: w["position"], default=None), "own": c.store["words"][key].get("page", "")}


# ---------- خلاصه برای بخش‌های دیگر ----------

def _recent(slug: str) -> dict | None:
    """همهٔ کلمه‌ها در ۲۸ روز اخیر و ۲۸ روز پیش از آن."""
    store, data = load(slug), _data(slug)
    if not store["words"] or not data["span"]:
        return None
    end = date.fromisoformat(data["span"][1])
    now, before = ([(end - timedelta(days=shift + WINDOW - 1)).isoformat(), (end - timedelta(days=shift)).isoformat()] for shift in (0, WINDOW))
    return compare(slug, now, before, store, data)


def digest(slug: str, now: list[str] | None = None, before: list[str] | None = None, limit: int = 5) -> dict:
    """برای داشبورد: پراکندگی و مهم‌ترین تغییرها در همان دو دوره‌ای که بالای داشبورد انتخاب شده است."""
    store, data = load(slug), _data(slug)
    out = {"words": len(store["words"]), "ready": 0}
    if not store["words"] or not now or not before:
        return out
    table = compare(slug, now, before, store, data)
    slim = lambda r: {k: r[k] for k in ("key", "keyword", "now", "before", "delta", "move")}
    # جابه‌جایی کلمهٔ کم‌جست‌وجو جلوی کلمهٔ مهم نمی‌افتد
    weight = lambda r: -abs(r["delta"] or FEW) * max(r["now"]["impressions"], r["before"]["impressions"]) ** 0.5
    pick = lambda *moves: [slim(r) for r in sorted((r for r in table["rows"] if r["move"] in moves), key=weight)[:limit]]
    return {**out, "ready": len(table["rows"]), "bands": BANDS, **{k: table[k] for k in ("now", "before", "moves", "clicks", "quiet", "spans")}, "flat": _flat(table), "fewer": _fewer(table["rows"]), "only": lands(table["only"]), "up": pick("up", "new"), "down": pick("down", "lost")}


def alerts(slug: str) -> list[dict]:
    """کلمهٔ هدفی که از صفحهٔ اول بیرون رفته یا گم شده؛ تغییر کم‌نمایش هشدار نمی‌گیرد."""
    table = _recent(slug)
    if not table:
        return []
    if table["quiet"] == "now":
        return [{"level": "bad", "text": "نمایش همهٔ کلمه‌های هدف با هم تقریباً صفر شده است؛ اول سایت، ایندکس و خود سرچ کنسول را بررسی کنید"}]
    rows = [r for r in table["rows"] if r["was"] < 2 and r["before"]["impressions"] >= MANY and (r["move"] == "lost" or r["move"] == "down" and r["band"] > 1)]
    if not rows:
        return []
    spot = lambda r: f"«{r['keyword']}»" + (f" ({nextstep._place(r['before']['position'])} به {nextstep._place(r['now']['position'])})" if r["move"] == "down" else "")
    more = f" و {len(rows) - 3} کلمهٔ دیگر" if len(rows) > 3 else ""
    doubt = "؛ ولی کلیک کلمه‌ها به این اندازه کم نشده و شاید فقط شمارش گوگل عوض شده باشد" if _flat(table) == "down" else ""
    return [{"level": "bad", "text": f"{len(rows)} کلمهٔ هدف از صفحهٔ اول بیرون رفت: {'، '.join(map(spot, rows[:3]))}{more}{doubt}"}]


def headline(slug: str) -> dict | None:
    """یک خط برای «همهٔ پروژه‌ها»: چند کلمهٔ هدف در صفحهٔ اول است."""
    table = _recent(slug)
    return table and {"words": len(table["rows"]), "first": first_page(table["now"]), "before": first_page(table["before"])}


def brief(slug: str, limit: int = 15) -> dict | None:
    """برای مدل: وضعیت کلی و کلمه‌هایی که کار لازم دارند."""
    found = view(slug)
    if not found["rows"]:
        return None
    site = ws.load_project(slug)["site_url"]
    rows = [r for r in found["rows"] if r["step"]["level"] in ("bad", "todo")][:limit]
    return {"total": len(found["rows"]), "on_first_page": first_page(found["now"]), "on_first_page_28_days_earlier": first_page(found["before"]), "clicks": found["clicks"]["now"], "clicks_28_days_earlier": found["clicks"]["before"], "span": found["spans"]["now"], "searches_from": lands(_data(slug)["country"], "en") or "all countries",
            "lasting_changes": [{"from": t["day"] or t["date"], "sudden": bool(t["day"]), "first_page_words": [t["before"], t["after"]], "weekly_clicks": t["clicks"], "clicks_moved_too": t["along"]} for t in turning(slug)],
            "needing_work": [{"keyword": r["keyword"], "position": r["now"]["position"], "position_28_days_earlier": r["before"]["position"], "impressions": r["now"]["impressions"], "clicks_within_reach": r["gain"],
                              "ranking_page": nz.short_page(r["page"]["url"], site) if r["page"] else "", "next": r["step"]["title"], "why": followup.plain(r["step"]["why"])} for r in rows]}
