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

IMPORTABLE = ("map-review", "site-structure", "site-slugs", "site-attributes", "blog-ideas")
EDITED = "ویرایش شما"
ADDITIVE = ("site-attributes", "blog-ideas")  # فقط اضافه می‌کنند و چیزی را که کاربر تأیید کرده عوض نمی‌کنند


def _version(slug: str, cluster: str) -> dict | None:
    """آخرین نسخهٔ متن یک صفحه. اگر کاربر بعد از جواب مدل دستی عوضش کرده، همان ویرایش هم یک نسخه می‌شود تا با متن تازه از بین نرود."""
    last = answers.latest(slug, content.PLAYBOOK, cluster)
    row = next((r for r in content._items(slug) if r["id"] == cluster), None)
    item = row and row["item"]
    if not item or not item["body"]:
        return last
    now = content.as_answer(item)
    same = next((a for a in answers.load(slug) if a["playbook"] == content.PLAYBOOK and a.get("cluster") == cluster and _reads(a["text"]) == now), None)
    if same and same["id"] == last["id"]:
        return last
    return answers.find(slug, answers.add(slug, content.PLAYBOOK, row["name"], now, cluster=cluster, by=same.get("by", "") if same else EDITED)["id"])


def _reads(text: str) -> str:
    """متنی که از یک جواب در صفحه می‌نشیند؛ خالی یعنی قالب جواب خوانده نمی‌شود."""
    try:
        return content.as_answer(content.parse(text))
    except ws.WorkspaceError:
        return ""


def feedback(slug: str, text: str, answer_id: str = "", cluster: str = "", keep_rule: bool = False) -> dict:
    """بازخورد روی آخرین جواب. از این به بعد بستهٔ همان تسک، جواب قبلی و بازخورد را هم دارد تا مدل اصلاح کند، نه از نو بنویسد."""
    entry = answers.find(slug, answer_id) if answer_id else answers.latest(slug, content.PLAYBOOK, cluster)
    if text.strip():
        if entry and answers.latest(slug, entry["playbook"], entry.get("cluster", ""), entry["subject"])["id"] != entry["id"]:
            raise ws.WorkspaceError("نسخهٔ تازه‌تری از این جواب هست؛ صفحه را تازه کنید و روی همان بازخورد بدهید.")
        page = entry.get("cluster", "") if entry and entry["playbook"] == content.PLAYBOOK else "" if entry else cluster
        if page:
            entry = _version(slug, page)
            if content.approved(slug, page):  # متن تأییدشده با جواب تازه عوض نمی‌شود؛ خواستن اصلاح یعنی دیگر تأییدشده نیست
                content.approve(slug, [page], on=False)
    if not entry:
        raise ws.WorkspaceError("هنوز جوابی نیست که روی آن بازخورد بدهید.")
    if keep_rule and text.strip():
        ws.add_rules(slug, text)
    return {"id": answers.feedback(slug, entry["id"], text)["id"]}


def pending(slug: str, options: dict) -> dict | None:
    """جواب قبلی همین تسک، اگر کاربر رویش بازخورد نوشته و هنوز نسخهٔ تازه‌ای نرسیده است."""
    if not options.get("playbook"):
        return None
    cluster = options.get("cluster") or ""
    last = answers.latest(slug, options["playbook"], cluster, subject(slug, options))
    if not last or not last.get("feedback"):
        return None
    if options["playbook"] == content.PLAYBOOK:
        item = content.load(slug).get(cluster)
        if not item or item.get("approved_at"):  # کاربر بعد از بازخورد، خودش متن را تأیید کرده است
            return None
        return {**last, "text": content.as_answer(item)}  # ویرایش دستی بعد از بازخورد هم به مدل می‌رسد
    return last


def wishes(slug: str) -> dict[str, list[str]]:
    """صفحه‌هایی که بازخوردشان هنوز منتظر نسخهٔ تازه است، با تسک‌هایشان."""
    out = {cid: [p for p in books if pending(slug, {"playbook": p, "cluster": cid})] for cid, books in answers.waiting(slug).items()}
    return {cid: books for cid, books in out.items() if books}


def kept(slug: str, playbook: str) -> list[dict]:
    """جواب‌های یک تسک. latest آخرین جواب هر صفحه یا موضوع است و place می‌گوید متنش در صفحه نشسته یا نه."""
    out, seen, pages = [], set(), content.load(slug) if playbook == content.PLAYBOOK else {}
    for a in answers.view(slug, playbook):
        key = a.get("cluster") or a["subject"]
        entry = {**a, "latest": key not in seen}
        seen.add(key)
        if playbook == content.PLAYBOOK and a.get("cluster") and entry["latest"]:
            item = pages.get(a["cluster"])
            entry["place"] = "held" if a.get("held") else "unread" if not item or not _reads(a["text"]) else "approved" if item.get("approved_at") else "review"
        entry["waiting"] = bool(entry["latest"] and a.get("feedback") and entry.get("place") != "approved")
        out.append(entry)
    return out


def use(slug: str, answer_id: str) -> dict:
    """یکی از نسخه‌های متن دوباره در صفحه می‌نشیند و منتظر تأیید می‌ماند."""
    entry = answers.find(slug, answer_id)
    if entry["playbook"] != content.PLAYBOOK or not entry.get("cluster"):
        raise ws.WorkspaceError("این جواب متن یک صفحه نیست.")
    _version(slug, entry["cluster"])
    content.take(slug, entry["cluster"], entry["text"], str(entry.get("by") or ""))
    return {"ok": True}


def keep(slug: str, playbook: str, subject: str, text: str, cluster: str = "", **source) -> dict:
    held = bool(cluster and playbook == content.PLAYBOOK and source.get("app") and content.approved(slug, cluster))
    if cluster and playbook == content.PLAYBOOK and text.strip() and not held:
        _version(slug, cluster)
    kept = answers.add(slug, playbook, subject, text, cluster=cluster, **source)
    if cluster and playbook in pack_context.BRIEFS:
        kw.mark_brief(slug, cluster)
    if cluster and playbook == content.PLAYBOOK:
        # برنامه متن تأییدشدهٔ کاربر را عوض نمی‌کند؛ خود جواب در هر حال ذخیره شده است
        if held:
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
            return " | ".join(filter(None, (entry["subject"], options.get("playbook") in ("reportage-brief", "reportage-article") and (options.get("medium") or (entry["media"][0]["host"] if len(entry["media"]) == 1 else "")))))
    if options.get("url") or options.get("query"):
        return str(options.get("url") or options.get("query")).strip()
    if options.get("cluster"):
        return next((c["name"] for c in kw.view(slug)["clusters"] if c["id"] == options["cluster"]), "")
    return ""
