"""خواندن کل سایت برای ممیزی فنی: صفحه‌به‌صفحه، آهسته و قابل ادامه.

فقط GET به همان سایت. robots.txt رعایت می‌شود، آدرسی که کاری انجام می‌دهد (سبد خرید، خروج، حذف) باز نمی‌شود و اگر سایت راه ندهد
خزش می‌ایستد؛ دورش زده نمی‌شود. هر صفحه همان لحظه روی دیسک می‌رود، پس خزش نیمه‌کاره از همان‌جا ادامه پیدا می‌کند.
قاعده‌های یافته‌ها در findings.py و کنار هم گذاشتن همه‌چیز در audit.py است.
"""
from __future__ import annotations

import csv
import heapq
import http.client
import io
import json
import re
import secrets
import ssl
import string
import threading
import time
import zlib
from collections import Counter
from pathlib import Path
from urllib.parse import parse_qsl, quote, urljoin, urlsplit, urlunsplit

import clusters
import keywords as kw
import onpage
import workspace as ws
from robots import OURS, Robots

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; seo-workspace/2.0)", "Accept": "text/html,application/xhtml+xml,*/*;q=0.8", "Accept-Encoding": "gzip"}
TIMEOUT, LONGEST = 20, 45    # ثانیه: برای هر پاسخ، و برای خواندن کامل یک صفحه
WORKERS, GAP = 2, 0.35       # هم‌زمان، و کمترین مکث هر کدام بعد از هر صفحه
MAX_DELAY = 10               # Crawl-delay بلندتر از این، همین حساب می‌شود
MAX_FOUND = 60_000           # آدرس؛ بیشتر از این یعنی فیلترها یا تقویم بی‌انتها آدرس می‌سازند
PER_FILTER, MAX_FILTERED = 12, 300  # از هر ترکیب پارامتر و در کل؛ بقیه فقط شمرده می‌شوند
HOPS = 6
REFUSALS, FAILURES = 6, 8    # پشت سر هم؛ بعد از آن خزش می‌ایستد
MAX_MAPS, MAX_MAPPED = 100, 50_000
PRIVATE = re.compile(r"/(wp-admin|wp-json|cart|checkout|my-account|basket|login|logout|signin|signout|register|cgi-bin)(/|$)|/(wp-login|xmlrpc)\.php|/feed/?$", re.I)
ACTS = re.compile(r"add[-_]to|remove|undo|delete|^action$|nonce|token|logout|wc-ajax|replytocom|^share|^print|download", re.I)
PAGED = re.compile(r"/page/\d+/?$", re.I)
# نوع صفحه از کلاس‌های body در وردپرس؛ ترتیب مهم است
KINDS = tuple((name, re.compile(rf"(?:^|\s)(?:{test})(?=\s|$)")) for name, test in (
    ("home", "home"), ("product", "single-product"), ("product_cat", "tax-product_cat"), ("product_tag", "tax-product_tag"), ("shop", "post-type-archive-product"), ("attachment", "attachment"),
    ("post", "single-post"), ("category", "category"), ("tag", "tag"), ("author", "author"), ("date", "date"), ("search", "search(?:-results|-no-results)?"), ("missing", "error404"), ("blog", "blog"), ("page", r"page-id-\d+")))
OTHER_KIND = re.compile(r"(?:^|\s)(?:single|tax|post-type-archive)-([\w-]+)")


def address(base: str, href: str) -> str:
    """آدرس کامل و یک‌شکل؛ چیزی که آدرس وب نیست خالی برمی‌گردد."""
    href = re.sub(r"[\t\r\n]", "", href or "").strip()
    if not href or href.startswith("#") or re.match(r"(?i)(?!https?:)[a-z][a-z0-9+.-]*:", href):
        return ""
    try:
        parts = urlsplit(urljoin(base, href))
        host, port = (parts.hostname or "").lower(), parts.port
        host = host if host.isascii() else host.encode("idna").decode()
    except ValueError:  # UnicodeError هم از همین است
        return ""
    if parts.scheme not in ("http", "https") or not host:
        return ""
    port = f":{port}" if port and port != {"http": 80, "https": 443}[parts.scheme] else ""
    return kw.canonical(urlunsplit((parts.scheme, host + port, parts.path or "/", parts.query, "")))


def bare(url: str) -> str:
    return urlsplit(url).netloc.removeprefix("www.")


# ---------- اتصال ----------

class Line:
    """اتصال ماندگار به سایت. ریدایرکت دنبال نمی‌شود تا خود ریدایرکت دیده شود."""

    def __init__(self, project: dict):
        self.project, self.links = project, {}

    def _connect(self, parts):
        kw._check_public(self.project, urlunsplit(parts))
        kind = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
        link = self.links[parts.scheme, parts.netloc] = kind(parts.hostname, parts.port, timeout=TIMEOUT)
        link.connect()
        return link

    def _drop(self, parts) -> None:
        link = self.links.pop((parts.scheme, parts.netloc), None)
        if link:
            link.close()

    def close(self) -> None:
        for link in self.links.values():
            link.close()
        self.links = {}

    def get(self, url: str, limit: int = onpage.MAX_HTML, any_kind: bool = False) -> dict:
        """پاسخ یک آدرس. code صفر یعنی پاسخی نیامد و error می‌گوید چرا."""
        parts = urlsplit(url)
        failed = {"code": 0, "ms": 0, "kind": "", "to": "", "tag": "", "wait": "", "body": b"", "size": 0}
        while True:
            link = self.links.get((parts.scheme, parts.netloc))
            kept = link is not None
            try:
                link = link or self._connect(parts)
                began = time.monotonic()
                link.request("GET", urlunsplit(("", "", parts.path or "/", parts.query, "")), headers=HEADERS)
                reply = link.getresponse()
                return self._read(parts, url, reply, int((time.monotonic() - began) * 1000), limit, any_kind)
            except ssl.SSLCertVerificationError:
                self._drop(parts)
                return {**failed, "error": "certificate"}
            except ws.WorkspaceError as exc:  # دامنه پیدا نشد یا عمومی نیست
                self._drop(parts)
                return {**failed, "error": str(exc)}
            except (OSError, http.client.HTTPException, zlib.error) as exc:
                self._drop(parts)
                if not kept or isinstance(exc, TimeoutError):
                    return {**failed, "error": "timeout" if isinstance(exc, TimeoutError) else "closed"}
                # سرور اتصال بیکارمانده را بسته بود؛ یک بار با اتصال تازه

    def _read(self, parts, url: str, reply, ms: int, limit: int, any_kind: bool) -> dict:
        kind, place = reply.getheader("Content-Type", ""), reply.getheader("Location") if 300 <= reply.status < 400 else ""
        # http.client هدر را latin-1 می‌خواند؛ حروف فارسی خام دوباره به بایت برمی‌گردند
        to = address(url, quote(place, safe=string.punctuation, encoding="iso-8859-1")) if place else ""
        wanted = limit if any_kind or "html" in kind.lower() or not kind else 0
        body, until = [], time.monotonic() + LONGEST
        size = 0
        while size <= (wanted or 65536):
            chunk = reply.read(65536)
            if not chunk or time.monotonic() > until:
                break
            body.append(chunk)
            size += len(chunk)
        if not reply.isclosed():  # بدنهٔ نیمه‌خوانده اتصال را برای درخواست بعدی خراب می‌کند
            self._drop(parts)
        raw = b"".join(body) if wanted else b""
        if raw[:2] == b"\x1f\x8b":
            raw = zlib.decompressobj(47).decompress(raw, limit + 1)
        odd = reply.getheader("Content-Encoding", "").lower() not in ("", "gzip", "x-gzip", "identity")  # فشرده‌سازی‌ای که نخواسته بودیم
        return {"code": reply.status, "ms": ms, "kind": kind, "to": to, "tag": ", ".join(reply.headers.get_all("X-Robots-Tag") or []).lower(), "wait": reply.getheader("Retry-After", ""),
                "body": b"" if odd else raw[:limit], "size": len(raw), "error": "encoding" if odd and wanted else ""}


def follow(line: Line, url: str, **more) -> dict:
    """همان get تا مقصد نهایی؛ hops همهٔ آدرس‌های میانی با کدشان است."""
    hops, seen = [], set()
    while True:
        got = line.get(url, **more)
        if not got["to"] or got["to"] in seen or len(hops) >= HOPS or not kw._own_url(line.project, got["to"]):
            return {**got, "final": url, "hops": hops, "loop": got["to"] in seen or len(hops) >= HOPS}
        hops.append([got["code"], got["to"]])
        seen.add(url)
        url = got["to"]


# ---------- یک صفحه ----------

def kind_of(classes: str) -> str:
    found = next((name for name, test in KINDS if test.search(classes)), "")
    other = "" if found else OTHER_KIND.search(classes)
    return found or (f"type:{other[1]}" if other else "")


def _sketch(words: list[str]) -> list[int]:
    """اثر انگشت متن؛ دو متن تقریباً یکسان، اثر انگشت تقریباً یکسان دارند."""
    if len(words) < 40:
        return []
    return heapq.nsmallest(24, {zlib.crc32(" ".join(words[i:i + 4]).encode()) for i in range(len(words) - 3)})


def digest(html: str, url: str) -> tuple[dict, list[tuple[str, str, bool]]]:
    """چیزی که برای ممیزی از HTML یک صفحه لازم است، و لینک‌هایش: (آدرس، متن لینک، در منو یا فوتر است؟)."""
    page = onpage._Page()
    page.feed(html[:onpage.MAX_HTML])
    page.close()
    page._close_link()
    words = re.findall(r"\w+", "".join(page.text).lower())
    base = address(url, page.base) or url
    ones = [h["text"][:200] for h in page.heads if h["level"] == 1]
    same = list(dict.fromkeys(address(base, c) for c in page.canonicals if c))
    out = {"title": onpage._tidy(page.title)[:300], "meta": onpage._tidy(page.meta.get("description", ""))[:400], "h1": ones[:3], "h1s": len(ones), "words": len(words), "sketch": _sketch(words),
           "robots": ", ".join(filter(None, (page.meta.get("robots", "").lower(), page.meta.get("googlebot", "").lower()))), "canonical": same[0] if same else "", "canonicals": len(same),
           "images": page.images, "no_alt": page.no_alt, "schema": sorted(set(page.schema))[:20], "lang": page.lang[:20], "hreflang": [[code.lower(), address(base, href)] for code, href in page.alternates][:60],
           "kind": kind_of(page.body), "insecure": len(page.insecure), "shell": page.shell and len(words) < 50, "refresh": page.refresh[:300]}
    found: dict[str, tuple[str, bool]] = {}
    for href, label, chrome in page.anchors:
        target = address(base, href)
        if target and target != url and (target not in found or found[target][1] and not chrome):
            found[target] = (label[:120], chrome)
    return {k: v for k, v in out.items() if v not in ("", [], 0, False)}, [(target, *about) for target, about in found.items()]


def look(line: Line, url: str) -> tuple[dict, list, dict]:
    """(رکورد صفحه، لینک‌ها، پاسخ خام)."""
    got = line.get(url)
    record = {"url": url, "code": got["code"], "ms": got["ms"]}
    record.update({k: got[k] for k in ("to", "error", "tag") if got[k]})
    if got["code"] != 200 or got["error"]:
        return record, [], got
    html = onpage.decode(got["body"], got["kind"]) if "html" in got["kind"].lower() or got["body"][:200].lstrip()[:1] == b"<" else ""
    if not html:
        return {**record, "file": got["kind"].split(";")[0][:60] or "?"}, [], got
    if onpage.is_robot_check(html):
        return {**record, "code": 403, "error": "robot check"}, [], {**got, "code": 403}
    about, links = digest(html, url)
    return {**record, "size": got["size"], **about}, links, got


# ---------- پیش از خزش: سایت، robots.txt، نسخه‌های آدرس و نقشهٔ سایت ----------

def signs(html: str) -> dict:
    """سیستم سایت و افزونهٔ سئو، از نشانه‌هایی که در کد صفحه می‌گذارند؛ برای اینکه راه‌حل دقیق نوشته شود."""
    has = lambda test: bool(re.search(test, html, re.I))
    plugin = next((name for name, test in (("rankmath", r"rank math"), ("yoast", r"yoast seo"), ("aioseo", r"all in one seo|aioseo")) if has(test)), "")
    system = "wordpress" if has(r"/wp-(content|includes)/|content=[\"']wordpress") else "shopify" if has(r"cdn\.shopify\.com") else ""
    return {"system": system, "plugin": plugin, "shop": system == "wordpress" and has(r"woocommerce")}


def sitemaps(line: Line, home: str, robots: Robots, submitted: list[str] = ()) -> tuple[dict, list[str]]:
    """(فایل‌های نقشهٔ سایت با تعداد آدرس، همهٔ آدرس‌ها). submitted نقشه‌هایی است که در سرچ کنسول ثبت شده‌اند."""
    guesses = [urljoin(home, n) for n in ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml")]
    named = list(dict.fromkeys(u for u in (address(home, s) for s in [*robots.sitemaps, *submitted]) if u and kw._own_url(line.project, u)))
    queue, seen, files, pages, tried = list(named), set(), [], {}, []
    while len(files) < MAX_MAPS and len(pages) < MAX_MAPPED:
        if not queue and not pages and guesses:
            queue, tried, guesses = guesses, list(guesses), []
        if not queue:
            break
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        got = follow(line, url, limit=kw.MAX_DOWNLOAD, any_kind=True)
        body = got["body"].decode("utf-8", "replace")
        found = [re.sub(r"<!\[CDATA\[|\]\]>", "", u).replace("&amp;", "&").strip() for u in re.findall(r"<loc>(.*?)</loc>", body, re.S)]
        nested = "<sitemapindex" in body
        if not guesses and not found and url in tried:
            continue  # حدسی که نبود، خطا نیست
        if url in tried:
            queue = []
        files.append({"url": url, "code": got["code"], "count": len(found), "index": nested, "bad": "" if found else "blocked" if got["code"] in onpage.REFUSED else "missing" if got["code"] != 200 else "empty" if re.search(r"<(urlset|sitemapindex)", body) else "not xml"})
        own = [u for u in (address(url, u) for u in found) if u]
        if nested:
            queue += own
        else:
            pages.update(dict.fromkeys(own))
    return {"files": files, "count": len(pages), "declared": bool(robots.sitemaps), "full": not queue}, list(pages)[:MAX_MAPPED]


def survey(line: Line, home: str, submitted: list[str] = ()) -> tuple[dict, list[str]]:
    """آنچه دربارهٔ کل سایت است، نه یک صفحه. اگر صفحهٔ اصلی باز نشود، همین‌جا خطا می‌دهد."""
    first = follow(line, home)
    if first["code"] in onpage.REFUSED or (first["code"] == 200 and onpage.is_robot_check(onpage.decode(first["body"], first["kind"]))):
        raise Refused(first["code"])
    if first["code"] != 200:
        said = {"certificate": "گواهی HTTPS سایت معتبر نیست.", "timeout": "سایت تا ۲۰ ثانیه پاسخ نداد."}.get(first["error"], first["error"] if first["error"] not in ("", "closed") else "")
        raise ws.WorkspaceError(said or (f"صفحهٔ اصلی سایت کد {first['code']} می‌دهد." if first["code"] else "سایت باز نشد. آدرس پروژه و روشن بودن سایت را بررسی کنید."))
    html, host = onpage.decode(first["body"], first["kind"]), urlsplit(home).netloc
    got = follow(line, urljoin(home, "/robots.txt"), limit=500_000, any_kind=True)
    text = got["body"].decode("utf-8", "replace") if got["code"] == 200 and not got["body"].lstrip()[:1] == b"<" else ""
    robots = Robots(text)
    out = {"home": first["final"], "robots": {"code": got["code"], "text": text[:20_000], "html": got["code"] == 200 and not text and bool(got["body"].strip())}, **signs(html)}
    assets = {address(home, u) for u in re.findall(r"(?:src|href)=[\"']([^\"']+\.(?:css|js)(?:\?[^\"']*)?)[\"']", html)[:80]}
    out["assets"] = [[u, robots.closes(u)] for u in sorted(assets) if u and bare(u) == bare(home) and robots.closes(u)][:5]
    if not re.search(r":\d+$|^[\d.]+$", host):
        out["variants"] = []
        for scheme in ("https", "http"):
            for name in (bare(home), f"www.{bare(home)}"):
                seen = follow(line, f"{scheme}://{name}/", limit=200_000)
                out["variants"].append({"url": f"{scheme}://{name}/", "code": seen["code"], "final": seen["final"], "hops": [code for code, _ in seen["hops"]], "error": seen["error"]})
    fake = follow(line, urljoin(home, f"/not-a-page-{secrets.token_hex(4)}/"))
    about = digest(onpage.decode(fake["body"], fake["kind"]), fake["final"])[0] if fake["code"] == 200 else {}
    out["fake"] = {"code": fake["code"], "home": fake["final"] == first["final"], "hops": [code for code, _ in fake["hops"]], "title": about.get("title", ""), "h1": about.get("h1", [])}
    out["maps"], pages = sitemaps(line, home, robots, submitted)
    return out, pages


class Refused(ws.WorkspaceError):
    """سایت این سرور را راه نمی‌دهد."""

    def __init__(self, code: int):
        super().__init__(f"فایروال سایت درخواست این سرور را رد کرد (کد {code})." if code != 200 else "سایت به‌جای صفحه، صفحهٔ بررسی ربات داد.")


# ---------- روی دیسک ----------

def _nav_key(frame: list) -> int:
    return zlib.crc32(repr(sorted(n for n, _ in frame)).encode())


class Store:
    """دو فایل افزودنی برای هر خزش: آدرس‌ها (شمارهٔ هر آدرس همان شمارهٔ خط است) و صفحه‌ها."""

    def __init__(self, base: Path, run: str):
        self.found, self.pages = base / f"{run}.urls", base / f"{run}.jsonl"
        self.lock, self.ids, self.urls, self.navs, self.fresh = threading.RLock(), {}, [], {}, []
        if self.found.exists():
            for line in self.found.read_text("utf-8").splitlines():
                self.ids[line] = len(self.urls)
                self.urls.append(line)
            self.navs = {_nav_key(r["links"]): r["nav"] for r in self.rows() if "nav" in r and "url" not in r}
        base.mkdir(parents=True, exist_ok=True)

    def number(self, url: str) -> int:
        with self.lock:
            if url not in self.ids:
                self.ids[url] = len(self.urls)
                self.urls.append(url)
                self.fresh.append(url + "\n")
            return self.ids[url]

    def write(self, record: dict) -> None:
        with self.lock, self.found.open("a", encoding="utf-8") as found, self.pages.open("a", encoding="utf-8") as file:
            found.writelines(self.fresh)  # پیش از صفحه‌ای که شمارهٔ آن‌ها را دارد
            self.fresh.clear()
            file.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")

    def keep(self, record: dict, links: list[tuple[str, str, bool]]) -> None:
        """لینک‌های متن با متن لینک؛ منو و فوتر که در همهٔ صفحه‌ها یکی است فقط یک بار نوشته می‌شود."""
        with self.lock:
            body = [[self.number(u), label] for u, label, chrome in links if not chrome]
            frame = [[self.number(u), label] for u, label, chrome in links if chrome]
            if frame:
                if self.nav_of(frame) is None:
                    self.navs[_nav_key(frame)] = len(self.navs)
                    self.write({"nav": self.nav_of(frame), "links": frame})
                record = {**record, "nav": self.nav_of(frame)}
            self.write({**record, "links": body} if body else record)

    def nav_of(self, frame: list) -> int | None:
        return self.navs.get(_nav_key(frame))

    def rows(self):
        """خط‌ها به ترتیب نوشته شدن؛ خط آخری که با خاموش شدن سرور نیمه مانده رد می‌شود."""
        if self.pages.exists():
            with self.pages.open(encoding="utf-8") as file:
                for line in file:
                    try:
                        yield json.loads(line)
                    except ValueError:
                        continue

    def remove(self) -> None:
        self.found.unlink(missing_ok=True)
        self.pages.unlink(missing_ok=True)


# ---------- خزش ----------

class Crawl:
    """چند کارگر، یک صف با اولویت. run همان دیکشنری‌ای است که داشبورد پیشرفت را از آن می‌خواند."""

    def __init__(self, project: dict, run: dict, store: Store, robots: Robots, home: str, root: str = "/"):
        """root مسیر Property است: برای https://site.com/de/ فقط همان بخش خوانده می‌شود."""
        self.project, self.run, self.store, self.robots, self.home, self.root = project, run, store, robots, home, root
        self.lock, self.stop = threading.RLock(), threading.Event()
        self.heap, self.level, self.taken, self.tried = [], {}, set(), Counter()
        self.filters, self.busy, self.refused, self.failed, self.order = Counter(), 0, 0, 0, 0
        self.held: list[tuple] = []  # ردشده‌ها؛ تا معلوم شود خود صفحه بسته است یا سایت دیگر راه نمی‌دهد
        self.refusal = 0
        self.pause_until, self.grace = 0.0, 5.0  # ثانیه صبر پیش از امتحان دوبارهٔ صفحهٔ اصلی
        run.update(read=0, errors=0)

    def recall(self) -> None:
        """ادامهٔ خزش نیمه‌کاره: صفحه‌های خوانده‌شده دوباره باز نمی‌شوند و لینک‌هایشان در صف می‌روند."""
        menus, rows = {}, {}
        for row in self.store.rows():
            if "nav" in row and "url" not in row:
                menus[row["nav"]] = [n for n, _ in row["links"]]
            elif "url" in row:
                rows[row["url"]] = {k: row[k] for k in ("code", "to", "canonical", "closed") if k in row} | {"out": [n for n, _ in row.get("links", [])], "nav": row.get("nav")}
        self.taken |= set(rows)
        self.run.update(read=sum("closed" not in r for r in rows.values()), errors=sum("closed" not in r and (not r["code"] or r["code"] >= 400) for r in rows.values()))
        for url, row in rows.items():
            self._learn(url, row, [(self.store.urls[n], "", False) for n in [*row["out"], *menus.get(row["nav"], [])]])

    def skip(self, url: str) -> str:
        """چرا این آدرس باز نمی‌شود؛ خالی یعنی باز می‌شود."""
        parts = urlsplit(url)
        names = [k for k, _ in parse_qsl(parts.query, keep_blank_values=True)]
        steps = [s for s in parts.path.split("/") if s]
        if bare(url) != bare(self.home) or not parts.path.startswith(self.root):
            return "outside"
        if clusters.FILE.search(parts.path):
            return "file"
        if PRIVATE.search(parts.path) or any(ACTS.search(n) for n in names):
            return "private"
        if len(steps) > 12 or (steps and Counter(steps).most_common(1)[0][1] > 2):
            return "trap"
        return ""

    def push(self, url: str, level: int, value: float = 0) -> None:
        """level کوچک‌تر زودتر خوانده می‌شود؛ value ترتیب داخل همان سطح است."""
        if self.skip(url):
            return
        with self.lock:
            fresh = url not in self.level
            if url in self.taken:
                self.level.setdefault(url, (level, -value))
                return
            if not fresh and self.level[url] <= (level, -value) or fresh and len(self.level) >= MAX_FOUND:
                return
            query = urlsplit(url).query
            if fresh and query:
                names = "&".join(sorted({k for k, _ in parse_qsl(query, keep_blank_values=True)}))
                self.filters[names] += 1
                self.filters[urlsplit(url).path, names] += 1
                if level > 2 and (self.filters[urlsplit(url).path, names] > PER_FILTER or self.filters[""] >= MAX_FILTERED):
                    self.level[url] = (99, 0)  # شمرده می‌شود ولی در صف نمی‌رود
                    return
                self.filters[""] += 1
            self.level[url] = (level, -value)
            self.order += 1
            heapq.heappush(self.heap, (level, -value, self.order, url))

    def _take(self) -> str:
        with self.lock:
            while self.heap and self.run["read"] + self.busy + len(self.held) < self.run["limit"] and not self.stop.is_set():
                level, value, _, url = heapq.heappop(self.heap)
                if url in self.taken or self.level.get(url) != (level, value):
                    continue
                self.taken.add(url)
                rule = self.robots.closes(url, OURS)
                if rule:
                    self.store.write({"url": url, "code": 0, "closed": rule})
                    continue
                self.busy += 1
                return url
            return ""

    def waiting(self) -> int:
        with self.lock:
            return sum(1 for level, value, _, url in self.heap if url not in self.taken and self.level.get(url) == (level, value))

    def _learn(self, url: str, record: dict, links: list) -> None:
        depth = self.level.get(url, (5, 0))[0]
        nearby = 2 if url == self.home else max(5, min(depth + 1, 20))
        for target, _, _ in links:
            self.push(target, nearby + (30 if urlsplit(target).query else 0))
        for target in (record.get("to"), record.get("canonical")):
            if target:
                self.push(target, 3)

    def _done(self, url: str, record: dict, links: list, got: dict) -> None:
        refused = got["code"] in onpage.REFUSED
        self.refusal = got["code"] if refused else self.refusal
        again = (record["code"] == 0 and record.get("error") != "certificate") or record["code"] >= 500 or record["code"] == 429
        with self.lock:
            self.busy -= 1
            self.refused = self.refused + 1 if refused else 0
            self.failed = self.failed + 1 if record["code"] == 0 else 0
            if got["code"] in (429, 503):
                wait = int(got["wait"]) if got["wait"].isdigit() else 20
                self.pause_until = max(self.pause_until, time.monotonic() + min(wait, 120))
            if again and not self.tried[url]:  # خطای لحظه‌ای مشکل صفحه نیست؛ آخر کار یک بار دیگر
                self.tried[url] += 1
                self.taken.discard(url)
                self.level[url] = (98, 0)
                self.order += 1
                heapq.heappush(self.heap, (98, 0, self.order, url))
            elif refused:
                self.held.append((url, record, links))
            else:
                self._settle()
                self._keep(url, record, links)

    def _keep(self, url: str, record: dict, links: list) -> None:
        self.run["read"] += 1
        self.run["errors"] += record["code"] == 0 or record["code"] >= 400
        self.store.keep(record, [link for link in links if bare(link[0]) == bare(self.home)])
        self._learn(url, record, links)

    def _settle(self, drop: bool = False) -> None:
        """بقیهٔ سایت باز می‌شود، پس صفحه‌های ردشده واقعاً بسته‌اند. با drop در ادامهٔ خزش دوباره امتحان می‌شوند."""
        held, self.held = self.held, []
        for url, record, links in held:
            if drop:
                self.taken.discard(url)
            else:
                self._keep(url, record, links)

    def _alive(self, line: Line) -> None:
        """چند خطا پشت سر هم شاید فقط یک بخش بسته باشد؛ اگر صفحهٔ اصلی هم باز نشود، خزش می‌ایستد."""
        with self.lock:
            why = "blocked" if self.refused >= REFUSALS else "down" if self.failed >= FAILURES else ""
            self.refused, self.failed = (0, 0) if why else (self.refused, self.failed)
        if why:
            self.stop.wait(self.grace)
            if look(line, self.home)[0]["code"] != 200:
                self.run["stopped"] = why
                self.stop.set()

    def _work(self, delay: float) -> None:
        line = Line(self.project)
        try:
            while not self.stop.is_set():
                url = self._take()
                if not url:
                    with self.lock:
                        if not self.busy:
                            return
                    self.stop.wait(0.1)
                    continue
                try:
                    record, links, got = look(line, url)
                except Exception as exc:  # noqa: BLE001 - صفحه‌ای با HTML عجیب نباید کل خزش را بیندازد
                    record, links, got = {"url": url, "code": 200, "ms": 0, "error": f"unread: {type(exc).__name__}"}, [], {"code": 200, "wait": ""}
                self._done(url, record, links, got)
                self._alive(line)
                rest = max(delay, GAP, min(record["ms"] / 2000, 3))  # سایت کُند، مکث بلندتر
                self.stop.wait(max(rest, self.pause_until - time.monotonic()))
        finally:
            line.close()

    def read(self) -> None:
        """تا تمام شدن صف، رسیدن به سقف یا توقف. نتیجه روی دیسک است."""
        delay = min(self.robots.delay(), MAX_DELAY)
        workers = [threading.Thread(target=self._work, args=(delay,), daemon=True) for _ in range(1 if delay else WORKERS)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        self._settle(drop=self.run.get("stopped") == "blocked")
        self.run["left"] = self.waiting()
        self.run["filters"] = [[names, count] for names, count in self.filters.most_common() if isinstance(names, str) and names][:20]


def slash(line: Line, urls: list[str]) -> list[dict]:
    """آدرس با و بدون / پایانی: اگر هر دو باز شوند و canonical یکی نکند، یک صفحه دو آدرس دارد."""
    out = []
    for url in urls:
        other = url.rstrip("/") if url.endswith("/") else url + "/"
        got = line.get(other)
        if got["code"] == 200 and "html" in got["kind"].lower():
            about = digest(onpage.decode(got["body"], got["kind"]), other)[0]
            out.append({"url": url, "other": other, "canonical": about.get("canonical", "")})
    return out


# ---------- ورود خروجی Screaming Frog ----------

COLUMNS = {"address": ("address", "url", "url encoded address"), "kind": ("content type", "content"), "code": ("status code",), "status": ("status",), "title": ("title 1", "title"), "meta": ("meta description 1", "meta description"),
           "h1": ("h1-1", "h1 1"), "h1b": ("h1-2", "h1 2"), "robots": ("meta robots 1", "meta robots"), "tag": ("x-robots-tag 1", "x-robots-tag"), "canonical": ("canonical link element 1", "canonical"),
           "words": ("word count",), "size": ("size (bytes)", "size"), "depth": ("crawl depth",), "inlinks": ("unique inlinks", "inlinks"), "time": ("response time",), "to": ("redirect url", "redirect uri"),
           "lang": ("language",), "reason": ("indexability status",)}


def _number(text: str) -> float:
    found = re.search(r"\d+(?:[.,]\d+)?", text or "")
    return float(found[0].replace(",", ".")) if found else 0.0


def from_table(home: str, text: str) -> tuple[list[dict], list[str], int]:
    """(رکوردها به همان شکل خزش، ستون‌های شناخته‌شده، تعداد ردیف‌هایی که مال این سایت نبود). ترتیب ستون‌ها مهم نیست."""
    text = text.lstrip("\ufeff")
    first = next((line for line in text.splitlines() if re.search(r"status code", line, re.I)), "")
    if not first or not re.search(r"\b(address|url)\b", first, re.I):
        raise ws.WorkspaceError("ستون‌های Address و Status Code در فایل پیدا نشد. در Screaming Frog زبان برنامه را انگلیسی بگذارید و از تب Internal خروجی CSV بگیرید.")
    csv.field_size_limit(10_000_000)
    rows = csv.reader(io.StringIO(text[text.index(first):]), delimiter=max(",;\t", key=first.count))
    head = [h.strip().strip('"').lower() for h in next(rows)]
    at = {name: next((head.index(n) for n in names if n in head), -1) for name, names in COLUMNS.items()}
    out, strange = {}, 0
    for row in rows:
        cell = lambda name: row[at[name]].strip() if 0 <= at[name] < len(row) else ""
        url = address(home, cell("address"))
        if not url or bare(url) != bare(home):
            strange += bool(url)
            continue
        code = int(_number(cell("code")))
        record = {"url": url, "code": code, "ms": int(_number(cell("time")) * 1000)}
        kind = cell("kind").lower()
        if "robots.txt" in (cell("status") + cell("reason")).lower():
            record["closed"] = "Disallow"
        if 300 <= code < 400:
            record["to"] = address(url, cell("to"))
        if kind and "html" not in kind or not kind and clusters.FILE.search(urlsplit(url).path):
            record["file"] = kind.split(";")[0][:60] or "?"
        elif code == 200:
            ones = [h[:200] for h in (cell("h1"), cell("h1b")) if h]
            record.update(title=cell("title")[:300], meta=cell("meta")[:400], h1=ones, h1s=len(ones), robots=cell("robots").lower(), tag=cell("tag").lower(), canonical=address(url, cell("canonical")), words=int(_number(cell("words"))), size=int(_number(cell("size"))), lang=cell("lang")[:20])
        record.update({name: int(_number(cell(name))) for name in ("depth", "inlinks") if cell(name)})
        out[url] = {k: v for k, v in record.items() if v not in ("", []) and (v or k in ("code", "depth", "inlinks", "words"))}
    if not out:
        raise ws.WorkspaceError("آدرسی از دامنهٔ همین پروژه در فایل نیست.")
    return list(out.values()), [name for name, n in at.items() if n >= 0], strange
