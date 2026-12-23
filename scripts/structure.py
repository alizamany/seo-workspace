"""ساختار سایت تازه: درخت صفحه‌ها از روی کیورد مپ، صفحه‌های بدون عبارت، و موج ساخت هر صفحه.

آدرس و جای هر خوشه در رکورد خود خوشه (keywords.json) می‌ماند تا با تغییر کیورد مپ گم نشود؛
صفحه‌هایی که عبارت ندارند (درباره ما، فهرست بلاگ) و زمان تأیید در structure.json هستند.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

import clusters
import keywords as kw
import normalize as nz
import workspace as ws

HOME, BLOG = "صفحه اصلی", "بلاگ"
MONEY = ("دسته", "محصول", "خدمت", "لندینگ", "محلی")
MAX_DEPTH = 3          # کلیک از صفحهٔ اصلی
MAX_PAGES = 200        # صفحه‌های بدون عبارت
FIELDS = {"keyword": ("keyword",), "url": ("target_url",), "title": ("page_title", "title", "نام صفحه"), "section": ("section", "page_type", "نوع صفحه"),
          "parent": ("parent_url", "parent", "صفحهٔ والد", "صفحه والد"), "wave": ("wave", "موج")}
EMPTY = ("", "-", "–", "—", "ندارد", "none", "n/a")
SECTION_KEYS = {nz.query_key(s): s for s in clusters.SECTIONS}


# ---------- ذخیره ----------

def load(slug: str) -> dict:
    path = ws.project_dir(slug) / "structure.json"
    return {"pages": [], "imported_at": None, "approved_at": None, **(json.loads(path.read_text("utf-8")) if path.exists() else {})}


def _save(slug: str, store: dict, plan: dict) -> None:
    kw._save(slug, store)
    ws.write_text(ws.project_dir(slug) / "structure.json", json.dumps(plan, ensure_ascii=False, indent=1) + "\n")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def started(plan: dict) -> bool:
    return bool(plan["imported_at"] or plan["approved_at"])


# ---------- آدرس ----------

def path_key(url) -> str:
    """کلید یک صفحه از روی مسیرش: «/Shoes» و «https://site.com/shoes/» یکی‌اند."""
    path = nz.display_url(urlsplit(str(url)).path).translate(nz.CHARS).strip("/").lower()
    return f"/{path}/" if path else "/"


def _address(project: dict, known: dict[str, str], text) -> str:
    """مسیر صفحهٔ تازه یا آدرس کامل صفحهٔ موجود؛ آدرس سایت دیگر یا متن نامعتبر خالی برمی‌گردد."""
    text = str(text or "").strip("`<>*\"' ")[:300]
    if re.match(r"https?://", text, re.I):
        if not kw._own_url(project, text):
            return ""
        text = urlsplit(text).path or "/"
    if not text.startswith("/") or text.startswith("//"):
        return ""
    # صفحه‌ای که واقعاً وجود دارد با آدرس کاملش شناخته می‌شود و صفحهٔ تازه با مسیرش
    return known.get(path_key(text)) or re.sub(r"\s+", "-", nz.display_url(text).strip())


def _known(store: dict) -> dict[str, str]:
    return {path_key(u): u for u in [*store["pages"], *(p["page"] for k in store["keywords"].values() for p in k.get("pages") or [])]}


# ---------- درخت ----------

def _heads(project: dict, live: list[dict]) -> dict[str, dict]:
    """صفحهٔ اصلی هر موضوع: خوشه‌ای که عبارتش خود موضوع است."""
    brands, out = [nz.query_key(b) for b in project["brand_terms"]], {}
    for item in sorted(live, key=lambda c: -(c["volume"] or 0)):
        if item["bucket"] == "deal" and item["section"] in MONEY and clusters.analyse(item["primary"], brands)["core"] == clusters.words(item["topic"]):
            out.setdefault(item["topic"], item)
    return out


def tree(project: dict, plan: dict, found: list[dict]) -> dict[str, dict]:
    """همهٔ صفحه‌ها به ترتیب درخت. جایی که کاربر یا مدل چیزی نگفته، والد و موج را خود ابزار پیشنهاد می‌دهد."""
    live = [c for c in found if c["bucket"] != "brand" and not c["skip"]]
    nodes: dict[str, dict] = {}

    def put(url, item=None, **given):
        node = nodes.setdefault(path_key(url), {"key": path_key(url), "url": url, "title": "", "section": "", "asked": None, "wave": 0, "clusters": [], "extra": item is None})
        if item:
            node["clusters"].append(item)
        for name, value in given.items():
            node[name] = node[name] or value
        return node

    for item in live:
        put(item["target_url"], item, title=item["plan"].get("title") or item["name"], section=item["section"], asked=item["plan"].get("parent"), wave=item["plan"].get("wave", 0))
    for page in plan["pages"]:
        put(page["url"], title=page["title"], section=page["section"], asked=page.get("parent"), wave=page.get("wave", 0))
    put("/", title="صفحهٔ اصلی", section=HOME)
    if not started(plan) and any(c["section"] == BLOG for c in live):
        put("/blog/", title="بلاگ", section=BLOG)

    heads = {topic: path_key(c["target_url"]) for topic, c in _heads(project, live).items()}
    blog = next((k for k in nodes if nodes[k]["extra"] and nodes[k]["section"] == BLOG), None)
    for key, node in nodes.items():
        parts = key.strip("/").split("/")
        above = ["/" + "/".join(parts[:n]) + "/" for n in range(len(parts) - 1, 0, -1)]
        topic = heads.get(node["clusters"][0]["topic"]) if node["clusters"] else None
        options = [node["asked"], *above, blog if node["section"] == BLOG else topic, "/"]
        node["parent"] = None if key == "/" else next(p for p in options if p in nodes and p != key)
        node["lost"] = node["asked"] if node["asked"] and node["asked"] not in nodes else None
    for key, node in nodes.items():  # والدهای چرخشی: حلقه از همین صفحه باز می‌شود
        seen, up = {key}, node["parent"]
        while up and up not in seen:
            seen.add(up)
            up = nodes[up]["parent"]
        if up == key:
            node["parent"] = "/"

    children: dict[str, list] = {}
    for key, node in nodes.items():
        node["volume"] = sum(c["volume"] or 0 for c in node["clusters"]) or None
        children.setdefault(node["parent"], []).append(key)
    order, stack = [], [("/", 0)]
    while stack:
        key, depth = stack.pop()
        nodes[key]["depth"] = depth
        order.append(key)
        ranked = sorted(children.get(key, []), key=lambda k: (nodes[k]["section"] == BLOG, nodes[k]["extra"] and not children.get(k), -(nodes[k]["volume"] or 0), k))
        stack += [(k, depth + 1) for k in reversed(ranked)]
    for key in reversed(order):  # فرزندها اول، چون والد نباید بعد از فرزندش ساخته شود
        node = nodes[key]
        node["auto"] = not node["wave"]
        if node["auto"]:
            own = 3 if node["section"] == BLOG else 1 if node["depth"] < 2 else 2
            node["wave"] = min([own, *(nodes[k]["wave"] for k in children.get(key, []))])
    return {key: nodes[key] for key in order}


def _missing(plan: dict, found: list[dict]) -> list[dict]:
    """خوشه‌هایی که بعد از ساخت ساختار هنوز کسی جایشان را تعیین نکرده است."""
    return [c for c in found if started(plan) and c["bucket"] != "brand" and not c["skip"] and not c["plan"].get("placed")]


def _issues(plan: dict, nodes: dict, found: list[dict]) -> list[dict]:
    name = lambda k: {"key": k, "title": nodes[k]["title"], "url": nz.display_url(nodes[k]["url"])}
    brief = lambda items: [{"id": c["id"], "name": c["name"]} for c in items]
    out = [{"type": "same_url", **name(k), "clusters": brief(n["clusters"])} for k, n in nodes.items() if len(n["clusters"]) > 1]
    if missing := _missing(plan, found):
        out.append({"type": "missing", "late": bool(plan["approved_at"]), "clusters": brief(missing)})
    lost: dict[str, list] = {}
    for key, node in nodes.items():
        if node["lost"]:
            lost.setdefault(node["lost"], []).append(node["title"])
    out += [{"type": "lost_parent", "url": k, "titles": v} for k, v in lost.items()]
    for key, node in nodes.items():
        first = min((n["wave"] for n in nodes.values() if n["parent"] == key), default=3)
        if first < node["wave"]:
            out.append({"type": "late_parent", **name(key), "wave": node["wave"], "need": first})
    if deep := [name(k) for k, n in nodes.items() if n["depth"] > MAX_DEPTH]:
        out.append({"type": "deep", "pages": deep})
    slugs: dict[bool, list] = {True: [], False: []}
    for key, node in nodes.items():
        if node["clusters"] and key != "/":
            slugs[key.strip("/").split("/")[-1].isascii()].append(name(key))
    if all(slugs.values()):
        few = min(slugs, key=lambda k: len(slugs[k]))
        out.append({"type": "mixed_slugs", "latin": few, "pages": slugs[few]})
    return out


def status(slug: str, project: dict, found: list[dict]) -> dict:
    """خلاصه برای ردیف مرحله‌ها و ترتیب بریف‌ها."""
    plan = load(slug)
    nodes, missing = tree(project, plan, found), len(_missing(plan, found))
    return {"started": started(plan), "done": bool(plan["approved_at"]) and not missing, "missing": missing, "approved": bool(plan["approved_at"]), "pages": len(nodes),
            "first": sum(n["wave"] == 1 for n in nodes.values()), "waves": {c["id"]: n["wave"] for n in nodes.values() for c in n["clusters"]} if started(plan) else {}}


def place_of(slug: str, project: dict, found: list[dict], cid: str) -> dict | None:
    """جای یک خوشه در ساختار، برای بریف همان صفحه."""
    plan = load(slug)
    nodes = tree(project, plan, found) if started(plan) else {}
    node = next((n for n in nodes.values() if any(c["id"] == cid for c in n["clusters"])), None)
    return node and {"node": node, "parent": nodes.get(node["parent"]), "children": [n for n in nodes.values() if n["parent"] == node["key"]]}


def view(slug: str) -> dict:
    project, store, plan = ws.load_project(slug), kw.load(slug), load(slug)
    found = kw.build(project, store)["clusters"]
    nodes = tree(project, plan, found)
    rows = [{**{k: n[k] for k in ("key", "url", "title", "section", "wave", "auto", "depth", "parent", "extra", "volume")}, "label": nz.display_url(n["url"]), "exists": n["url"].startswith("http"),
             "clusters": [{"id": c["id"], "name": c["name"], "primary": c["primary"], "count": len(c["keywords"]), "keywords": [k["keyword"] for k in c["keywords"][:10]]} for c in n["clusters"]]} for n in nodes.values()]
    return {"rows": rows, "issues": _issues(plan, nodes, found), "clusters": sum(c["bucket"] != "brand" for c in found), "sections": clusters.SECTIONS,
            "skipped": [{"id": c["id"], "name": c["name"], "volume": c["volume"]} for c in found if c["skip"]],
            "started": started(plan), "imported": bool(plan["imported_at"]), "approved": bool(plan["approved_at"])}


# ---------- تغییر ----------

def _wave(value) -> int:
    found = re.search(r"[1-3]", str(value or "").translate(nz.CHARS))
    return int(found[0]) if found else 0


def _record(store: dict, item: dict) -> dict:
    return store["clusters"].setdefault(item["id"], store["clusters"].pop(item["record"], {}))


class _Edit:
    """خواندن، تغییر و ذخیرهٔ هر دو فایل زیر یک قفل."""

    def __init__(self, slug: str):
        self.slug = slug

    def __enter__(self):
        kw._lock.acquire()
        try:
            self.project, self.store, self.plan = ws.load_project(self.slug), kw.load(self.slug), load(self.slug)
            self.found = kw.build(self.project, self.store)["clusters"]
            self.nodes = tree(self.project, self.plan, self.found)
            self.known = _known(self.store)
        except BaseException:
            kw._lock.release()
            raise
        return self

    def __exit__(self, kind, *_):
        try:
            if kind is None:
                _save(self.slug, self.store, self.plan)
        finally:
            kw._lock.release()

    def node(self, key) -> dict:
        if str(key) not in self.nodes:
            raise ws.WorkspaceError("این صفحه دیگر در ساختار نیست؛ صفحه را تازه کنید.")
        return self.nodes[str(key)]

    def picked(self, ids: list) -> list[dict]:
        wanted = set(map(str, ids))
        return [c for c in self.found if c["id"] in wanted and c["bucket"] != "brand"]

    def page(self, node: dict) -> dict:
        """رکورد صفحهٔ بدون عبارت؛ صفحه‌ای که ابزار پیشنهاد داده با اولین تغییر ذخیره می‌شود."""
        page = next((p for p in self.plan["pages"] if path_key(p["url"]) == node["key"]), None)
        if page is None:
            page = self.add(node["url"], node["title"], node["section"])
        return page

    def add(self, url: str, title: str, section: str, **more) -> dict:
        if len(self.plan["pages"]) >= MAX_PAGES:
            raise ws.WorkspaceError(f"سقف صفحه‌های بدون عبارت {MAX_PAGES} مورد است.")
        page = {"url": url, "title": title or nz.display_url(url).strip("/") or "صفحهٔ اصلی", "section": section, **{k: v for k, v in more.items() if v}}
        self.plan["pages"].append(page)
        return page

    def records(self, node: dict) -> list[dict]:
        return [_record(self.store, c) for c in node["clusters"]] or [self.page(node)]

    def move(self, old: str, url: str) -> int:
        """آدرس تازهٔ یک صفحه؛ زیرصفحه‌هایی که مسیرشان با آدرس قبلی شروع می‌شود هم همراهش می‌روند، جز صفحه‌ای که از قبل روی سایت هست."""
        base = urlsplit(url).path.rstrip("/")
        moved = {old: url}
        for key, node in self.nodes.items():
            if key != old and key.startswith(old) and not node["url"].startswith("http"):
                target = base + "/" + "/".join(node["url"].strip("/").split("/")[old.count("/") - 1:]) + "/"
                if path_key(target) not in self.nodes:
                    moved[key] = target
        for key, node in self.nodes.items():
            fresh = {"parent": path_key(moved[node["parent"]])} if node["parent"] in moved else {}
            if key in moved and key != old:
                fresh["target_url" if node["clusters"] else "url"] = moved[key]
            for record in self.records(node) if fresh else []:
                record.update(fresh)
        return len(moved) - 1

    def rehome(self, key: str, target: str) -> None:
        """زیرصفحه‌های صفحه‌ای که جابه‌جا یا حذف شده همراه آن می‌روند."""
        for child in [n for n in self.nodes.values() if n["parent"] == key]:
            for record in self.records(child):
                record["parent"] = target


def save(slug: str, changes: dict) -> dict:
    """ویرایش یک صفحه: نام، آدرس، نوع، والد یا موج. cluster یعنی فقط همان خوشه از صفحهٔ مشترک جدا شود."""
    with _Edit(slug) as edit:
        node = edit.node(changes.get("key"))
        one = next((c for c in node["clusters"] if c["id"] == changes.get("cluster")), None)
        if changes.get("cluster") and not one:
            raise ws.WorkspaceError("این خوشه دیگر در این صفحه نیست؛ صفحه را تازه کنید.")
        records, new, moved = [_record(edit.store, one)] if one else edit.records(node), {}, 0
        if changes.get("title") is not None:
            new["title"] = kw.tidy(changes["title"])
            if not new["title"]:
                raise ws.WorkspaceError("نام صفحه را بنویسید.")
        if changes.get("section"):
            if changes["section"] not in clusters.SECTIONS:
                raise ws.WorkspaceError("نوع صفحه شناخته نشد.")
            new["section"] = changes["section"]
        if changes.get("wave"):
            new["wave"] = _wave(changes["wave"])
        if changes.get("parent"):
            up = edit.node(changes["parent"])["key"]
            walk = up
            while walk and walk != node["key"]:
                walk = edit.nodes[walk]["parent"]
            if walk:
                raise ws.WorkspaceError("یک صفحه نمی‌تواند زیر خودش یا زیرصفحهٔ خودش باشد.")
            new["parent"] = up
        if changes.get("url") is not None:
            url = _address(edit.project, edit.known, changes["url"])
            if not url:
                raise ws.WorkspaceError("آدرس باید مسیری باشد که با / شروع می‌شود، مثل /shoes/hiking/.")
            key = path_key(url)
            if key != node["key"]:
                if key in edit.nodes:
                    raise ws.WorkspaceError(f"این آدرس برای «{edit.nodes[key]['title']}» است. آدرس دیگری بنویسید، یا اگر هر دو یک صفحه‌اند در کیورد مپ یکی‌شان کنید.")
                if node["key"] == "/" and not node["clusters"]:
                    raise ws.WorkspaceError("آدرس صفحهٔ اصلی عوض نمی‌شود.")
                if not one and node["key"] != "/":
                    moved = edit.move(node["key"], url)
            new["target_url" if node["clusters"] else "url"] = url
        for record in records:
            record.update(new)
        return {"moved": moved}


def place(slug: str, ids: list) -> dict:
    """جای پیشنهادی ابزار برای این خوشه‌ها پذیرفته می‌شود."""
    with _Edit(slug) as edit:
        return {"placed": _settle(edit, {c["id"] for c in edit.picked(ids) if not c["skip"]})}


def _settle(edit: _Edit, ids: set) -> int:
    count = 0
    for node in edit.nodes.values():
        for item in node["clusters"]:
            if item["id"] in ids:
                _record(edit.store, item).update(target_url=node["url"], section=item["section"], parent=node["parent"] or "/", wave=node["wave"], placed=True)
                count += 1
    return count


def skip(slug: str, ids: list, on: bool) -> dict:
    """خوشه‌ای که صفحه نمی‌خواهد از ساختار و بریف‌ها کنار می‌رود، ولی در کیورد مپ می‌ماند."""
    with _Edit(slug) as edit:
        items = edit.picked(ids)
        gone = {c["id"] for c in items}
        for node in list(edit.nodes.values()) if on else []:
            if node["clusters"] and gone >= {c["id"] for c in node["clusters"]} and node["key"] != "/":
                edit.rehome(node["key"], node["parent"])
        for item in items:
            record = _record(edit.store, item)
            record.pop("skip", None)
            record["placed"] = True
            if on:
                record["skip"] = True
        return {"changed": len(items)}


def relocate(slug: str, moves: dict[str, str]) -> int:
    """آدرس تازهٔ چند صفحه با هم، بدون عوض شدن جایشان در درخت: آدرس واقعی بعد از ساخت در سایت، یا اسلاگ‌های تازه."""
    with _Edit(slug) as edit:
        moves = {k: _address(edit.project, edit.known, u) for k, u in moves.items() if k in edit.nodes and k != "/"}
        moves = {k: u for k, u in moves.items() if u and u != edit.nodes[k]["url"]}
        keys = {k: path_key(moves.get(k, n["url"])) for k, n in edit.nodes.items()}
        twice = [k for k in moves if list(keys.values()).count(keys[k]) > 1]
        for key in twice:
            keys[key] = key
            del moves[key]
        changes = {}
        for key, node in edit.nodes.items():
            if key in moves or node["parent"] in moves:
                fresh = {"parent": keys.get(node["parent"], node["parent"])} if node["parent"] else {}
                if key in moves:
                    fresh["target_url" if node["clusters"] else "url"] = moves[key]
                    if node["clusters"]:
                        # صفحهٔ تازه‌ساخته هنوز متن ندارد و همان «جدید» می‌ماند
                        for item, record in zip(node["clusters"], edit.records(node)):
                            record.setdefault("work_type", item["work_type"])
                changes[key] = (edit.records(node), fresh)
        for records, fresh in changes.values():
            for record in records:
                record.update(fresh)
        return len(moves)


def add_page(slug: str, data: dict) -> dict:
    with _Edit(slug) as edit:
        url = _address(edit.project, edit.known, data.get("url"))
        if not url:
            raise ws.WorkspaceError("آدرس باید مسیری باشد که با / شروع می‌شود، مثل /about/.")
        if path_key(url) in edit.nodes:
            raise ws.WorkspaceError("این آدرس از قبل در ساختار هست.")
        section = data.get("section") if data.get("section") in clusters.SECTIONS else "سایر"
        edit.add(url, kw.tidy(data.get("title")), section, parent=data.get("parent") if data.get("parent") in edit.nodes else "", wave=_wave(data.get("wave")), mine=True)
        return {"ok": True}


def drop_page(slug: str, key: str) -> dict:
    with _Edit(slug) as edit:
        node = edit.node(key)
        if node["clusters"] or node["key"] == "/":
            raise ws.WorkspaceError("فقط صفحهٔ بدون عبارت حذف می‌شود.")
        edit.rehome(node["key"], node["parent"])
        edit.plan["pages"] = [p for p in edit.plan["pages"] if path_key(p["url"]) != node["key"]]
        return {"ok": True}


def approve(slug: str) -> dict:
    """همین درخت نهایی می‌شود: آدرس و جای همهٔ صفحه‌ها ثبت می‌شود و با دادهٔ تازه خودبه‌خود عوض نمی‌شود."""
    with _Edit(slug) as edit:
        if not any(n["clusters"] for n in edit.nodes.values()):
            raise ws.WorkspaceError("هنوز صفحه‌ای در ساختار نیست. اول کیورد مپ را کامل کنید.")
        twice = next((n for n in edit.nodes.values() if len(n["clusters"]) > 1), None)
        if twice:
            raise ws.WorkspaceError(f"دو خوشه با هم آدرس {nz.display_url(twice['url'])} را دارند؛ اول یکی‌شان کنید یا آدرس جدا بدهید.")
        _settle(edit, {c["id"] for c in edit.found})
        for node in edit.nodes.values():
            if node["extra"] and node["key"] != "/":
                edit.page(node).update(parent=node["parent"], wave=node["wave"])
        edit.plan["approved_at"] = _now()
        return {"pages": len(edit.nodes)}


# ---------- ورود جواب مدل ----------

def _rows(text: str) -> list[dict]:
    out = []
    for head, rows in kw.tables(text):
        at = {field: head.index(n) for field, names in FIELDS.items() for n in reversed(names) if n in head}
        if {"keyword", "url"} <= set(at):
            out += [{f: cells[i].strip("`*«» ") for f, i in at.items() if i < len(cells)} for cells in rows]
    return out


def fits(text: str) -> bool:
    """جدول ساختار سایت است، نه جدول کلمات: آدرس دارد ولی خوشه و حجم ندارد."""
    heads = [set(head) for head, _ in kw.tables(text) if "keyword" in head]
    return bool(heads) and "target_url" in heads[-1] and not heads[-1] & {"cluster", "volume", "خوشه", "حجم"}


def import_answer(slug: str, text: str) -> dict:
    """درخت سایت از جدول keyword | page_title | section | target_url | parent_url | wave. هیچ عبارت تازه‌ای به بانک اضافه نمی‌شود."""
    rows = _rows(text)
    if not rows:
        raise ws.WorkspaceError("جدولی با ستون‌های keyword و target_url در جواب پیدا نشد. کل جواب مدل را بچسبانید.")
    with _Edit(slug) as edit:
        names: dict[str, dict] = {}
        for pick in (lambda c: [c["name"]], lambda c: [c["primary"]], lambda c: [k["keyword"] for k in c["keywords"]]):
            for item in edit.found:
                for word in pick(item):
                    names.setdefault(nz.query_key(word), item)
        titles, chosen, extras, dropped, rejected = {}, {}, {}, set(), 0
        for row in rows:
            row["address"], word = _address(edit.project, edit.known, row.get("url")), row.get("keyword", "")
            row["item"] = None if word.lower() in EMPTY else names.get(nz.query_key(kw.tidy(word)))
            row["name"] = next((t for t in (kw.tidy(row.get("title")), kw.tidy(word)) if t.lower() not in EMPTY), "")
            if row["address"] and row["name"]:
                titles.setdefault(nz.query_key(row["name"]), path_key(row["address"]))
        for row in rows:
            item, up = row["item"], row.get("parent", "")
            parent = path_key(up) if _address(edit.project, {}, up) else titles.get(nz.query_key(up), "")
            detail = {"title": row["name"], "section": SECTION_KEYS.get(nz.query_key(row.get("section", "")), ""), "parent": parent, "wave": _wave(row.get("wave"))}
            if item and (item["bucket"] == "brand" or item["id"] in chosen or item["id"] in dropped):
                continue
            if item and row.get("url", "").lower() in EMPTY:
                dropped.add(item["id"])
            elif not row["address"]:
                rejected += 1
            elif item:
                chosen[item["id"]] = {**detail, "target_url": row["address"]}
            elif path_key(row["address"]) != "/":
                extras.setdefault(path_key(row["address"]), {**detail, "url": row["address"]})
        if not chosen:
            raise ws.WorkspaceError("هیچ ردیفی از جدول با خوشه‌های کیورد مپ یکی نبود. ستون keyword باید نام خوشه‌ها را بدون تغییر داشته باشد.")
        for item in edit.found:
            if item["bucket"] == "brand":
                continue
            record = _record(edit.store, item)
            for name in ("title", "parent", "wave", "placed", *(["skip"] if item["id"] in chosen else [])):
                record.pop(name, None)
            if item["id"] in chosen:
                record.update({k: v for k, v in chosen[item["id"]].items() if v}, placed=True)
            elif item["id"] in dropped or item["skip"]:
                record.update(skip=True, placed=True)
        used = {path_key(c["target_url"]) for c in chosen.values()}
        edit.plan["pages"] = [p for p in edit.plan["pages"] if p.get("mine") and path_key(p["url"]) not in used | set(extras)]
        for key, page in extras.items():
            if key not in used:
                edit.add(page["url"], page["title"], page["section"] or "سایر", parent=page["parent"], wave=page["wave"])
        edit.plan.update(imported_at=_now(), approved_at=None)
        return {"placed": len(chosen), "extra": len(set(extras) - used), "skipped": len(dropped), "rejected": rejected}
