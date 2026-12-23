"""پیاده‌سازی ساختار در سایت: چند پرسش، پیش‌نمایش، و ساختن دسته‌ها و صفحه‌ها با تأیید مدیر.
سایتی که ابزار به آن وصل نیست را برنامه‌نویس می‌سازد؛ ابزار فهرست کار را می‌دهد و بعد همان آدرس‌ها را باز و بررسی می‌کند.

قاعده‌ها: چیزی حذف یا بازنویسی نمی‌شود؛ صفحه‌ای که هست شناخته و وصل می‌شود، نه دوباره‌ساخته. صفحه‌ها پیش‌نویس ساخته می‌شوند و
والد همیشه پیش از فرزند. بعد از ساخت، آدرس واقعی سایت در درخت و کیورد مپ می‌نشیند تا بریف، لینک داخلی و سرچ کنسول یکی باشند.
"""
from __future__ import annotations

import json
import re
import secrets
import threading
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from urllib import robotparser
from urllib.parse import urljoin, urlsplit

import clusters
import keywords as kw
import normalize as nz
import onpage
import structure
import wordpress as wp
import workspace as ws

PLATFORMS = {"woocommerce": "وردپرس با ووکامرس", "wordpress": "وردپرس بدون فروشگاه", "custom": "سایت اختصاصی یا سیستم دیگر", "none": "هنوز سایتی نیست"}
WORDPRESS = ("woocommerce", "wordpress")
# سیستمی که کاربر در پرسش‌های شروع نوشته است؛ به ترتیب، چون «وردپرس و ووکامرس» هر دو را دارد
NAMED = (("woocommerce", r"ووکامرس|woo"), ("wordpress", r"وردپرس|word ?press"), ("custom", r"اختصاصی|شاپیفای|پرستا|مجنتو|جوملا|لاراول|جنگو|custom|shopify|presta|magento|joomla|laravel|django|next"))
MAX_ATTRIBUTES = 30
BATCH = 4                # صفحه در هر درخواست بررسی
THIN = 50                # کمتر از این واژه یعنی صفحه هنوز متن ندارد
LOG = 200
_lock = threading.RLock()
_busy: set = set()


def load(slug: str) -> dict:
    path = ws.project_dir(slug) / "rollout.json"
    return {"answers": {}, "attributes": [], "built": {}, "moved": {}, "checks": {}, "probe": None, "log": [], "confirmed_at": None, **(json.loads(path.read_text("utf-8")) if path.exists() else {})}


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

def _said(slug: str) -> str:
    """سیستم سایت از روی جواب پرسش‌های شروع، تا یک چیز دو بار پرسیده نشود."""
    text = ws.read_doc(slug, "context.md")
    line = lambda label: next(iter(re.findall(rf"^- {label}:(.*)$", text, re.M)), "").lower()
    found = next((key for key, words in NAMED if re.search(words, line("پلتفرم و افزونهٔ سئو"))), "")
    return found or ("none" if re.search(r"ساخته نشده|طراحی|نداریم|ندارد", line("وضعیت سایت")) else "")


def platform(slug: str, data: dict | None = None) -> str:
    site = wp.info(slug)
    return ("woocommerce" if site["shop"] else "wordpress") if site else (data or load(slug))["answers"].get("platform") or _said(slug)


def _slugs(rows: list[dict]) -> dict:
    """چند صفحهٔ ساخته‌نشده اسلاگ لاتین دارند و چند تا نه."""
    fresh = [r for r in rows if r["key"] != "/" and not r["exists"]]
    latin = sum(r["key"].isascii() for r in fresh)
    return {"latin": latin, "own": len(fresh) - latin}


def questions(project: dict, kind: str, slugs: dict) -> list[dict]:
    out = [{"id": "platform", "short": "سایت", "title": "سایت با چه ساخته شده یا می‌شود؟", "options": PLATFORMS, "why": ""}]
    if project["language"] == "fa" and any(slugs.values()):
        out.append({"id": "slugs", "short": "آدرس‌ها", "title": "آدرس صفحه‌ها فارسی باشند یا انگلیسی؟", "options": {"own": "فارسی", "latin": "انگلیسی"}, "best": "own" if slugs["own"] > slugs["latin"] else "latin",
                    "why": "هر دو در گوگل رتبه می‌گیرند. انگلیسی کوتاه است و هنگام کپی به ‎%D8…‎ تبدیل نمی‌شود؛ فارسی در نتیجهٔ گوگل خواناتر است. مهم این است که همه یک‌دست باشند و بعد از انتشار عوض نشوند."})
    if kind == "woocommerce":
        out.append({"id": "attributes", "short": "ویژگی‌ها", "title": "ویژگی‌های محصول، مثل جنس و سایز، هم ساخته شوند؟", "options": {"yes": "بله", "no": "فعلاً نه"}, "best": "yes",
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


def _there(data: dict, row: dict) -> bool:
    """صفحه در سایت هست: ابزار ساخته، در بررسی دیده شده یا از قبل بوده است."""
    return row["key"] in data["built"] or (row["exists"] and (data["checks"].get(row["key"]) or {}).get("state") != "missing")


def progress(slug: str, rows: list[dict] | None = None) -> dict:
    """خلاصه برای ردیف مرحله‌ها؛ به سایت سر نمی‌زند. موج ۱ که در سایت باشد مرحله کامل است، چون موج‌های بعد کم‌کم ساخته می‌شوند."""
    data, site = load(slug), wp.info(slug)
    kind = platform(slug, data)
    wanted = [r for r in _wanted(rows if rows is not None else structure.view(slug)["rows"], kind == "woocommerce") if r["kind"] in ("page", "product_cat")]
    left = [r for r in wanted if not _there(data, r)]
    first = min((r["wave"] for r in wanted), default=0)
    return {"platform": kind, "connected": bool(site), "total": len(wanted), "made": len(wanted) - len(left), "next_wave": min((r["wave"] for r in left), default=0), "checked": bool(data["probe"]),
            "done": bool(data["confirmed_at"]) or bool(wanted and not any(r["wave"] == first for r in left))}


def view(slug: str) -> dict:
    project, data, tree = ws.load_project(slug), load(slug), structure.view(slug)
    kind, slugs = platform(slug, data), _slugs(tree["rows"])
    # درختی که همهٔ اسلاگ‌هایش یک‌دست است، جواب پرسش آدرس را خودش داده است
    want, site = data["answers"].get("slugs") or ("" if all(slugs.values()) else "own" if slugs["own"] else "latin" if slugs["latin"] else ""), wp.info(slug)
    return {"platform": kind, "said": bool(kind and not site and not data["answers"].get("platform")), "site": site, "questions": questions(project, kind, slugs), "answers": {**data["answers"], "platform": kind, "slugs": want}, "attributes": data["attributes"], "log": data["log"][::-1][:40],
            "approved": tree["approved"], "slugs": slugs, "odd_slugs": slugs["own"] if want == "latin" else slugs["latin"] if want == "own" else min(slugs.values()), "progress": progress(slug, tree["rows"]),
            "unclear": sum(i["type"] in ("same_url", "missing", "lost_parent") for i in tree["issues"]), "pages": _pages(data, tree["rows"], kind == "woocommerce"), "probe": _found(data, tree["rows"]), "confirmed": bool(data["confirmed_at"]), "host": kw._domain(project)}


def _pages(data: dict, rows: list[dict], shop: bool) -> list[dict]:
    """همهٔ صفحه‌های درخت با چیزی که در آخرین بررسی دیده شده است."""
    spare, names = _strangers(data, rows), {r["key"]: r["title"] for r in rows}
    out = []
    for row in _wanted(rows, shop):
        seen, there = data["checks"].get(row["key"]), _there(data, row)
        line = {**{k: row[k] for k in ("key", "title", "section", "depth", "wave", "parent", "kind")}, "url": row["label"], "up": names.get(row["parent"], ""), "type": wp.TITLES.get(row["kind"], ""), "there": there, "seen": seen}
        if not there and spare:
            line["like"] = next((nz.display_url(u) for u, words in spare.items() if _alike(row, words)), "")
        out.append(line)
    return out


# ---------- بررسی سایتی که دیگری ساخته است ----------

def _strangers(data: dict, rows: list[dict]) -> dict[str, frozenset]:
    """صفحه‌های نقشهٔ سایت که در درخت نیستند، با واژه‌های آخرین بخش آدرسشان."""
    known = {r["key"] for r in rows}
    return {u: clusters.words(wp.leaf(u).replace("-", " ")) for u in (data["probe"] or {}).get("sitemap", []) if structure.path_key(u) not in known}


def _alike(row: dict, words: frozenset) -> bool:
    """همین صفحه با آدرس دیگر: همهٔ واژه‌های نام صفحه یا عبارت اصلی در آدرس هست و آدرس چیز زیادی اضافه ندارد."""
    names = [clusters.words(n) for n in (row["title"], *(c["primary"] for c in row["clusters"]))]
    return any(n and n <= words and len(words) <= len(n) + 1 for n in names)


def _found(data: dict, rows: list[dict]) -> dict | None:
    probe = data["probe"]
    if not probe:
        return None
    others = [nz.display_url(u) for u in _strangers(data, rows)]
    return {**{k: v for k, v in probe.items() if k not in ("sitemap", "robots")}, "sitemap": len(probe["sitemap"]), "others": others[:40], "more": max(len(others) - 40, 0)}


def _open(project: dict, url: str) -> dict:
    """یک صفحه از بیرون، همان‌طور که گوگل می‌بیند."""
    try:
        body, headers, final = kw.download(project, url, onpage.MAX_HTML)
    except urllib.error.HTTPError as exc:
        return {"state": "blocked" if exc.code in onpage.REFUSED else "missing" if exc.code in (404, 410) else "error", "code": exc.code}
    except ws.WorkspaceError as exc:
        return {"state": "error", "code": 0, "why": str(exc)}
    except (OSError, EOFError, ValueError):
        return {"state": "error", "code": 0}
    html = onpage.decode(body, headers.get("Content-Type", ""))
    if onpage.is_robot_check(html):
        return {"state": "blocked", "code": 200}
    page = onpage.parse(html, final)
    heads = [h["text"] for h in page["heads"] if h["level"] == 1]
    return {"state": "ok", "code": 200, "final": final, "title": page["title"][:200], "h1": heads[:3], "words": page["words"], "robots": page["robots"] + " " + headers.get("X-Robots-Tag", "").lower(), "canonical": page["canonical"]}


def _robots(project: dict) -> str:
    try:
        body, headers, _ = kw.download(project, urljoin(kw.home_url(project), "/robots.txt"), 200_000)
        return body.decode("utf-8", "replace") if "html" not in headers.get("Content-Type", "") else ""
    except (ws.WorkspaceError, OSError, EOFError, ValueError):
        return ""


def _allowed(robots: str, url: str) -> bool:
    rules = robotparser.RobotFileParser()
    rules.parse(robots.splitlines())
    return rules.can_fetch("Googlebot", url)


def _map(project: dict) -> list[str]:
    try:
        return kw.sitemap_urls(project)[0][:2000]
    except (ws.WorkspaceError, OSError, EOFError, ValueError):
        return []


def survey(slug: str) -> dict:
    """پیش از بررسی صفحه‌ها: سایت باز می‌شود؟ برای آدرس ساختگی ۴۰۴ می‌دهد؟ robots.txt و نقشهٔ سایت چه می‌گویند؟ چیزی در سایت عوض نمی‌شود."""
    project = ws.load_project(slug)
    if project.get("sample"):
        raise ws.WorkspaceError("پروژهٔ نمونه سایت واقعی ندارد.")
    home = kw.home_url(project)
    with ThreadPoolExecutor(BATCH) as pool:
        first, fake, robots, pages = pool.submit(_open, project, home), pool.submit(_open, project, urljoin(home, f"/not-a-page-{secrets.token_hex(4)}/")), pool.submit(_robots, project), pool.submit(_map, project)
        first, fake, robots, pages = first.result(), fake.result(), robots.result(), pages.result()
    if first["state"] == "blocked":
        raise wp._blocked(first["code"])
    if first["state"] == "error":
        raise ws.WorkspaceError(first.get("why") or (f"سایت با کد {first['code']} پاسخ داد." if first["code"] else "سایت باز نشد. آدرس پروژه و روشن بودن سایت را بررسی کنید."))
    with _lock:
        data = load(slug)
        # آدرس ساختگی اگر صفحه‌ای نشان دهد، صفحهٔ ناموجود را فقط با شباهت به همان می‌شود شناخت
        data["probe"] = {"at": structure._now(), "sitemap": pages, "robots": robots, "closed": not _allowed(robots, home), "always": [fake["title"], fake["h1"]] if fake["state"] == "ok" else None, "hidden": "noindex" in first.get("robots", "")}
        _save(slug, data)
    return {"keys": [r["key"] for r in structure.view(slug)["rows"]]}


def _judge(project: dict, row: dict, probe: dict) -> dict:
    url = urljoin(kw.home_url(project), kw.canonical(row["url"])) if row["url"].startswith("http") else kw.canonical(urljoin(kw.home_url(project), row["url"]))
    seen, notes = _open(project, url), []
    out = {"state": seen["state"], "code": seen["code"], "url": url, "at": structure._now()}
    if seen["state"] != "ok":
        return {**out, "notes": notes}
    to = structure.path_key(seen["final"])
    if row["key"] != "/" and (to == "/" or probe["always"] == [seen["title"], seen["h1"]]):
        return {**out, "state": "missing", "notes": ["به‌جای کد ۴۰۴ به صفحهٔ اصلی می‌رود"] if to == "/" else []}
    if to != row["key"]:
        return {**out, "state": "moved", "to": nz.display_url(seen["final"]), "notes": notes}
    away = seen["canonical"] and structure.path_key(seen["canonical"]) != row["key"]
    notes += [t for bad, t in (("noindex" in seen["robots"], "noindex دارد و در گوگل نمی‌آید"), (not _allowed(probe["robots"], seen["final"]), "robots.txt آن را بسته است"), (away, f"canonical آن به {nz.display_url(urlsplit(seen['canonical']).path)} اشاره می‌کند"),
                               (not seen["title"], "Title ندارد"), (not seen["h1"], "H1 ندارد"), (len(seen["h1"]) > 1, "بیش از یک H1 دارد"), (seen["words"] < THIN, "هنوز متن ندارد")) if bad]
    return {**out, "url": seen["final"], "title": seen["title"], "h1": (seen["h1"] or [""])[0], "notes": notes}


def check(slug: str, keys: list) -> dict:
    """باز کردن چند صفحه از درخت. صفحه‌ای که دیده شود در درخت و کیورد مپ «موجود» می‌شود."""
    project, probe = ws.load_project(slug), load(slug)["probe"]
    if not probe:
        raise ws.WorkspaceError("اول «بررسی سایت» را از ابتدا بزنید.")
    rows = {r["key"]: r for r in structure.view(slug)["rows"]}
    picked = [rows[k] for k in map(str, keys) if k in rows][:BATCH]
    with ThreadPoolExecutor(BATCH) as pool:
        seen = dict(zip([r["key"] for r in picked], pool.map(lambda r: _judge(project, r, probe), picked)))
    with _lock:
        data = load(slug)
        data["checks"].update(seen)
        _save(slug, data)
    _settle(slug, {k: s["url"] for k, s in seen.items() if s["state"] == "ok" and k != "/" and not rows[k]["exists"]})
    return {"seen": {k: s["state"] for k, s in seen.items()}}


def same(slug: str, key: str, url: str) -> dict:
    """کاربر می‌گوید این صفحه در سایت هست، شاید با آدرس دیگری."""
    project = ws.load_project(slug)
    row = next((r for r in structure.view(slug)["rows"] if r["key"] == key and key != "/"), None)
    if not row:
        raise ws.WorkspaceError("این صفحه دیگر در ساختار نیست؛ صفحه را تازه کنید.")
    full = kw.canonical(urljoin(kw.home_url(project), str(url or "").strip() or row["url"]))
    if not kw._own_url(project, full) or structure.path_key(full) == "/":
        raise ws.WorkspaceError("آدرس باید یک صفحه از همین سایت باشد، مثل /category/shoes/.")
    _settle(slug, {key: full})
    now = structure.path_key(full)
    if not any(r["key"] == now and r["exists"] and r["title"] == row["title"] for r in structure.view(slug)["rows"]):
        raise ws.WorkspaceError("این آدرس در ساختار برای صفحهٔ دیگری است.")
    with _lock:
        data = load(slug)
        data["checks"].pop(key, None)
        data["checks"][now] = {"state": "ok", "code": 0, "url": full, "at": structure._now(), "notes": [], "said": True}
        _save(slug, data)
    return {"key": now, "moved": now != key}


# ---------- فهرست کار برای برنامه‌نویس ----------

RULES = (
    ("آدرس‌ها", "آدرس هر صفحه دقیقاً همان ستون «آدرس» باشد؛ با و بدون / پایانی، با و بدون www و نسخهٔ http همه با یک ریدایرکت ۳۰۱ به همان برسند."),
    ("صفحهٔ ناموجود", "آدرس ناموجود کد ۴۰۴ بدهد، نه ۲۰۰ و نه ریدایرکت به صفحهٔ اصلی."),
    ("Title، Meta و H1", "برای هر صفحه جدا و از پنل قابل ویرایش باشد. هر صفحه فقط یک H1 دارد."),
    ("canonical", "هر صفحه به آدرس خودش اشاره کند. آدرس فیلتر، مرتب‌سازی و جست‌وجو به صفحهٔ اصلی همان دسته اشاره کند."),
    ("متن دسته", "دسته جای متن با H2، H3، جدول و تصویر داشته باشد و متن در HTML اولیه باشد، نه فقط با JavaScript."),
    ("breadcrumb", "مسیر ستون «مسیر» در صفحه دیده شود و Schema از نوع BreadcrumbList داشته باشد."),
    ("نقشهٔ سایت", "‎/sitemap.xml همهٔ صفحه‌های منتشرشده را خودکار داشته باشد و صفحهٔ noindex در آن نباشد."),
    ("robots.txt", "فایل‌ها و صفحه‌های اصلی بسته نباشند و آدرس نقشهٔ سایت در آن نوشته شود."),
    ("صفحهٔ بدون متن", "تا متن صفحه آماده نشده، پیش‌نویس یا noindex بماند."),
    ("فهرست‌های بلند", "صفحه‌بندی دسته با لینک معمولی (a href) باشد تا گوگل محصول‌های صفحه‌های بعد را پیدا کند."),
    ("سرعت و موبایل", "تصویر WebP با عرض و ارتفاع مشخص؛ LCP زیر ۲٫۵ ثانیه در موبایل."),
    ("دسترسی", "امکان افزودن کد تأیید سرچ کنسول و گرفتن خروجی صفحه‌ها فراهم باشد."),
)


def sheets(slug: str) -> list[dict]:
    """برگه‌های فایل Excel: صفحه‌ها به ترتیب ساخت، ویژگی‌ها و چک‌لیست فنی."""
    import content
    project, data, tree = ws.load_project(slug), load(slug), structure.view(slug)["rows"]
    rows, home = {r["key"]: r for r in tree}, kw.home_url(project)
    texts = {structure.path_key(r["target_url"]): r["item"] for r in content._items(slug) if r["item"] and r["item"].get("approved_at")}

    def trail(row):
        names = []
        while row:
            names.append(row["title"])
            row = rows.get(row["parent"])
        return " ‹ ".join(reversed(names))
    lines = []
    for n, row in enumerate(sorted(tree, key=lambda r: r["wave"]), 1):  # sorted پایدار است، پس والد پیش از فرزند می‌ماند
        text = texts.get(row["key"]) or {}
        lines.append([n, row["wave"], row["title"], nz.display_url(urljoin(home, row["url"])), rows[row["parent"]]["title"] if row["parent"] else "", trail(row), row["section"], " | ".join(c["primary"] for c in row["clusters"]),
                      text.get("title", ""), text.get("meta", ""), text.get("h1", ""), "در ZIP محتوا" if text else "هنوز آماده نیست", "هست" if _there(data, row) or row["key"] == "/" else "ساخته شود"])
    out = [{"title": "صفحه‌ها", "head": ["ترتیب", "موج", "نام صفحه در منو", "آدرس", "صفحهٔ والد", "مسیر", "نوع صفحه", "عبارت اصلی", "Title", "Meta Description", "H1", "متن", "وضعیت در سایت"], "rows": lines}]
    if data["attributes"]:
        out.append({"title": "ویژگی‌ها", "head": ["ویژگی", "اسلاگ", "مقدارها", "برای دسته‌ها"], "rows": [[a["name"], a["slug"], "، ".join(a["values"]), a.get("for", "")] for a in data["attributes"]]})
    return [*out, {"title": "چک‌لیست فنی", "head": ["موضوع", "چیزی که باید درست باشد", "انجام شد؟"], "rows": [[a, b, ""] for a, b in RULES]}]


def excel(slug: str) -> bytes:
    import schedule
    return schedule.workbook(sheets(slug), ws.load_project(slug)["language"] == "fa")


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
