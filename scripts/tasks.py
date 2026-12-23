"""چیزی که بعد از جواب مدل لازم است: ذخیره در پروژه و وارد کردن جدولش. داشبورد، API مدل‌ها و کانکتورها همین را صدا می‌زنند."""
from __future__ import annotations

import re

import answers
import clusters
import content
import keywords as kw
import normalize as nz
import pack_context
import reportage
import rollout
import structure
import workspace as ws

IMPORTABLE = ("seed-ideas", "map-review", "site-structure", "site-slugs", "site-attributes", "blog-ideas")
ADDITIVE = ("site-attributes", "blog-ideas")  # فقط اضافه می‌کنند و چیزی را که کاربر تأیید کرده عوض نمی‌کنند


def keep(slug: str, playbook: str, subject: str, text: str, cluster: str = "", **source) -> dict:
    kept = answers.add(slug, playbook, subject, text, cluster=cluster, **source)
    if cluster and playbook in pack_context.BRIEFS:
        kw.mark_brief(slug, cluster)
    if cluster and playbook == content.PLAYBOOK:
        # برنامه متن تأییدشدهٔ کاربر را عوض نمی‌کند؛ خود جواب در هر حال ذخیره شده است
        if source.get("app") and content.approved(slug, cluster):
            return {**kept, "content": "held"}
        try:
            content.take(slug, cluster, text, str(source.get("by") or ""))
        except ws.WorkspaceError as exc:
            return {**kept, "content": "unread", "problem": str(exc)}
        return {**kept, "content": "taken"}
    return kept


def _ideas(slug: str, text: str, chosen: bool) -> dict:
    """موضوع‌های بلاگ: فقط عبارت‌هایی که در بانک نیستند. وقتی خود کاربر وارد می‌کند، تأییدشده به تقویم می‌روند."""
    known, rows = kw.load(slug)["keywords"], []
    for head, body in kw.tables(text):
        if {"keyword", "cluster"} <= set(head):
            rows += [(cells[head.index("keyword")], cells[head.index("cluster")]) for cells in body if len(cells) > max(head.index("keyword"), head.index("cluster"))]
    fresh = [(k, c) for k, c in rows if nz.query_key(kw.tidy(k)) and nz.query_key(kw.tidy(k)) not in known]
    if not rows:
        raise ws.WorkspaceError("جدولی با ستون‌های keyword و cluster در جواب پیدا نشد.")
    if not fresh:
        raise ws.WorkspaceError("همهٔ این موضوع‌ها از قبل در کیورد مپ هستند.")
    before = {c["id"] for c in kw.view(slug)["clusters"]}
    taken = {nz.query_key(c["name"]) for c in kw.view(slug)["clusters"]}
    lines = [f"| {k.replace('|', ' ')} | {(c if nz.query_key(kw.tidy(c)) not in taken else k).replace('|', ' ')} | {structure.BLOG} |" for k, c in fresh]
    result = kw.import_text(slug, "\n".join(["| keyword | cluster | section |", "|---|---|---|", *lines]))
    new = [c["id"] for c in kw.view(slug)["clusters"] if c["id"] not in before]
    if chosen and new:
        kw.approve(slug, new)
        if structure.started(structure.load(slug)):
            structure.place(slug, new)
    return {**result, "topics": len(new)}


def import_table(slug: str, playbook: str, text: str, chosen: bool = False) -> dict:
    """chosen یعنی خود کاربر روی وارد کردن زده است، نه یک برنامه از بیرون."""
    if playbook not in IMPORTABLE:
        raise ws.WorkspaceError("جواب این تسک جدولی برای وارد کردن ندارد.")
    if playbook == "blog-ideas":
        return _ideas(slug, text, chosen)
    direct = {"site-structure": structure.import_answer, "site-slugs": rollout.import_slugs, "site-attributes": rollout.import_attributes}.get(playbook)
    if direct:
        return direct(slug, text)
    if not any(re.search(r"(^|[|\t])[\s*`]*keyword[\s*`]*([|\t]|$)", line, re.I) and re.search(r"[|\t]", line) for line in text.splitlines()):
        raise ws.WorkspaceError("جدولی با ستون keyword در جواب پیدا نشد.")
    return kw.import_text(slug, text)


def settled(slug: str, playbook: str) -> bool:
    """کاربر نتیجهٔ این مرحله را تأیید کرده است؛ جواب تازهٔ یک برنامه نباید خودکار جای آن را بگیرد."""
    if playbook in ADDITIVE:
        return False
    if playbook in ("site-structure", "site-slugs"):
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
