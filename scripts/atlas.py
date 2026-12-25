"""نمای کلی کیورد مپ: هر دسته چند صفحه دارد، کار هر صفحه به کجا رسیده و همان‌ها در یک فایل Excel."""
from __future__ import annotations

import normalize as nz
import workspace as ws

# ترتیب، ترتیب پیشرفت کار است
STAGES = {"live": "منتشرشده", "brief": "بریف آماده", "approved": "تأییدشده", "waits": "منتظر تصمیم", "none": "بدون نیاز به کار"}
STATES = {"working": "در حال کار", "idle": "شروع نشده", "done": "تمام شده", "covered": "کاری لازم ندارد"}
PRIORITY = {3: "بالا", 2: "متوسط", 1: "کم"}
SOURCES = {"gsc": "سرچ کنسول", "seosignal": "سئو سیگنال", "tracker": "پایش سئو سیگنال", "import": "ورود دستی", "ideas": "پیشنهاد مدل", "sample": "ساختگی"}


def _stage(item: dict, live: set[str]) -> str:
    from clusters import STATUSES
    if item["status"] == STATUSES[3] or item["id"] in live:
        return "live"
    if item["status"] == STATUSES[2]:
        return "brief"
    if item["bucket"] == "brand" or item["skip"] or item["under"] or item["work_type"] == "بدون اقدام":
        return "none"
    return "approved" if item["status"] == STATUSES[1] else "waits"


def groups(slug: str, found: list[dict]) -> list[dict]:
    """دسته‌ها به ترتیب تقاضا. به هر خوشه هم stage اضافه می‌شود تا نما و جدول یک چیز بگویند."""
    import content
    live = {cid for cid, item in content.load(slug).items() if ((item or {}).get("site") or {}).get("status") == "publish"}
    out: dict[str, dict] = {}
    for item in found:
        item["stage"] = _stage(item, live)
        group = out.setdefault(item["group"], {"name": item["group"], "clusters": [], "keywords": 0, "volume": None, "impressions": 0, "clicks": 0, "stages": dict.fromkeys(STAGES, 0)})
        group["clusters"].append(item["id"])
        group["keywords"] += len(item["keywords"])
        if item["volume"] is not None:
            group["volume"] = (group["volume"] or 0) + item["volume"]
        group["impressions"] += item["impressions"]
        group["clicks"] += item["clicks"]
        group["stages"][item["stage"]] += 1
    for group in out.values():
        s = group["stages"]
        work = len(group["clusters"]) - s["none"]
        group["state"] = "covered" if not work else "done" if s["live"] == work else "working" if s["live"] + s["brief"] + s["approved"] else "idle"
    # نمایش بانک ۹۰روزه است و حجم ماهانه
    return sorted(out.values(), key=lambda g: (-max(g["volume"] or 0, g["impressions"] / 3), -len(g["clusters"]), g["name"]))


def view(slug: str, data: dict) -> dict:
    return {"groups": groups(slug, data["clusters"]), "stages": STAGES, "states": STATES}


def sheets(slug: str) -> list[dict]:
    import keywords as kw
    data = kw.view(slug)
    found = data["clusters"]
    listed = groups(slug, found)
    by_id, seen = {c["id"]: c for c in found}, any(c["impressions"] for c in found)
    title = lambda c: c["plan"].get("title") or c["name"]
    gsc = lambda *values: list(values) if seen else []
    pages = [by_id[cid] for g in listed for cid in g["clusters"]]
    out = [{"title": "دسته‌ها", "head": ["دسته", "وضعیت", "صفحه", "عبارت", "حجم ماهانه", *gsc("نمایش ۹۰ روز", "کلیک ۹۰ روز"), *STAGES.values(), "مهم‌ترین صفحه‌ها"],
            "rows": [[g["name"], STATES[g["state"]], len(g["clusters"]), g["keywords"], g["volume"], *gsc(g["impressions"], g["clicks"]), *(g["stages"][s] for s in STAGES),
                      "، ".join(title(c) for c in sorted((by_id[i] for i in g["clusters"]), key=lambda c: (-(c["volume"] or 0), -c["impressions"]))[:4])] for g in listed]},
           {"title": "کیورد مپ", "head": ["دسته", "صفحه", "عبارت اصلی", "عبارت‌های فرعی", "نیت", "نوع صفحه", "صفحهٔ هدف", "صفحه هست؟", "نوع کار", "اولویت", "مرحلهٔ کار", "حجم ماهانه", *gsc("نمایش ۹۰ روز", "کلیک ۹۰ روز", "جایگاه"), "یادداشت"],
            "rows": [[c["group"], title(c), c["primary"], "، ".join(k["keyword"] for k in c["keywords"] if k["keyword"].strip("\u200c ") != c["primary"]), c["intent"], c["section"], c["target_label"],
                      f"زیر «{c['under']['name']}»" if c["under"] else c["url_status"], c["work_type"], PRIORITY.get(c["priority"], ""), STAGES[c["stage"]], c["volume"], *gsc(c["impressions"], c["clicks"], c["position"]), c["notes"]] for c in pages]},
           {"title": "کلمات", "head": ["عبارت", "دسته", "صفحه", "نیت", "حجم ماهانه", "رقابت", *gsc("نمایش ۹۰ روز", "کلیک ۹۰ روز", "جایگاه"), "منبع"],
            "rows": [[k["keyword"], c["group"], title(c), c["intent"], k["volume"], k["competition"], *gsc(k["impressions"], k["clicks"], k["position"]), "، ".join(SOURCES.get(s, s) for s in k["sources"])] for c in pages for k in c["keywords"]]}]
    if data["issues"]:
        out.append({"title": "تصمیم‌های باز", "head": ["صفحه", "عبارت اصلی", "چه دیده شد", "پیشنهاد", "آدرس‌ها"],
                    "rows": [[title(by_id[i["cluster"]]), i["keywords"], i["evidence"], i["recommendation"], "، ".join(nz.display_url(u) for u in i["urls"])] for i in data["issues"] if i["cluster"] in by_id]})
    return out


def excel(slug: str) -> bytes:
    import schedule
    made = sheets(slug)
    if not made[1]["rows"]:
        raise ws.WorkspaceError("کیورد مپ هنوز خالی است؛ اول کلمه اضافه کنید.")
    return schedule.workbook(made, ws.load_project(slug)["language"] == "fa")
