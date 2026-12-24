"""تقویم محتوا: دو مسیر کنار هم، صفحه‌های فروش (دسته، خدمت، محصول) و بلاگ. تاریخ‌ها از موج ساخت، اولویت و سرعت تیم درمی‌آید.

خروجی یک فایل Excel با دو برگه است که Google Sheets مستقیم بازش می‌کند؛ بدون کتابخانهٔ بیرونی.
"""
from __future__ import annotations

import io
import re
import threading
import zipfile
from datetime import date, timedelta
from html import escape

import content
import focus
import keywords as kw
import normalize as nz
import structure
import workspace as ws

MAX_PACE = 20
MAX_WAITING = 300
TRACKS = {"pages": "دسته و خدمات", "blog": "بلاگ"}
REASON = {"info": "جست‌وجوگر دنبال جواب و راهنمایی است", "best": "جست‌وجوگر گزینه‌ها را مقایسه می‌کند", "deal": "جست‌وجوگر می‌خواهد ببیند و بخرد", "local": "جست‌وجوگر همین را در یک شهر می‌خواهد"}
_lock = threading.RLock()


def _day(text) -> str:
    try:
        return date.fromisoformat(str(text)).isoformat() if text else ""
    except ValueError:
        raise ws.WorkspaceError("تاریخ معتبر نیست.") from None


def change(slug: str, given: dict) -> dict:
    """شروع، سرعت و طول کل برنامه؛ یا تاریخ یک صفحه (خالی یعنی ترتیب خودکار)؛ یا آوردن و بردن صفحه‌ها بین برنامه و فهرست انتظار."""
    with _lock:
        data, before = focus.load(slug), {}
        if "planned" in given:
            before = {b["id"]: b for b in _rows(slug) if b["planned"]}
            for cid in map(str, (given.get("ids") or [given.get("id")])[:MAX_WAITING]):
                data["pick"][cid] = bool(given["planned"])
                if not given["planned"]:
                    data["dates"].pop(cid, None)
        elif given.get("id"):
            data["dates"].pop(str(given["id"]), None)
            if given.get("date"):
                data["dates"][str(given["id"])] = _day(given["date"])
        else:
            data["start"] = _day(given.get("start")) or data["start"] or _next(ws.load_project(slug)).isoformat()
            for track in focus.PACE:
                if given.get(track) not in (None, ""):
                    data["pace"][track] = min(max(int(re.sub(r"\D", "", str(given[track]).translate(nz.CHARS)) or 0), 0), MAX_PACE)
            if str(given.get("weeks") or "").isdigit() and int(given["weeks"]) in focus.LENGTHS:
                data["weeks"] = int(given["weeks"])
        focus.save(slug, data)
        if not before:
            return {"ok": True}
        after, mine = {b["id"] for b in _rows(slug) if b["planned"]}, set(map(str, given.get("ids") or [given.get("id")]))
        # ظرفیت ثابت است: با آوردن یک صفحه شاید صفحهٔ دیگری به انتظار برود، و کاربر باید بداند کدام
        return {"ok": True, "left": [b["name"] for cid, b in before.items() if cid not in after and cid not in mine]}


def _rows(slug: str) -> list[dict]:
    import intake
    return intake.briefs(slug)


# ---------- تاریخ ----------

def _workdays(project: dict) -> tuple:
    """روزهای کاری هفته: شنبه تا چهارشنبه برای بازار فارسی، دوشنبه تا جمعه برای بقیه (دوشنبه = ۰)."""
    return (5, 6, 0, 1, 2) if project["language"] == "fa" else (0, 1, 2, 3, 4)


def _next(project: dict, day: date | None = None) -> date:
    day = day or date.today() + timedelta(days=1)
    while day.weekday() not in _workdays(project):
        day += timedelta(days=1)
    return day


def _slots(project: dict, start: date, pace: int):
    """روزهای انتشار: با سرعت n در هفته، پخش در روزهای کاری."""
    days = _workdays(project)
    week = start - timedelta(days=days.index(start.weekday()) if start.weekday() in days else 0)
    offsets = sorted((d - days[0]) % 7 for d in days)
    while pace:
        for i in range(pace):
            day = week + timedelta(days=offsets[i * 5 // pace])
            if day >= start:
                yield day.isoformat()
        week += timedelta(days=7)


def jalali(iso: str) -> str:
    """تاریخ شمسی برای تقویمی که به کارفرما یا نویسنده داده می‌شود."""
    y, m, d = map(int, iso.split("-"))
    before = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    gy = y + 1 if m > 2 else y
    days = 355666 + 365 * y + (gy + 3) // 4 - (gy + 99) // 100 + (gy + 399) // 400 + d + before[m - 1]
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    jm, jd = (1 + days // 31, 1 + days % 31) if days < 186 else (7 + (days - 186) // 30, 1 + (days - 186) % 30)
    return f"{jy}/{jm:02d}/{jd:02d}"


# ---------- تقویم ----------

def _plan(slug: str) -> dict:
    project, data = ws.load_project(slug), focus.load(slug)
    found = {c["id"]: c for c in kw.view(slug)["clusters"]}
    live = [c for c in found.values() if c["bucket"] != "brand" and not c["skip"]]
    heads = structure._heads(project, live)
    for each in sorted(live, key=lambda c: -(c["volume"] or 0)):  # موضوعی که صفحهٔ مادر ندارد: پرجست‌وجوترین صفحهٔ فروش همان موضوع
        if each["section"] in structure.MONEY:
            heads.setdefault(each["topic"], each)
    start = _next(project, date.fromisoformat(data["start"])) if data["start"] else _next(project)
    tracks: dict[str, list] = {"pages": [], "blog": []}
    waiting: dict[str, list] = {"pages": [], "blog": []}
    for row in content.queue(slug):
        cluster = found[row["id"]]
        money = heads.get(cluster["topic"]) if row["blog"] else None
        (tracks if row["planned"] else waiting)[focus.track(row)].append({
            **{k: row[k] for k in ("id", "name", "section", "work_type", "wave", "volume", "priority", "status", "state", "state_title", "ready", "site", "content", "reach", "position", "client")}, "title": cluster["plan"].get("title") or row["name"],
            "url": nz.display_url(row["target_url"]), "primary": cluster["primary"], "others": [k["keyword"] for k in cluster["keywords"] if k["keyword"] != cluster["primary"]][:12], "intent": cluster["intent"],
            "reason": REASON.get(cluster["bucket"], ""), "supports": {"name": money["name"], "url": nz.display_url(money["target_url"])} if money else None})
    for name, rows in tracks.items():
        slots = _slots(project, start, data["pace"][name])
        for row in rows:
            fixed = data["dates"].get(row["id"])
            done = row["state"] in ("live", "scheduled") and row["site"]
            row["fixed"] = bool(fixed)
            row["date"] = (row["site"]["at"] or "")[:10] if done and row["state"] == "live" else fixed or ("" if row["state"] == "live" else next(slots, ""))
        rows.sort(key=lambda r: (r["date"] or "9999", r["wave"] or 9))
    end = start + timedelta(days=7 * data["weeks"] - 1)
    return {"tracks": tracks, "waiting": waiting, "start": start.isoformat(), "end": end.isoformat(), "saved": bool(data["start"]), "pace": data["pace"], "weeks": data["weeks"], "language": project["language"]}


def date_of(slug: str, cid: str) -> str:
    return next((r["date"] for rows in _plan(slug)["tracks"].values() for r in rows if r["id"] == cid), "")


def _sheets(plan: dict) -> list[dict]:
    """همان ستون‌ها برای Excel، گوگل شیت و بستهٔ مدل."""
    persian, out = plan["language"] == "fa", []
    for name, title in TRACKS.items():
        head = ["تاریخ انتشار", *(["تاریخ شمسی"] if persian else []), "موضوع" if name == "blog" else "صفحه", "نوع صفحه", "عبارت اصلی", "عبارت‌های فرعی", "حجم ماهانه", "نیت", "آدرس", "نوع کار", *(["پشتیبان کدام صفحه"] if name == "blog" else []), "موج", "وضعیت", "لینک منتشرشده"]
        rows = [[r["date"], *([jalali(r["date"]) if r["date"] else ""] if persian else []), r["title"], r["section"], r["primary"], "، ".join(r["others"]), r["volume"], r["intent"], r["url"], r["work_type"],
                 *([r["supports"]["name"] if r["supports"] else ""] if name == "blog" else []), r["wave"], r["state_title"], (r["site"] or {}).get("url", "") if r["state"] == "live" and str((r["site"] or {}).get("url", "")).startswith("http") else ""] for r in plan["tracks"][name]]
        out.append({"id": name, "title": title, "head": head, "rows": rows})
    return out


def view(slug: str) -> dict:
    plan = _plan(slug)
    more = {name: max(0, len(rows) - MAX_WAITING) for name, rows in plan["waiting"].items()}
    return {**plan, "waiting": {name: rows[:MAX_WAITING] for name, rows in plan["waiting"].items()}, "more": more, "titles": TRACKS, "lengths": focus.LENGTHS, "sheets": _sheets(plan)}


def markdown(slug: str) -> str | None:
    import pack_context
    sheets = [s for s in _sheets(_plan(slug)) if s["rows"]]
    return "\n\n".join(f"### برگهٔ «{s['title']}»\n\n" + pack_context.table(s["head"], [["" if c is None else c for c in r] for r in s["rows"]]) for s in sheets) or None


# ---------- فایل Excel ----------

def _column(n: int) -> str:
    return (_column(n // 26 - 1) if n > 25 else "") + chr(65 + n % 26)


def _cell(ref: str, value, style: int = 0) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, (int, float)):
        return f'<c r="{ref}" s="{style}"><v>{value}</v></c>'
    if re.fullmatch(r"\d{4}-\d\d-\d\d", str(value)):
        return f'<c r="{ref}" s="2"><v>{(date.fromisoformat(value) - date(1899, 12, 30)).days}</v></c>'
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value))
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{escape(text)}</t></is></c>'


def workbook(sheets: list[dict], rtl: bool) -> bytes:
    """xlsx کمینه: سطر عنوان ثابت، فیلتر، تاریخ واقعی و چیدمان راست‌به‌چپ. متن‌ها inlineStr هستند، پس فرمول اجرا نمی‌شود."""
    kind, out = "application/vnd.openxmlformats-officedocument.spreadsheetml", io.BytesIO()
    space = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    links = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as book:
        put = lambda name, text: book.writestr(name, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + text)
        put("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{kind}.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="{kind}.styles+xml"/>' + "".join(f'<Override PartName="/xl/worksheets/sheet{n}.xml" ContentType="{kind}.worksheet+xml"/>' for n in range(1, len(sheets) + 1)) + "</Types>")
        put("_rels/.rels", f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{links}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        put("xl/workbook.xml", f'<workbook {space} xmlns:r="{links}"><sheets>' + "".join(f'<sheet name="{escape(s["title"])}" sheetId="{n}" r:id="rId{n}"/>' for n, s in enumerate(sheets, 1)) + "</sheets></workbook>")
        put("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(f'<Relationship Id="rId{n}" Type="{links}/worksheet" Target="worksheets/sheet{n}.xml"/>' for n in range(1, len(sheets) + 1))
            + f'<Relationship Id="rId{len(sheets) + 1}" Type="{links}/styles" Target="styles.xml"/></Relationships>')
        put("xl/styles.xml", f'<styleSheet {space}><numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy\\-mm\\-dd"/></numFmts><fonts count="2"><font><sz val="11"/><name val="Tahoma"/></font><font><b/><sz val="11"/><name val="Tahoma"/></font></fonts>'
            '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFF1EFE6"/></patternFill></fill></fills><borders count="1"><border/></borders>'
            '<cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="3"><xf xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf><xf xfId="0" fontId="1" fillId="2" applyFont="1" applyFill="1"/><xf xfId="0" numFmtId="164" applyNumberFormat="1" applyAlignment="1"><alignment vertical="top"/></xf></cellXfs></styleSheet>')
        for n, sheet in enumerate(sheets, 1):
            widths = [min(max([len(str(h)) + 2, *(len(str(r[i] or "")) + 2 for r in sheet["rows"])]), 46) for i, h in enumerate(sheet["head"])]
            lines = [f'<row r="{r}">' + "".join(_cell(f"{_column(i)}{r}", v, int(r == 1)) for i, v in enumerate(row)) + "</row>" for r, row in enumerate([sheet["head"], *sheet["rows"]], 1)]
            last, side = f"{_column(len(sheet['head']) - 1)}{len(sheet['rows']) + 1}", ' rightToLeft="1"' if rtl else ""
            put(f"xl/worksheets/sheet{n}.xml", f'<worksheet {space}><dimension ref="A1:{last}"/><sheetViews><sheetView workbookViewId="0"{side}><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
                "<cols>" + "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths, 1)) + f'</cols><sheetData>' + "".join(lines) + f'</sheetData><autoFilter ref="A1:{last}"/></worksheet>')
    return out.getvalue()


def excel(slug: str) -> bytes:
    plan = _plan(slug)
    sheets = _sheets(plan)
    left = [r for rows in plan["waiting"].values() for r in rows]
    if left:
        sheets.append({"id": "waiting", "title": "فهرست انتظار", "head": ["صفحه یا موضوع", "نوع صفحه", "عبارت اصلی", "حجم ماهانه", "جایگاه فعلی", "کلیک در دسترس (برآورد ماهانه)", "نوع کار", "آدرس"],
                       "rows": [[r["title"], r["section"], r["primary"], r["volume"], r["position"], r["reach"], r["work_type"], r["url"]] for r in left]})
    return workbook(sheets, plan["language"] == "fa")
