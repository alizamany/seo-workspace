"""خواندن محتوای خود صفحه (Title، Meta، تیترها، متن، اسکیما، لینک داخلی) و سنجیدن آن با عبارت‌های سرچ کنسول.

فقط یک درخواست خواندن به همان آدرس می‌زند. اگر فایروال سایت رد کرد، دورش نمی‌زند؛ کاربر کد صفحه را می‌چسباند.
"""
from __future__ import annotations

import json
import re
import urllib.error
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import clusters
import keywords as kw
import normalize as nz
import workspace as ws

MAX_HTML = 3_000_000
KEEP_TEXT = 12_000       # نویسه از متن اصلی که در بستهٔ زمینه می‌آید
TITLE_MAX, TITLE_MIN = 65, 25
META_MAX, META_MIN = 165, 70
THIN_WORDS = 250
MIN_IMPRESSIONS = 20     # عبارتی کم‌نمایش‌تر از این سنجیده نمی‌شود
SKIP = {"script", "style", "noscript", "template", "svg", "iframe", "select", "button"}
CHROME = {"header", "footer", "nav", "aside", "form"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
BLOCKS = {"p", "div", "li", "td", "th", "br", "tr", "section", "article", "h1", "h2", "h3", "h4", "h5", "h6", "dt", "dd", "blockquote"}


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.title, self.meta, self.canonical, self.lang = "", {}, "", ""
        # فقط برای ممیزی کل سایت: همهٔ لینک‌ها با منو و فوتر، همهٔ canonicalها، نسخه‌های زبانی و نشانه‌های قالب
        self.anchors: list[tuple[str, str, bool]] = []
        self.canonicals: list[str] = []
        self.alternates: list[tuple[str, str]] = []
        self.base = self.body = self.refresh = ""
        self.insecure, self.shell = [], False
        self.heads: list[dict] = []
        self.text: list[str] = []
        self.links: list[tuple[str, str]] = []
        self.images = self.no_alt = 0
        self.schema: list[str] = []
        self.hreflang: list[str] = []
        self._head: dict | None = None
        self._link: list | None = None
        self._json: list[str] | None = None
        self._title = False

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag not in VOID:
            self.stack.append(tag)
        if tag == "html":
            self.lang = a.get("lang", "")
        elif tag == "title" and not self.title and "svg" not in self.stack:
            self._title = True
        elif tag == "meta":
            name = (a.get("name") or a.get("property") or "").lower()
            if name and name not in self.meta:
                self.meta[name] = a.get("content", "").strip()
            if a.get("http-equiv", "").lower() == "refresh":
                self.refresh = self.refresh or a.get("content", "")
        elif tag == "base":
            self.base = self.base or a.get("href", "").strip()
        elif tag == "body":
            self.body = self.body or a.get("class", "")
        elif tag == "link":
            rel = a.get("rel", "").lower().split()
            if "canonical" in rel:
                self.canonical = self.canonical or a.get("href", "").strip()
                self.canonicals.append(a.get("href", "").strip())
            if "alternate" in rel and a.get("hreflang"):
                self.hreflang.append(a["hreflang"])
                self.alternates.append((a["hreflang"], a.get("href", "").strip()))
        elif tag == "script" and "ld+json" in a.get("type", ""):
            self._json = []
        elif re.fullmatch(r"h[1-6]", tag):
            self._head = {"level": int(tag[1]), "text": "", "chrome": self._chrome()}
        elif tag == "img" and not self._chrome():
            self.images += 1
            self.no_alt += not a.get("alt", "").strip()
            if self._head is not None:
                self._head["text"] += " " + a.get("alt", "")
        elif tag == "a" and a.get("href"):
            self._close_link()  # لینک بازمانده با شروع لینک بعدی بسته می‌شود
            self._link = [a["href"], "", self._chrome()]
        elif tag == "div" and a.get("id") in ("root", "app", "__next", "__nuxt", "___gatsby"):
            self.shell = True
        if tag == "img" and self._link is not None:
            self._link[1] += " " + a.get("alt", "")
        if (tag in ("img", "script", "iframe") and a.get("src", "").startswith("http://")) or (tag == "link" and "stylesheet" in a.get("rel", "").lower() and a.get("href", "").startswith("http://")):
            self.insecure.append(a.get("src") or a.get("href"))
        if tag in BLOCKS and not self._hidden():
            self.text.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self._title = False
        elif tag == "script" and self._json is not None:
            self._types("".join(self._json))
            self._json = None
        elif re.fullmatch(r"h[1-6]", tag) and self._head is not None:
            self._head["text"] = _tidy(self._head["text"])
            if self._head["text"]:
                self.heads.append(self._head)
            self._head = None
        elif tag == "a":
            self._close_link()
        # HTML واقعی تگ‌های بازمانده دارد؛ تا همان تگ برمی‌گردیم
        if tag in self.stack:
            while self.stack.pop() != tag:
                pass
        if tag in BLOCKS and not self._hidden():
            self.text.append("\n")

    def handle_data(self, data):
        if self._json is not None:
            return self._json.append(data)
        if self._title:
            self.title += data
            return None
        if self._hidden():
            return None
        if self._head is not None:
            self._head["text"] += data
        if self._link is not None:
            self._link[1] += data
        if not self._chrome() and "head" not in self.stack:
            self.text.append(data)
        return None

    def _close_link(self) -> None:
        if self._link is not None:
            href, label, chrome = self._link
            self.anchors.append((href, _tidy(label), chrome))
            if not chrome:
                self.links.append((href, _tidy(label)))
            self._link = None

    def _hidden(self) -> bool:
        return any(t in SKIP for t in self.stack)

    def _chrome(self) -> bool:
        return any(t in CHROME for t in self.stack) and "main" not in self.stack and "article" not in self.stack

    def _types(self, raw: str) -> None:
        def walk(node):
            if isinstance(node, list):
                for item in node:
                    walk(item)
            elif isinstance(node, dict):
                kind = node.get("@type")
                self.schema += [str(k) for k in (kind if isinstance(kind, list) else [kind]) if k]
                for value in node.values():
                    if isinstance(value, (dict, list)):
                        walk(value)
        try:
            walk(json.loads(raw))
        except (ValueError, RecursionError):
            self.schema.append("نامعتبر")


def _tidy(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def parse(html: str, url: str) -> dict:
    page = _Page()
    page.feed(html[:MAX_HTML])
    page.close()
    text = re.sub(r" *\n\s*", "\n", re.sub(r"[ \t\r\f\v\xa0]+", " ", "".join(page.text))).strip()
    inside = {}
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    for href, label in page.links:
        try:
            target = urljoin(url, href).split("#")[0]
            parts = urlsplit(target)
        except ValueError:
            continue
        if parts.scheme in ("http", "https") and (parts.hostname or "").removeprefix("www.") == host and kw.canonical(target) != kw.canonical(url):
            inside.setdefault(kw.canonical(target), label)
    return {"title": _tidy(page.title), "meta": _tidy(page.meta.get("description", "")), "robots": page.meta.get("robots", "").lower() + " " + page.meta.get("googlebot", "").lower(),
            "canonical": urljoin(url, page.canonical) if page.canonical else "", "lang": page.lang, "heads": [{"level": h["level"], "text": h["text"][:300]} for h in page.heads if not h["chrome"] or h["level"] == 1][:120],
            "words": len(re.findall(r"\w+", text)), "text": text[:KEEP_TEXT], "body": " ".join(sorted(set(clusters.tokenize(text)))), "images": page.images, "no_alt": page.no_alt,
            "links": len(inside), "inside": sorted(inside)[:600], "schema": sorted(set(page.schema)), "hreflang": sorted(set(page.hreflang))}


REFUSED = (401, 403, 406, 418, 429, 503)


def is_robot_check(html: str) -> bool:
    return len(html) < 20_000 and bool(re.search(r"cf-chl|challenge-platform|captcha|arvancloud.{0,200}(cookie|challenge)", html[:20_000], re.I | re.S))


def decode(body: bytes, kind: str) -> str:
    charset = re.search(r"charset=[\"']?([\w-]+)", kind + " " + body[:2048].decode("latin-1"))
    try:
        return body.decode(charset[1] if charset else "utf-8", "replace")
    except LookupError:
        return body.decode("utf-8", "replace")


def read(project: dict, url: str) -> dict:
    """محتوای زندهٔ صفحه. خطای فایروال با راه جایگزین گفته می‌شود."""
    try:
        body, headers, final = kw.download(project, url, MAX_HTML)
    except urllib.error.HTTPError as exc:
        if exc.code in REFUSED:
            raise ws.WorkspaceError(f"فایروال سایت درخواست این سرور را رد کرد (کد {exc.code}). کد صفحه را از مرورگر خودتان بچسبانید.") from None
        raise ws.WorkspaceError(f"صفحه با کد {exc.code} پاسخ داد.") from None
    except (OSError, EOFError, ValueError):
        raise ws.WorkspaceError("صفحه باز نشد. آدرس را بررسی کنید یا کد صفحه را از مرورگر خودتان بچسبانید.") from None
    kind = headers.get("Content-Type", "")
    if "html" not in kind:
        raise ws.WorkspaceError("این آدرس یک صفحهٔ HTML نیست.")
    html = decode(body, kind)
    if is_robot_check(html):
        raise ws.WorkspaceError("سایت به‌جای صفحه، صفحهٔ بررسی ربات داد. کد صفحه را از مرورگر خودتان بچسبانید.")
    data = parse(html, final)
    data["robots"] += " " + headers.get("X-Robots-Tag", "").lower()
    return {"at": _now(), "source": "live", "final": kw.canonical(final), **data}


def from_text(url: str, text: str) -> dict:
    if not re.search(r"<(html|head|body|title|h1|div|p)\b", text, re.I):
        raise ws.WorkspaceError("کد HTML صفحه پیدا نشد. در مرورگر Ctrl+U را بزنید، همه را کپی کنید و اینجا بچسبانید.")
    data = parse(text, url)
    if data["canonical"] and urlsplit(data["canonical"]).hostname and (urlsplit(data["canonical"]).hostname or "").removeprefix("www.") != (urlsplit(url).hostname or "").removeprefix("www."):
        raise ws.WorkspaceError(f"این کد متعلق به سایت دیگری است: {nz.display_url(data['canonical'])[:120]}")
    return {"at": _now(), "source": "paste", "final": url, **data}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------- سنجش ----------

def _where(query: str, content: dict) -> dict:
    words = {t for t in clusters.tokenize(query) if t not in clusters.STOP} or set(clusters.tokenize(query))
    has = lambda text: words <= set(clusters.tokenize(text))
    first = " ".join(h["text"] for h in content["heads"] if h["level"] == 1)
    other = [h["text"] for h in content["heads"] if h["level"] > 1]
    return {"title": has(content["title"]), "h1": has(first), "heads": any(has(t) for t in other), "body": words <= set(content["body"].split())}


def coverage(content: dict, rows: list[dict], limit: int = 25) -> list[dict]:
    """برای پرنمایش‌ترین عبارت‌ها: واژه‌های هرکدام در Title، H1، تیترهای دیگر و متن هست یا نه."""
    out, seen = [], set()
    for r in sorted(rows, key=lambda r: -max(r["impr_cur"], r["impr_prev"])):
        key = nz.query_key(r["label"])
        if key in seen or max(r["impr_cur"], r["impr_prev"]) < MIN_IMPRESSIONS:
            continue
        seen.add(key)
        out.append({"query": r["label"], "impressions": r["impr_cur"], "clicks": r["clicks_cur"], "position": r["pos_cur"], **_where(r["label"], content)})
        if len(out) >= limit:
            break
    return out


def check(content: dict, url: str, rows: list[dict]) -> list[dict]:
    """یافته‌های روشن از خود صفحه، مهم‌ترین اول. طول Title و Meta راهنماست، نه قانون گوگل."""
    out: list[dict] = []

    def found(level, title, evidence, action):
        out.append({"level": level, "title": title, "evidence": evidence, "action": action})
    first = [h["text"] for h in content["heads"] if h["level"] == 1]
    if "noindex" in content["robots"] or re.search(r"\bnone\b", content["robots"]):
        found("bad", "صفحه noindex است", content["robots"].strip(), "اگر این صفحه باید در گوگل باشد، noindex را بردارید.")
    same = lambda a, b: kw.canonical(a).split("?")[0].rstrip("/").replace("://www.", "://").replace("http://", "https://") == kw.canonical(b).split("?")[0].rstrip("/").replace("://www.", "://").replace("http://", "https://")
    if content["canonical"] and not same(content["canonical"], url):
        found("bad", "canonical به صفحهٔ دیگری اشاره می‌کند", nz.display_url(content["canonical"]), "اگر عمدی نیست، canonical را به همین آدرس برگردانید.")
    if content["source"] == "live" and not same(content["final"], url):
        found("warn", "این آدرس ریدایرکت می‌شود", nz.display_url(content["final"]), "لینک‌های داخلی و نقشهٔ سایت را به مقصد نهایی ببرید.")
    title, meta = content["title"], content["meta"]
    if not title:
        found("bad", "Title ندارد", "تگ title خالی است", "یک Title یکتا با عبارت اصلی بنویسید.")
    elif len(title) > TITLE_MAX or len(title) < TITLE_MIN:
        found("info", "Title خیلی بلند است" if len(title) > TITLE_MAX else "Title کوتاه است", f"{len(title)} نویسه: {title}", "عبارت اصلی و مزیت صفحه را در حدود ۵۰ تا ۶۰ نویسهٔ اول بیاورید.")
    if not meta:
        found("warn", "Meta Description ندارد", "گوگل خودش از متن صفحه انتخاب می‌کند", "یک توضیح ۱۲۰ تا ۱۵۵ نویسه‌ای با دلیل روشن برای کلیک بنویسید.")
    elif len(meta) > META_MAX or len(meta) < META_MIN:
        found("info", "Meta Description بلند است" if len(meta) > META_MAX else "Meta Description کوتاه است", f"{len(meta)} نویسه", "حدود ۱۲۰ تا ۱۵۵ نویسه مناسب است.")
    if not first:
        found("warn", "H1 ندارد", "هیچ تگ h1 در صفحه نیست", "یک H1 روشن با عبارت اصلی بگذارید.")
    elif len(first) > 1:
        found("info", f"{len(first)} تگ H1 دارد", "، ".join(first[:4]), "معمولاً یکی کافی است؛ بقیه را H2 کنید.")
    cover = coverage(content, rows)
    lost = [c for c in cover if not c["body"]]
    if lost:
        found("warn", f"{len(lost)} عبارت پرنمایش در متن صفحه نیست", "، ".join(f"{c['query']} ({c['impressions']} نمایش)" for c in lost[:6]), "اگر به نیت صفحه می‌خورند، یک بخش یا پرسش برایشان اضافه کنید.")
    weak = [c for c in cover[:5] if not c["title"] and not c["h1"]]
    if weak:
        found("warn", f"{len(weak)} عبارت از ۵ عبارت اول صفحه در Title و H1 نیست", "، ".join(c["query"] for c in weak), "مهم‌ترین عبارت باید در Title یا H1 دیده شود.")
    if content["words"] < THIN_WORDS:
        found("info", "متن صفحه کم است", f"حدود {content['words']} واژه بدون منو و فوتر", "کم بودن متن خودش مشکل نیست؛ ببینید پرسش‌های کاربر پاسخ گرفته‌اند یا نه." + (" شاید بخشی از متن با JavaScript ساخته می‌شود و اینجا دیده نمی‌شود." if content["source"] == "live" else ""))
    if "نامعتبر" in content["schema"]:
        found("warn", "یک JSON-LD نامعتبر است", "کد اسکیما خوانده نشد", "اسکیما را در Rich Results Test بررسی کنید.")
    elif not content["schema"]:
        found("info", "اسکیما ندارد", "هیچ JSON-LD در صفحه نیست", "متناسب با نوع صفحه BreadcrumbList، Product یا Article اضافه کنید.")
    if content["images"] >= 3 and content["no_alt"] > content["images"] / 2:
        found("info", "بیشتر تصویرها alt ندارند", f"{content['no_alt']} از {content['images']}", "برای تصویرهای محتوایی alt کوتاه و دقیق بنویسید.")
    if content["links"] < 3:
        found("info", "لینک داخلی کم است", f"{content['links']} لینک در متن اصلی", "به صفحه‌های هم‌موضوع لینک بدهید.")
    order = {"bad": 0, "warn": 1, "info": 2}
    return sorted(out, key=lambda f: order[f["level"]])
