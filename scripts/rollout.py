"""پیاده‌سازی ساختار در سایت: چند پرسش، پیش‌نمایش، و ساختن دسته‌ها و صفحه‌ها با تأیید مدیر.

قاعده‌ها: چیزی حذف یا بازنویسی نمی‌شود؛ صفحه‌ای که هست شناخته و وصل می‌شود، نه دوباره‌ساخته. صفحه‌ها پیش‌نویس ساخته می‌شوند و
والد همیشه پیش از فرزند. بعد از ساخت، آدرس واقعی سایت در درخت و کیورد مپ می‌نشیند تا بریف، لینک داخلی و سرچ کنسول یکی باشند.
"""
from __future__ import annotations

import json
import re
import threading
from html import unescape
from urllib.parse import urlsplit

import keywords as kw
import normalize as nz
import structure
import wordpress as wp
import workspace as ws

PLATFORMS = {"woocommerce": "وردپرس با ووکامرس", "wordpress": "وردپرس بدون فروشگاه", "custom": "سایت اختصاصی یا سیستم دیگر", "none": "هنوز سایتی نیست"}
WORDPRESS = ("woocommerce", "wordpress")
MAX_ATTRIBUTES = 30
LOG = 200
_lock = threading.RLock()
_busy: set = set()


def load(slug: str) -> dict:
    path = ws.project_dir(slug) / "rollout.json"
    return {"answers": {}, "attributes": [], "built": {}, "moved": {}, "log": [], "confirmed_at": None, **(json.loads(path.read_text("utf-8")) if path.exists() else {})}


def _save(slug: str, data: dict) -> None:
    data["log"] = data["log"][-LOG:]
    ws.write_text(ws.project_dir(slug) / "rollout.json", json.dumps(data, ensure_ascii=False, indent=1) + "\n")


class _Alone:
    """کلیک دوم یا تب دوم نباید همان صفحه را دو بار بسازد."""

    def __init__(self, *key):
        self.key = key

    def __enter__(self):
        with _lock:
            if self.key in _busy:
                raise ws.WorkspaceError("همین کار الان در حال انجام است.")
            _busy.add(self.key)

    def __exit__(self, *_):
        with _lock:
            _busy.discard(self.key)


def note(slug: str, text: str, url: str = "") -> None:
    with _lock:
        data = load(slug)
        data["log"].append({"at": structure._now(), "text": text, "url": url})
        _save(slug, data)


# ---------- پرسش‌ها ----------

def platform(slug: str, data: dict | None = None) -> str:
    site = wp.info(slug)
    return ("woocommerce" if site["shop"] else "wordpress") if site else (data or load(slug))["answers"].get("platform", "")


def _slugs(rows: list[dict]) -> dict:
    """چند صفحهٔ ساخته‌نشده اسلاگ لاتین دارند و چند تا نه."""
    fresh = [r for r in rows if r["key"] != "/" and not r["exists"]]
    latin = sum(r["key"].isascii() for r in fresh)
    return {"latin": latin, "own": len(fresh) - latin}


def questions(project: dict, kind: str, slugs: dict) -> list[dict]:
    out = [{"id": "platform", "title": "سایت با چه ساخته شده یا می‌شود؟", "options": PLATFORMS, "why": ""}]
    if project["language"] == "fa":
        out.append({"id": "slugs", "title": "آدرس صفحه‌ها فارسی باشند یا انگلیسی؟", "options": {"own": "فارسی", "latin": "انگلیسی"}, "best": "own" if slugs["own"] > slugs["latin"] else "latin",
                    "why": "هر دو در گوگل رتبه می‌گیرند. انگلیسی کوتاه است و هنگام کپی به ‎%D8…‎ تبدیل نمی‌شود؛ فارسی در نتیجهٔ گوگل خواناتر است. مهم این است که همه یک‌دست باشند و بعد از انتشار عوض نشوند."})
    if kind == "woocommerce":
        out.append({"id": "attributes", "title": "ویژگی‌های محصول، مثل جنس و سایز، هم ساخته شوند؟", "options": {"yes": "بله", "no": "فعلاً نه"}, "best": "yes",
                    "why": "برای فیلتر و مقایسهٔ محصول لازم‌اند. آرشیو هر ویژگی خاموش ساخته می‌شود تا ده‌ها صفحهٔ کم‌محتوا ایندکس نشود."})
    return out


def answer(slug: str, given: dict) -> dict:
    allowed = {"platform": PLATFORMS, "slugs": ("own", "latin"), "attributes": ("yes", "no")}
    with _lock:
        data = load(slug)
        for name, value in given.items():
            if name in allowed and value in allowed[name]:
                data["answers"][name] = value
        _save(slug, data)
        return {"ok": True}


def import_slugs(slug: str, text: str) -> dict:
    """جدول target_url | new_url از مدل. صفحه‌ای که در سایت هست یا ابزار ساخته عوض نمی‌شود، چون ریدایرکت می‌خواهد."""
    rows, moves, kept = [], {}, 0
    for head, body in kw.tables(text):
        if "target_url" in head and "new_url" in head:
            rows += [(cells[head.index("target_url")], cells[head.index("new_url")]) for cells in body if len(cells) > max(head.index("target_url"), head.index("new_url"))]
    if not rows:
        raise ws.WorkspaceError("جدولی با ستون‌های target_url و new_url در جواب پیدا نشد.")
    now, built = {r["key"]: r for r in structure.view(slug)["rows"]}, load(slug)["built"]
    for old, new in rows:
        key, new = structure.path_key(old.strip("`<> ")), new.strip("`<> ")
        if key in now and key != "/" and new.startswith("/"):
            if now[key]["exists"] or key in built:
                kept += 1
            else:
                moves[key] = new.rstrip("/") + "/"
    return {"moved": structure.relocate(slug, moves), "kept": kept}


def confirm(slug: str, on: bool) -> dict:
    """سایتی که ابزار به آن دسترسی ندارد: خود کاربر می‌گوید ساختار ساخته شده است."""
    with _lock:
        data = load(slug)
        data["confirmed_at"] = structure._now() if on else None
        _save(slug, data)
        return {"ok": True}


# ---------- نوع هر صفحه ----------

def kind_of(section: str, shop: bool, extra: bool = False) -> str:
    if section == structure.HOME:
        return "home"
    if section == structure.BLOG:
        return "page" if extra else "post"  # صفحهٔ فهرست بلاگ عبارت ندارد و برگه است
    if shop and section in ("دسته", "محصول"):
        return "product_cat" if section == "دسته" else "product"
    return "page"


def _wanted(rows: list[dict], shop: bool) -> list[dict]:
    return [{**r, "kind": "home" if r["key"] == "/" else kind_of(r["section"], shop, r["extra"])} for r in rows]


def progress(slug: str, rows: list[dict] | None = None) -> dict:
    """خلاصه برای ردیف مرحله‌ها؛ به سایت سر نمی‌زند."""
    data, site = load(slug), wp.info(slug)
    kind = platform(slug, data)
    wanted = [r for r in _wanted(rows if rows is not None else structure.view(slug)["rows"], kind == "woocommerce") if r["kind"] in ("page", "product_cat")]
    made = sum(r["key"] in data["built"] or r["exists"] for r in wanted)
    return {"platform": kind, "connected": bool(site), "total": len(wanted), "made": made, "done": bool(data["confirmed_at"]) or bool(site and wanted and made == len(wanted))}


def view(slug: str) -> dict:
    project, data, tree = ws.load_project(slug), load(slug), structure.view(slug)
    kind, slugs = platform(slug, data), _slugs(tree["rows"])
    want = data["answers"].get("slugs")
    return {"platform": kind, "site": wp.info(slug), "questions": questions(project, kind, slugs), "answers": {**data["answers"], "platform": kind}, "attributes": data["attributes"], "log": data["log"][::-1][:40],
            "approved": tree["approved"], "slugs": slugs, "odd_slugs": slugs["own"] if want == "latin" else slugs["latin"] if want == "own" else 0, "progress": progress(slug, tree["rows"]),
            "confirmed": bool(data["confirmed_at"]), "host": kw._domain(project)}


# ---------- پیش‌نمایش و ساخت ----------

def _index(found: list[dict], term: bool) -> dict:
    """چیزهای موجود سایت با کلید مسیر؛ پیش‌نویس‌ها با اسلاگ و والد مسیر می‌گیرند."""
    by_id, out = {r["id"]: r for r in found}, {}

    def path(row, depth=0):
        up = by_id.get(row.get("parent") or 0)
        return (path(up, depth + 1) if up and depth < 10 else "/") + nz.display_url(row["slug"]).strip("/") + "/"
    for row in found:
        out[structure.path_key(path(row) if "?" in row["link"] or (not term and row.get("status") != "publish") else row["link"])] = row
    return out


def _title(row: dict) -> str:
    return unescape(row.get("name") or (row.get("title") or {}).get("raw") or (row.get("title") or {}).get("rendered") or "")


def plan(slug: str) -> dict:
    """پیش‌نمایش: برای هر صفحهٔ درخت، در سایت هست یا ساخته می‌شود و با چه آدرسی. فقط می‌خواند؛ صفحه‌های موجود را به درخت وصل می‌کند."""
    client, site, data = wp.client(slug), wp.info(slug), load(slug)
    rows = _wanted(structure.view(slug)["rows"], site["shop"])
    kinds = {r["kind"] for r in rows}
    terms = client.all(wp.PATHS["product_cat"], _fields="id,slug,name,parent,link,count") if site["shop"] and "product_cat" in kinds else []
    pages = client.all(wp.PATHS["page"], status="any", context="edit", _fields="id,slug,link,status,parent,title.raw") if "page" in kinds else []
    there = {"product_cat": _index(terms, True), "page": _index(pages, False)}
    names = {(nz.query_key(_title(t)), t["parent"]): t for t in terms}
    ids = {kind: {r["id"]: r for r in found} for kind, found in (("product_cat", terms), ("page", pages))}
    out, at, address, built = [], {}, {}, {}
    for row in rows:
        kind, key, up = row["kind"], row["key"], row["parent"]
        line = {**{k: row[k] for k in ("key", "title", "section", "depth", "wave", "parent")}, "kind": kind, "type": wp.TITLES.get(kind, ""), "id": 0, "url": row["label"], "note": ""}
        if kind not in there:
            line["action"] = "skip" if kind == "home" else "later"
            if kind == "post" and re.fullmatch(r"[^%]*%postname%/?", site.get("permalinks") or "") and not row["exists"]:
                line["url"] = site["permalinks"].replace("%postname%", wp.leaf(row["url"]))
            out.append(line)
            continue
        parent = at.get(up) if up and address.get(up, ("",))[0] == kind else None
        base = address[up][1] if address.get(up, ("",))[0] == kind else site["base"] if kind == "product_cat" else "/"
        expected = base + wp.leaf(row["url"]) + "/"
        known = data["built"].get(key) or {}
        found = ids[kind].get(known.get("id")) if known.get("type") == kind else None
        found = found or there[kind].get(structure.path_key(row["url"])) or there[kind].get(structure.path_key(expected))
        if not found and kind == "product_cat":
            found = names.get((nz.query_key(row["title"]), parent or 0)) if not up or up == "/" or parent else None
        if found:
            live = kind == "product_cat" or found["status"] == "publish"
            line.update(action="exists", id=found["id"], status="publish" if kind == "product_cat" else found["status"], url=nz.display_url(found["link"]) if live and "?" not in found["link"] else expected, count=found.get("count"))
            built[key] = {"type": kind, "id": found["id"], "status": line["status"], "url": found["link"] if live and "?" not in found["link"] else expected, **({"mine": True} if known.get("mine") else {})}
        else:
            missing = up not in (None, "/") and address.get(up, ("",))[0] == kind and not parent
            line.update(action="create", url=expected, after=up if missing else "")
        if up not in (None, "/") and address.get(up, (kind,))[0] != kind:
            line["note"] = "در وردپرس برگه زیر دستهٔ محصول نمی‌رود؛ در سطح اول ساخته می‌شود و با لینک به هم وصل می‌شوند."
        at[key], address[key] = line["id"], (kind, structure.path_key(nz.display_url(urlpath(line["url"]))))
        out.append(line)
    with _lock:
        data = load(slug)
        gone = [k for k, b in data["built"].items() if b["type"] in there and k not in built]
        for key in gone:  # در سایت پاک شده است
            del data["built"][key]
        data["built"].update(built)
        _save(slug, data)
    _settle(slug, {k: b["url"] for k, b in built.items()})
    moved = load(slug)["moved"]
    for line in out:
        line["key"] = moved.get(line["key"], line["key"])
        line["parent"] = moved.get(line["parent"], line["parent"])
        line["after"] = moved.get(line.get("after"), line.get("after")) or ""
    return {"rows": out, "create": sum(r["action"] == "create" for r in out), "exists": sum(r["action"] == "exists" for r in out), "later": sum(r["action"] == "later" for r in out)}


def urlpath(url: str) -> str:
    return urlsplit(url).path if url.startswith("http") else url


def _settle(slug: str, urls: dict[str, str]) -> None:
    """آدرس واقعی سایت در درخت می‌نشیند و کلید صفحه‌ها در همین فایل هم عوض می‌شود. آدرس قبلی برای لینک‌های نوشته‌شده می‌ماند."""
    kw.add_pages(slug, [u for u in urls.values() if u.startswith("http")])  # درخت با این فهرست می‌فهمد کدام صفحه روی سایت هست
    before = {r["key"]: r["title"] for r in structure.view(slug)["rows"]}
    moves = {k: u for k, u in urls.items() if k in before}
    if not structure.relocate(slug, moves):
        return
    after = {r["key"] for r in structure.view(slug)["rows"]}
    with _lock:
        data = load(slug)
        for old, url in moves.items():
            new = structure.path_key(url)
            if new != old and new in after:
                data["moved"] = {**{k: new if v == old else v for k, v in data["moved"].items()}, old: new}
                if old in data["built"]:
                    data["built"][new] = data["built"].pop(old)
        data["moved"] = {k: v for k, v in data["moved"].items() if k not in after}
        _save(slug, data)


def _final(item: dict, kind: str, fallback: str) -> str:
    """آدرس نهایی چیزی که تازه ساخته شد؛ برای پیش‌نویس از الگوی پیوند یکتا."""
    if kind == "product_cat" or item.get("status") == "publish":
        return item["link"] if "?" not in item["link"] else fallback
    template, made = item.get("permalink_template") or "", item.get("slug") or item.get("generated_slug") or ""  # generated_slug از عنوان ساخته می‌شود، نه از اسلاگ
    path = nz.display_url(urlpath(re.sub(r"%(pagename|postname)%", lambda _: made, template))) if "%" in template else ""
    return path if path.strip("/") and "?" not in template else fallback


def build(slug: str, key: str) -> dict:
    """ساختن یک صفحه از درخت. داشبورد آن را یکی‌یکی صدا می‌زند تا پیشرفت دیده شود و بشود متوقفش کرد."""
    with _Alone(slug, "build"):
        client, site, data = wp.client(slug), wp.info(slug), load(slug)
        if not structure.load(slug)["approved_at"]:
            raise ws.WorkspaceError("اول ساختار سایت را تأیید کنید.")
        rows = {r["key"]: r for r in _wanted(structure.view(slug)["rows"], site["shop"])}
        key = data["moved"].get(key, key)
        row = rows.get(key)
        if not row or row["kind"] not in ("page", "product_cat"):
            raise ws.WorkspaceError("این صفحه دیگر در ساختار نیست؛ پیش‌نمایش را تازه کنید.")
        kind, up = row["kind"], row["parent"]
        if wp.NEEDS[kind] not in site["can"]:
            raise ws.WorkspaceError(f"کاربر وردپرس اجازهٔ ساختن {wp.TITLES[kind]} را ندارد.")
        parent = 0
        if up and up != "/" and rows[up]["kind"] == kind:
            if up not in data["built"]:
                raise ws.WorkspaceError(f"اول «{rows[up]['title']}» باید ساخته شود.")
            parent = data["built"][up]["id"]
        found, fresh = wp.locate(client, kind, row["url"], parent), False
        item = found and found[1]
        if not item:
            given = {"slug": wp.leaf(row["url"]), "parent": parent}
            try:
                item = client.call("POST", wp.PATHS[kind], {**given, "name": row["title"]} if kind == "product_cat" else {**given, "title": row["title"], "status": "draft"}, context="edit", _fields=wp.FIELDS)
                fresh = True
            except wp.WpError as exc:
                if exc.code != "term_exists" or not exc.data.get("term_id"):
                    raise
                item = wp.one(client, kind, exc.data["term_id"])
                if not item or item["parent"] != parent:
                    raise ws.WorkspaceError(f"دسته‌ای با اسلاگ «{given['slug']}» جای دیگری از سایت هست. آدرس این صفحه را در ساختار عوض کنید.") from None
        status = "publish" if kind == "product_cat" else item["status"]
        url = _final(item, kind, row["url"])
        with _lock:
            data = load(slug)
            data["built"][key] = {"type": kind, "id": item["id"], "status": status, "url": url, **({"mine": True} if fresh else {})}
            _save(slug, data)
        _settle(slug, {key: url})
        if fresh:
            note(slug, f"{wp.TITLES[kind]} «{row['title']}» {'ساخته شد' if status == 'publish' else 'پیش‌نویس شد'}", url if url.startswith("http") else "")
        return {"key": structure.path_key(url), "title": row["title"], "url": nz.display_url(url), "created": fresh, "status": status}


# ---------- ویژگی‌های محصول ----------

def _attribute(given: dict) -> dict | None:
    name = kw.tidy(given.get("name"))
    values = given.get("values")
    values = values if isinstance(values, list) else re.split(r"[،,;؛\n]+", str(values or ""))
    slug = re.sub(r"[^a-z0-9-]+", "-", str(given.get("slug") or "").strip().lower()).strip("-")[:24]
    return {"name": name[:60], "slug": slug, "values": list(dict.fromkeys(filter(None, (kw.tidy(v)[:80] for v in values))))[:60], "for": kw.tidy(given.get("for"))} if name else None


def set_attributes(slug: str, items: list) -> dict:
    clean = [a for a in (_attribute(i) for i in items if isinstance(i, dict)) if a][:MAX_ATTRIBUTES]
    with _lock:
        data = load(slug)
        made = {a["name"]: a.get("id") for a in data["attributes"]}
        data["attributes"] = [{**a, **({"id": made[a["name"]]} if made.get(a["name"]) else {})} for a in {a["name"]: a for a in clean}.values()]
        _save(slug, data)
        return {"count": len(data["attributes"])}


def import_attributes(slug: str, text: str) -> dict:
    """جدول attribute | slug | values | categories از مدل؛ به فهرست فعلی اضافه می‌شود."""
    names, found = {"attribute": "name", "slug": "slug", "values": "values", "categories": "for"}, []
    for head, body in kw.tables(text):
        if "attribute" in head and "values" in head:
            found += [{names[h]: cells[i].strip("`* ") for i, h in enumerate(head) if h in names and i < len(cells)} for cells in body]
    if not found:
        raise ws.WorkspaceError("جدولی با ستون‌های attribute و values در جواب پیدا نشد.")
    have = load(slug)["attributes"]
    return set_attributes(slug, [*have, *(f for f in found if kw.tidy(f.get("name")) not in {a["name"] for a in have})])


def build_attribute(slug: str, name: str) -> dict:
    """ویژگی سراسری ووکامرس با مقدارهایش. مقدارهای موجود دست نمی‌خورند."""
    with _Alone(slug, "build"):
        client, site, data = wp.client(slug), wp.info(slug), load(slug)
        item = next((a for a in data["attributes"] if a["name"] == name), None)
        if not item or not site["shop"]:
            raise ws.WorkspaceError("این ویژگی در فهرست نیست یا سایت ووکامرس ندارد.")
        same = lambda a: nz.query_key(a["name"]) == nz.query_key(name) or (item["slug"] and a["slug"].removeprefix("pa_") == item["slug"])
        there = next((a for a in client.call("GET", "wc/v3/products/attributes", _fields="id,name,slug") if same(a)), None)
        made = there or client.call("POST", "wc/v3/products/attributes", {"name": name, **({"slug": item["slug"]} if item["slug"] else {}), "type": "select", "order_by": "menu_order", "has_archives": False})
        path, added = f"wc/v3/products/attributes/{made['id']}/terms", 0
        have = {nz.query_key(t["name"]) for t in client.all(path, _fields="id,name")}
        for value in item["values"]:
            if nz.query_key(value) not in have:
                client.call("POST", path, {"name": value})
                added += 1
        with _lock:
            data = load(slug)
            for each in data["attributes"]:
                if each["name"] == name:
                    each["id"] = made["id"]
            _save(slug, data)
        if not there or added:
            note(slug, f"ویژگی «{name}» با {added} مقدار تازه {'به‌روز' if there else 'ساخته'} شد")
        return {"created": not there, "added": added}
