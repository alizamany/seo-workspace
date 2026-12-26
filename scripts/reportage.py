"""رپورتاژ: کلمه‌ها و صفحه‌های هدف، رسانه از تریبون و سئو سیگنال، انکرتکست، عنوان، بریف و متن.

ترتیب کار هر رسانه در STEPS است و gate() نمی‌گذارد مرحله‌ای پیش از قبلی‌اش به مدل برود.

این بخش فقط جست‌وجو می‌کند. ساخت کمپین و سفارش در تریبون عمداً در فهرست ابزارهای مجاز نیست.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import secrets
import threading
from datetime import date, datetime, timedelta, timezone

import answers
import clusters
import keywords as kw
import linkplan
import mcp_client
import normalize as nz
import render_html
import review
import tracker
import workspace as ws

MAX_ITEMS = 100
MAX_MEDIA = 20
SEARCH_ROWS = 40
SIGNAL_DAYS = 30          # هر پیشنهاد سئو سیگنال از سقف روزانه کم می‌کند
MATCH_IN_TRIBOON = 8      # رسانهٔ هم‌موضوع که قیمت و شرایطش در تریبون هم خوانده می‌شود
MAX_KEYWORDS = 4
SHARED_HOSTS = ("google.com", "blogspot.com", "medium.com", "wordpress.com", "github.io")
DETAILS = 8               # سقف get_plan_details در هر درخواست
MAX_TARGETS = 5
MAX_RULES = 3000
FILTERS = {"min_index_rate": "حداقل ایندکس", "min_organic_traffic": "حداقل ترافیک", "category": "دستهٔ رسانه", "topics": "موضوع", "min_follow": "حداقل لینک فالو", "max_price": "حداکثر قیمت"}
ARGS = {"category": "category_ids", "topics": "thematic_category_ids", "min_follow": "min_follow_back_link"}
NUMBERS = ("price", "traffic", "index_rate", "healthy_rate", "spam", "authority", "max_word", "max_image", "follow", "nofollow", "hours")
HEADERS = {"host": ("domain", "دامنه", "url", "آدرس"), "name": ("website", "رسانه", "media"), "plan_id": ("plan_id",), "plan": ("plan", "plan_title", "پلن"),
           "price": ("price", "قیمت"), "traffic": ("organic_traffic", "ترافیک"), "index_rate": ("index_rate", "ایندکس"), "max_word": ("max_word", "سقف کلمه"),
           "follow": ("max_follow_link", "max_follow_back_link", "لینک فالو"), "reason": ("reason", "دلیل")}
# مرحله‌های هر رسانه و کاری که در آن مانده است
STEPS = {"anchors": "انکرتکست", "title": "عنوان", "brief": "بریف", "approve": "تأیید بریف", "text": "متن", "publish": "انتشار", "done": "منتشر شد"}
# چیزهایی که کاربر برای رسانه ساخته و با افزودن دوبارهٔ همان رسانه نباید پاک شود
MINE = {"anchors": [], "title": "", "ideas": [], "approved": None, "published": "", "published_at": ""}
_lock = threading.RLock()


def load(slug: str) -> dict:
    path = ws.project_dir(slug) / "reportage.json"
    data = {"items": [], "signal": {}, "rules": {}, "policy": linkplan.POLICY, **(json.loads(path.read_text("utf-8")) if path.exists() else {})}
    data["items"] = [_full(slug, i) for i in data["items"]]
    data["signal"] = {k: {**v, "rows": [{"topics": [], **row} for row in v["rows"]]} for k, v in data["signal"].items()}
    return data


def _full(slug: str, entry: dict) -> dict:
    """رپورتاژهای ساخته‌شده با نسخهٔ قبلی یک صفحه و یک عبارت داشتند."""
    if "targets" not in entry:
        entry = {**entry, "subject": f"{entry['url']} | {entry['keyword']}", "targets": [{"url": entry["url"], "words": [entry["keyword"]]}],
                 "types": list(linkplan.TYPES), "brand": linkplan.brand_name(ws.load_project(slug)), "note": "", "topics": None}
    return {**entry, "media": [{**MINE, "topics": [], **m} for m in entry["media"]]}


def _save(slug: str, data: dict) -> None:
    ws.write_text(ws.project_dir(slug) / "reportage.json", json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def item(slug: str, item_id: str) -> dict:
    found = next((i for i in load(slug)["items"] if i["id"] == item_id), None)
    if not found:
        raise ws.WorkspaceError("این رپورتاژ پیدا نشد.")
    return found


def _change(slug: str, item_id: str, work) -> dict:
    with _lock:
        data = load(slug)
        for entry in data["items"]:
            if entry["id"] == item_id:
                work(entry)
                _save(slug, data)
                return {"ok": True}
    raise ws.WorkspaceError("این رپورتاژ پیدا نشد.")


# ---------- صفحهٔ هدف ----------

def targets_of(slug: str, dashboard: dict | None = None) -> list[dict]:
    """صفحه‌هایی که به نتیجه نزدیک‌اند؛ بدون سرچ کنسول، خوشه‌های کیورد مپ."""
    project, dashboard = ws.load_project(slug), dashboard or nz.build_dashboard(slug)
    brands = [nz.query_key(b) for b in project["brand_terms"]]
    pages: dict[str, list] = {}
    for r in dashboard["striking"]:
        if not any(b and b in nz.query_key(r["query"]) for b in brands):
            pages.setdefault(kw.canonical(r["page"]), []).append(r)
    out = []
    for url, rows in pages.items():
        rows.sort(key=lambda r: -r["impressions"])
        out.append({"url": url, "label": nz.display_url(url), "keyword": rows[0]["query"], "position": rows[0]["position"], "impressions": sum(r["impressions"] for r in rows),
                    "volume": None, "related": [r["query"] for r in rows[1:6]]})
    out.sort(key=lambda t: -t["impressions"])
    if not out:
        store = kw.load(slug)
        out = [{"url": c["target_url"], "label": nz.display_url(c["target_url"]), "keyword": c["primary"], "position": None, "impressions": None, "volume": c["volume"],
                "related": [k["keyword"] for k in c["keywords"][1:6]]} for c in kw.build(project, store)["clusters"] if c["bucket"] != "brand" and c["target_url"] and not c["skip"]]
    return out[:12]


def _setup(slug: str, targets, types, brand: str, note: str) -> dict:
    """صفحه‌ها با کلمه‌هایشان، نوع لینک‌ها، نام برند و توضیح؛ کلمهٔ بدون صفحه فقط برای پیدا کردن رسانه می‌ماند."""
    project, known, pages, loose = ws.load_project(slug), review._known(slug), {}, []
    for t in targets if isinstance(targets, list) else []:
        words = [w for w in map(kw.tidy, t.get("words") or []) if w]
        if not str(t.get("url") or "").strip():
            loose += words
            continue
        page = pages.setdefault(review.resolve(project, known, str(t["url"]).rstrip("* ")), [])
        page += [w for w in words if nz.query_key(w) not in map(nz.query_key, page)]
    if not pages or not all(pages.values()):
        raise ws.WorkspaceError("برای هر صفحهٔ هدف دست‌کم یک کلمه لازم است." if pages else "دست‌کم برای یک کلمه، صفحهٔ هدف را مشخص کنید.")
    if len(pages) > MAX_TARGETS:
        raise ws.WorkspaceError(f"هر رپورتاژ حداکثر {MAX_TARGETS} صفحهٔ هدف می‌گیرد؛ بقیه را در رپورتاژ دیگری بگذارید.")
    chosen = [t for t in linkplan.TYPES if t in (types if isinstance(types, list) else linkplan.TYPES)]
    if not chosen:
        raise ws.WorkspaceError("دست‌کم یک نوع لینک یا منشن انتخاب کنید.")
    brand = kw.tidy(brand) or linkplan.brand_name(project)
    if not brand and set(chosen) <= {"brand", "mention", "brand_exact"}:
        raise ws.WorkspaceError("برای برند منشن، نام برند را بنویسید.")
    goals = [{"url": u, "words": w[:linkplan.MAX_WORDS]} for u, w in pages.items()]
    return {"url": goals[0]["url"], "keyword": goals[0]["words"][0], "targets": goals, "types": chosen, "brand": brand, "note": note.strip()[:2000], "loose": loose[:linkplan.MAX_WORDS]}


def create(slug: str, url: str = "", keyword: str = "", targets=None, types=None, brand: str = "", note: str = "") -> dict:
    """با فهرست صفحه‌ها و کلمه‌ها، یا فقط یک صفحه و یک عبارت."""
    if not targets and not kw.tidy(keyword):
        raise ws.WorkspaceError("عبارت اصلی رپورتاژ را بنویسید.")
    made = _setup(slug, targets or [{"url": url, "words": [keyword]}], types, brand, note)
    loose = made.pop("loose")
    near = {t["url"]: t["related"] for t in targets_of(slug)}
    own = {nz.query_key(w) for t in made["targets"] for w in t["words"]}
    related = [w for w in dict.fromkeys(kw.tidy(k) for k in (*loose, *(r for t in made["targets"] for r in near.get(t["url"], [])))) if w and nz.query_key(w) not in own][:8]
    with _lock:
        data = load(slug)
        if len(data["items"]) >= MAX_ITEMS:
            raise ws.WorkspaceError(f"سقف رپورتاژهای هر پروژه {MAX_ITEMS} مورد است.")
        key = secrets.token_hex(5)
        # موضوع جواب‌ها ثابت می‌ماند تا با ویرایش کلمه‌ها بریف و متن گم نشود
        words = "، ".join([w for t in made["targets"] for w in t["words"]][:4])
        data["items"].insert(0, {"id": key, "subject": f"{words[:300]} ({key[:4]})", **made, "related": related, "topics": None, "budget": None, "media": [],
                                 "created": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        _save(slug, data)
    return {"id": key}


def setup(slug: str, item_id: str, targets, types, brand: str, note: str) -> dict:
    made = _setup(slug, targets, types, brand, note)
    loose = made.pop("loose")
    return _change(slug, item_id, lambda i: i.update(made, related=list(dict.fromkeys([*loose, *i["related"]]))[:8]))


def match(slug: str, text: str) -> dict:
    words = linkplan.split_words(text)
    if not words:
        raise ws.WorkspaceError("کلمه‌ها را بنویسید؛ هر کلمه در یک خط یا با «،» جدا شده.")
    return {"words": linkplan.match(slug, words)}


def set_policy(slug: str, text: str) -> dict:
    with _lock:
        data = load(slug)
        data["policy"] = text.strip()[:MAX_RULES]
        _save(slug, data)
    return {"ok": True}


def remove(slug: str, item_id: str) -> dict:
    with _lock:
        data = load(slug)
        data["items"] = [i for i in data["items"] if i["id"] != item_id]
        _save(slug, data)
    return {"ok": True}


def set_budget(slug: str, item_id: str, value) -> dict:
    return _change(slug, item_id, lambda i: i.update(budget=_number(value)))


# ---------- رسانه ----------

def _number(value) -> int | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value)
    text = str(value or "").translate(nz.CHARS).replace("٫", ".")
    digits = re.sub(r"[^\d.,٬ ]", "", text).strip(" .,٬")
    unit = 1_000_000 if "میلیون" in text else 1000 if "هزار" in text else 1
    if re.fullmatch(r"\d+(\.\d+)?" if unit > 1 else r"\d+\.\d{1,2}", digits):
        return round(float(digits) * unit)
    return kw._int(digits)


def medium(raw: dict) -> dict | None:
    """شکل یکسان یک رسانه، از هر منبعی که آمده باشد. topics موضوع‌هایی است که رسانه در آن‌ها سابقه دارد."""
    host = tracker.host(raw.get("host"))
    if not re.fullmatch(r"[\w-]+(\.[\w-]+)+", host):
        return None
    text = lambda key, size: re.sub(r"\s+", " ", str(raw.get(key) or "")).strip()[:size]
    ranks = [{"keyword": kw.tidy(r.get("keyword")), "rank": _number(r.get("rank")), "url": str(r.get("url") or "")[:500]} for r in raw.get("ranks") or [] if isinstance(r, dict)][:5]
    out = {"host": host, "name": text("name", 80) or host, "plan_id": _number(raw.get("plan_id")), "plan": text("plan", 120), "reason": text("reason", 400), "categories": [str(c)[:40] for c in raw.get("categories") or []][:4],
           "sources": sorted({s for s in raw.get("sources") or [] if s in ("triboon", "seosignal", "import")}), "ranks": ranks, "topics": [re.sub(r"\s+", " ", str(t)).strip()[:60] for t in raw.get("topics") or []][:8], **{k: _number(raw.get(k)) for k in NUMBERS}}
    out["price"] = out["price"] or None
    out["flags"] = _flags(out)
    return out


def _flags(m: dict) -> list[str]:
    flags = []
    if m["host"].endswith(SHARED_HOSTS):
        flags.append("آمار مال دامنهٔ میزبان است، نه خود رسانه")
    if m["traffic"] is not None and m["traffic"] < 100:
        flags.append("ترافیک گوگل تقریباً صفر")
    if m["index_rate"] is not None and m["index_rate"] < 60:
        flags.append(f"فقط {m['index_rate']}٪ انتشارهای اخیرش ایندکس شده")
    if m["healthy_rate"] is not None and m["healthy_rate"] < 60:
        flags.append(f"فقط {m['healthy_rate']}٪ لینک‌های اخیرش سالم مانده")
    if m["spam"] is not None and m["spam"] >= 10:
        flags.append(f"Spam Score {m['spam']}")
    if any(re.search(r"/(product|shop|cart)", r["url"]) for r in m["ranks"]):
        flags.append("شاید فروشگاه رقیب باشد")
    return flags


def _from_triboon(plan: dict) -> dict | None:
    return medium({"host": plan.get("url"), "name": plan.get("website"), "plan_id": plan.get("plan_id"), "plan": plan.get("plan_title"), "price": plan.get("discounted_price") or plan.get("price"),
                   "traffic": plan.get("organic_traffic"), "index_rate": plan.get("index_rate"), "healthy_rate": plan.get("healthy_rate"), "spam": plan.get("spam_score"), "authority": plan.get("domain_authority"),
                   "max_word": plan.get("max_word"), "max_image": plan.get("max_image"), "follow": plan.get("max_follow_back_link"), "nofollow": plan.get("max_no_follow_back_link"), "hours": plan.get("publish_hours"),
                   "categories": plan.get("categories"), "topics": plan.get("topics"), "sources": ["triboon"]})


def _plans(args: dict) -> dict:
    return mcp_client.call("search_plans", args, "triboon")


def _order(m: dict):
    return (-sum(r.get("exact", False) for r in m["ranks"]), -len(m["ranks"]), len(m["flags"]), -len(m["topics"]), m.get("place", 0), -(m["traffic"] or 0))


def search(slug: str, item_id: str, wanted: dict) -> dict:
    """جست‌وجوی تریبون. نتیجهٔ خالی، می‌گوید برداشتن کدام فیلتر به نتیجه می‌رسد."""
    entry = item(slug, item_id)
    args = {ARGS.get(k, k): _number(wanted.get(k)) for k in ("max_price", "min_organic_traffic", "min_index_rate", "min_follow") if _number(wanted.get(k))}
    if _number(wanted.get("category")):
        args["category_ids"] = [_number(wanted["category"])]
    if str(wanted.get("text") or "").strip():
        args["query"] = str(wanted["text"]).strip()[:100]
    topics = [t for t in wanted.get("topics") or [] if isinstance(t, dict) and _number(t.get("id"))][:linkplan.MAX_THEMES]
    if topics:
        args["thematic_category_ids"] = [_number(t["id"]) for t in topics]
    if "topics" in wanted:
        _change(slug, item_id, lambda i: i.update(topics=[{"id": _number(t["id"]), "title": str(t.get("title") or "")[:60]} for t in topics]))
    found, total = [], None
    # هر موضوع جدا پرسیده می‌شود تا معلوم باشد رسانه به کدام موضوع‌ها می‌خورد؛ تریبون خودش بر پایهٔ سابقهٔ همان موضوع مرتب می‌کند
    for t in topics or [None]:
        reply = _plans({**args, **({"thematic_category_ids": [_number(t["id"])], "sort": "best"} if t else {"sort": "traffic"}), "limit": SEARCH_ROWS})
        total = reply.get("total_matches") if len(topics) < 2 else None
        for place, plan in enumerate(reply.get("plans", [])):
            row = _from_triboon({**plan, "topics": [t["title"]] if t else []})
            found += [{**row, "place": place if t else 0}] if row else []
    rows = _merge(found)
    known = {m["host"]: m for m in _saved_topical(slug, entry)}
    rows = _merge([*rows, *(known[r["host"]] for r in rows if r["host"] in known)])
    loosen = []
    if not rows:
        for key, title in FILTERS.items():
            name = ARGS.get(key, key)
            if name in args:
                count = _plans({**{k: v for k, v in args.items() if k != name}, "limit": 1}).get("total_matches", 0)
                if count:
                    loosen.append({"key": key, "title": title, "count": count})
    return {"rows": sorted(rows, key=_order), "total": len(rows) if total is None else total, "loosen": loosen}


def _merge(rows: list) -> list[dict]:
    """ردیف‌های یک دامنه از چند منبع یکی می‌شود؛ قیمت و شرایط تریبون مقدم است و ارزان‌ترین پلن می‌ماند."""
    out: dict[str, dict] = {}
    for new in filter(None, rows):
        old = out.get(new["host"])
        if not old:
            out[new["host"]] = new
            continue
        first, second = (new, old) if "triboon" in new["sources"] and ("triboon" not in old["sources"] or (new["price"] or 1e12) < (old["price"] or 1e12)) else (old, new)
        merged = {k: v if v not in (None, "", []) else second[k] for k, v in first.items()}
        merged["sources"] = sorted({*first["sources"], *second["sources"]})
        merged["topics"] = list(dict.fromkeys([*old["topics"], *new["topics"]]))
        merged["place"] = min(old.get("place", 0), new.get("place", 0))
        merged["flags"] = _flags(merged)
        out[new["host"]] = merged
    return list(out.values())


def _words(entry: dict) -> list[str]:
    """کلمه‌ها یکی‌درمیان از صفحه‌ها می‌آید تا رسانه به همهٔ صفحه‌های هدف بخورد."""
    longest = max(len(t["words"]) for t in entry["targets"])
    mixed = [t["words"][i] for i in range(longest) for t in entry["targets"] if i < len(t["words"])]
    return list(dict.fromkeys([*mixed, *entry["related"]]))[:MAX_KEYWORDS]


def _signal_key(entry: dict) -> str:
    return " | ".join(sorted(nz.query_key(w) for w in _words(entry)))


def _saved_topical(slug: str, entry: dict) -> list[dict]:
    return (load(slug)["signal"].get(_signal_key(entry)) or {}).get("rows", [])


def topical(slug: str, item_id: str, force: bool = False) -> dict:
    """رسانه‌هایی که همین حالا برای موضوع رپورتاژ در گوگل دیده می‌شوند، همراه با قیمت تریبون."""
    entry = item(slug, item_id)
    key, words = _signal_key(entry), _words(entry)
    saved = load(slug)["signal"].get(key)
    if force or not saved or datetime.now(timezone.utc) - datetime.fromisoformat(saved["at"]) > timedelta(days=SIGNAL_DAYS):
        reply = mcp_client.call("reportage_suggest", {"keywords": words}, "seosignal")
        if not reply.get("ok", True) or not isinstance(reply.get("data"), list):
            raise ws.WorkspaceError("سئو سیگنال داده‌ای برنگرداند.")
        # «خرید» و «قیمت» نشانهٔ هم‌موضوع بودن نیست؛ هستهٔ عبارت مقایسه می‌شود
        sets, rows, hidden = [set(clusters.analyse(w)["core"]) or set(clusters.tokenize(w)) for w in words], [], 0
        for r in reply["data"]:
            # گاهی عبارت نامربوط هم برمی‌گردد؛ فقط عبارتی می‌ماند که با موضوع واژهٔ مشترک دارد
            ranks = []
            for rank in r.get("ranks") or []:
                mine = set(clusters.tokenize(rank.get("keyword") or ""))
                if any(mine & s for s in sets):
                    path = str(rank.get("url") or "")
                    ranks.append({**rank, "url": path if path.startswith("http") else f"https://{r.get('domain')}{path}", "exact": any(s <= mine for s in sets)})
            ranks.sort(key=lambda x: (not x["exact"], x.get("rank") or 999))
            row = medium({"host": r.get("domain"), "price": r.get("price"), "ranks": ranks, "sources": ["seosignal"]}) if ranks else None
            if not row:
                hidden += 1
                continue
            for kept, original in zip(row["ranks"], ranks):
                kept["exact"] = original["exact"]
            rows.append(row)
        saved = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "rows": rows, "hidden": hidden, "words": words,
                 "remaining": ((reply.get("meta") or {}).get("daily") or {}).get("remaining")}
        with _lock:
            data = load(slug)
            data["signal"][key] = saved
            _save(slug, data)
    rows = sorted(saved["rows"], key=_order)
    if mcp_client.configured("triboon"):
        for row in rows[:MATCH_IN_TRIBOON]:
            plans = [_from_triboon(p) for p in _plans({"query": row["host"], "limit": 5}).get("plans", [])]
            rows += [p for p in plans if p and p["host"] == row["host"]]
        rows = sorted(_merge(rows), key=_order)
    return {"rows": rows, "hidden": saved["hidden"], "words": saved["words"], "remaining": saved["remaining"], "at": saved["at"]}


def choose(slug: str, item_id: str, raw: dict) -> dict:
    row = medium(raw if isinstance(raw, dict) else {})
    if not row:
        raise ws.WorkspaceError("دامنهٔ رسانه درست نیست.")
    return _add(slug, item_id, _with_rules([row]))


def _with_rules(rows: list[dict]) -> list[dict]:
    """قوانین متن و لینک هر رسانه از تریبون. اگر گرفته نشد، انتخاب رسانه عقب نمی‌افتد و rules خالی می‌ماند."""
    asked = [r for r in rows if r["plan_id"]] if mcp_client.configured("triboon") else []
    plain = lambda v: re.sub(r"[ \t]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(v or "")))).strip()[:MAX_RULES]
    for start in range(0, len(asked), DETAILS):
        part = asked[start:start + DETAILS]
        try:
            reply = mcp_client.call("get_plan_details", {"plan_ids": [r["plan_id"] for r in part]}, "triboon")
        except mcp_client.McpError:
            break
        plans = {p.get("plan_id"): p for p in reply.get("items", []) if isinstance(p, dict)}
        for r in part:
            p = plans.get(r["plan_id"])
            if p and tracker.host(p.get("url")) == r["host"]:
                r["rules"] = {"text": plain(p.get("text_rules")), "link": plain(p.get("link_rules"))}
                r["topics"] = r["topics"] or [str(t).strip()[:60] for t in p.get("thematic_categories") or []][:8]
    return rows


def refresh_rules(slug: str, item_id: str) -> dict:
    entry = item(slug, item_id)
    fresh = {r["host"]: r.get("rules") for r in _with_rules([{**m, "rules": None} for m in entry["media"]])}

    def work(i):
        for m in i["media"]:
            m["rules"] = fresh.get(m["host"]) or m.get("rules")
    return {**_change(slug, item_id, work), "found": sum(bool(v) for v in fresh.values())}


def set_rules(slug: str, host: str, text: str) -> dict:
    """قانونی که کاربر از رسانه شنیده؛ برای همهٔ رپورتاژهای همین پروژه در آن رسانه می‌ماند."""
    host = tracker.host(host)
    with _lock:
        data = load(slug)
        data["rules"].pop(host, None)
        if text.strip():
            data["rules"][host] = text.strip()[:MAX_RULES]
        _save(slug, data)
    return {"ok": True}


def _add(slug: str, item_id: str, rows: list[dict]) -> dict:
    def work(entry):
        have = {m["host"]: m for m in entry["media"]}
        for row in rows:
            old = have.get(row["host"], {})
            have[row["host"]] = {**row, "rules": row.get("rules") or old.get("rules"), **{k: old.get(k, v) for k, v in MINE.items()}}
        if len(have) > MAX_MEDIA:
            raise ws.WorkspaceError(f"برای هر رپورتاژ حداکثر {MAX_MEDIA} رسانه انتخاب کنید.")
        entry["media"] = list(have.values())
    return {**_change(slug, item_id, work), "added": len(rows)}


def drop(slug: str, item_id: str, host: str) -> dict:
    return _change(slug, item_id, lambda i: i.update(media=[m for m in i["media"] if m["host"] != host]))


def publish(slug: str, item_id: str, host: str, url: str) -> dict:
    url = url.strip()
    if url and (not re.fullmatch(r"https?://\S+", url) or tracker.host(url) != host):
        raise ws.WorkspaceError("آدرس متن منتشرشده باید از همین رسانه باشد.")

    def work(entry):
        for m in entry["media"]:
            if m["host"] == host:
                m["published"], m["published_at"] = url[:1000], date.today().isoformat() if url else ""
    return _change(slug, item_id, work)


def import_media(slug: str, item_id: str, text: str) -> dict:
    """جدولی که Claude با کانکتور تریبون ساخته، یا خود پاسخ JSON تریبون."""
    rows, start = [], text.find("{")
    if '"plans"' in text and start >= 0:
        try:
            rows = [_from_triboon(p) for p in json.JSONDecoder().raw_decode(text[start:])[0].get("plans", [])]
        except (ValueError, AttributeError):
            raise ws.WorkspaceError("پاسخ JSON کامل نیست؛ کل آن را بچسبانید.") from None
    columns: dict[str, int] = {}
    for line in [] if rows else text.splitlines():
        if "|" not in line:
            columns = {}
            continue
        cells = [c.strip("*` ") for c in kw._cells(line, "|")]
        names = [c.lower() for c in cells]
        found = {field: names.index(n) for field, aliases in HEADERS.items() for n in aliases if n in names}
        if "host" in found:
            columns = found
        elif columns and not re.fullmatch(r"[\s|:-]+", line):
            row = {f: cells[i] for f, i in columns.items() if i < len(cells)}
            link = re.search(r"\]\((\S+?)\)", row.get("host", ""))
            rows.append(medium({**row, "host": link[1] if link else row.get("host"), "sources": ["import"]}))
    rows = _with_rules(_merge(rows))
    if not rows:
        raise ws.WorkspaceError("جدولی با ستون domain پیدا نشد. کل جواب Claude را بچسبانید.")
    return _add(slug, item_id, rows)


# ---------- انکر، عنوان و بریف ----------

def _tails(slug: str, entry: dict, rows: list | None = None) -> dict[str, list[str]]:
    rows = nz.build_dashboard(slug)["query_page"] if rows is None else rows
    brands = [*ws.load_project(slug)["brand_terms"], entry["brand"]]
    return {t["url"]: linkplan.longtails(rows, t["url"], t["words"], brands) for t in entry["targets"]}


def suggest_anchors(slug: str, item_id: str, host: str = "") -> dict:
    """بدون host فقط رسانه‌هایی پر می‌شوند که انکر ندارند؛ انتخاب کاربر دست نمی‌خورد."""
    entry = item(slug, item_id)
    hosts = {m["host"] for m in entry["media"] if (m["host"] == host if host else not m["anchors"])}
    tails = _tails(slug, entry)
    made = linkplan.suggest(ws.load_project(slug), entry, tails, hosts)

    def work(i):
        for m in i["media"]:
            if made.get(m["host"]):
                m["anchors"] = made[m["host"]]
    return {**_change(slug, item_id, work), "filled": sum(bool(v) for v in made.values())}


def _on(slug: str, item_id: str, host: str, **values) -> dict:
    def work(entry):
        found = next((m for m in entry["media"] if m["host"] == host), None)
        if not found:
            raise ws.WorkspaceError("این رسانه در این رپورتاژ نیست.")
        found.update(values)
    return _change(slug, item_id, work)


def set_anchors(slug: str, item_id: str, host: str, rows) -> dict:
    return _on(slug, item_id, host, anchors=linkplan.clean(ws.load_project(slug), review._known(slug), rows))


def set_title(slug: str, item_id: str, host: str, title: str) -> dict:
    return _on(slug, item_id, host, title=re.sub(r"\s+", " ", title).strip()[:200])


def import_ideas(slug: str, item_id: str, text: str) -> dict:
    """جدول عنوان‌های پیشنهادی مدل. فقط پیشنهاد است و عنوان نهایی را کاربر انتخاب می‌کند."""
    found: dict[str, list] = {}
    for head, body in kw.tables(text):
        if {"domain", "title"} <= set(head):
            for cells in body:
                row = {h: c.strip("*` ") for h, c in zip(head, cells)}
                link = re.search(r"\]\((\S+?)\)", row.get("domain", ""))
                if row.get("title"):
                    found.setdefault(tracker.host(link[1] if link else row.get("domain")), []).append({"title": row["title"][:200], "angle": row.get("angle", "")[:500]})
    mine = {m["host"] for m in item(slug, item_id)["media"]} & set(found)
    if not mine:
        raise ws.WorkspaceError("جدولی با ستون‌های domain و title برای رسانه‌های این رپورتاژ در جواب پیدا نشد.")

    def work(entry):
        for m in entry["media"]:
            if m["host"] in mine:
                m["ideas"] = found[m["host"]][:6]
    return {**_change(slug, item_id, work), "added": sum(len(found[h][:6]) for h in mine), "media": len(mine)}


def subject(entry: dict, host: str = "") -> str:
    return " | ".join(filter(None, [entry["subject"], host]))


def _answer(kept: list[dict], playbook: str, entry: dict, host: str) -> dict | None:
    """آخرین جواب همین رسانه. بریف‌های نسخهٔ قبلی برای همهٔ رسانه‌ها با هم نوشته می‌شد."""
    names = (subject(entry, host), subject(entry)) if playbook == "reportage-brief" else (subject(entry, host),)
    return next((a for name in names for a in kept if a["playbook"] == playbook and a["subject"] == name[:500]), None)


def _plan(m: dict) -> str:
    """اگر بعد از تأیید بریف، انکر یا عنوان عوض شود، تأیید دیگر معتبر نیست."""
    return hashlib.sha256(json.dumps([m["anchors"], m["title"]], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def _approved(m: dict, brief: dict | None) -> bool:
    return bool(brief and m["approved"] and m["approved"] == {"answer": brief["id"], "plan": _plan(m)})


def approve(slug: str, item_id: str, host: str, answer_id: str) -> dict:
    entry = item(slug, item_id)
    m = next((m for m in entry["media"] if m["host"] == host), None)
    brief = m and _answer(answers.load(slug), "reportage-brief", entry, host)
    if not brief:
        raise ws.WorkspaceError("هنوز بریفی برای این رسانه نیست.")
    if brief["id"] != answer_id:
        raise ws.WorkspaceError("نسخهٔ تازه‌تری از این بریف رسیده است؛ صفحه را تازه کنید و همان را بخوانید.")
    return _on(slug, item_id, host, approved={"answer": brief["id"], "plan": _plan(m)})


def _step(m: dict, brief: dict | None, text: dict | None) -> str:
    if m["published"]:
        return "done"
    if text:
        return "publish"
    if not m["anchors"]:
        return "anchors"
    if not m["title"]:
        return "title"
    return "brief" if not brief else "text" if _approved(m, brief) else "approve"


def gate(slug: str, entry: dict, playbook: str, host: str) -> dict | None:
    """پیش‌نیاز هر تسک رپورتاژ؛ برای متن، بریف تأییدشده را برمی‌گرداند."""
    if playbook == "reportage-topics":
        bare = [m["name"] for m in entry["media"] if not m["anchors"]]
        if bare or not entry["media"]:
            raise ws.WorkspaceError(f"اول انکرتکست این رسانه‌ها را مشخص کنید: {'، '.join(bare)}" if bare else "اول رسانه انتخاب کنید.")
    if playbook not in ("reportage-brief", "reportage-article"):
        return None
    m = next((m for m in entry["media"] if m["host"] == host), None)
    if not m:
        raise ws.WorkspaceError("مشخص کنید این متن برای کدام رسانهٔ همین رپورتاژ است.")
    kept = answers.load(slug)
    brief = _answer(kept, "reportage-brief", entry, host)
    if playbook == "reportage-article":
        # متنی که قبلاً نوشته شده با بازخورد اصلاح می‌شود و دوباره پشت تأیید نمی‌ماند
        if not _approved(m, brief) and not _answer(kept, playbook, entry, host):
            raise ws.WorkspaceError("متن بعد از تأیید بریف نوشته می‌شود. اول بریف این رسانه را در بخش رپورتاژ بخوانید و تأیید کنید.")
        return brief
    if not m["anchors"] or not m["title"]:
        raise ws.WorkspaceError("بریف به انکرتکست و عنوان نیاز دارد. اول هر دو را در بخش رپورتاژ مشخص کنید.")
    return None


# ---------- نما ----------

def view(slug: str) -> dict:
    kept, data, project, dashboard = answers.load(slug), load(slug), ws.load_project(slug), nz.build_dashboard(slug)
    items = []
    for entry in data["items"]:
        said, media = linkplan.warnings(entry), []
        for m in entry["media"]:
            brief, text = _answer(kept, "reportage-brief", entry, m["host"]), _answer(kept, "reportage-article", entry, m["host"])
            media.append({**m, "step": _step(m, brief, text), "warnings": said[m["host"]], "brief": brief["id"] if brief else "", "approved": _approved(m, brief), "written": bool(text),
                          "problems": linkplan.check(m, text["text"]) if text and m["anchors"] else [], "own_rules": data["rules"].get(m["host"], "")})
        live, steps = sum(m["step"] == "done" for m in media), list(STEPS)
        waiting = min((steps.index(m["step"]) for m in media), default=0)
        state = "انتخاب رسانه" if not media else f"{live} از {len(media)} منتشر شده" if live else f"نوبت {STEPS[steps[waiting]]}"
        tails = _tails(slug, entry, dashboard["query_page"])
        items.append({**entry, "label": nz.display_url(entry["url"]), "targets": [{**t, "label": nz.display_url(t["url"]), "longtail": tails[t["url"]]} for t in entry["targets"]],
                      "subject": subject(entry), "media": media, "state": state, "total": sum(m["price"] or 0 for m in media), "unpriced": sum(m["price"] is None for m in media)})
    return {"items": items, "targets": targets_of(slug, dashboard), "types": linkplan.TYPES, "steps": STEPS, "policy": data["policy"], "brand": linkplan.brand_name(project)}


def brief_text(slug: str, item_id: str, host: str) -> dict:
    found = _answer(answers.load(slug), "reportage-brief", item(slug, item_id), host)
    if not found:
        raise ws.WorkspaceError("هنوز بریفی برای این رسانه نیست.")
    return {"id": found["id"], "html": render_html.to_html(render_html.unwrap(found["text"]))}


def themes(slug: str, item_id: str) -> dict:
    """همهٔ موضوع‌های تخصصی تریبون و پیشنهاد ما برای همین کلمه‌ها؛ انتخاب قبلی کاربر مقدم است."""
    entry = item(slug, item_id)
    known = [{"id": c["id"], "title": str(c["title"]).strip()} for c in mcp_client.call("list_taxonomy", {"kind": "thematic_categories"}, "triboon").get("items", []) if c.get("title")]
    words = [w for t in entry["targets"] for w in t["words"]]
    guess = linkplan.themes(words, known) or linkplan.themes(entry["related"], known)
    return {"topics": known, "picked": guess if entry["topics"] is None else entry["topics"], "guessed": entry["topics"] is None}


def categories() -> list[dict]:
    reply = mcp_client.call("list_taxonomy", {"kind": "website_categories"}, "triboon")
    return [{"id": c["id"], "title": c["title"]} for c in reply.get("items", []) if c.get("title")]
