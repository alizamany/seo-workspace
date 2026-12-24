"""محتوای هر صفحه: متن، Title و Meta، تصویرها، تأیید کاربر و گذاشتن در سایت.

متن از جواب مدل خوانده می‌شود و تا کاربر تأییدش نکند به سایت نمی‌رود. هنگام انتشار چیزی حذف نمی‌شود و متنی که از قبل در سایت هست فقط
با اجازهٔ جدا عوض می‌شود؛ نسخهٔ قبلی‌اش در پروژه می‌ماند تا بشود برش گرداند.
"""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import re
import secrets
import threading
import zipfile
from base64 import b64decode
from datetime import date

import clusters
import keywords as kw
import normalize as nz
import rollout
import schema
import structure
import wordpress as wp
import workspace as ws

PLAYBOOK = "page-content"
MORE = "<!--more-->"
FIELDS = {"title": ("title", "seo title", "عنوان سئو", "title tag"), "meta": ("meta description", "meta", "توضیح متا", "متا", "description"), "h1": ("h1", "عنوان صفحه", "تیتر اصلی"),
          "slug": ("slug", "اسلاگ"), "excerpt": ("excerpt", "خلاصه", "چکیده")}
PARTS = {"body": ("متن", "content", "body", "text", "inhalt", "متن صفحه"), "images": ("تصویرها", "تصاویر", "images", "bilder"), "notes": ("یادداشت", "یادداشت‌ها", "یادداشتها", "notes", "notizen", "برای تأیید", "برای تایید")}
LIMITS = {"title": 300, "meta": 600, "h1": 300, "slug": 200, "excerpt": 1000, "body": 150_000, "notes": 20_000}
MAX_IMAGE = 6 * 1024 * 1024
HEAVY = 400 * 1024
MAX_IMAGES = 12
MAGIC = ((b"\x89PNG\r\n\x1a\n", "png", "image/png"), (b"\xff\xd8\xff", "jpg", "image/jpeg"), (b"RIFF", "webp", "image/webp"))
BUILDERS = ("data-elementor-type", "elementor-element", "[vc_row", "[et_pb_", "fl-builder-content", "ct-section", "brxe-")
BLANK = schema.BLANK
PLUGINS = {"yoast": "Yoast", "rankmath": "Rank Math"}  # افزونه‌هایی که خودشان JSON-LD مسیر و مقاله را می‌سازند
HOW = ("draft", "publish", "schedule")
_lock = threading.RLock()


def load(slug: str) -> dict:
    path = ws.project_dir(slug) / "content.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else {}


def _save(slug: str, data: dict) -> None:
    ws.write_text(ws.project_dir(slug) / "content.json", json.dumps(data, ensure_ascii=False, indent=1) + "\n")


# ---------- خواندن جواب مدل ----------

def _label(line: str) -> str:
    return nz.query_key(re.sub(r"[^\w\s\u200c]", " ", line))


NAMES = {_label(n): (kind, key) for kind, group in (("field", FIELDS), ("part", PARTS)) for key, names in group.items() for n in names}


def parse(text: str) -> dict:
    """قالبی که پلی‌بوک می‌خواهد: چند سطر «نام: مقدار»، بعد بخش‌های متن، تصویرها و یادداشت."""
    lines = [line.rstrip() for line in text.replace("\r", "").strip().split("\n")]
    fence = next((i for i, line in enumerate(lines) if re.match(r"^\s*(`{3,}|~{3,})\s*(markdown|md|text)?\s*$", line)), None)
    if fence is not None and fence < 40:  # کل خروجی در یک بلوک کد آمده تا دکمهٔ کپی همان متن خام را بدهد
        mark = lines[fence].strip()[:3]
        end = next((i for i in range(len(lines) - 1, fence, -1) if lines[i].strip().startswith(mark)), len(lines))
        lines = lines[fence + 1:end]
    out: dict = {**{k: "" for k in FIELDS}, "body": "", "notes": "", "images": []}
    part, parts = "head", {"head": [], "body": [], "images": [], "notes": []}
    for line in lines:
        bare = line.strip()
        named = NAMES.get(_label(bare)) if bare and len(bare) < 40 and "|" not in bare and re.match(r"^[=#*\-_\s]*[^\s=#*\-_]", bare) else None
        if named and named[0] == "part" and re.match(r"^\s*(={2,}|#{1,3}\s|\*\*|-{3,})", bare):
            part = named[1]
            continue
        if part == "head":
            field = re.match(r"^[\s>*\-#]*\**\s*([^:：|]{1,30}?)\s*\**\s*[:：]\s*\**\s*(.*)$", line)
            found = field and NAMES.get(_label(field[1]))
            if found and found[0] == "field":
                out[found[1]] = field[2].strip().strip("*`").strip()
                continue
        parts[part].append(line)
    if not parts["body"]:  # مدل سرعنوان «متن» را ننوشته؛ از اولین تیتر به بعد متن است
        first = next((i for i, line in enumerate(parts["head"]) if re.match(r"^#{1,4}\s", line)), None)
        parts["body"] = parts["head"][first:] if first is not None else []
    out["body"], out["notes"] = _split("\n".join(parts["body"])).strip(), "\n".join(parts["notes"]).strip()
    if len(re.sub(r"\W", "", out["body"])) < 80:
        raise ws.WorkspaceError("متن صفحه در جواب پیدا نشد. کل جواب مدل را با دکمهٔ Copy خودش کپی کنید، نه با انتخاب متن.")
    top = re.match(r"^#\s+(.+)\n*", out["body"])
    if top:  # H1 را قالب سایت می‌سازد
        out["h1"], out["body"] = out["h1"] or top[1].strip(" *#"), out["body"][top.end():].strip()
    for head, rows in kw.tables("\n".join(parts["images"])):
        at = {k: head.index(k) for k in ("file", "alt", "prompt") if k in head}
        if "file" in at:
            out["images"] += [{"name": _name(cells[at["file"]]), **{k: cells[i].strip("`* ") for k, i in at.items() if k != "file" and i < len(cells)}} for cells in rows if len(cells) > at["file"]]
    for alt, name in re.findall(r"!\[([^\]]*)\]\(([^)\s]+)\)", out["body"]):
        if _name(name) not in [i["name"] for i in out["images"]]:
            out["images"].append({"name": _name(name), "alt": alt, "prompt": ""})
    out["images"] = [i for i in out["images"] if i["name"]][:MAX_IMAGES]
    return {**out, **{k: out[k][:n] for k, n in LIMITS.items()}}


def as_answer(item: dict) -> str:
    """متن فعلی صفحه به همان قالبی که مدل می‌دهد و parse می‌خواند."""
    cell = lambda text: str(text or "").replace("\n", " ").replace("|", "\\|").strip()
    head = [f"{name}: {item[key]}" for name, key in (("Title", "title"), ("Meta Description", "meta"), ("H1", "h1"), ("Slug", "slug"), ("Excerpt", "excerpt")) if item.get(key)]
    images = [f"| {i['name']} | {cell(i.get('alt'))} | {cell(i.get('prompt'))} |" for i in item["images"]]
    return "\n".join([*head, "", "=== متن ===", "", item["body"], *(["", "=== تصویرها ===", "", "| file | alt | prompt |", "|---|---|---|", *images] if images else []), *(["", "=== یادداشت ===", "", item["notes"]] if item.get("notes") else [])]).strip()


def _split(text: str) -> str:
    return re.sub(r"<!--\s*more\s*-->", MORE, text, flags=re.I)


def _name(text: str) -> str:
    """نام فایل تصویر بدون پسوند، لاتین و کوتاه."""
    return re.sub(r"[^a-z0-9]+", "-", re.sub(r"\.(png|jpe?g|webp|gif|avif)$", "", text.strip("`* ").split("/")[-1].lower())).strip("-")[:60]


# ---------- متن به HTML سایت ----------

def _inline(text: str, link) -> str:
    out, at = [], 0
    for m in re.finditer(r"\[([^\]]+)\]\(([^)\s]+)\)", text):
        out.append(_marks(text[at:m.start()]))
        href = link(m[2])
        out.append(f'<a href="{html.escape(href)}">{_marks(m[1])}</a>' if href else _marks(m[1]))
        at = m.end()
    return "".join(out) + _marks(text[at:])


def _marks(text: str) -> str:
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: f"<strong>{m[1] or m[2]}</strong>", text)
    text = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<em>\1</em>", text)
    return re.sub(r"`([^`]+)`", r"\1", text)


def site_html(body: str, link=lambda url: url, image=lambda name, alt: "") -> str:
    """HTML تمیز برای سایت: بدون کلاس، style و کد. هر چیز دیگری در متن escape می‌شود."""
    lines, out, i = body.replace("\r", "").split("\n"), [], 0
    item = lambda line: re.match(r"^\s*([-*•]|\d+[.)])\s+(.*)", line.translate(nz.CHARS) if re.match(r"^\s*[۰-۹]", line) else line)
    text = lambda t: _inline(t.strip(), link)
    while i < len(lines):
        line = lines[i].strip()
        heading, shot = re.match(r"^(#{1,6})\s+(.*?)\s*#*$", line), re.match(r"^!\[([^\]]*)\]\(([^)\s]+)\)$", line)
        if re.fullmatch(r"<!--\s*more\s*-->", line, re.I):
            out.append(MORE)
        elif heading:
            level = min(max(len(heading[1]), 2), 4)
            out.append(f"<h{level}>{text(heading[2].strip('* '))}</h{level}>")
        elif shot:
            out.append(image(_name(shot[2]), shot[1]))
        elif line.startswith("|") and i + 1 < len(lines) and re.fullmatch(r"\|?[\s:|-]*-[\s:|-]*\|?", lines[i + 1].strip()):
            row = lambda raw, tag: "<tr>" + "".join(f"<{tag}>{text(c)}</{tag}>" for c in kw._cells(raw, "|")) + "</tr>"
            head, i, rows = row(line, "th"), i + 2, []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(row(lines[i].strip(), "td"))
                i += 1
            out.append(f"<table><thead>{head}</thead><tbody>{''.join(rows)}</tbody></table>")
            continue
        elif item(line):
            tag, rows = "ol" if item(line)[1][0].isdigit() else "ul", []
            while i < len(lines) and (found := item(lines[i])) and found[1][0].isdigit() == (tag == "ol"):
                rows.append("<li>" + text(re.sub(r"^\s*([-*•]|[\d۰-۹]+[.)])\s+", "", lines[i])) + "</li>")
                i += 1
            out.append(f"<{tag}>{''.join(rows)}</{tag}>")
            continue
        elif line.startswith(">"):
            out.append(f"<blockquote><p>{text(line.lstrip('> '))}</p></blockquote>")
        elif line and not re.fullmatch(r"([-*_=]\s*){3,}", line) and not line.startswith("<!--"):
            out.append(f"<p>{text(line)}</p>")
        i += 1
    return "\n".join(filter(None, out))


# ---------- خوشه و صفحه ----------

def _shop(slug: str) -> bool:
    return rollout.platform(slug) == "woocommerce"


def _items(slug: str) -> list[dict]:
    """خوشه‌هایی که صفحه و بریف می‌خواهند، همراه محتوای هرکدام. محتوای خوشه‌ای که در کیورد مپ یکی شده با آدرسش پیدا می‌شود."""
    import intake
    data, rows = load(slug), intake.briefs(slug)
    ids = {r["id"] for r in rows}
    lost = {v["key"]: v for k, v in data.items() if k not in ids and v.get("key")}
    return [{**r, "item": data.get(r["id"]) or lost.get(structure.path_key(r["target_url"]))} for r in rows]


def _find(slug: str, cid: str) -> dict:
    row = next((r for r in _items(slug) if r["id"] == cid), None)
    if not row:
        raise ws.WorkspaceError("این صفحه در کیورد مپ پیدا نشد؛ شاید خوشه‌اش یکی یا حذف شده است.")
    return row


STATES = {"brief": "بریف لازم دارد", "text": "متن لازم دارد", "review": "منتظر تأیید متن", "ready": "آمادهٔ سایت", "draft": "پیش‌نویس در سایت", "scheduled": "زمان‌بندی‌شده", "live": "منتشرشده"}


def state_of(row: dict) -> str:
    item = row.get("item")
    site = (item or {}).get("site") or {}
    if item and item["body"]:
        if not item.get("approved_at"):
            return "review"
        if not site or site["sha"] != _sha(item):
            return "ready"
        return {"publish": "live", "future": "scheduled"}.get(site["status"], "draft")
    return "live" if row["status"] == clusters.STATUSES[3] else "text" if row["ready"] else "brief"


def _sha(item: dict) -> str:
    """اثر انگشت محتوای تأییدشده؛ اگر بعد از انتشار متن عوض شود، صفحه دوباره «آمادهٔ سایت» می‌شود."""
    kept = [item[k] for k in ("title", "meta", "h1", "body", "excerpt")] + [[i["name"], i.get("alt"), i.get("file")] for i in item["images"]]
    return hashlib.sha256(json.dumps(kept, ensure_ascii=False).encode()).hexdigest()[:16]


def queue(slug: str) -> list[dict]:
    """همهٔ صفحه‌ها با وضعیت محتوا؛ برای تقویم، صفحهٔ محتوا، مرحله‌ها و کانکتور."""
    shop, out, pages = _shop(slug), [], Pages(slug)
    for row in _items(slug):
        item = row.pop("item")
        site = (item or {}).get("site") or {}
        state = state_of({**row, "item": item})
        out.append({**row, "state": state, "state_title": STATES[state], "kind": rollout.kind_of(row["section"], shop), "blog": row["section"] == structure.BLOG,
                    "relink": any(pages.state(u)[0] == "live" for u in site.get("pending") or []),
                    "content": item and {"title": item["title"], "by": item.get("by", ""), "saved_at": item["saved_at"], "images": len(item["images"]), "files": sum(bool(i.get("file")) for i in item["images"])},
                    "site": {k: site.get(k) for k in ("url", "edit", "status", "at", "pending", "seo", "lost")} if site else None})
    return out


def _fold(rows: list[dict]) -> dict:
    counts = {k: 0 for k in STATES}
    for row in rows:
        counts[row["state"]] += 1
    return counts


def counts(slug: str) -> dict:
    return _fold([r for r in queue(slug) if r["planned"]])


# ---------- بررسی پیش از انتشار ----------

def _links(body: str) -> list[str]:
    return [url for shot, url in re.findall(r"(!?)\[[^\]]*\]\(([^)\s]+)\)", body) if not shot]


class Pages:
    """آدرس‌های سایت: کدام صفحه زنده است و لینک نوشته‌شده الان به کجا می‌رسد."""

    def __init__(self, slug: str):
        self.project, data, store = ws.load_project(slug), rollout.load(slug), kw.load(slug)
        self.moved, self.built = data["moved"], data["built"]
        self.known = structure._known(store)
        self.rows = {r["key"]: r for r in structure.view(slug)["rows"]}
        self.planned = {k: r["title"] for k, r in self.rows.items()}
        self.tree = self.rows if structure.started(structure.load(slug)) else {}

    def state(self, url: str) -> tuple[str, str]:
        """(وضعیت، آدرس): out خارج از سایت، live، wait هنوز منتشر نشده، lost در سایت و ساختار نیست، bad آدرس نامعتبر."""
        if url.startswith("#"):
            return "live", url
        if url.startswith("//") or not re.match(r"https?://|/", url):
            return "bad", ""
        if not url.startswith("/") and not kw._own_url(self.project, url):
            return "out", url
        key = structure.path_key(url)
        key = self.moved.get(key, key)
        built = self.built.get(key)
        if key == "/":
            return "live", "/"
        if built:
            return ("live", built["url"]) if built["status"] == "publish" else ("wait", "")
        if key in self.known:
            return "live", self.known[key]
        return ("wait", "") if key in self.planned else ("lost", "")

    def link(self, waiting: set):
        def resolve(url: str) -> str:
            state, href = self.state(url)
            if state == "wait":
                waiting.add(self.moved.get(structure.path_key(url), structure.path_key(url)))
            return href if href else ""
        return resolve


def forbidden(slug: str) -> list[str]:
    """واژه‌های داخل گیومه در بخش «ممنوع» قوانین پروژه؛ همان فهرستی که به مدل هم گفته می‌شود."""
    out, inside = [], False
    for line in ws.read_doc(slug, "rules.md").splitlines():
        if line.startswith("#"):
            inside = bool(re.search(r"ممنوع|verboten|forbidden|banned", line, re.I))
        elif inside:
            out += re.findall(r"[«„“\"]([^«»„“”\"\n]{2,40})[»“”\"]", line)
    return list(dict.fromkeys(w.strip() for w in out if w.strip()))


def _fold_text(text: str) -> str:
    """متن با فاصلهٔ ساده و املای یکسان، تا «ارزان‌ترین» و «ارزان ترین» یکی دیده شوند."""
    return re.sub(r"\s+", " ", text.replace("\u200c", " ").translate(nz.CHARS)).lower()


def _times(phrase: str, text: str) -> int:
    inner = r"\s*".join(map(re.escape, _fold_text(phrase).split()))
    return len(re.findall(rf"(?<!\w){inner}(?!\w)", text)) if inner else 0


def _wording(slug: str, row: dict, item: dict, terms: list[str]) -> list[str]:
    """چیزهایی که چشم زود از دست می‌دهد: واژهٔ ممنوع پروژه، تکرار مصنوعی، عبارت‌های جاافتاده و متن کوتاه."""
    body = re.sub(r"!?\[([^\]]*)\]\([^)]*\)|<!--.*?-->|[#|*]", r"\1 ", item["body"])
    text, whole = _fold_text(body), _fold_text(" ".join((item["title"], item["meta"], item["h1"], item["excerpt"], body)))
    count, out = len(text.split()), []
    if used := [w for w in forbidden(slug) if _times(w, whole)]:
        out.append(f"{'، '.join(f'«{w}»' for w in used[:5])} در متن هست و قوانین پروژه بدون سند اجازه نمی‌دهد.")
    if (n := _times(row["primary"], text)) >= 6 and count / n < 40:
        out.append(f"«{row['primary']}» در متن {n} بار آمده، یعنی هر {round(count / n)} کلمه یک بار؛ چند مورد را با ضمیر یا هم‌معنی عوض کنید.")
    known = clusters.words(whole)
    if absent := [t for t in terms if not clusters.words(t) <= known]:
        out.append(f"این عبارت‌های همین خوشه در متن نیستند: {'، '.join(absent[:4])}. اگر طبیعی می‌نشینند، در متن یا تیترها بیاورید.")
    if count < (400 if row["section"] == structure.BLOG else 150):
        out.append(f"متن فقط {count} کلمه است؛ ببینید به همهٔ پرسش‌های بریف جواب داده است.")
    return out


def checks(slug: str, row: dict, item: dict, everything: dict | None = None, pages: Pages | None = None, terms: list[str] | None = None) -> list[dict]:
    """stop جلوی انتشار را می‌گیرد؛ warn فقط هشدار است. terms عبارت‌های دیگر خوشه است و فقط در صفحهٔ خود متن داده می‌شود."""
    out, primary = [], nz.query_key(row["primary"])
    add = lambda level, text: out.append({"level": level, "text": text})
    blanks = BLANK.findall("\n".join(item[k] for k in ("title", "meta", "h1", "body")))
    if blanks:
        add("stop", f"{len(blanks)} جای خالی در متن هست که باید با اطلاعات کارفرما پر شود، مثل {blanks[0]}")
    if not item["title"]:
        add("stop", "Title نوشته نشده است.")
    elif len(item["title"]) > 65:
        add("warn", f"Title {len(item['title'])} نویسه است و شاید در گوگل کوتاه شود؛ حدود ۶۰ نویسه بهتر است.")
    if not item["meta"]:
        add("warn", "Meta Description ندارد و گوگل خودش تکه‌ای از متن را نشان می‌دهد.")
    elif len(item["meta"]) > 165:
        add("warn", f"Meta Description {len(item['meta'])} نویسه است؛ حدود ۱۵۵ نویسه بهتر است.")
    if item["title"] and primary and primary not in nz.query_key(item["title"]) and not clusters.words(row["primary"]) <= clusters.words(item["title"]):
        add("warn", f"عبارت اصلی «{row['primary']}» در Title نیست.")
    if primary and not clusters.words(row["primary"]) <= clusters.words(" ".join(item["body"].split()[:120]) + " " + item["h1"]):
        add("warn", f"عبارت اصلی «{row['primary']}» در H1 و ابتدای متن نیامده است.")
    others = everything if everything is not None else load(slug)
    twin = next((v for k, v in others.items() if v is not item and v.get("title") and item["title"] and v["title"] == item["title"] and v.get("id") != item.get("id")), None)
    if twin:
        add("warn", f"همین Title برای «{twin['name']}» هم نوشته شده است.")
    if not re.search(r"^#{2,3}\s", item["body"], re.M):
        add("warn", "متن هیچ تیتر H2 ندارد.")
    for text in _wording(slug, row, item, terms or []):
        add("warn", text)
    if row["section"] == "دسته" and MORE not in item["body"] and len(item["body"].split()) > 120:
        add("warn", f"متن بالای محصول‌ها جدا نشده است؛ بعد از پاراگراف اول یک سطر {MORE} بگذارید تا بقیه پایین فهرست برود.")
    pages = pages or Pages(slug)
    states: dict[str, list] = {}
    for url in dict.fromkeys(_links(item["body"])):
        states.setdefault(pages.state(url)[0], []).append(nz.display_url(url))
    for state, text in (("lost", "لینک به آدرسی هست که نه در سایت دیده شده و نه در ساختار؛ هنگام انتشار فقط متنش می‌ماند"), ("wait", "لینک به صفحه‌ای هست که هنوز منتشر نشده؛ فعلاً فقط متنش می‌رود و بعد از انتشار آن صفحه با «تازه کردن لینک‌ها» لینک می‌شود"),
                        ("bad", "آدرس لینک درست نیست و برداشته می‌شود")):
        if states.get(state):
            add("warn", f"{text}: {'، '.join(states[state][:4])}")
    if row["section"] != structure.HOME and not states.get("live") and not states.get("wait"):
        add("warn", "متن هیچ لینک داخلی ندارد.")
    waiting = [i for i in item["images"] if not i.get("file")]
    if not item["images"]:
        add("warn", "تصویری برای این صفحه نیست.")
    elif waiting:
        add("warn", f"{len(waiting)} تصویر هنوز بارگذاری نشده و صفحه بدون آن‌ها می‌رود.")
    placed = {_name(n) for n in re.findall(r"!\[[^\]]*\]\(([^)\s]+)\)", item["body"])} | {item.get("cover")}
    loose = [i["name"] for i in item["images"] if i.get("file") and i["name"] not in placed]
    if loose and row["section"] != "محصول":  # محصول تصویرها را در گالری نشان می‌دهد
        add("warn", f"این تصویرها در متن جایی ندارند و دیده نمی‌شوند: {'، '.join(loose[:4])}. جایشان را با ![توضیح](نام فایل) در متن مشخص کنید.")
    if any(i.get("file") and not i.get("alt") for i in item["images"]):
        add("warn", "دست‌کم یک تصویر متن جایگزین (alt) ندارد.")
    return out


# ---------- نوشتن و تأیید ----------

def _cluster(slug: str, cid: str) -> dict:
    found = next((c for c in kw.view(slug)["clusters"] if c["id"] == cid), None)
    if not found:
        raise ws.WorkspaceError("این صفحه در کیورد مپ پیدا نشد؛ شاید خوشه‌اش یکی یا حذف شده است.")
    return found


def _put(slug: str, cid: str, fresh: dict, **more) -> dict:
    cluster = _cluster(slug, cid)
    with _lock:
        data = load(slug)
        old = data.get(cid) or next((data.pop(k) for k, v in list(data.items()) if v.get("key") == structure.path_key(cluster["target_url"]) and k not in {c["id"] for c in kw.view(slug)["clusters"]}), {})
        files = {i["name"]: {k: i[k] for k in ("file", "size", "media") if k in i} for i in old.get("images", [])}
        images = [{**i, **files.pop(i["name"], {})} for i in fresh["images"]]
        images += [i for i in old.get("images", []) if i["name"] in files and i.get("file")]  # تصویر بارگذاری‌شده با متن تازه گم نمی‌شود
        item = {**{"id": secrets.token_hex(6), "site": None, "cover": ""}, **old, **fresh, "images": images[:MAX_IMAGES], "name": cluster["name"], "key": structure.path_key(cluster["target_url"]), "saved_at": structure._now(), "approved_at": None, **more}
        if item["cover"] not in [i["name"] for i in images]:
            item["cover"] = images[0]["name"] if images else ""
        data[cid] = item
        _save(slug, data)
        return item


def take(slug: str, cid: str, text: str, by: str = "") -> dict:
    """جواب مدل، متن تازهٔ صفحه می‌شود و منتظر تأیید می‌ماند."""
    return _put(slug, cid, parse(text), by=by)


def approved(slug: str, cid: str) -> bool:
    return bool((load(slug).get(cid) or {}).get("approved_at"))


def save(slug: str, cid: str, given: dict) -> dict:
    """ویرایش دستی. هر تغییری در متن، تأیید قبلی را برمی‌دارد."""
    old = load(slug).get(cid) or {**{k: "" for k in LIMITS}, "images": []}
    if given.get("seen") and old.get("saved_at") and given["seen"] != old["saved_at"]:
        raise ws.WorkspaceError("نسخهٔ تازه‌ای از این متن رسیده است. نوشتهٔ خودتان را کپی کنید و صفحه را تازه کنید تا روی آن نرود.")
    fresh = {k: str(given.get(k, old[k]) or "").replace("\r", "").strip()[:n] for k, n in LIMITS.items()}
    fresh["body"] = _split(fresh["body"])
    if not fresh["body"]:
        raise ws.WorkspaceError("متن صفحه خالی است.")
    alts = given.get("alts") if isinstance(given.get("alts"), dict) else {}
    images = [{**i, "alt": kw.tidy(alts.get(i["name"], i.get("alt")))} for i in old["images"]]
    if old.get("body") and all(fresh[k] == old[k] for k in fresh) and images == old["images"] and given.get("cover", old.get("cover")) == old.get("cover"):
        return {"ok": True, "changed": False, "saved_at": old["saved_at"]}
    for name in dict.fromkeys(_name(n) for n in re.findall(r"!\[[^\]]*\]\(([^)\s]+)\)", fresh["body"])):
        if name and name not in [i["name"] for i in images]:
            images.append({"name": name, "alt": "", "prompt": ""})
    _put(slug, cid, {**fresh, "images": images}, by=old.get("by", ""), cover=_name(str(given.get("cover") or old.get("cover") or "")))
    return {"ok": True, "changed": True, "saved_at": load(slug)[cid]["saved_at"]}


def approve(slug: str, ids: list, on: bool = True) -> dict:
    """تأیید متن چند صفحه. صفحه‌ای که جای خالی دارد تأیید نمی‌شود."""
    rows, pages, done, held = {r["id"]: r for r in _items(slug)}, Pages(slug), 0, []
    for cid in map(str, ids):
        row = rows.get(cid)
        if not row or not row["item"] or not row["item"]["body"]:
            continue
        stop = next((c["text"] for c in checks(slug, _with_primary(slug, row), row["item"], pages=pages) if c["level"] == "stop"), "") if on else ""
        if stop:
            held.append({"name": row["name"], "why": stop})
            continue
        with _lock:
            data = load(slug)
            if cid in data:
                data[cid]["approved_at"] = structure._now() if on else None
                _save(slug, data)
                done += 1
    return {"approved": done, "held": held}


def _with_primary(slug: str, row: dict) -> dict:
    return row if "primary" in row else {**row, "primary": _cluster(slug, row["id"])["primary"]}


def detail(slug: str, cid: str) -> dict:
    found = _cluster(slug, cid)
    row = {**_find(slug, cid), "primary": found["primary"]}
    item, shop = row.pop("item"), _shop(slug)
    terms = sorted((k for k in found["keywords"] if k["keyword"] != found["primary"]), key=lambda k: (-(k["volume"] or 0), -(k["impressions"] or 0)))[:6]
    base = {**row, "state": state_of({**row, "item": item}), "kind": rollout.kind_of(row["section"], shop), "states": STATES}
    if not item:
        return {**base, "item": None, "checks": [], "html": ""}
    pages = Pages(slug)
    show = lambda name, alt: next((f'<figure><img src="/api/projects/{slug}/media/{i["file"]}" alt="{html.escape(i.get("alt") or alt)}"></figure>' for i in item["images"] if i["name"] == name and i.get("file")),
                                  f'<p class="slot">تصویر {html.escape(name)}: {html.escape(alt)}</p>')
    kept = {**{k: v for k, v in item.items() if k != "site"}, "site": {k: v for k, v in item["site"].items() if k != "backup"} | {"backup": bool(item["site"].get("backup"))} if item.get("site") else None}
    return {**base, "item": kept, "checks": checks(slug, row, item, pages=pages, terms=[k["keyword"] for k in terms]), "schema": {**schema.build(pages.project, row, item, pages.tree, pages.built), "plugin": PLUGINS.get((wp.info(slug) or {}).get("seo"), "")}, "html": site_html(item["body"], pages.link(set()) if pages.built or pages.known else (lambda u: u if re.match(r"https?://|/", u) else ""), show),
            "words": len(re.sub(r"[#|*\-]", " ", item["body"]).split()), "plain": site_html(item["body"], _clean_link)}


# ---------- تصویرها ----------

def add_image(slug: str, cid: str, name: str, data_b64: str, alt: str = "") -> dict:
    try:
        raw = b64decode(data_b64, validate=True)
    except ValueError:
        raise ws.WorkspaceError("فایل تصویر خوانده نشد.") from None
    kind = next((ext for magic, ext, _ in MAGIC if raw.startswith(magic) and (ext != "webp" or raw[8:12] == b"WEBP")), None)
    if not kind:
        raise ws.WorkspaceError("فقط تصویر JPG، PNG یا WebP پذیرفته می‌شود.")
    if len(raw) > MAX_IMAGE:
        raise ws.WorkspaceError("تصویر بزرگ‌تر از ۶ مگابایت است.")
    with _lock:
        data = load(slug)
        item = data.get(cid)
        if not item:
            raise ws.WorkspaceError("اول متن این صفحه را بسازید.")
        name = _name(name) or f"{_name(item['slug']) or 'image'}-{len(item['images']) + 1}"
        entry = next((i for i in item["images"] if i["name"] == name), None)
        if not entry:
            if len(item["images"]) >= MAX_IMAGES:
                raise ws.WorkspaceError(f"هر صفحه حداکثر {MAX_IMAGES} تصویر می‌گیرد.")
            entry = {"name": name, "alt": "", "prompt": ""}
            item["images"].append(entry)
        entry.pop("media", None)
        entry.update(file=f"{name}-{hashlib.sha256(raw).hexdigest()[:8]}.{kind}", size=len(raw), **({"alt": kw.tidy(alt)} if alt else {}))
        folder = ws.project_dir(slug) / "media"
        folder.mkdir(exist_ok=True)
        (folder / entry["file"]).write_bytes(raw)
        item["cover"] = item.get("cover") or name
        _save(slug, data)
        return {"name": name, "heavy": len(raw) > HEAVY}


def drop_image(slug: str, cid: str, name: str) -> dict:
    """تصویر از این صفحه کنار می‌رود؛ چیزی از کتابخانهٔ رسانهٔ سایت حذف نمی‌شود."""
    with _lock:
        data = load(slug)
        item = data.get(cid)
        if item:
            item["images"] = [i for i in item["images"] if i["name"] != name]
            item["cover"] = item["cover"] if item["cover"] != name else (item["images"][0]["name"] if item["images"] else "")
            _save(slug, data)
        return {"ok": True}


def media(slug: str, name: str) -> tuple[bytes, str]:
    if not re.fullmatch(r"[a-z0-9-]{1,80}\.(png|jpg|webp)", name):
        raise ws.WorkspaceError("تصویر پیدا نشد.")
    path = ws.project_dir(slug) / "media" / name
    if not path.is_file():
        raise ws.WorkspaceError("تصویر پیدا نشد.")
    return path.read_bytes(), next(mime for _, ext, mime in MAGIC if name.endswith(ext))


# ---------- گذاشتن در سایت ----------

def _raw(found: dict) -> str:
    return found["description"] if isinstance(found.get("description"), str) else (found.get("content") or {}).get("raw") or ""


def _print(text: str) -> str:
    """وردپرس فاصله‌ها و & را کمی عوض می‌کند؛ برای مقایسه فقط متن می‌ماند."""
    return hashlib.sha256(re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]+>", "", text))).encode()).hexdigest()[:16]


def _tags(text: str) -> dict:
    return {t: len(re.findall(rf"<{t}[\s>]", text)) for t in ("h2", "h3", "p", "li", "td", "a")}


def _send_images(client, slug: str, cid: str, item: dict) -> dict[str, dict]:
    """هر تصویر یک بار به کتابخانهٔ رسانه می‌رود و شناسه‌اش همان‌جا ذخیره می‌شود تا تکرار نشود."""
    out = {}
    for entry in item["images"]:
        if not entry.get("file"):
            continue
        if not entry.get("media"):
            raw, mime = media(slug, entry["file"])
            name = f"{entry['name']}.{entry['file'].rsplit('.', 1)[1]}"
            made = client.call("POST", "wp/v2/media", raw=raw, headers={"Content-Type": mime, "Content-Disposition": f'attachment; filename="{name}"'}, _fields="id,source_url,media_details")
            size = made.get("media_details") or {}
            entry["media"] = {"id": made["id"], "url": made["source_url"], "width": size.get("width"), "height": size.get("height")}
            client.call("POST", f"wp/v2/media/{made['id']}", {"alt_text": entry.get("alt") or "", "title": entry.get("alt") or entry["name"]}, _fields="id")
            with _lock:
                data = load(slug)
                for each in data[cid]["images"]:
                    if each["name"] == entry["name"]:
                        each["media"] = entry["media"]
                _save(slug, data)
        out[entry["name"]] = {**entry["media"], "alt": entry.get("alt") or ""}
    return out


def _clean_link(url: str) -> str:
    """برای متنی که بیرون از ابزار می‌رود: فقط آدرس معمولی، نه javascript: یا آدرس بی‌پروتکل."""
    return url if re.match(r"https?://|/(?!/)|#", url) else ""


def _figure(shots: dict):
    def show(name: str, alt: str) -> str:
        shot = shots.get(name)
        if not shot:
            return ""
        size = f' width="{shot["width"]}" height="{shot["height"]}"' if shot.get("width") and shot.get("height") else ""
        return f'<figure><img class="wp-image-{shot["id"]}" src="{html.escape(shot["url"])}" alt="{html.escape(shot["alt"] or alt)}"{size}></figure>'
    return show


def publish(slug: str, cid: str, how: str = "draft", replace: bool = False) -> dict:
    """گذاشتن محتوای تأییدشدهٔ یک صفحه در سایت. needs=replace یعنی آنجا متن دیگری هست و باید جدا اجازه داده شود."""
    if how not in HOW:
        raise ws.WorkspaceError("روش انتشار شناخته نشد.")
    with rollout._Alone(slug, "build"):
        client, site, row = wp.client(slug), wp.info(slug), _with_primary(slug, _find(slug, cid))
        item = row["item"]
        if not item or not item.get("approved_at"):
            raise ws.WorkspaceError(f"متن «{row['name']}» هنوز تأیید نشده است.")
        pages = Pages(slug)
        stop = next((c["text"] for c in checks(slug, row, item, pages=pages) if c["level"] == "stop"), "")
        if stop:
            raise ws.WorkspaceError(stop)
        kind, url = rollout.kind_of(row["section"], site["shop"]), row["target_url"]
        if kind == "home":
            raise ws.WorkspaceError("صفحهٔ اصلی معمولاً در صفحه‌ساز قالب چیده می‌شود. متنش را کپی کنید و همان‌جا بگذارید.")
        built = rollout.load(slug)["built"].get(structure.path_key(url)) or {}
        there = (built["type"], wp.one(client, built["type"], built["id"])) if built else None
        if not there or not there[1]:
            others = tuple(k for k in ("page", "post", "product_cat", "product", "category") if site["shop"] or not k.startswith("product")) if url.startswith("http") else ()
            there = wp.locate(client, kind, url, None, others)
        if url.startswith("http") and not there:
            raise ws.WorkspaceError(f"این صفحه در کیورد مپ «موجود» است ولی در وردپرس پیدا نشد: {nz.display_url(url)}. شاید با قالب یا افزونهٔ دیگری ساخته شده است.")
        kind, found = there if there else (kind, None)
        term = kind in wp.TERMS
        if term and not site["helper"]:
            raise ws.WorkspaceError("وردپرس بدون «افزونهٔ کمکی» تیترها، پاراگراف‌ها و جدول‌های متن دسته را حذف می‌کند. اول افزونه را از «پیاده‌سازی» نصب کنید.")
        need = wp.NEEDS.get(kind)
        if need and need not in site["can"]:
            raise ws.WorkspaceError(f"کاربر وردپرس اجازهٔ نوشتن {wp.TITLES[kind]} را ندارد.")
        old, before = _raw(found) if found else "", (item.get("site") or {})
        if found and not term and any(mark in old + str((found.get("content") or {}).get("rendered") or "") for mark in BUILDERS):
            raise ws.WorkspaceError("این صفحه با صفحه‌ساز (مثل Elementor) چیده شده و نوشتن متن از بیرون چیدمانش را خراب می‌کند. متن را کپی کنید و در خود صفحه‌ساز بگذارید.")
        foreign = bool(re.sub(r"<[^>]+>|\s|&nbsp;", "", old)) and _print(old) != before.get("print")
        if foreign and not replace:
            return {"needs": "replace", "name": row["name"], "words": wp.words(found), "url": nz.display_url(found["link"]), "live": term or found.get("status") == "publish", "start": re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", old))).strip()[:200]}
        backup = before.get("backup") or []
        if foreign:
            seo = found.get("seo_workspace") or {}
            backup = [*backup, {"at": structure._now(), "text": old, **({"seo": seo} if seo else {})}][-5:]
        shots, waiting = _send_images(client, slug, cid, item) if "upload_files" in site["can"] else {}, set()
        text = site_html(item["body"], pages.link(waiting), _figure(shots))
        cover = shots.get(item.get("cover") or "")
        live = term or bool(found and found.get("status") == "publish")
        if not term:
            text = text.replace(MORE, "").replace("\n\n", "\n")
        given: dict = {"description": text} if term else {"content": text, **({"excerpt": item["excerpt"]} if item["excerpt"] and kind != "page" else {})}
        if site["helper"]:
            given["seo_workspace"] = {k: v for k, v in (("title", item["title"]), ("description", item["meta"]), ("keyword", row["primary"])) if v}
        if cover and not term:
            given["featured_media"] = cover["id"]
        when = _when(slug, cid) if how == "schedule" else None
        if not term and not live:
            # محصول بدون قیمت و موجودی نباید زنده شود
            status = "draft" if kind == "product" else {"draft": "draft", "publish": "publish", "schedule": "future" if when else "publish"}[how]
            given.update(status=status, **({"date": f"{when}T09:00:00"} if status == "future" else {}))
        if not found:
            given.update({"slug": wp.leaf(url)}, **({"name": row["name"]} if term else {"title": item["h1"] or row["name"]}))
            parent = _parent(slug, url, kind)
            if parent and kind != "post":
                given["parent"] = parent
        elif not term and not live and item["h1"]:
            given["title"] = item["h1"]
        path = wp.PATHS[kind] + (f"/{found['id']}" if found else "")
        try:
            if kind == "product" and not found:
                path, given = "wc/v3/products", {"name": item["h1"] or row["name"], "slug": wp.leaf(url), "type": "simple", "status": "draft", "description": text, "short_description": item["excerpt"],
                                                 **({"images": [{"id": s["id"]} for s in sorted(shots.values(), key=lambda s: s is not cover)]} if shots else {}), **({"categories": [{"id": c}]} if (c := _parent(slug, url, "product_cat")) else {}), **({"seo_workspace": given["seo_workspace"]} if site["helper"] else {})}
                saved = wp.one(client, "product", client.call("POST", path, given, _fields="id")["id"])
            else:
                saved = client.call("POST", path, given, context="edit", _fields=wp.FIELDS)
        except wp.WpError as exc:
            if exc.code == "term_exists":
                raise ws.WorkspaceError("دسته‌ای با همین نام یا اسلاگ جای دیگری از سایت هست. در «پیاده‌سازی» پیش‌نمایش را تازه کنید.") from None
            raise
        if cover and kind == "product_cat":
            client.call("POST", f"wc/v3/products/categories/{saved['id']}", {"image": {"id": cover["id"]}}, _fields="id")
        return _record(slug, cid, row, item, kind, saved, text, backup, waiting, site)


def _when(slug: str, cid: str) -> str:
    """تاریخ همین صفحه در تقویم، اگر هنوز نرسیده باشد."""
    import schedule
    day = schedule.date_of(slug, cid)
    return day if day and day > date.today().isoformat() else ""


def _parent(slug: str, url: str, kind: str) -> int:
    """شناسهٔ والد در وردپرس. والدی که باید باشد و نیست خطا می‌دهد، وگرنه زیردسته بی‌صدا در ریشهٔ سایت ساخته می‌شود."""
    rows = {r["key"]: r for r in structure.view(slug)["rows"]}
    up = (rows.get(structure.path_key(url)) or {}).get("parent")
    built = rollout.load(slug)["built"].get(up) or {}
    if not built and up and up != "/" and rollout.kind_of(rows[up]["section"], _shop(slug), rows[up]["extra"]) == kind:
        raise ws.WorkspaceError(f"این صفحه زیر «{rows[up]['title']}» است و آن هنوز در سایت نیست. اول آن را در «ساخت در سایت» بسازید.")
    return built["id"] if built.get("type") == kind else 0


def _record(slug: str, cid: str, row: dict, item: dict, kind: str, saved: dict, text: str, backup: list, waiting: set, site: dict) -> dict:
    term = kind in wp.TERMS
    status, kept, url = "publish" if term else saved["status"], _raw(saved), rollout._final(saved, "product_cat" if term else kind, row["target_url"])
    lost = any(n > _tags(kept)[t] for t, n in _tags(text).items())
    seo = saved.get("seo_workspace") or {}
    root = site["url"].rstrip("/") + "/wp-admin/"
    entry = {"type": kind, "id": saved["id"], "status": status, "url": url, "at": structure._now(), "sha": _sha(item), "print": _print(kept), "pending": sorted(waiting), "lost": lost, "backup": backup,
             "edit": root + (f"term.php?taxonomy={kind}&tag_ID={saved['id']}" if term else f"post.php?post={saved['id']}&action=edit"),
             "seo": "written" if seo.get("title") and html.unescape(seo["title"]) == re.sub(r"\s+", " ", item["title"]).strip() else "manual", "date": saved.get("date") if status == "future" else ""}
    with _lock:
        data = load(slug)
        entry["first"] = (data[cid].get("site") or {}).get("first") or (entry["at"] if status == "publish" else "")
        data[cid]["site"] = entry
        _save(slug, data)
    key = structure.path_key(row["target_url"])
    with rollout._lock:
        plan = rollout.load(slug)
        plan["built"][key] = {**(plan["built"].get(key) or {"mine": True}), "type": kind, "id": saved["id"], "status": status, "url": url}
        rollout._save(slug, plan)
    rollout._settle(slug, {key: url})
    if status in ("publish", "future"):
        kw.edit_cluster(slug, cid, {"status": clusters.STATUSES[3]})
    if status == "publish":
        _tell(slug, url)
    rollout.note(slug, f"محتوای «{row['name']}» {dict(publish='منتشر شد', future='زمان‌بندی شد').get(status, 'پیش‌نویس شد')}", url if url.startswith("http") else entry["edit"])
    return {"ok": True, "name": row["name"], "status": status, "url": nz.display_url(url), "edit": entry["edit"], "lost": lost, "seo": entry["seo"], "pending": len(waiting), "date": entry["date"]}


def _tell(slug: str, url: str) -> None:
    """صفحه به «پیگیری» می‌رود و در پروژهٔ وصل به سرچ کنسول، در «اقدام‌ها» هم ثبت می‌شود تا اثرش سنجیده شود."""
    import actions
    import followup
    project = ws.load_project(slug)
    followup.resume(slug, url)
    if project["gsc"] and not project.get("sample") and url.startswith("http"):
        try:
            actions.change(slug, {"url": url, "status": "done", "note": "محتوای تازه از همین ابزار منتشر شد"})
        except ws.WorkspaceError:
            pass  # ثبت نشدن اقدام نباید انتشار موفق را خطا نشان دهد


def restore(slug: str, cid: str) -> dict:
    """برگرداندن متنی که پیش از جایگزینی در سایت بود."""
    with rollout._Alone(slug, "build"):
        entry = (load(slug).get(cid) or {}).get("site") or {}
        if not entry.get("backup"):
            raise ws.WorkspaceError("نسخهٔ قبلی برای این صفحه ذخیره نشده است.")
        client, back = wp.client(slug), entry["backup"][-1]
        given = {"description" if entry["type"] in wp.TERMS else "content": back["text"], **({"seo_workspace": back["seo"]} if back.get("seo") else {})}
        client.call("POST", f"{wp.PATHS[entry['type']]}/{entry['id']}", given, _fields="id")
        with _lock:
            data = load(slug)
            data[cid]["site"].update(backup=entry["backup"][:-1], sha="", print="")
            _save(slug, data)
        rollout.note(slug, f"متن قبلی «{data[cid]['name']}» به سایت برگشت", entry["url"] if entry["url"].startswith("http") else entry["edit"])
        return {"ok": True}


def mark(slug: str, cid: str, url: str = "") -> dict:
    """محتوایی که خود کاربر یا برنامه‌نویس در سایت گذاشته است."""
    project, row = ws.load_project(slug), _find(slug, cid)
    url = url.strip()
    if url and (not url.startswith("http") or not kw._own_url(project, url)):
        raise ws.WorkspaceError("آدرس کامل صفحه را از همین سایت بنویسید.")
    if row["item"]:
        with _lock:
            data = load(slug)
            first = (data[cid].get("site") or {}).get("first") or structure._now()
            data[cid]["site"] = {"type": "hand", "id": 0, "status": "publish", "url": url or row["target_url"], "at": structure._now(), "first": first, "sha": _sha(data[cid]), "print": "", "pending": [], "lost": False, "backup": [], "edit": "", "seo": "hand", "date": ""}
            data[cid]["approved_at"] = data[cid]["approved_at"] or structure._now()
            _save(slug, data)
    if url:
        rollout._settle(slug, {structure.path_key(row["target_url"]): url})
    kw.edit_cluster(slug, cid, {"status": clusters.STATUSES[3]})
    _tell(slug, url)
    if not row["item"]:  # متنش در ابزار نیست، ولی مثل بقیه بعد از انتشار زیر نظر می‌ماند
        import followup
        followup.track(slug, url or row["target_url"], cid)
    return {"ok": True}


# ---------- تحویل برای سایتی که ابزار به آن دسترسی ندارد ----------

def handover(slug: str) -> bytes:
    """ZIP برای برنامه‌نویس: فهرست صفحه‌ها و چک‌لیست فنی، یک HTML برای هر متن تأییدشده، و تصویرها."""
    out, sheet = io.BytesIO(), io.StringIO()
    writer = csv.writer(sheet)
    writer.writerow(["file", "page_type", "url", "slug", "h1", "title_tag", "meta_description", "primary_keyword", "excerpt", "cover_image", "images"])
    clean = lambda v: re.sub(r"^([=+@]|-(?!\d))", r"'\1", str(v or ""))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as pack:
        rows, pages = [r for r in _items(slug) if r["item"] and r["item"].get("approved_at")], Pages(slug)
        pack.writestr("site-pages.xlsx", rollout.excel(slug))
        for n, row in enumerate(rows, 1):
            item, primary = row["item"], _with_primary(slug, row)["primary"]
            shots = {i["name"]: i for i in item["images"] if i.get("file")}
            show = lambda name, alt: f'<figure><img src="../images/{shots[name]["file"]}" alt="{html.escape(shots[name].get("alt") or alt)}"></figure>' if name in shots else ""
            name = f"pages/{n:02d}-{_name(wp.leaf(row['target_url'])) or 'page'}.html"
            lang, rtl = ws.load_project(slug)["language"], ' dir="rtl"' if ws.load_project(slug)["language"] == "fa" else ""
            pack.writestr(name, f'<!doctype html>\n<html lang="{lang}"{rtl}>\n<head>\n<meta charset="utf-8">\n<title>{html.escape(item["title"])}</title>\n<meta name="description" content="{html.escape(item["meta"])}">\n{schema.build(pages.project, row, item, pages.tree, pages.built)["code"]}\n</head>\n<body>\n<h1>{html.escape(item["h1"] or row["name"])}</h1>\n{site_html(item["body"], _clean_link, show)}\n</body>\n</html>\n')
            for shot in shots.values():
                pack.writestr(f"images/{shot['file']}", media(slug, shot["file"])[0])
            cover = shots.get(item.get("cover") or "")
            writer.writerow(map(clean, [name, row["section"], nz.display_url(row["target_url"]), wp.leaf(row["target_url"]), item["h1"], item["title"], item["meta"], primary, item["excerpt"], cover and cover["file"], " | ".join(s["file"] for s in shots.values())]))
        pack.writestr("pages.csv", "\ufeff" + sheet.getvalue())
    return out.getvalue()


def approved_text(slug: str, limit: int = 40) -> str | None:
    """متن‌های تأییدشده برای بستهٔ تحویل به مدل."""
    rows = [r for r in _items(slug) if r["item"] and r["item"].get("approved_at") and state_of(r) != "live"][:limit]
    return "\n\n".join(f"### {r['name']} ({r['section']})\n\n- آدرس: `{nz.display_url(r['target_url'])}`\n- Title: {r['item']['title']}\n- Meta Description: {r['item']['meta']}\n- H1: {r['item']['h1']}\n\n```html\n{site_html(r['item']['body'], _clean_link)}\n```" for r in rows) or None
