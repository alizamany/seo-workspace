"""JSON-LD هر صفحه از روی جای آن در درخت سایت و متن نوشته‌شده. فقط چیزی وارد کد می‌شود که در خود صفحه هم دیده می‌شود.

گوگل از مه ۲۰۲۶ برای FAQ نتیجهٔ غنی نشان نمی‌دهد؛ FAQPage فقط کمک می‌کند پرسش و پاسخ صفحه بهتر فهمیده شود.
"""
from __future__ import annotations

import json
import re
from urllib.parse import quote, unquote

import structure
import tracker

HOME = {"fa": "خانه", "de": "Startseite", "en": "Home"}
FAQ = re.compile(r"پرسش|سؤال|سوال|\bFAQ\b|häufig|frequently asked|common questions", re.I)
BLANK = re.compile(r"\[(?:تکمیل|نیاز به تأیید|نیاز به تایید|ergänzen|bitte ergänzen|to fill|to confirm|todo|placeholder)[^\]]*\](?!\()", re.I)  # جای خالی متن


def base(project: dict) -> str:
    found = re.match(r"https?://[^/]+", project["site_url"])
    return found[0] if found else f"https://{tracker.host(project['site_url'])}"


def absolute(site: str, url: str) -> str:
    return url if url.startswith("http") else site + quote(unquote(url), safe="/-_.~")


def plain(text: str) -> str:
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return re.sub(r"\s+", " ", re.sub(r"\*\*|__|`|<!--.*?-->|^\s*(?:[-*]|\d+[.)])\s+", "", text, flags=re.M)).strip()


def questions(body: str) -> list[tuple[str, str]]:
    """پرسش‌های بخش FAQ متن با پاسخشان: تیترهای زیر آن بخش یا سطرهای پررنگی که علامت سؤال دارند."""
    out: list[list] = []
    section = 0
    for line in body.splitlines():
        head, bold = re.match(r"(#{2,5})\s+(.+)", line), re.fullmatch(r"\s*\*\*(.+?[؟?])\s*\*\*\s*:?\s*", line)
        if head:
            depth, title = len(head[1]), plain(head[2])
            if FAQ.search(title) and title[-1:] not in "؟?":
                section = depth
            elif section and depth <= section:
                section = 0
            elif section:
                out.append([title, []])
        elif section and bold:
            out.append([plain(bold[1]), []])
        elif section and out and line.strip() and not line.lstrip().startswith("|"):
            out[-1][1].append(line)
    pairs = [(ask, plain("\n".join(answer))) for ask, answer in out]
    return [(ask, answer) for ask, answer in pairs if answer and not BLANK.search(ask + answer)]


def trail(key: str, rows: dict[str, dict]) -> list[dict]:
    """از ریشه تا خود صفحه؛ rows همان درخت تأییدشده است."""
    out, seen = [], set()
    while key and key != "/" and key in rows and key not in seen:
        seen.add(key)
        out.append(rows[key])
        key = rows[key]["parent"]
    return out[::-1]


def build(project: dict, row: dict, item: dict, rows: dict[str, dict], built: dict[str, dict]) -> dict:
    site, lang, live = base(project), project["language"], item.get("site") or {}
    key = structure.path_key(row["target_url"])
    address = lambda k, url: (built.get(k) or {}).get("url") or absolute(site, url)
    page = live.get("url") if live.get("status") == "publish" else address(key, row["target_url"])
    blocks, name = [], item["h1"] or row["name"]
    if key != "/":
        path = trail(key, rows)[:-1]
        steps = [(HOME[lang], site + "/"), *((n["title"], address(n["key"], n["url"])) for n in path), (name, page)]
        blocks.append({"@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": n, "name": title, "item": url} for n, (title, url) in enumerate(steps, 1)]})
    if row["section"] == structure.BLOG:
        shots = [i["media"]["url"] for i in item["images"] if i.get("media") and i["media"].get("url")]
        owner = {"@type": "Organization", "name": project["name"], "url": site + "/"}
        blocks.append({"@type": "Article", "headline": name[:110], **({"description": item["meta"]} if item["meta"] else {}), "inLanguage": lang, "mainEntityOfPage": page, **({"image": shots} if shots else {}),
                       **({"datePublished": live.get("first") or live["at"], "dateModified": live["at"]} if live.get("status") == "publish" and live.get("at") else {}), "author": owner, "publisher": owner})
    asked = questions(item["body"])
    if len(asked) > 1:
        blocks.append({"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": ask, "acceptedAnswer": {"@type": "Answer", "text": answer}} for ask, answer in asked]})
    return {"types": [b["@type"] for b in blocks], "questions": len(asked), "code": code(blocks)}


def code(blocks: list[dict]) -> str:
    """بستن تگ در خود متن هم ممکن است؛ برای همین </ در JSON می‌شکند."""
    return "\n".join('<script type="application/ld+json">\n' + json.dumps({"@context": "https://schema.org", **b}, ensure_ascii=False, indent=2).replace("</", "<\\/") + "\n</script>" for b in blocks)
