"""از توضیح کسب‌وکار به کلمات: متن کاربر در context.md می‌ماند، مدل زبانی فهرست می‌دهد و کاربر از آن انتخاب می‌کند."""
from __future__ import annotations

import re

import answers
import clusters
import intake
import keywords as kw
import normalize as nz
import workspace as ws

PLAYBOOK = "seed-ideas"
MAX_ABOUT = 20_000
SHORT = 12  # کوتاه‌تر از این چیزی به مدل نمی‌گوید


def rows(text: str) -> list[dict]:
    """ردیف‌های جدول جواب مدل، بدون تکرار املایی. جواب بدون جدول کلمات خالی برمی‌گردد."""
    lines = [line for line in text.splitlines() if line.strip() and not line.strip().startswith("```")]
    found, out = kw._entries(text, lines) if lines else None, {}
    for entry in found or []:
        word = kw.tidy(str(entry.get("keyword") or "").strip(" `*"))
        key = nz.query_key(word)
        if key and key not in out and len(word.split()) <= 12:
            out[key] = {"key": key, "keyword": word, "topic": kw.tidy(str(entry.get("topic") or "").strip(" `*")), "intent": kw.tidy(entry.get("intent"))}
    return list(out.values())


def view(slug: str, have: dict) -> dict:
    """چیزی که کاربر گفته و آخرین فهرستی که مدل داده است. have: کلیدهای بانک کلمات."""
    out = {"about": intake.section(slug, "about"), "products": _products(slug), "rows": [], "at": "", "by": ""}
    for answer in answers.load(slug):
        if answer["playbook"] == PLAYBOOK and (found := rows(answer["text"])):
            for row in found:
                row["added"] = row["key"] in have
                row["intent"] = row["intent"] or clusters.analyse(row["keyword"], [])["intent"]
            return {**out, "rows": found, "at": answer["at"], "by": answer.get("by", "")}
    return out


def _products(slug: str) -> list[str]:
    value = intake.line(slug, "products")
    return [p.strip() for p in re.split(r"[،,؛;\n]", value) if p.strip()]


def describe(slug: str, about: str, products: str) -> dict:
    """ذخیرهٔ توضیح کاربر. متن خالی چیزی را که قبلاً نوشته شده پاک نمی‌کند."""
    about, products = about.strip(), intake._items(products)
    if len(about) > MAX_ABOUT:
        raise ws.WorkspaceError("توضیح خیلی بلند است؛ مهم‌ترین بخش‌ها را نگه دارید.")
    if len(about) < SHORT and not products:
        raise ws.WorkspaceError("یک یا دو جمله دربارهٔ کسب‌وکار بنویسید، یا دست‌کم یک محصول یا خدمت.")
    if about:
        intake.put_section(slug, "about", about)
    if products:
        intake.put_line(slug, "products", "، ".join(products))
    return {"ok": True}


def add(slug: str, items: list) -> dict:
    """عبارت‌های انتخاب‌شده با دستهٔ پیشنهادی مدل وارد بانک می‌شوند."""
    return kw.add(slug, items, "ideas")
