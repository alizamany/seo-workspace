"""چیزی که بعد از جواب مدل لازم است: ذخیره در پروژه و وارد کردن جدولش. داشبورد، API مدل‌ها و کانکتورها همین را صدا می‌زنند."""
from __future__ import annotations

import re

import answers
import clusters
import keywords as kw
import pack_context
import reportage
import structure
import workspace as ws

IMPORTABLE = ("seed-ideas", "map-review", "site-structure")


def keep(slug: str, playbook: str, subject: str, text: str, cluster: str = "", **source) -> dict:
    kept = answers.add(slug, playbook, subject, text, cluster=cluster, **source)
    if cluster and playbook in pack_context.BRIEFS:
        kw.mark_brief(slug, cluster)
    return kept


def import_table(slug: str, playbook: str, text: str) -> dict:
    if playbook == "site-structure":
        return structure.import_answer(slug, text)
    if playbook not in IMPORTABLE:
        raise ws.WorkspaceError("جواب این تسک جدولی برای وارد کردن ندارد.")
    if not any(re.search(r"(^|[|\t])[\s*`]*keyword[\s*`]*([|\t]|$)", line, re.I) and re.search(r"[|\t]", line) for line in text.splitlines()):
        raise ws.WorkspaceError("جدولی با ستون keyword در جواب پیدا نشد.")
    return kw.import_text(slug, text)


def settled(slug: str, playbook: str) -> bool:
    """کاربر نتیجهٔ این مرحله را تأیید کرده است؛ جواب تازهٔ یک برنامه نباید خودکار جای آن را بگیرد."""
    if playbook == "site-structure":
        return bool(structure.load(slug)["approved_at"])
    return any(c["status"] != clusters.STATUSES[0] for c in kw.view(slug)["clusters"] if c["bucket"] != "brand")


def subject(slug: str, options: dict) -> str:
    """موضوع جواب، همان که صفحهٔ بسته می‌سازد: رپورتاژ، آدرس، عبارت یا نام خوشه."""
    if options.get("reportage"):
        entry = next((r for r in reportage.view(slug)["items"] if r["id"] == options["reportage"]), None)
        if entry:
            return " | ".join(filter(None, (entry["subject"], options.get("playbook") == "reportage-article" and options.get("medium"))))
    if options.get("url") or options.get("query"):
        return str(options.get("url") or options.get("query")).strip()
    if options.get("cluster"):
        return next((c["name"] for c in kw.view(slug)["clusters"] if c["id"] == options["cluster"]), "")
    return ""
