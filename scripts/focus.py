"""برنامهٔ متمرکز: از میان همهٔ صفحه‌هایی که کار می‌خواهند، همان تعدادی که تیم در این بازه می‌رسد. بقیه در فهرست انتظار می‌مانند.

تنظیم‌ها در calendar.json هستند: شروع، سرعت، طول برنامه، تاریخ‌های دستی و صفحه‌هایی که خود کاربر به برنامه آورده یا بیرون برده است.
"""
from __future__ import annotations

import json
import re

import clusters
import keywords as kw
import normalize as nz
import structure
import workspace as ws

PACE = {"pages": 3, "blog": 1}
WEEKS = 13
LENGTHS = (4, 8, 13, 26, 52)
WEIGHT = {3: 2.0, 2: 1.0, 1: 0.4}
CLIENT = 1.5


def load(slug: str) -> dict:
    path = ws.project_dir(slug) / "calendar.json"
    saved = json.loads(path.read_text("utf-8")) if path.exists() else {}
    return {"start": "", "dates": {}, "pick": {}, "weeks": WEEKS, **saved, "pace": {**PACE, **saved.get("pace", {})}}


def save(slug: str, data: dict) -> None:
    ws.write_text(ws.project_dir(slug) / "calendar.json", json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def track(row: dict) -> str:
    return "blog" if row["section"] == structure.BLOG else "pages"


def reach(item: dict) -> int:
    """برآورد کلیک ماهانهٔ بیشتر: تقاضای ماهانه × CTR جایگاه هدف، منهای کلیک فعلی. فقط برای ترتیب کار، نه وعده."""
    demand, now = max(item["impressions"] / 3, item["volume"] or 0), item["position"]  # نمایش‌های بانک ۹۰روزه‌اند
    goal = 5 if now is None or now > 10 else 3 if now > 3 else 1
    return max(0, round(demand * nz.CURVE[goal] / 100 - item["clicks"] / 3))


def _client(slug: str) -> tuple[list[frozenset], set[str]]:
    """محصول‌های اولویت‌دار و صفحه‌های پولساز، از جواب پرسش‌های شروع پروژه."""
    import intake
    text = ws.read_doc(slug, "context.md")

    def given(key: str) -> list[str]:
        found = intake._line(intake.QUESTIONS[key][1]).search(text)
        value = found[0].partition(":")[2] if found else ""
        return [] if intake.EMPTY in value else [p.strip() for p in re.split(r"[،,؛;]", re.sub(r"\([^)]*\)", " ", value)) if p.strip()]
    words = [frozenset(clusters.tokenize(p)) for p in given("products")]
    return [w for w in words if 0 < len(w) <= 5], {structure.path_key(u) for u in given("money_pages")}


def mark(slug: str, project: dict, rows: list[dict], found: list[dict]) -> list[dict]:
    """هر ردیف: در برنامه هست یا نه، برآورد کلیک و دلیل‌ها. ترتیب خروجی، ترتیب کار است."""
    import content
    data, texts = load(slug), content.load(slug)
    by_id = {c["id"]: c for c in found}
    more: dict[str, int] = {}
    for c in found:  # عبارت‌هایی که همان صفحه باید پوشش بدهد هم تقاضای همان صفحه‌اند
        if c.get("under"):
            more[c["under"]["id"]] = more.get(c["under"]["id"], 0) + reach(c)
    products, money = _client(slug)
    for row in rows:
        c = by_id[row["id"]]
        tokens = set(clusters.tokenize(c["primary"])) | set(clusters.tokenize(c["name"]))
        row["client"] = any(p <= tokens for p in products) or structure.path_key(c["target_url"]) in money
        row["reach"], row["position"] = reach(c) + more.get(c["id"], 0), c["position"]
        row["_score"] = (row["reach"] + 1) * WEIGHT.get(row["priority"], 1) * (CLIENT if row["client"] else 1)
        item = texts.get(row["id"]) or {}
        row["_live"] = row["status"] == clusters.STATUSES[3] or (item.get("site") or {}).get("status") == "publish"
        row["_busy"] = row["ready"] or bool(item.get("body"))
    rows.sort(key=lambda r: (r["status"] == clusters.STATUSES[0], r["wave"] or 0, -r["_score"]))
    for name in PACE:
        room = data["pace"][name] * data["weeks"]
        mine = [r for r in rows if track(r) == name]
        for r in mine:
            choice = data["pick"].get(r["id"])
            r["planned"] = r["_live"] or choice is not False and (r["_busy"] or bool(choice) or r["id"] in data["dates"])
        room -= sum(r["planned"] and not r["_live"] for r in mine)
        for r in mine:
            if not r["planned"] and data["pick"].get(r["id"]) is not False and room > 0:
                r["planned"], room = True, room - 1
    for row in rows:
        for key in ("_score", "_live", "_busy"):
            del row[key]
    return rows
