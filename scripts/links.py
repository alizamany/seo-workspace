"""لینک داخلی: صفحه‌های نزدیک نتیجه، و صفحه‌های مرتبط همان سایت که باید به آن‌ها لینک بدهند؛ با متن لینک و دلیل.

پیشنهادها از بانک کلمات و کیورد مپ می‌آیند. بودن یا نبودن لینک فقط با خواندن خود صفحه معلوم می‌شود. گذاشتن لینک در وردپرس فقط روی
عبارتی است که همین حالا در متن هست، با تأیید مدیر، و همان لینک با یک کلیک برداشته می‌شود.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from urllib.parse import unquote, urlsplit

import clusters
import content
import focus
import followup
import keywords as kw
import normalize as nz
import onpage
import rollout
import structure
import wordpress as wp
import workspace as ws

NEAR = (3.5, 20)         # بالاتر از این به لینک نیاز ندارد، پایین‌تر از این لینک به‌تنهایی کافی نیست
PER_TARGET, PER_SOURCE = 5, 4
MAX_TARGETS = 40
BATCH = 6
ANCHOR_WORDS = 6
FRESH_DAYS = 28          # کارهای پشت سر هم روی یک صفحه یک اقدام‌اند تا اثرشان با هم سنجیده شود
KIND = {"بلاگ": 1.0, "دسته": 0.9, "لندینگ": 0.9, "خدمت": 0.9, "محلی": 0.9, "صفحه اصلی": 0.8, "محصول": 0.5}
STATES = {"done": "انجام شد", "dismissed": "لازم نیست"}
SHUT = re.compile(r"(?is)<(a|h[1-6]|script|style|button|code|pre|figcaption|label|select|textarea)\b[^>]*>.*?</\1\s*>|<!--.*?-->|<[^>]+>|\[[^\]]*\]")
_lock = threading.RLock()


def load(slug: str) -> dict:
    path = ws.project_dir(slug) / "links.json"
    return {"read": {}, "pairs": {}, **(json.loads(path.read_text("utf-8")) if path.exists() else {})}


def _save(slug: str, data: dict) -> None:
    ws.write_text(ws.project_dir(slug) / "links.json", json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def _pair(source: str, target: str) -> str:
    return hashlib.sha256(f"{source}>{target}".encode()).hexdigest()[:12]


# ---------- پیشنهاد ----------

def _strength(store: dict) -> dict[str, dict]:
    """کلیک و نمایش ۹۰روزهٔ هر صفحه از بانک کلمات، و عبارت‌هایی که گوگل برایشان نشانش می‌دهد."""
    out: dict[str, dict] = {}
    for key, word in store["keywords"].items():
        for row in word.get("pages", []):
            page = nz.listing(row["page"])
            item = out.setdefault(structure.path_key(page), {"url": page, "clicks": 0, "impressions": 0, "words": {}})
            item["clicks"] += row["clicks"]
            item["impressions"] += row["impressions"]
            item["words"][key] = item["words"].get(key, 0) + row["impressions"]
    return out


def _anchors(found: list[dict]) -> list[str]:
    """متن‌های لینک، پرتقاضا اول. عبارت‌های خیلی بلند متن لینک طبیعی نیستند."""
    rows = sorted((k for c in found for k in c["keywords"]), key=lambda k: -max(k.get("impressions") or 0, k.get("volume") or 0))
    names = [k["keyword"].strip("\u200c ") for k in rows]
    return [n for n in dict.fromkeys(names) if len(n.split()) <= ANCHOR_WORDS] or names[:1]


def _found(slug: str) -> list[dict]:
    """صفحهٔ منتشرشدهٔ زیر نظر، تا به سه نتیجهٔ اول نرسیده با هر جایگاهی لینک می‌خواهد."""
    return suggest(ws.load_project(slug), kw.load(slug), kw.view(slug)["clusters"], followup.unfinished(slug))


def _alone(primary: str) -> dict:
    """صفحه‌ای که خوشه‌ای در کیورد مپ ندارد، فقط با عبارت اصلی خودش."""
    return {"id": "", "name": primary, "primary": primary, "topic": None, "position": None, "impressions": 0, "clicks": 0, "volume": None, "keywords": [{"key": nz.query_key(primary), "keyword": primary}]}


def suggest(project: dict, store: dict, found: list[dict], followed: list[dict] = ()) -> list[dict]:
    pages = _strength(store)
    for url in store["pages"]:
        pages.setdefault(structure.path_key(nz.listing(url)), {"url": nz.listing(url), "clicks": 0, "impressions": 0, "words": {}})
    pages = {k: p for k, p in pages.items() if not clusters.FILE.search(urlsplit(p["url"]).path)}
    kind = clusters.kinds_of(sorted(p["url"] for p in pages.values()))
    named = {k: frozenset(clusters.tokenize(re.sub(r"[-/+.]", " ", unquote(urlsplit(p["url"]).path)))) for k, p in pages.items()}
    clusters_by_id = {c["id"]: c for c in found}
    targets: dict[str, dict] = {}
    for page in followed:
        cluster = clusters_by_id.get((page["map"] or {}).get("id"))
        if cluster or page["primary"]:
            targets[structure.path_key(page["url"])] = {"url": page["url"], "found": [cluster or _alone(page["primary"])], "followed": True}
    for c in found:
        if c["bucket"] == "brand" or c["skip"] or c.get("under") or not c["target_url"].startswith("http"):
            continue
        fresh = c["status"] == clusters.STATUSES[3] and c["position"] is None
        if fresh or (c["position"] and NEAR[0] <= c["position"] <= NEAR[1]):
            item = targets.setdefault(structure.path_key(c["target_url"]), {"url": c["target_url"], "found": []})
            if c not in item["found"]:
                item["found"].append(c)
    for item in targets.values():
        item["found"].sort(key=lambda c: -c["impressions"])
        item["reach"] = sum(focus.reach(c) for c in item["found"])
    used: dict[str, int] = {}
    out, room = [], {True: MAX_TARGETS, False: MAX_TARGETS}  # صفحه‌های زیر نظر جای فرصت‌های دیگر را نمی‌گیرند
    for key, item in sorted(targets.items(), key=lambda t: (not t[1].get("followed"), -t[1]["reach"], t[0])):
        if not room[bool(item.get("followed"))]:
            continue
        mine, head = {k["key"]: k["keyword"] for c in item["found"] for k in c["keywords"]}, item["found"][0]
        core = frozenset(t for t in clusters.tokenize(head["primary"]) if t not in clusters.STOP)
        topics = {c["topic"] for c in item["found"]}
        near = {structure.path_key(c["target_url"]): c["name"] for c in found if c["topic"] in topics and not c["skip"] and not c.get("under") and c["bucket"] != "brand"}
        rows = []
        for other, page in pages.items():
            if other == key:
                continue
            shared = {w: n for w, n in page["words"].items() if w in mine}
            if shared:
                best = max(shared, key=shared.get)
                weight, why, anchor = 3 + min(1, sum(shared.values()) / 500), f"گوگل این صفحه را هم برای «{mine[best]}» نشان می‌دهد", mine[best]
            elif other in near:
                weight, why, anchor = 2, f"هم‌موضوع است: {near[other]}", ""
            elif core and core <= named[other]:
                weight, why, anchor = 1.5, "دربارهٔ همین موضوع است", ""
            else:
                continue
            section = kind(page["url"])
            if section == "محصول" and not page["impressions"]:
                continue  # محصول از راه دسته‌اش لینک می‌گیرد و لینک از صفحهٔ دیده‌نشده کمکی نمی‌کند
            rows.append({"key": other, "url": page["url"], "section": section, "clicks": page["clicks"], "impressions": page["impressions"], "why": why, "anchor": anchor,
                         "_score": weight * (0.3 if re.search(r"/(product-)?tag/", other) else KIND.get(section, 0.7)) * (1 + math.log10(1 + page["clicks"] * 10 + page["impressions"]))})
        rows.sort(key=lambda r: (-r["_score"], r["key"]))
        words, picked = _anchors(item["found"]), []
        for row in rows:
            if len(picked) == PER_TARGET:
                break
            if used.get(row["key"], 0) >= PER_SOURCE:
                continue
            used[row["key"]] = used.get(row["key"], 0) + 1
            # متن لینک‌ها یکسان نباشد: عبارت خود صفحهٔ مبدأ، وگرنه نوبتی از عبارت‌های خوشه
            if not row["anchor"] or len(row["anchor"].split()) > ANCHOR_WORDS:
                row["anchor"] = words[len(picked) % min(4, len(words))]
            del row["_score"]
            picked.append({"id": _pair(row["key"], key), **row})
        if picked:
            out.append({"key": key, "url": item["url"], "name": head["name"], "position": head["position"], "impressions": sum(c["impressions"] for c in item["found"]), "reach": item["reach"], "followed": bool(item.get("followed")),
                        "words": words[:12], "links": picked})
            room[bool(item.get("followed"))] -= 1
    return out


# ---------- خواندن صفحه‌های مبدأ ----------

GAP = r"(?:[\s\u200c]|&nbsp;|&zwnj;|&#8204;)+"
ALIKE = {"ی": "[یيىئ]", "ک": "[کك]", "ه": "[هة]", "ا": "[اآأإ]", "آ": "[اآ]"}


def pattern(phrase: str) -> re.Pattern:
    """همان عبارت با ی و ک عربی، نیم‌فاصله یا فاصله؛ نه وسط واژهٔ دیگر."""
    parts = ["".join(ALIKE.get(ch, re.escape(ch)) for ch in word) for word in re.split(r"[\s\u200c]+", phrase.strip("\u200c ")) if word]
    return re.compile(r"(?<![\w\u200c])" + GAP.join(parts) + r"(?![\w\u200c])", re.I)


def says(text: str, words: list[str]) -> str:
    """نخستین عبارت صفحهٔ هدف که همین حالا در متن مبدأ هست."""
    return next((m[0] for w in words if (m := pattern(w).search(text))), "")


def _look(slug: str, project: dict, source: str, targets: list[dict], linked: bool) -> dict:
    try:
        page = onpage.read(project, source)
        inside, text = {structure.path_key(u) for u in page["inside"]}, page["text"]
    except ws.WorkspaceError as exc:
        if not linked:
            return {"error": str(exc)}
        try:  # فایروال جلوی خواندن صفحه را گرفته؛ متن را از خود وردپرس می‌خوانیم
            there = _there(slug, source)
        except ws.WorkspaceError:
            there = None
        if not there:
            return {"error": str(exc)}
        raw = content._raw(there[1])
        inside = {structure.path_key(html.unescape(u)) for u in re.findall(r"<a\b[^>]*?href=[\"']([^\"']+)", raw, re.I) if u.startswith("/") or kw._own_url(project, u)}
        text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    return {"error": "", "to": sorted(inside), "says": {t["key"]: phrase for t in targets if (phrase := says(text, t["words"]))}}


def check(slug: str, again: bool = False) -> dict:
    """چند صفحهٔ مبدأ بعدی خوانده می‌شود. اگر فایروال رد کند، همان‌جا می‌ایستد."""
    project = ws.load_project(slug)
    if project.get("sample"):
        raise ws.WorkspaceError("پروژهٔ نمونه سایت واقعی ندارد.")
    found = _found(slug)
    with _lock:
        data = load(slug)
        if again:
            data["read"] = {}
            _save(slug, data)
    by_source: dict[str, list] = {}
    for target in found:
        for row in target["links"]:
            by_source.setdefault(row["key"], [row["url"]]).append(target)
    waiting = [k for k in by_source if k not in data["read"]]
    linked = bool(wp.info(slug))
    with ThreadPoolExecutor(3) as pool:
        got = list(pool.map(lambda k: (k, _look(slug, project, by_source[k][0], by_source[k][1:], linked)), waiting[:BATCH]))
    blocked = next((r["error"] for _, r in got if r["error"].startswith(("فایروال", "سایت به‌جای"))), "")
    with _lock:
        data = load(slug)
        for key, result in got:
            if not (blocked and result["error"]):
                data["read"][key] = {"at": structure._now(), **result}
        data["blocked"] = blocked
        _save(slug, data)
    return {"read": len(data["read"]), "left": 0 if blocked else max(0, len(waiting) - BATCH), "blocked": blocked}


# ---------- نمایش و ثبت ----------

def view(slug: str) -> dict:
    project, store, data = ws.load_project(slug), kw.load(slug), load(slug)
    found = _found(slug)
    seen, closed = set(), 0
    for target in found:
        for row in target["links"]:
            read, saved = data["read"].get(row["key"]), data["pairs"].get(row["id"])
            row["state"] = saved["state"] if saved else "unknown" if not read else "error" if read["error"] else "linked" if target["key"] in read["to"] else "missing"
            row["error"] = read["error"] if read else ""
            row["says"] = (read or {}).get("says", {}).get(target["key"], "")
            row["label"] = nz.display_url(row["url"])
            row["placed"] = bool(saved and saved.get("tag"))
            seen.add(row["key"])
            closed += row["state"] in ("linked", "done", "dismissed")
        target["label"] = nz.display_url(target["url"])
        target["links"].sort(key=lambda r: ({"missing": 0 if r["says"] else 1, "unknown": 2, "error": 3}.get(r["state"], 4)))
    site = wp.info(slug)
    # کاری که انجام شده، حتی اگر با دادهٔ تازه دیگر پیشنهاد نشود، در فهرست می‌ماند
    known = {row["id"] for t in found for row in t["links"]}
    past = [{"id": i, **{k: p.get(k, "") for k in ("state", "at", "anchor")}, "source": nz.display_url(p["source"]), "target": nz.display_url(p["target"]), "placed": bool(p.get("tag")), "current": i in known}
            for i, p in sorted(data["pairs"].items(), key=lambda x: x[1]["at"], reverse=True)]
    return {"targets": found, "past": past, "sources": len(seen), "read": sum(k in data["read"] for k in seen), "closed": closed, "total": sum(len(t["links"]) for t in found), "blocked": data.get("blocked", ""),
            "wordpress": bool(site), "ip": wp._own_ip() if data.get("blocked") else "", "sample": bool(project.get("sample")), "gsc": bool(store["gsc_range"])}


def _find(slug: str, ident: str) -> tuple[dict, dict]:
    for target in _found(slug):
        for row in target["links"]:
            if row["id"] == ident:
                return target, row
    raise ws.WorkspaceError("این پیشنهاد با دادهٔ فعلی پیدا نشد. صفحه را تازه کنید.")


def mark(slug: str, ids: list, state: str) -> dict:
    """انجام‌شده، لازم نیست، یا برگرداندن به فهرست."""
    if state and state not in STATES:
        raise ws.WorkspaceError("این وضعیت شناخته نشد.")
    done: dict[str, int] = {}
    for ident in map(str, ids):
        if state:
            target, row = _find(slug, ident)
            entry = {"state": state, "at": structure._now(), "source": row["url"], "target": target["url"], "anchor": row["anchor"]}
        with _lock:
            data = load(slug)
            if state:
                data["pairs"][ident] = {**data["pairs"].get(ident, {}), **entry}
            elif data["pairs"].get(ident, {}).get("tag"):
                raise ws.WorkspaceError("این لینک را ابزار در سایت گذاشته است؛ برای برگرداندن «برداشتن لینک» را بزنید.")
            else:
                data["pairs"].pop(ident, None)
            _save(slug, data)
        if state == "done":
            done[target["url"]] = done.get(target["url"], 0) + 1
    for url, count in done.items():
        _tell(slug, url, count)
    return {"ok": True}


def _tell(slug: str, url: str, count: int) -> None:
    """لینک‌های یک صفحه در «اقدام‌ها» یک کار حساب می‌شوند تا اثرشان بعد از دو هفته سنجیده شود."""
    import actions
    project = ws.load_project(slug)
    if not project["gsc"] or project.get("sample"):
        return
    old = actions.load(slug).get(actions._key(url)) or {}
    recent = old.get("status") == "done" and old["done_at"] >= (date.today() - timedelta(days=FRESH_DAYS)).isoformat()
    found = re.search(r"(\d+) لینک داخلی اضافه شد", old.get("note", "")) if recent else None
    text = f"{count + int(found[1] if found else 0)} لینک داخلی اضافه شد"
    note = old["note"].replace(found[0], text) if found else "؛ ".join(filter(None, [old.get("note", "") if recent else "", text]))
    try:
        actions.change(slug, {"url": url, "status": "done", "note": note, **({"done_at": old["done_at"]} if recent else {})})
    except ws.WorkspaceError:
        pass  # ثبت نشدن اقدام نباید لینک موفق را خطا نشان دهد


# ---------- گذاشتن لینک در وردپرس ----------

def _there(slug: str, url: str) -> tuple[str, dict] | None:
    shop = (wp.info(slug) or {}).get("shop")
    return wp.locate(wp.client(slug), "post", url, None, tuple(k for k in ("page", "product_cat", "product", "category") if shop or not k.startswith("product")))


def spot(raw: str, words: list[str]) -> tuple[int, int] | None:
    """جای نخستین عبارت مناسب در متن؛ داخل لینک، تیتر، کد و تگ حساب نمی‌شود."""
    shut = [m.span() for m in SHUT.finditer(raw)]
    for word in words:
        for m in pattern(word).finditer(raw):
            if not any(a < m.end() and m.start() < b for a, b in shut):
                return m.span()
    return None


def insert(slug: str, ident: str, sure: bool = False) -> dict:
    """بدون sure فقط پیش‌نمایش: کدام عبارت در کجای متن لینک می‌شود. با sure همان یک لینک در سایت گذاشته می‌شود."""
    with rollout._Alone(slug, "build"):
        target, row = _find(slug, ident)
        site, client = wp.info(slug), wp.client(slug)
        there = _there(slug, row["url"])
        if not there:
            raise ws.WorkspaceError("این صفحه در وردپرس پیدا نشد؛ شاید با قالب یا افزونهٔ دیگری ساخته شده است. لینک را دستی بگذارید.")
        kind, found = there
        term, raw = kind in wp.TERMS, content._raw(found)
        if term and not site["helper"]:
            raise ws.WorkspaceError("برای نوشتن در متن دسته، اول «افزونهٔ کمکی» را از «ساخت در سایت» نصب کنید.")
        if not term and any(mark_ in raw + str((found.get("content") or {}).get("rendered") or "") for mark_ in content.BUILDERS):
            raise ws.WorkspaceError("این صفحه با صفحه‌ساز (مثل Elementor) چیده شده است. لینک را در خود صفحه‌ساز بگذارید.")
        need = wp.NEEDS.get(kind)
        if need and need not in site["can"]:
            raise ws.WorkspaceError(f"کاربر وردپرس اجازهٔ نوشتن {wp.TITLES[kind]} را ندارد.")
        if any(structure.path_key(html.unescape(u)) == target["key"] for u in re.findall(r"<a\b[^>]*?href=[\"']([^\"']+)", raw, re.I)):
            _keep(slug, row["key"], target["key"])
            return {"there": True}
        at = spot(raw, list(dict.fromkeys([row["anchor"], *target["words"]])))
        if not at:
            return {"missing": True, "edit": _edit(site, kind, found["id"])}
        phrase = raw[at[0]:at[1]]
        plain = lambda text: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>|<[^>]*$|^[^<]*>", " ", text)))
        shown = {"phrase": html.unescape(phrase), "before": plain(raw[max(0, at[0] - 160):at[0]])[-90:], "after": plain(raw[at[1]:at[1] + 160])[:90], "kind": wp.TITLES[kind], "live": term or found.get("status") == "publish"}
        if not sure:
            return shown
        tag = f'<a href="{html.escape(kw.canonical(target["url"]))}">{phrase}</a>'
        text = raw[:at[0]] + tag + raw[at[1]:]
        saved = client.call("POST", f"{wp.PATHS[kind]}/{found['id']}", {"description" if term else "content": text}, context="edit", _fields=wp.FIELDS)
        kept = re.search(re.escape(tag[:tag.index(">")]) + r"[^>]*>" + re.escape(phrase) + "</a>", content._raw(saved))
        if not kept:
            raise ws.WorkspaceError("وردپرس متن را ذخیره کرد ولی لینک را نگه نداشت. دسترسی کاربر یا افزونه‌های امنیتی را بررسی کنید.")
        with _lock:
            data = load(slug)
            data["pairs"][ident] = {"state": "done", "at": structure._now(), "source": row["url"], "target": target["url"], "anchor": html.unescape(phrase), "tag": kept[0], "phrase": phrase, "type": kind, "wp": found["id"]}
            _save(slug, data)
        rollout.note(slug, f"لینک «{html.unescape(phrase)}» به «{target['name']}» اضافه شد", row["url"])
    _tell(slug, target["url"], 1)
    return {"ok": True, **shown}


def _keep(slug: str, source: str, target: str) -> None:
    with _lock:
        data = load(slug)
        read = data["read"].setdefault(source, {"at": structure._now(), "error": "", "to": [], "says": {}})
        read.update(error="", to=sorted({*read.get("to", []), target}))
        read.setdefault("says", {})
        _save(slug, data)


def _edit(site: dict, kind: str, ident: int) -> str:
    root = site["url"].rstrip("/") + "/wp-admin/"
    return root + (f"term.php?taxonomy={kind}&tag_ID={ident}" if kind in wp.TERMS else f"post.php?post={ident}&action=edit")


def undo(slug: str, ident: str) -> dict:
    """برداشتن همان لینک؛ بقیهٔ متن، حتی اگر بعد از آن ویرایش شده باشد، دست نمی‌خورد."""
    with rollout._Alone(slug, "build"):
        entry = load(slug)["pairs"].get(ident) or {}
        if not entry.get("tag"):
            raise ws.WorkspaceError("این لینک را ابزار نگذاشته است.")
        client = wp.client(slug)
        found = wp.one(client, entry["type"], entry["wp"])
        raw = content._raw(found) if found else ""
        if entry["tag"] in raw:
            client.call("POST", f"{wp.PATHS[entry['type']]}/{entry['wp']}", {"description" if entry["type"] in wp.TERMS else "content": raw.replace(entry["tag"], entry["phrase"], 1)}, _fields="id")
            rollout.note(slug, f"لینک «{entry['anchor']}» برداشته شد", entry["source"])
        with _lock:
            data = load(slug)
            data["pairs"].pop(ident, None)
            _save(slug, data)
        return {"ok": True, "gone": entry["tag"] not in raw}
