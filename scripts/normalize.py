"""تمیزسازی داده و محاسبهٔ افت/رشد، فرصت و هم‌خوری از روی اسنپ‌شات‌ها.

    python scripts/normalize.py --project sample-site        # خروجی JSON داشبورد

آستانه‌ها قاعدهٔ تجربی‌اند، نه قانون گوگل؛ هر سرنخ پیش از اقدام باید بررسی شود.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from urllib.parse import unquote, urlsplit

import workspace as ws

CANNIBAL_MIN_SHARE = 20      # درصد نمایش؛ تعریف MarketMetrik. کمتر از این «ضعیف» است
CANNIBAL_STRONG_SHARE = 35   # سهم صفحهٔ دوم که هم‌خوری را جدی می‌کند
POSITION_DROP = 1.0
IMPRESSION_DROP = -20.0
CTR_DROP = -20.0

# CTR تقریبی هر جایگاه؛ فقط وقتی دادهٔ خود سایت در آن جایگاه کم است
CURVE = {1: 25, 2: 14, 3: 9.5, 4: 6.5, 5: 5, 6: 4, 7: 3, 8: 2.5, 9: 2.2, 10: 2}
CHARS = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ة": "ه", "ۀ": "ه", "أ": "ا", "إ": "ا", "آ": "ا", "ؤ": "و",
                        **{c: str(i % 10) for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩")}})


def query_key(text: str) -> str:
    """کلید یکسان برای املاهای مختلف یک عبارت: ی/ک عربی، ارقام، اعراب، نیم‌فاصله و فاصله."""
    text = unicodedata.normalize("NFKC", text).translate(CHARS).lower()
    text = "".join(c for c in text if not ("\u064b" <= c <= "\u065f" or c in "\u0640\u200c\u200d\u200e\u200f"))
    return re.sub(r"\s+", "", text)


def display_url(url: str) -> str:
    """URL خوانا: حروف فارسی encode‌شده باز می‌شوند."""
    decoded = unquote(url, errors="replace")
    return url if "\ufffd" in decoded else re.sub(r"[\s\u200e\u200f\u202a-\u202e\u2066-\u2069]", " ", decoded)


def strip_fragment(url: str) -> str:
    return url.split("#", 1)[0]


def listing(url: str) -> str:
    """صفحهٔ دوم و بعدیِ یک دسته همان دسته است: «/shop/page/3/» می‌شود «/shop/»."""
    path, _, query = strip_fragment(url).partition("?")
    rest = "&".join(p for p in query.split("&") if p and not re.fullmatch(r"(paged?|product-page)=\d+", p))
    return re.sub(r"/page/\d+(?=/?$)", "", path) + (f"?{rest}" if rest else "")


def pct_change(current: float, previous: float) -> float | None:
    return None if not previous else round((current - previous) / previous * 100, 1)


def ctr(clicks: float, impressions: float) -> float:
    return round(clicks / impressions * 100, 2) if impressions else 0.0


def diagnose(row: dict) -> str:
    """سرنخ محتمل افت از روی سه سنجه. علت قطعی نیست."""
    if row["status"] == "lost":
        return "حذف کامل از نتایج"
    position = (row["pos_cur"] or 0) - (row["pos_prev"] or 0) if row["pos_cur"] and row["pos_prev"] else 0
    impressions = row["impr_pct"] if row["impr_pct"] is not None else 0
    click_rate = pct_change(row["ctr_cur"], row["ctr_prev"]) or 0
    if position >= POSITION_DROP:
        return "افت جایگاه"
    if impressions <= IMPRESSION_DROP:
        return "کاهش نمایش بدون افت جایگاه"
    if click_rate <= CTR_DROP:
        return "افت CTR بدون افت جایگاه"
    return "ترکیبی یا جزئی"


def compare_row(row: dict, dimension: str) -> dict:
    out = {k: row.get(k) for k in ("clicks_prev", "clicks_cur", "clicks_delta", "impr_prev", "impr_cur",
                                   "pos_prev", "pos_cur", "status")}
    out["label"] = display_url(row[dimension]) if dimension == "page" else row[dimension]
    if dimension == "page":
        out["url"] = row[dimension]
    out["clicks_pct"] = pct_change(row["clicks_cur"], row["clicks_prev"])
    out["impr_pct"] = pct_change(row["impr_cur"], row["impr_prev"])
    out["ctr_cur"], out["ctr_prev"] = ctr(row["clicks_cur"], row["impr_cur"]), ctr(row["clicks_prev"], row["impr_prev"])
    out["hint"] = diagnose(out)
    return out


def compare_view(data: dict | None, dimension: str) -> dict:
    if not data:
        return {"losers": [], "winners": [], "new": []}

    def rows(*names):
        # سرور ردیفی را که کامل حذف شده هم در «losers» می‌گذارد و هم در «lost»
        return [compare_row(r, dimension) for r in {r[dimension]: r for n in names for r in data.get(n, [])}.values()]

    # «lost» ممکن است بدون کلیک هم باشد؛ آن‌ها افت ترافیک نیستند
    losers = sorted((r for r in rows("losers", "lost") if r["clicks_delta"] < 0), key=lambda r: r["clicks_delta"])
    winners = sorted((r for r in rows("winners") if r["clicks_delta"] > 0), key=lambda r: -r["clicks_delta"])
    return {"losers": losers, "winners": winners, "new": sorted(rows("new"), key=lambda r: -r["impr_cur"])}


def _by_listing(rows: list[dict]) -> list[dict]:
    """هر عبارت برای هر فهرست یک ردیف: صفحهٔ ۲ همان دسته، فرصت جدایی نیست."""
    best: dict[tuple, dict] = {}
    for r in sorted(rows, key=lambda r: -r["impressions"]):
        page = listing(r["page"])
        best.setdefault((r["query"], page), {**r, "page": page, "label": r["query"], "page_label": display_url(page)})
    return list(best.values())


def striking_view(data: dict | None) -> list[dict]:
    return [{**r, "zone": "page2" if r["position"] > 10 else "page1"} for r in _by_listing((data or {}).get("striking_distance", []))]


def low_ctr_view(data: dict | None) -> list[dict]:
    return _by_listing((data or {}).get("low_ctr_vs_site_median", []))


def zero_click_view(pages: dict | None, compare: dict | None, min_impressions: int) -> list[dict]:
    """صفحه‌های بدون کلیک، به ترتیب بیشترین نمایش. بدون دادهٔ pages از ردیف‌های مقایسه استفاده می‌شود."""
    if pages:
        rows = [(r["page"], r["impressions"], r["position"]) for r in pages.get("top_rows", []) if not r["clicks"]]
    else:
        rows = [(r["page"], r["impr_cur"], r["pos_cur"]) for name in ("losers", "winners", "new")
                for r in (compare or {}).get(name, []) if not r["clicks_cur"]]
    out = [{"page": u, "label": display_url(u), "impressions": i, "position": p} for u, i, p in rows if i >= max(min_impressions, 1) and listing(u) == strip_fragment(u)]
    return sorted(out, key=lambda r: -r["impressions"])


def _finish_case(query: str, variants: list[str], impressions: int, pages: list[dict], source: str) -> dict | None:
    pages = sorted(pages, key=lambda p: -p["share"])
    if len(pages) < 2:
        return None
    second = pages[1]["share"]
    return {"query": query, "variants": variants, "impressions": impressions, "pages": pages, "source": source,
            "strength": "قوی" if second >= CANNIBAL_STRONG_SHARE else "متوسط" if second >= CANNIBAL_MIN_SHARE else "ضعیف"}


def _merge_pages(rows: list[dict], weight: str) -> list[dict]:
    """نسخه‌های #fragment یک صفحه (لینک پرش) و صفحه‌های بعدی یک دسته یک URL حساب می‌شوند، نه رقیب هم."""
    merged: dict[str, dict] = {}
    for row in rows:
        url = listing(row["page"])
        item = merged.setdefault(url, {"page": url, "label": display_url(url), "clicks": 0, "weight": 0, "_pos": 0.0})
        item["clicks"] += row["clicks"]
        item["weight"] += row[weight]
        item["_pos"] += (row["position"] or 0) * row[weight]
    for item in merged.values():
        item["position"] = round(item.pop("_pos") / item["weight"], 1) if item["weight"] else None
    return list(merged.values())


def cannibalization_view(opportunities: dict | None, query_page: dict | None, min_impressions: int) -> list[dict]:
    """نتیجهٔ MarketMetrik به‌علاوهٔ گروه‌بندی املاهای یک عبارت از دادهٔ عبارت+صفحه."""
    cases: dict[str, dict] = {}
    for item in (opportunities or {}).get("cannibalization", []):
        pages = _merge_pages(item["pages"], "share")
        for page in pages:
            page["share"] = page.pop("weight")
        case = _finish_case(item["query"], [item["query"]], item["impressions"], pages, "MarketMetrik")
        if case:
            cases[query_key(item["query"])] = case
    groups: dict[str, list[dict]] = {}
    for row in (query_page or {}).get("top_rows", []):
        groups.setdefault(query_key(row["query"]), []).append(row)
    for key, rows in groups.items():
        total = sum(r["impressions"] for r in rows)
        if key in cases or total < max(min_impressions, 1):
            continue
        by_size: dict[str, int] = {}
        for row in rows:
            by_size[row["query"]] = by_size.get(row["query"], 0) + row["impressions"]
        variants = sorted(by_size, key=lambda q: -by_size[q])
        pages = _merge_pages(rows, "impressions")
        for page in pages:
            page["share"] = round(page.pop("weight") / total * 100)
        case = _finish_case(variants[0], variants, total, pages, "محاسبهٔ محلی")
        if case:
            cases[key] = case
    return sorted(cases.values(), key=lambda c: (("قوی", "متوسط", "ضعیف").index(c["strength"]), -c["impressions"]))


# ---------- انتخاب اسنپ‌شات و ساخت داشبورد ----------

def available_views(snaps: list[dict]) -> list[dict]:
    views, seen = [], set()
    for snap in snaps:
        if snap["meta"]["kind"].startswith("compare"):
            view = {"current": snap["data"]["current"], "previous": snap["data"]["previous"]}
            key = view_id(view)
            if key not in seen:
                seen.add(key)
                views.append({"id": key, **view})
    return views


def view_id(view: dict) -> str:
    return "_".join(view["current"] + view["previous"])


def _pick(snaps: list[dict], kind: str, test) -> dict | None:
    return next((s for s in snaps if s["meta"]["kind"] == kind and test(s["data"])), None)


def build_dashboard(slug: str, view: str = "") -> dict:
    project, snaps = ws.load_project(slug), ws.list_snapshots(slug)
    snaps = [s for s in snaps if s["data"]["site_url"] == project["site_url"]]
    views = available_views(snaps)
    chosen = next((v for v in views if v["id"] == view), views[0] if views else None)
    result = {"project": project, "views": views, "view": chosen, "sources": {}, "empty": not snaps}

    def matches(data):
        return chosen and [data["current"], data["previous"]] == [chosen["current"], chosen["previous"]]

    def in_range(span):
        return lambda data: bool(chosen) and data["range"] == chosen[span]

    picked = {kind: _pick(snaps, kind, matches) for kind in ("compare_page", "compare_query")}
    for kind in ("opportunities", "query_page", "pages"):
        # اگر همین بازه نبود، تازه‌ترین نشان داده می‌شود و بازهٔ خودش کنارش می‌آید
        picked[kind] = _pick(snaps, kind, in_range("current")) or _pick(snaps, kind, lambda _: True)
    picked["daily_current"] = _pick(snaps, "daily", in_range("current"))
    picked["daily_previous"] = _pick(snaps, "daily", in_range("previous"))

    for kind, snap in picked.items():
        if snap:
            span = snap["data"].get("range") or snap["data"].get("current")
            result["sources"][kind] = {"fetched_at": snap["meta"]["fetched_at"], "source": snap["meta"]["source"], "range": span,
                                       "same_range": not chosen or span in (chosen["current"], chosen["previous"])}
    data = {kind: snap["data"] if snap else None for kind, snap in picked.items()}
    base = data["compare_page"] or data["compare_query"]
    result["totals"] = {"current": base["totals_current"], "previous": base["totals_previous"]} if base else None
    result["pages"] = compare_view(data["compare_page"], "page")
    result["queries"] = compare_view(data["compare_query"], "query")
    result["striking"] = striking_view(data["opportunities"])
    result["low_ctr"] = low_ctr_view(data["opportunities"])
    result["variants"] = (data["opportunities"] or {}).get("spelling_variants", [])
    result["cannibalization"] = cannibalization_view(data["opportunities"], data["query_page"], project["min_impressions"])
    result["zero_click"] = zero_click_view(data["pages"], data["compare_page"], project["min_impressions"])
    result["daily"] = {"current": (data["daily_current"] or {}).get("top_rows", []),
                       "previous": (data["daily_previous"] or {}).get("top_rows", [])}
    result["query_page"] = [{**r, "page_label": display_url(r["page"])} for r in (data["query_page"] or {}).get("top_rows", [])]
    return result


def _one_per_page(rows: list[dict]) -> list[dict]:
    """املاهای مختلف یک عبارت برای هر صفحه جمع می‌شوند؛ لینک‌های # یک صفحه همان نمایش صفحه‌اند و دوباره شمرده نمی‌شوند."""
    seen: dict[tuple, dict] = {}
    for row in rows:
        slot = seen.setdefault((row.get("query", ""), listing(row["page"])), {"clicks": 0, "impressions": 0, "position": None})
        slot["clicks"] += row["clicks"]
        if row["impressions"] > slot["impressions"]:
            slot.update(impressions=row["impressions"], position=row["position"])
    merged = _merge_pages([{"page": page, **slot} for (_, page), slot in seen.items()], "impressions")
    return sorted(({"page": p["page"], "clicks": p["clicks"], "impressions": p["weight"], "ctr": ctr(p["clicks"], p["weight"]), "position": p["position"]} for p in merged), key=lambda p: (-p["clicks"], -p["impressions"]))


def keyword_view(slug: str, query: str, dashboard: dict) -> dict:
    """هر چه دربارهٔ یک عبارت ذخیره شده است؛ برای پلی‌بوک افت عبارت."""
    key, view = query_key(query), dashboard["view"]
    groups = dashboard["queries"]
    compare = [r for name in ("losers", "winners", "new") for r in groups[name] if query_key(r["label"]) == key]
    pages = {"current": None, "previous": None}
    if view:
        for snap in ws.list_snapshots(slug):
            if snap["meta"]["kind"] != "keyword" or query_key(snap["meta"].get("query", "")) != key:
                continue
            for span in pages:
                if pages[span] is None and snap["data"]["range"] == view[span]:
                    pages[span] = snap["data"].get("top_rows", [])
    if pages["current"] is None:
        pages["current"] = [r for r in dashboard["query_page"] if query_key(r["query"]) == key] or None
    return {"compare": compare, "pages": {span: rows and _one_per_page(rows) for span, rows in pages.items()}}


def short_page(url: str, site_url: str) -> str:
    """مسیر صفحه نسبت به دامنهٔ پروژه؛ زیردامنه‌های دیگر کامل می‌مانند."""
    host = site_url.replace("sc-domain:", "") if site_url.startswith("sc-domain:") else urlsplit(site_url).netloc
    parts = urlsplit(url)
    if parts.netloc.removeprefix("www.") != host.removeprefix("www."):
        return display_url(url)
    return display_url(url.split(parts.netloc, 1)[1]) or "/"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="محاسبهٔ دادهٔ داشبورد از اسنپ‌شات‌ها")
    parser.add_argument("--project", required=True)
    try:
        print(json.dumps(build_dashboard(parser.parse_args().project), ensure_ascii=False, indent=2))
    except ws.WorkspaceError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
