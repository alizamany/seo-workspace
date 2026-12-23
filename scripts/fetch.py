"""واکشی از MarketMetrik با کش، و وارد کردن دستی خروجی JSON.

    python scripts/fetch.py --project my-client --days 28
    python scripts/fetch.py --project my-client --import output.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, timedelta

import mcp_client
import workspace as ws

GSC_LAG_DAYS = 2
JOBS = {
    "compare_page": "مقایسهٔ دوره‌ای صفحات",
    "compare_query": "مقایسهٔ دوره‌ای عبارت‌ها",
    "opportunities": "فرصت‌ها و هم‌خوری",
    "query_page": "جفت عبارت و صفحه",
    "pages": "عملکرد همهٔ صفحه‌ها",
    "daily_current": "روند روزانهٔ دورهٔ فعلی",
    "daily_previous": "روند روزانهٔ دورهٔ قبل",
}
KEYWORD_JOBS = {"keyword_current": "صفحه‌های عبارت در دورهٔ فعلی", "keyword_previous": "صفحه‌های عبارت در دورهٔ قبل"}


def periods(days: int, compare: str = "previous", today: date | None = None) -> dict:
    if days not in (7, 28, 90):
        raise ws.WorkspaceError("بازه باید ۷، ۲۸ یا ۹۰ روز باشد.")
    end = (today or date.today()) - timedelta(days=GSC_LAG_DAYS)
    start = end - timedelta(days=days - 1)
    # ۳۶۴ روز = ۵۲ هفتهٔ کامل، تا روزهای هفته روی هم بیفتند
    shift = timedelta(days=364 if compare == "year" else days)
    return {"current": [start.isoformat(), end.isoformat()],
            "previous": [(start - shift).isoformat(), (end - shift).isoformat()]}


def build_job(project: dict, job: str, span: dict, query: str = "", top_n: int = 200) -> tuple[str, dict]:
    """نام ابزار و آرگومان‌های دقیق هر واکشی."""
    (cur_start, cur_end), (prev_start, prev_end) = span["current"], span["previous"]
    args: dict = {"site_url": project["site_url"]}
    if project["country"]:
        args["country"] = project["country"]
    if job in ("compare_page", "compare_query"):
        args.update(dimension=job.split("_")[1], current_start=cur_start, current_end=cur_end,
                    previous_start=prev_start, previous_end=prev_end, top_n=top_n)
        return "gsc_compare_periods", args
    if job == "opportunities":
        args.update(start_date=cur_start, end_date=cur_end, min_impressions=project["min_impressions"], top_n=top_n)
        if project["brand_terms"]:
            args["brand_terms"] = project["brand_terms"]
        return "gsc_opportunities", args
    which = (prev_start, prev_end) if job.endswith("_previous") else (cur_start, cur_end)
    args.update(start_date=which[0], end_date=which[1], top_n=top_n)
    if job == "query_page":
        args.update(dimensions=["query", "page"], sort_by="impressions")
    elif job == "pages":
        args.update(dimensions=["page"], sort_by="impressions")
    elif job in ("daily_current", "daily_previous"):
        args.update(dimensions=["date"], sort_by="date")
    elif job in KEYWORD_JOBS:
        if not query.strip():
            raise ws.WorkspaceError("عبارت را وارد کنید.")
        args.update(dimensions=["page"], sort_by="impressions", query_regex=f"^{re2_escape(query.strip())}$")
    else:
        raise ws.WorkspaceError("نوع واکشی ناشناخته است.")
    return "gsc_query", args


def re2_escape(text: str) -> str:
    return re.sub(r"([\\.+*?()|\[\]{}^$])", r"\\\1", text)


def fetch(slug: str, job: str, span: dict, query: str = "", force: bool = False, auto: bool = False) -> dict:
    project = ws.load_project(slug)
    if project.get("sample"):
        raise ws.WorkspaceError("پروژهٔ نمونه دادهٔ ساختگی دارد و به MCP وصل نمی‌شود. یک پروژهٔ تازه بسازید.")
    if not project["gsc"]:
        raise ws.WorkspaceError("این پروژه هنوز سرچ کنسول ندارد. بعد از راه‌اندازی، آن را در تنظیمات پروژه روشن کنید.")
    tool, args = build_job(project, job, span, query)
    if not force:
        hit = ws.cached(slug, tool, args)
        if hit:
            return {"job": job, "from_cache": True, "fetched_at": hit["meta"]["fetched_at"], "warnings": _warnings(hit["data"])}
    data = mcp_client.call(tool, args)
    if data.get("site_url") != project["site_url"]:
        raise ws.WorkspaceError("پاسخ MCP متعلق به این Property نبود و ذخیره نشد.")
    kind = {"daily_current": "daily", "daily_previous": "daily",
            "keyword_current": "keyword", "keyword_previous": "keyword"}.get(job, job)
    extra = {**({"query": query.strip()} if kind == "keyword" else {}), **({"auto": True} if auto else {})}
    snap = ws.save_snapshot(slug, kind, tool, args, data, "mcp", **extra)
    return {"job": job, "from_cache": False, "fetched_at": snap["meta"]["fetched_at"], "warnings": _warnings(data)}


def _warnings(data: dict) -> list[str]:
    out = []
    for key in ("no_data", "warnings"):
        value = data.get(key)
        if value:
            out += [str(v) for v in value] if isinstance(value, list) else [str(value)]
    return out


# ---------- ورود دستی ----------

def extract_objects(text: str) -> list[dict]:
    """همهٔ شیءهای JSON را از دل هر متنی بیرون می‌کشد (خروجی خام، آرایه، یا پاسخ چت با ```)."""
    decoder, found, i = json.JSONDecoder(), [], 0
    while (i := _next_open(text, i)) >= 0:
        try:
            value, i = decoder.raw_decode(text, i)
        except ValueError:
            i += 1
            continue
        found += [v for v in (value if isinstance(value, list) else [value]) if isinstance(v, dict)]
    return found


def _next_open(text: str, start: int) -> int:
    spots = [p for p in (text.find("{", start), text.find("[", start)) if p >= 0]
    return min(spots) if spots else -1


def import_text(slug: str, text: str) -> dict:
    project = ws.load_project(slug)
    saved, errors = [], []
    objects = [o for o in extract_objects(text) if "site_url" in o]
    if not objects:
        raise ws.WorkspaceError("خروجی MarketMetrik در این متن پیدا نشد. JSON خام باید فیلد site_url داشته باشد.")
    for number, data in enumerate(objects, 1):
        try:
            if data["site_url"] != project["site_url"]:
                raise ws.WorkspaceError(f"متعلق به {data['site_url']} است، نه {project['site_url']}.")
            if data.get("filters") and not project["country"]:
                raise ws.WorkspaceError("با فیلتر گرفته شده و تصویر کل سایت نیست.")
            kind, tool = ws.detect_kind(data)
            _check_shape(kind, data)
            ws.save_snapshot(slug, kind, tool, {}, data, "import")
            saved.append(kind)
        except ws.WorkspaceError as exc:
            errors.append(f"خروجی {number}: {exc}")
    return {"saved": saved, "errors": errors}


def _check_shape(kind: str, data: dict) -> None:
    fields = ("current", "previous") if kind.startswith("compare") else ("range",)
    for field in fields:
        value = data.get(field)
        if not (isinstance(value, list) and len(value) == 2 and all(isinstance(v, str) for v in value)):
            raise ws.WorkspaceError(f"فیلد {field} ناقص است؛ خروجی را کامل کپی کنید.")


def claude_prompt(slug: str, span: dict) -> str:
    """پرامپتی که در Claude (با کانکتور MarketMetrik) همان داده‌ها را می‌گیرد."""
    project = ws.load_project(slug)
    lines = ["این فراخوانی‌های فقط‌خواندنی را با کانکتور MarketMetrik دقیقاً با همین آرگومان‌ها اجرا کن.",
             "سپس خروجی JSON خام هر فراخوانی را بدون خلاصه‌سازی، حذف ردیف یا تغییر عدد، پشت سر هم در یک بلوک کد بگذار. هیچ تحلیلی ننویس.", ""]
    for number, job in enumerate(JOBS, 1):
        tool, args = build_job(project, job, span, top_n=90 if job.startswith("daily") else 30)
        lines.append(f"{number}. `{tool}`\n```json\n{json.dumps(args, ensure_ascii=False)}\n```")
    return "\n".join(lines)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="واکشی یا وارد کردن دادهٔ سرچ کنسول")
    parser.add_argument("--project", required=True, help="نام پوشه در projects/")
    parser.add_argument("--days", type=int, default=28, choices=(7, 28, 90))
    parser.add_argument("--compare", default="previous", choices=("previous", "year"))
    parser.add_argument("--force", action="store_true", help="نادیده گرفتن کش")
    parser.add_argument("--import", dest="file", help="فایل JSON خروجی MCP")
    options = parser.parse_args()
    try:
        if options.file:
            with open(options.file, encoding="utf-8-sig") as handle:
                result = import_text(options.project, handle.read())
            print("ذخیره شد:", "، ".join(result["saved"]) or "هیچ")
            sys.exit("\n".join(result["errors"]) or None)
        span = periods(options.days, options.compare)
        failed = False
        for job, title in JOBS.items():
            try:
                result = fetch(options.project, job, span, force=options.force)
                print(f"✓ {title}" + (" (از کش)" if result["from_cache"] else ""), *result["warnings"])
            except ws.WorkspaceError as exc:
                failed = True
                print(f"✗ {title}: {exc}")
        sys.exit(1 if failed else 0)
    except ws.WorkspaceError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
