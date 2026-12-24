"""قاعده‌های ممیزی فنی: از دادهٔ یک خزش و سرچ کنسول، چه چیزی مشکل است و چقدر مهم است.

هر قاعده یک تابع است: ردیف‌های مشکل‌دار را برمی‌گرداند، [] یعنی سنجیده شد و سالم است، متن یعنی سنجیده نشد و چرا، و None یعنی به این
سایت مربوط نیست. دادهٔ لازم هر قاعده در needs نوشته می‌شود تا چیزی که خوانده نشده هیچ‌وقت «سالم» حساب نشود.
شدت از اثر بر صفحه‌های باارزش می‌آید، نه از تعداد هشدار. اینجا نه چیزی خوانده می‌شود و نه ذخیره؛ متن راه‌حل‌ها در remedies.py است.
مرزها تجربی‌اند، نه قانون گوگل؛ برای همین یک‌جا نوشته شده‌اند.
"""
from __future__ import annotations

import re
from array import array
from collections import Counter, defaultdict, deque
from datetime import date, timedelta
from statistics import median
from urllib.parse import parse_qsl, urlsplit

import clusters
import crawl
import followup
import keywords as kw
import normalize as nz
import review
from robots import Robots

LEVELS = ("critical", "high", "medium", "low")
MAX_ROWS = 1000              # ردیف ذخیره‌شده از هر یافته؛ تعداد کامل جدا می‌ماند
MAX_SOURCES = 25
TOP_SHARE = 0.8              # صفحه‌هایی که روی هم این سهم از کلیک را دارند «پرکلیک»اند
CRITICAL_SHARE, HIGH_SHARE, HIGH_CLICKS = 0.1, 0.01, 20  # سهم از کلیک کل سایت در ۹۰ روز
DEEP, THIN, FEW_KIND = 4, 80, 5
SLOW, VERY_SLOW = 1500, 3000  # هزارم ثانیه تا اولین پاسخ
GOOGLE_READS, HEAVY = 2_000_000, 1_000_000  # گوگل فقط ۲ مگابایت اول HTML را می‌خواند
ALIKE = 0.8                  # سهم مشترک اثر انگشت دو متن
STALE_MAP = 30               # روز از آخرین خواندن نقشهٔ سایت توسط گوگل
CAMPAIGN = re.compile(r"^(utm_|gclid|fbclid|gad_|_gl|srsltid|ref$|v$|ver$)", re.I)
KIND_NAMES = {"home": "صفحهٔ اصلی", "product": "محصول", "product_cat": "دستهٔ محصول", "product_tag": "برچسب محصول", "shop": "فروشگاه", "post": "نوشته", "page": "برگه", "category": "دستهٔ نوشته", "tag": "برچسب نوشته",
              "author": "صفحهٔ نویسنده", "date": "آرشیو تاریخ", "search": "نتیجهٔ جست‌وجو", "attachment": "پیوست", "blog": "بلاگ", "paged": "صفحه‌بندی (page/2)", "filter": "آدرس با پارامتر", "other": "صفحه‌های دیگر", "missing": "صفحه‌های دیگر"}
SEGMENTS = {"product": "product", "product-category": "product_cat", "product-tag": "product_tag", "category": "category", "tag": "tag", "author": "author", "blog": "blog", "shop": "shop"}
HREFLANG = re.compile(r"^(x-default|[a-z]{2,3}(-[a-z]{4})?(-([a-z]{2}|\d{3}))?)$")


def same(url: str) -> str:
    """کلید یک صفحه، بدون فرق www، http و / پایانی."""
    return review._same(url)


def path(url: str) -> str:
    return nz.display_url(re.sub(r"^https?://[^/]+", "", url)) or "/"


def _segment(url: str) -> str:
    """بخش اول آدرس، اگر صفحه زیر آن باشد: /product/tent/ مال product است و /about/ مال هیچ بخشی."""
    steps = path(url).strip("/").split("/")
    return steps[0] if len(steps) > 1 else ""


class Site:
    """یک خزش آمادهٔ پرسیدن. known: دادهٔ سرچ کنسول، نقشهٔ سایت و صفحه‌های هدف پروژه."""

    def __init__(self, project: dict, run: dict, store: crawl.Store, known: dict):
        self.project, self.run, self.known, self.store = project, run, known, store
        self.survey, self.home = run.get("survey") or {}, run["home"]
        self.robots = Robots((self.survey.get("robots") or {}).get("text", ""))
        self.pages, self.outs, self.navs, self.said, self.lines = {}, {}, {}, {}, {}
        for n, row in enumerate(store.rows()):
            if "said" in row:
                self.said[row["said"]] = row
            elif "url" not in row:
                self.navs[row["nav"]] = array("I", [k for k, _ in row["links"]])
            else:
                links = row.pop("links", None)
                self.outs[row["url"]] = array("I", [k for k, _ in links]) if links else array("I")
                self.pages[row["url"]], self.lines[row["url"]] = row, n
        self.crawled = run["source"] == "crawl"
        self.complete = self.crawled and not run.get("left") and not run.get("stopped") and run["status"] != "running"
        self.google, self.old, self.position = self._numbers("pages"), self._numbers("old"), {same(u): v[2] for u, v in known.get("pages", {}).items()}
        self.connected = bool(known.get("pages") or known.get("old"))
        self.total = sum(c for c, _ in self.google.values())
        self.mapped = {u: None for u in known.get("map", [])}
        self.map_keys = {same(u) for u in self.mapped}
        self.targets = {same(u) for u in known.get("targets", [])}
        self.top = self._top()
        self._count_links()
        self.depth = self._depths() if self.crawled else {u: p["depth"] for u, p in self.pages.items() if "depth" in p}
        self._kinds()
        self.via = {self.final(u)[0] if p.get("to") else p["canonical"] for u, p in self.pages.items() if (p.get("to") or p.get("canonical", u) != u) and any(self.into(u))}
        self._shut, self._open = {}, {}
        self._alive = [(u, p) for u, p in self.pages.items() if self.indexable(u) and self.plain(u)]

    def _numbers(self, name: str) -> dict[str, tuple[int, int]]:
        out: dict[str, list] = {}
        for url, (clicks, shown, *_) in self.known.get(name, {}).items():
            slot = out.setdefault(same(url), [0, 0])
            slot[0] += clicks
            slot[1] = max(slot[1], shown)
        return {k: tuple(v) for k, v in out.items()}

    def _top(self) -> set[str]:
        out, left = set(), self.total * TOP_SHARE
        for key, (clicks, _) in sorted(self.google.items(), key=lambda t: -t[1][0]):
            if left <= 0 or not clicks:
                break
            out.add(key)
            left -= clicks
        return out

    def _count_links(self) -> None:
        """چند صفحه به هر آدرس لینک داده‌اند، جدا از متن و از منو."""
        self.body, self.frame, self.used = Counter(), Counter(), Counter()
        for url, page in self.pages.items():
            self.body.update(self.outs[url])
            if "nav" in page:
                self.used[page["nav"]] += 1
        for nav, count in self.used.items():
            for n in self.navs.get(nav, ()):
                self.frame[n] += count

    def into(self, url: str) -> tuple[int, int]:
        n = self.store.ids.get(url)
        if self.crawled:
            return self.body[n], self.frame[n]
        return self.pages.get(url, {}).get("inlinks", 0), 0

    def _depths(self) -> dict[str, int]:
        """کمترین تعداد کلیک از صفحهٔ اصلی. ریدایرکت یک کلیک جدا حساب نمی‌شود."""
        urls, seen, opened = self.store.urls, {self.home: 0}, set()
        queue = deque([self.home])
        while queue:
            url = queue.popleft()
            page, depth = self.pages.get(url), seen[url]
            if not page:
                continue
            to = page.get("to")
            if to:
                if to not in seen:
                    seen[to] = depth
                    queue.appendleft(to)
                continue
            nexts = list(self.outs.get(url, ()))
            if page.get("nav") is not None and page["nav"] not in opened:
                opened.add(page["nav"])
                nexts += self.navs.get(page["nav"], ())
            for n in nexts:
                target = urls[n]
                if target not in seen:
                    seen[target] = depth + 1
                    queue.append(target)
        return seen

    def _kinds(self) -> None:
        """نوع هر بخش از سایت، از روی نوعی که صفحه‌های خوانده‌شدهٔ همان بخش در وردپرس دارند."""
        found = {}
        for url in [*self.pages, *self.mapped, *self.known.get("pages", {})]:
            found.setdefault(same(url), url)
        self.everything, votes, sizes = list(found.values()), defaultdict(Counter), Counter()
        for url in self.everything:
            sizes[_segment(url)] += 1
            if self.pages.get(url, {}).get("kind"):
                votes[_segment(url)][self.pages[url]["kind"]] += 1
        self.areas = {seg: SEGMENTS.get(seg) or (votes[seg].most_common(1)[0][0] if votes[seg] else f"/{seg}/" if n >= FEW_KIND else "") for seg, n in sizes.items() if seg}
        self.per_kind = Counter(self.kind(u) for u, p in self.pages.items() if self.html(p))

    def kind(self, url: str) -> str:
        if url == self.home:
            return "home"
        if crawl.PAGED.search(urlsplit(url).path):
            return "paged"
        return "filter" if urlsplit(url).query else self.pages.get(url, {}).get("kind") or self.areas.get(_segment(url)) or "other"

    def label(self, kind: str) -> str:
        return KIND_NAMES.get(kind) or kind.removeprefix("type:")

    # ---------- پرسش‌های ساده دربارهٔ یک صفحه ----------

    def clicks(self, url: str) -> int:
        return self.google.get(same(url), (0, 0))[0]

    def shown(self, url: str) -> int:
        return self.google.get(same(url), (0, 0))[1]

    def before(self, url: str) -> int:
        """کلیک در ۱۶ ماه."""
        return max(self.old.get(same(url), (0, 0))[0], self.clicks(url))

    def matters(self, url: str) -> bool:
        return url == self.home or same(url) in self.top or same(url) in self.targets

    def known_to_google(self, url: str) -> bool:
        return self.shown(url) > 0 or self.clicks(url) > 0

    def lost(self, url: str) -> bool:
        """قبلاً کلیک داشته و در ۹۰ روز اخیر حتی یک نمایش هم نگرفته است."""
        return self.before(url) >= 10 and not self.known_to_google(url)

    def seen(self) -> int:
        """صفحه‌هایی که در ۹۰ روز در گوگل دیده شده‌اند."""
        return sum(self.plain(u) and self.known_to_google(u) for u in self.everything)

    @staticmethod
    def html(page: dict) -> bool:
        return page["code"] == 200 and "file" not in page and not page.get("error")

    @staticmethod
    def hidden(page: dict) -> bool:
        return bool(re.search(r"\b(noindex|none)\b", f"{page.get('robots', '')} {page.get('tag', '')}"))

    def closed(self, url: str) -> str:
        if url not in self._shut:
            self._shut[url] = self.robots.closes(url) if self.crawled else self.pages.get(url, {}).get("closed", "")
        return self._shut[url]

    def away(self, page: dict) -> str:
        """canonical به صفحهٔ دیگر؛ فرق http، www یا / پایانی اینجا حساب نیست."""
        to = page.get("canonical", "")
        return to if to and same(to) != same(page["url"]) else ""

    def indexable(self, url: str) -> bool:
        if url not in self._open:
            page = self.pages.get(url)
            self._open[url] = bool(page and self.html(page) and not self.hidden(page) and not self.away(page) and not self.closed(url))
        return self._open[url]

    def plain(self, url: str) -> bool:
        """نه صفحه‌بندی و نه آدرس پارامتردار."""
        return self.kind(url) not in ("paged", "filter")

    def alive(self) -> list[tuple[str, dict]]:
        """صفحه‌هایی که می‌توانند در گوگل باشند."""
        return self._alive

    def final(self, url: str) -> tuple[str, list[str], bool]:
        """(مقصد نهایی ریدایرکت، مسیر، حلقه است؟)."""
        trail = [url]
        while self.pages.get(trail[-1], {}).get("to"):
            to = self.pages[trail[-1]]["to"]
            if to in trail:
                return to, [*trail, to], True
            trail.append(to)
        return trail[-1], trail, False


# ---------- شدت ----------

def weigh(site: Site, rows: list[dict], base: str) -> str:
    """صفحهٔ اصلی یا سهم بزرگی از کلیک سایت، بحرانی است؛ کلیک کمتر یا صفحهٔ هدف، مهم. کمتر از base نمی‌شود."""
    clicks = sum(site.clicks(u) for u in {r["url"] for r in rows})
    share = clicks / site.total if site.total else 0
    level = "critical" if any(r["url"] == site.home for r in rows) or share >= CRITICAL_SHARE and clicks >= HIGH_CLICKS else "high" if share >= HIGH_SHARE or clicks >= HIGH_CLICKS or any(site.matters(r["url"]) for r in rows) else base
    return min(level, base, key=LEVELS.index)


def part(rows: list, total: int, share: float, up: str, base: str) -> str:
    return up if total and len(rows) / total >= share else base


# ---------- قاعده‌ها ----------

RULES: dict[str, tuple] = {}
NO_CRAWL = "سایت از این سرور خوانده نشده است"
NO_GSC = "سرچ کنسول وصل نیست یا داده‌ای نداد"
NEEDS = {
    "pages": (lambda s: bool(s.pages), "هیچ صفحه‌ای خوانده نشده است"),
    "crawl": (lambda s: s.crawled and bool(s.pages), NO_CRAWL),
    "all": (lambda s: s.complete, "همهٔ سایت خوانده نشده است"),
    "survey": (lambda s: "robots" in s.survey, NO_CRAWL),
    "console": (lambda s: s.connected, NO_GSC),
    "map": (lambda s: bool(s.mapped), "نقشهٔ سایت خوانده نشد"),
    "said": (lambda s: bool(s.said), "وضعیت ایندکس از گوگل پرسیده نشده است"),
}


def rule(name: str, base: str = "medium", needs: str = "pages", whole: bool = False):
    """تابع قاعده ردیف‌ها را می‌دهد؛ یا (ردیف‌ها، شدت) وقتی شدت قاعدهٔ خودش را دارد.

    needs نام‌هایی از NEEDS یا ستون‌های لازم در خروجی Screaming Frog است. whole یعنی دربارهٔ کل سایت است و کلیک یک صفحه معنی ندارد.
    """
    def register(check):
        RULES[name] = (check, base, needs.split(), whole)
        return check
    return register


def _lacks(site: Site, needs: list[str]) -> str:
    for need in needs:
        ready, why = NEEDS.get(need) or (lambda s, need=need: s.crawled or need in s.run.get("columns", []), "ستونش در فایل نبود")
        if not ready(site):
            return why
    return ""


def _pages(site: Site, test) -> list[dict]:
    return [{"url": u, "note": note} for u, p in site.pages.items() for note in [test(u, p)] if note]


@rule("closed_site", "critical", "survey", True)
def closed_site(site):
    rule_ = site.robots.closes(site.home)
    return [{"url": site.home, "note": rule_}] if rule_ else []


@rule("robots_file", "high", "survey", True)
def robots_file(site):
    seen = site.survey["robots"]
    home = {"url": crawl.address(site.home, "/robots.txt")}
    if seen["code"] >= 500 or not seen["code"]:
        return [{**home, "note": f"کد {seen['code']}" if seen["code"] else "پاسخ نداد"}], "high"
    return ([{**home, "note": "به‌جای فایل متنی، یک صفحهٔ HTML می‌آید"}], "low") if seen["html"] else []


@rule("assets", "medium", "survey", True)
def assets(site):
    return [{"url": u, "note": said} for u, said in site.survey["assets"]]


@rule("certificate", "high", "survey", True)
def certificate(site):
    bad = _pages(site, lambda u, p: p.get("error") == "certificate" and "گواهی HTTPS نامعتبر")
    bad += [{"url": v["url"], "note": "گواهی HTTPS این نسخه معتبر نیست"} for v in site.survey.get("variants", []) if v["error"] == "certificate"]
    return bad


@rule("versions", "high", "survey", True)
def versions(site):
    """http، https، www و بدون www باید همه با یک ۳۰۱ به یک آدرس برسند."""
    if not site.survey.get("variants"):
        return None
    home, open_, slow = urlsplit(site.survey["home"]), [], []
    for v in site.survey["variants"]:
        final = urlsplit(v["final"])
        if v["code"] == 200 and (final.scheme, final.netloc) != (home.scheme, home.netloc):
            open_.append({"url": v["url"], "note": "جدا باز می‌شود و به نسخهٔ اصلی نمی‌رود"})
        elif v["code"] == 200 and any(code in (302, 303, 307) for code in v["hops"]):
            slow.append({"url": v["url"], "note": f"با ریدایرکت موقت ({v['hops'][0]}) به نسخهٔ اصلی می‌رود"})
        elif v["code"] == 200 and len(v["hops"]) > 1:
            slow.append({"url": v["url"], "note": f"با {len(v['hops'])} ریدایرکت پشت هم به نسخهٔ اصلی می‌رسد"})
    seen = [{"url": u, "note": f"{v[1]} نمایش در گوگل با این نسخه از آدرس"} for u, v in site.known.get("pages", {}).items() if (urlsplit(u).scheme, urlsplit(u).netloc) != (home.scheme, home.netloc) and v[1] >= 10 and crawl.bare(u) == crawl.bare(site.home)]
    return (open_ + seen + slow, "high") if open_ else (seen + slow, "low")


@rule("slashes", "medium", "survey", True)
def slashes(site):
    if "slash" not in site.survey:
        return "صفحه‌ای برای امتحان پیدا نشد"
    return [{"url": s["other"], "note": f"مثل {path(s['url'])} باز می‌شود و canonical آن را یکی نمی‌کند"} for s in site.survey["slash"] if not s["canonical"] or s["canonical"] == s["other"]]


@rule("fake_page", "medium", "survey", True)
def fake_page(site):
    """آدرسی که وجود ندارد باید ۴۰۴ بدهد."""
    fake = site.survey["fake"]
    if fake["code"] in (404, 410):
        return []
    said = "به صفحهٔ اصلی می‌رود" if fake["home"] else f"کد {fake['code']} می‌دهد" if fake["code"] else "پاسخ نمی‌دهد"
    return [{"url": site.home, "note": f"آدرس ساختگی {said}، نه ۴۰۴"}], "high" if fake["code"] == 200 and not fake["home"] else "medium"


@rule("server", "high")
def server(site):
    rows = _pages(site, lambda u, p: p["code"] >= 500 and f"کد {p['code']}")
    return rows, "critical" if len(rows) >= 0.1 * len(site.pages) and len(rows) >= 3 else weigh(site, rows, "high" if len(rows) > 2 else "medium")


@rule("unanswered", "medium")
def unanswered(site):
    names = {"timeout": "تا ۲۰ ثانیه پاسخ نداد", "closed": "اتصال قطع شد", "encoding": "پاسخ خوانده نشد"}
    rows = _pages(site, lambda u, p: not p["code"] and "closed" not in p and p.get("error") != "certificate" and names.get(p.get("error"), "باز نشد"))
    return rows, weigh(site, rows, "medium")


@rule("gone_traffic", "medium", "console")
def gone_traffic(site):
    """آدرسی که در گوگل سابقه دارد ولی دیگر نیست؛ کلیک و اعتبارش از دست می‌رود."""
    if not site.pages:
        rows = [{"url": u, "note": "گوگل: پیدا نشد"} for u, s in site.said.items() if s["state"] == "missing"]
        for r in rows:
            r.update(past=site.before(r["url"]))
        return (rows, weigh(site, rows, "medium")) if rows else "فقط وضعیت چند صفحه از گوگل پرسیده شد"
    rows = [r for r in _pages(site, lambda u, p: p["code"] in (404, 410) and (site.before(u) or site.known_to_google(u)) and f"کد {p['code']}") if crawl.bare(r["url"]) == crawl.bare(site.home)]
    near = _nearest(site, [r["url"] for r in rows])
    for r in rows:
        r.update(past=site.before(r["url"]), to=near.get(r["url"], ""))
    return rows, weigh(site, rows, "high" if sum(r["past"] for r in rows) >= 50 else "medium")


@rule("gone_linked", "medium", "pages inlinks")
def gone_linked(site):
    rows = []
    for u, p in site.pages.items():
        body, frame = site.into(u)
        if p["code"] in (404, 410) and "file" not in p and (body or frame):
            rows.append({"url": u, "note": f"کد {p['code']}", "in": [body, frame]})
    wide = any(r["in"][1] >= max(5, 0.3 * len(site.pages)) for r in rows)
    return rows, "high" if wide or any(r["in"][0] >= 20 for r in rows) else part(rows, len(site.pages), 0.02, "high", "medium")


@rule("moved_lost", "high", "pages to")
def moved_lost(site):
    """ریدایرکتی که به صفحهٔ خراب یا حلقه می‌رسد."""
    rows = []
    for u, p in site.pages.items():
        if p.get("to"):
            last, trail, loop = site.final(u)
            code = site.pages.get(last, {}).get("code")
            if loop or code in (404, 410) or code is not None and code >= 500:
                rows.append({"url": u, "note": ("حلقه: " if loop else f"مقصد کد {code} می‌دهد: ") + " ← ".join(path(t) for t in trail[1:5]), "in": list(site.into(u))})
    return rows, weigh(site, rows, "high")


@rule("chains", "low", "pages to")
def chains(site):
    rows = []
    for u, p in site.pages.items():
        if p.get("to"):
            last, trail, loop = site.final(u)
            if not loop and len(trail) > 2 and site.pages.get(last, {}).get("code") == 200:
                rows.append({"url": u, "note": f"{len(trail) - 1} ریدایرکت: " + " ← ".join(path(t) for t in trail[1:5]), "to": last, "in": list(site.into(u))})
    return rows, "medium" if any(site.known_to_google(r["url"]) or r["in"][1] for r in rows) else "low"


@rule("moved_linked", "low", "pages to inlinks")
def moved_linked(site):
    rows = []
    for u, p in site.pages.items():
        body, frame = site.into(u)
        last, _, loop = site.final(u) if p.get("to") else ("", [], True)
        if not loop and (body or frame) and crawl.bare(last) == crawl.bare(site.home) and site.pages.get(last, {}).get("code", 200) == 200:
            rows.append({"url": u, "note": f"کد {p['code']}", "to": last, "in": [body, frame]})
    return rows, "medium" if any(r["in"][1] >= max(5, 0.3 * len(site.pages)) for r in rows) else "low"


@rule("temporary", "low", "pages to")
def temporary(site):
    rows = _pages(site, lambda u, p: p["code"] in (302, 303, 307) and site.plain(u) and crawl.bare(p.get("to", "")) == crawl.bare(site.home) and (site.known_to_google(u) or site.before(u) or any(site.into(u)) or same(u) in site.map_keys) and f"کد {p['code']}")
    for r in rows:
        r["to"] = site.pages[r["url"]]["to"]
    return rows, "medium" if any(site.known_to_google(r["url"]) for r in rows) else "low"


@rule("noindex", "medium", "pages robots")
def noindex(site):
    """noindex روی صفحه‌ای که گوگل نشانش می‌دهد یا هدف پروژه است. noindex بقیهٔ صفحه‌ها شاید عمدی باشد."""
    rows = _pages(site, lambda u, p: site.html(p) and site.hidden(p) and (site.known_to_google(u) or site.before(u) >= 10 or same(u) in site.targets or u == site.home) and (f"meta robots: {p['robots']}" if re.search("noindex|none", p.get("robots", "")) else f"هدر X-Robots-Tag: {p.get('tag', '')}"))
    return rows, weigh(site, rows, "medium")


@rule("robots_pages", "medium")
def robots_pages(site):
    if site.robots.closes(site.home):
        return "کل سایت بسته است؛ اول همان را درست کنید"
    rows = [{"url": u, "note": said} for u in site.everything for said in [site.closed(u)] if said and (site.known_to_google(u) or same(u) in site.map_keys or same(u) in site.targets)]
    return rows, weigh(site, rows, "medium")


@rule("canonical_away", "medium", "pages canonical")
def canonical_away(site):
    rows = []
    for u, p in site.pages.items():
        to = site.away(p) if site.html(p) else ""
        if to and site.plain(u) and (site.known_to_google(u) or same(u) in site.map_keys or same(u) in site.targets or u == site.home):
            rows.append({"url": u, "note": "canonical به صفحهٔ دیگر", "to": to})
    return rows, weigh(site, rows, "medium")


@rule("canonical_lost", "medium", "pages canonical")
def canonical_lost(site):
    rows = []
    for u, p in site.pages.items():
        to = p.get("canonical", "") if site.html(p) else ""
        goal = site.pages.get(to) if to and to != u else None
        why = "" if not goal else "ریدایرکت می‌شود" if goal.get("to") else f"کد {goal['code']} می‌دهد" if goal["code"] != 200 else "noindex دارد" if site.hidden(goal) else "خودش به صفحهٔ دیگری canonical دارد" if site.away(goal) else ""
        if why:
            rows.append({"url": u, "note": f"مقصد canonical {why}", "to": to})
    return rows, weigh(site, rows, "medium") if any(not site.pages[r["to"]].get("to") for r in rows) else "low"


@rule("canonical_none", "low", "pages canonical")
def canonical_none(site):
    rows = _pages(site, lambda u, p: site.indexable(u) and not p.get("canonical") and "canonical ندارد")
    return rows, "medium" if len(rows) >= 0.3 * max(len(site.pages), 1) and site.run.get("filters") else "low"


@rule("canonicals", "medium", "crawl")
def canonicals(site):
    return _pages(site, lambda u, p: p.get("canonicals", 0) > 1 and f"{p['canonicals']} canonical مختلف")


@rule("paged_canonical", "low", "pages canonical")
def paged_canonical(site):
    rows = []
    for u, p in site.pages.items():
        if site.kind(u) == "paged" and site.html(p) and p.get("canonical") and same(p["canonical"]) == same(crawl.PAGED.sub("/", u)):
            rows.append({"url": u, "note": "canonical به صفحهٔ اول فهرست", "to": p["canonical"]})
    return rows, "medium" if len(rows) >= 10 else "low"


@rule("map_none", "medium", "survey", True)
def map_none(site):
    maps = site.survey["maps"]
    if maps["files"] or site.survey.get("console"):
        return []
    return [{"url": site.home, "note": "در robots.txt و آدرس‌های معمول پیدا نشد"}]


@rule("map_files", "medium", "survey", True)
def map_files(site):
    maps = site.survey["maps"]
    names = {"blocked": "سایت اجازه نداد", "missing": "باز نمی‌شود", "empty": "خالی است", "not xml": "به‌جای XML چیز دیگری می‌آید"}
    return [{"url": f["url"], "note": f"{names[f['bad']]} (کد {f['code']})"} for f in maps["files"] if f["bad"]]


@rule("map_bad", "medium", "pages map")
def map_bad(site):
    """نقشهٔ سایت فقط باید صفحهٔ سالم، اصلی و قابل ایندکس داشته باشد."""
    def why(u):
        p = site.pages.get(u)
        return "" if not p else f"کد {p['code']}" if p["code"] in (404, 410) or p["code"] >= 500 else "ریدایرکت می‌شود" if p.get("to") else "noindex دارد" if site.html(p) and site.hidden(p) else "canonical به صفحهٔ دیگر" if site.html(p) and site.away(p) else "در robots.txt بسته است" if site.closed(u) else ""
    rows = [{"url": u, "note": said} for u in site.mapped for said in [why(u)] if said]
    return rows, part(rows, len(site.mapped), 0.1, "medium", "low")


@rule("map_missing", "low", "pages map console")
def map_missing(site):
    if not site.survey.get("maps", {}).get("full", True):
        return "نقشهٔ سایت کامل خوانده نشد"
    rows = [{"url": u, "note": "قابل ایندکس است ولی در نقشهٔ سایت نیست"} for u, _ in site.alive() if same(u) not in site.map_keys and site.known_to_google(u)]
    return rows, "medium" if any(site.matters(r["url"]) for r in rows) else "low"


@rule("map_google", "medium", "", True)
def map_google(site):
    console = site.survey.get("console")
    if console is None:
        return NO_GSC
    if not console:
        return [{"url": site.home, "note": "هیچ نقشه‌ای در سرچ کنسول ثبت نشده است"}], "low"
    today, rows = date.fromisoformat(site.run["started"][:10]), []
    for m in console:
        read = m.get("last_downloaded", "")[:10]
        why = [f"{m['errors']} خطا"] if m.get("errors") else []
        why += [f"{m['warnings']} هشدار"] if m.get("warnings") else []
        why += ["گوگل هنوز آن را نخوانده است"] if not read else [f"آخرین خواندن گوگل {{{read}}}"] if (today - date.fromisoformat(read)).days > STALE_MAP else []
        if why:
            rows.append({"url": m["path"], "note": "، ".join(why)})
    return rows, "medium" if any(m.get("errors") for m in console) else "low"


@rule("orphans", "medium", "crawl all")
def orphans(site):
    """صفحه‌ای که هیچ صفحهٔ دیگری، حتی با یک ریدایرکت، به آن لینک نداده است."""
    rows = [{"url": u, "note": "در نقشهٔ سایت هست" if same(u) in site.map_keys else "گوگل آن را می‌شناسد"} for u, _ in site.alive() if u != site.home and not any(site.into(u)) and u not in site.via]
    return rows, weigh(site, rows, "medium")


@rule("deep", "low", "pages depth")
def deep(site):
    if site.crawled and not site.complete:
        return NEEDS["all"][1]
    rows = [{"url": u, "note": f"{site.depth[u]} کلیک تا صفحهٔ اصلی"} for u, _ in site.alive() if site.depth.get(u, 0) >= DEEP and (site.matters(u) or site.depth[u] > DEEP)]
    return rows, "medium" if any(site.matters(r["url"]) for r in rows) else "low"


@rule("filters", "low", "")
def filters(site):
    """آدرس‌های فیلتر و مرتب‌سازی که گوگل می‌تواند ایندکس کند."""
    if not site.pages and not site.connected:
        return NO_GSC
    names = lambda u: [k for k, _ in parse_qsl(urlsplit(u).query, keep_blank_values=True) if not CAMPAIGN.search(k)]
    seen = [u for u in site.known.get("pages", {}) if names(u) and site.shown(u)]
    rows = [{"url": u, "note": f"{site.shown(u)} نمایش در گوگل"} for u in seen] + [{"url": u, "note": "قابل ایندکس است"} for u, p in site.pages.items() if site.kind(u) == "filter" and names(u) and site.indexable(u) and u not in seen]
    many = sum(n for _, n in site.run.get("filters", []))
    return rows, "medium" if len(seen) >= 10 or many >= 200 and rows else "low"


@rule("shell", "high", "crawl")
def shell(site):
    rows = _pages(site, lambda u, p: p.get("shell") and "HTML اولیه تقریباً خالی است")
    return rows, weigh(site, rows, "high")


@rule("thin", "low", "pages words")
def thin(site):
    alive = site.alive()
    rows = [{"url": u, "note": f"{p.get('words', 0)} واژه"} for u, p in alive if p.get("words", 0) < THIN and not p.get("shell") and not site.clicks(u) and u != site.home and ("words" in p or site.crawled)]
    return rows, part(rows, len(alive), 0.15, "medium", "low")


@rule("text_same", "medium", "crawl")
def text_same(site):
    """متن اصلی چند صفحه تقریباً یکی است."""
    marks, homes = {u: set(p["sketch"]) for u, p in site.alive() if p.get("sketch")}, defaultdict(list)
    for u, mark in marks.items():
        for bit in mark:
            homes[bit].append(u)
    group, rows = {}, []
    for u, mark in marks.items():
        if u in group:
            continue
        shared = Counter(v for bit in mark if len(homes[bit]) <= 200 for v in homes[bit] if v != u and v not in group)
        close = [v for v, n in shared.items() if n >= ALIKE * max(len(mark), len(marks[v]))]
        for v in [u, *close] if close else []:
            group[v] = u
    sizes = Counter(group.values())
    for u, head in sorted(group.items(), key=lambda t: (-sizes[t[1]], t[1], t[0] != t[1])):
        rows.append({"url": u, "note": f"{site.pages[u].get('words', 0)} واژه", "group": f"متن مشابه {path(head)}"})
    return rows, "medium" if len(rows) >= 10 or any(site.clicks(r["url"]) for r in rows) else "low"


def _shared(site: Site, field: str, least: int = 2) -> list[dict]:
    homes = defaultdict(list)
    for u, p in site.alive():
        value = p.get(field)
        value = value[0] if isinstance(value, list) and value else value
        if value:
            homes[nz.query_key(str(value))].append((u, str(value)))
    return [{"url": u, "note": "", "group": twins[0][1]} for twins in sorted(homes.values(), key=len, reverse=True) if len(twins) >= least for u, _ in twins]


@rule("title_none", "medium", "pages title")
def title_none(site):
    rows = [{"url": u, "note": "Title ندارد"} for u, p in site.alive() if not p.get("title")]
    return rows, weigh(site, rows, "medium")


@rule("title_same", "medium", "pages title")
def title_same(site):
    rows = _shared(site, "title")
    return rows, part(rows, len(site.alive()), 0.05, "medium", "low")


@rule("meta_none", "low", "pages meta")
def meta_none(site):
    return [{"url": u, "note": "Meta Description ندارد"} for u, p in site.alive() if not p.get("meta")]


@rule("meta_same", "low", "pages meta")
def meta_same(site):
    return _shared(site, "meta")


@rule("h1_none", "low", "pages h1")
def h1_none(site):
    return [{"url": u, "note": "H1 ندارد"} for u, p in site.alive() if not p.get("h1s")]


@rule("h1_same", "low", "pages h1")
def h1_same(site):
    """یک H1 در صفحه‌های زیاد معمولاً لوگو یا نام سایت است."""
    rows, alive = _shared(site, "h1", 3), site.alive()
    return rows, part(rows, len(alive), 0.3, "medium", "low")


@rule("h1_many", "low", "pages h1b")
def h1_many(site):
    return [{"url": u, "note": f"{p['h1s']} تگ H1"} for u, p in site.alive() if p.get("h1s", 0) > 1]


@rule("schema_bad", "medium", "crawl")
def schema_bad(site):
    return [{"url": u, "note": "یک بلوک JSON-LD خوانده نمی‌شود"} for u, p in site.alive() if "نامعتبر" in p.get("schema", [])]


@rule("schema_none", "low", "crawl")
def schema_none(site):
    rows = [{"url": u, "note": "Product ندارد" if site.kind(u) == "product" else "هیچ JSON-LD ندارد"} for u, p in site.alive() if not p.get("schema") or site.kind(u) == "product" and not {"Product", "ProductGroup"} & set(p["schema"])]
    return rows, "medium" if sum(site.kind(r["url"]) == "product" for r in rows) >= 5 else "low"


@rule("hreflang", "medium", "crawl")
def hreflang(site):
    rows, tagged = [], {u: p["hreflang"] for u, p in site.pages.items() if p.get("hreflang") and site.html(p)}
    if not tagged:
        return None  # سایت نسخهٔ زبانی ندارد
    for u, versions_ in tagged.items():
        wrong = [code for code, _ in versions_ if not HREFLANG.match(code)]
        dead = [to for _, to in versions_ if to in site.pages and site.pages[to]["code"] != 200]
        one_way = [to for _, to in versions_ if to != u and to in tagged and u not in [t for _, t in tagged[to]]]
        why = [f"کد نادرست: {'، '.join(wrong[:3])}"] if wrong else []
        why += [f"نسخهٔ {path(dead[0])} کد {site.pages[dead[0]]['code']} می‌دهد"] if dead else []
        why += [f"{path(one_way[0])} به این صفحه برنمی‌گردد"] if one_way else []
        why += ["به خودش اشاره نمی‌کند"] if u not in [to for _, to in versions_] else []
        if why:
            rows.append({"url": u, "note": "، ".join(why)})
    return rows


@rule("insecure", "low", "crawl")
def insecure(site):
    return _pages(site, lambda u, p: u.startswith("https:") and p.get("insecure") and f"{p['insecure']} فایل با آدرس http")


@rule("alts", "low", "crawl")
def alts(site):
    alive = site.alive()
    images, empty = sum(p.get("images", 0) for _, p in alive), sum(p.get("no_alt", 0) for _, p in alive)
    if images < 20 or empty < 0.3 * images:
        return []
    return sorted(({"url": u, "note": f"{p['no_alt']} از {p['images']} تصویر"} for u, p in alive if p.get("no_alt", 0) >= 2), key=lambda r: -site.pages[r["url"]]["no_alt"])


@rule("slow", "low", "pages time")
def slow(site):
    """زمان تا اولین پاسخ از سرور ابزار، نه سرعت صفحه برای کاربر."""
    times = {u: p["ms"] for u, p in site.pages.items() if site.html(p) and p.get("ms")}
    if len(times) < 5:
        return []
    middle = median(times.values())
    rows = [{"url": u, "note": f"{ms / 1000:.1f} ثانیه"} for u, ms in sorted(times.items(), key=lambda t: -t[1]) if ms >= VERY_SLOW]
    if middle >= SLOW:
        return [{"url": site.home, "note": f"میانهٔ همهٔ صفحه‌ها {middle / 1000:.1f} ثانیه"}, *(r for r in rows if r["url"] != site.home)], "high" if middle >= VERY_SLOW else "medium"
    return rows, part(rows, len(times), 0.1, "medium", "low")


@rule("heavy", "low", "pages size")
def heavy(site):
    rows = _pages(site, lambda u, p: p.get("size", 0) >= HEAVY and f"HTML {p['size'] / 1_000_000:.1f} مگابایت")
    return rows, "high" if any(site.pages[r["url"]]["size"] >= GOOGLE_READS for r in rows) else "low"


@rule("files", "low")
def files(site):
    """فایل و تصویری که باز نمی‌شود؛ فقط در خروجی Screaming Frog هست."""
    if site.crawled:
        return "تصویرها و فایل‌ها باز نمی‌شوند تا به سایت فشار نیاید"
    rows = _pages(site, lambda u, p: "file" in p and (p["code"] >= 400 or not p["code"] and "closed" not in p) and f"{p['file']}، کد {p['code']}")
    return rows, "medium" if len(rows) >= 20 else "low"


@rule("vanished", "medium", "console")
def vanished(site):
    """قبلاً کلیک می‌گرفت، حالا سالم است ولی در ۹۰ روز اخیر در گوگل دیده نشده.

    بیشتر آدرس‌هایی که از نتایج می‌افتند فقط ریدایرکت یا حذف شده‌اند؛ وقتی سایت باز نشده باشد، فقط صفحه‌ای می‌آید که گوگل چیز دیگری دربارهٔ آن گفته است.
    """
    if not site.pages and not site.said:
        return NEEDS["said"][1]
    pool = [u for u, _ in site.alive()] if site.pages else [u for u, s in site.said.items() if site.plain(u) and s["state"] not in ("missing", "redirect")]
    forgot = "گوگل دیگر این آدرس را نمی‌شناسد" + ("" if site.pages else "؛ ببینید صفحه هنوز هست یا نه")
    rows = [{"url": u, "note": forgot if site.said.get(u, {}).get("state") == "unknown" else _google_says(site, u) or "در ۹۰ روز اخیر نمایش نداشته", "past": site.before(u)} for u in pool if site.lost(u)]
    return rows, "high" if sum(r["past"] for r in rows) >= 100 else "medium"


@rule("google_out", "medium", "said")
def google_out(site):
    """صفحه‌ای که قبلاً کلیک داشته، با همین وضعیت در vanished می‌آید."""
    rows = [{"url": u, "note": _google_says(site, u)} for u, s in site.said.items() if s["state"] not in ("indexed", "duplicate", "canonical", "other", "redirect", "missing") and not site.lost(u)]
    return rows, weigh(site, rows, "medium")


@rule("google_canonical", "medium", "said")
def google_canonical(site):
    rows = [{"url": u, "note": "گوگل صفحهٔ دیگری را اصلی می‌داند", "to": s.get("canonical", "")} for u, s in site.said.items() if s.get("canonical") and s["state"] != "redirect"]
    return rows, weigh(site, rows, "medium")


@rule("unseen", "low", "console")
def unseen(site):
    """صفحه‌های نقشهٔ سایت که در ۹۰ روز حتی یک نمایش هم نداشته‌اند."""
    if not site.mapped:
        sent = max(((m["submitted"], m["path"]) for m in site.survey.get("console") or []), default=(0, ""))
        seen = site.seen()
        if not sent[0]:
            return NEEDS["map"][1]
        return ([{"url": sent[1], "note": f"{sent[0]} آدرس در نقشه، {seen} صفحه با نمایش در ۹۰ روز"}] if sent[0] - seen >= 20 else []), "medium" if seen < 0.6 * sent[0] else "low"
    pool = [u for u in site.mapped if site.plain(u) and (u not in site.pages or site.indexable(u))]
    rows = [{"url": u, "note": f"{site.pages[u].get('words', 0)} واژه" if u in site.pages else ""} for u in pool if not site.known_to_google(u)]
    if len(rows) < 20:
        return []
    return rows, part(rows, len(pool), 0.4, "medium", "low")


def _google_says(site: Site, url: str) -> str:
    said = site.said.get(url)
    return "" if not said or said["state"] == "indexed" else f"گوگل: {followup.INDEX.get(said['state'], said.get('coverage', ''))}"


def _nearest(site: Site, dead: list[str]) -> dict[str, str]:
    """نزدیک‌ترین صفحهٔ سالم به یک آدرس ازبین‌رفته، از روی واژه‌های آدرس، Title و H1. حدس است و کاربر باید ببیندش."""
    homes, words = defaultdict(set), {}
    name = lambda url: clusters.words(re.sub(r"[-_/]+", " ", nz.display_url(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1])))
    for u, p in site.alive():
        if u != site.home:
            words[u] = name(u) | clusters.words(" ".join(p.get("h1", [])[:1]))
            for w in words[u]:
                homes[w].add(u)
    out = {}
    for url in dead:
        mine = name(url)
        near = {u for w in mine if len(homes[w]) <= 300 for u in homes[w]}
        best = max(near, key=lambda u: (len(mine & words[u]) / len(mine | words[u]), site.clicks(u)), default="")
        if best and len(mine & words[best]) / len(mine) >= 0.6:
            out[url] = best
    return out


# ---------- کنار هم گذاشتن ----------

def examine(site: Site, skipped: dict[str, list[str]] | None = None, cleared: dict[str, int] | None = None) -> dict:
    """همهٔ قاعده‌ها روی یک خزش. skipped: آدرس‌هایی که کاربر گفته در این قاعده عمدی‌اند؛ cleared: صفحه‌ای که پیش از این خط خوانده شده رفع‌شده است."""
    found, healthy, unchecked = [], [], []
    for name, (check, base, needs, whole) in RULES.items():
        answer = _lacks(site, needs) or check(site)
        if answer is None:
            continue
        if isinstance(answer, str):
            unchecked.append([name, answer])
            continue
        rows, level = answer if isinstance(answer, tuple) else (answer, base)
        waived, line = set((skipped or {}).get(name, [])), (cleared or {}).get(name, 0)
        rows = [r for r in rows if site.lines.get(r["url"], line) >= line]
        if not rows:
            healthy.append(name)
            continue
        for r in rows:
            r.update(clicks=0 if whole else site.clicks(r["url"]), impressions=0 if whole else site.shown(r["url"]))
        if not whole and "group" not in rows[0] and name not in ("alts", "slow"):
            rows.sort(key=lambda r: (-r["clicks"], -r.get("past", 0), -sum(r.get("in", [0])), -r["impressions"]))
        rows, aside = [r for r in rows if same(r["url"]) not in waived], [r for r in rows if same(r["url"]) in waived]
        kinds = Counter(site.kind(r["url"]) for r in rows)
        found.append({"id": name, "level": level, "site": whole, "count": len(rows), "clicks": sum({same(r["url"]): r["clicks"] for r in rows}.values()), "past": sum(r.get("past", 0) for r in rows), "rows": rows[:MAX_ROWS], "aside": aside[:MAX_ROWS],
                      "kinds": [[site.label(k), n, site.per_kind[k]] for k, n in kinds.most_common(4)], "whole": next((site.label(k) for k, n in kinds.most_common(2) if n >= FEW_KIND and n >= 0.8 * site.per_kind[k] and k != "other"), "")})
    _evidence(site, found)
    found.sort(key=lambda f: (LEVELS.index(f["level"]), -f["clicks"], -f["past"], -f["count"]))
    return {"found": found, "healthy": healthy, "unchecked": unchecked}


def _evidence(site: Site, found: list[dict]) -> None:
    """لینک خراب بدون دانستن صفحهٔ مبدأ به کار برنامه‌نویس نمی‌آید."""
    wanted = {site.store.ids[r["url"]]: [] for f in found for r in f["rows"] if "in" in r and r["url"] in site.store.ids}
    frame: dict[int, str] = {}
    if not wanted or not site.crawled:
        return
    for n, row in enumerate(site.store.rows()):
        if "url" in row and "said" not in row and site.lines.get(row["url"]) == n or "nav" in row and "url" not in row:
            for k, label in row.get("links", []):
                if k in wanted and "url" in row:
                    wanted[k].append([row["url"], label])
                elif k in wanted:
                    frame.setdefault(k, label)
    for f in found:
        for r in f["rows"]:
            k = site.store.ids.get(r["url"])
            if "in" in r and k in wanted:
                r["from"] = sorted(wanted[k], key=lambda s: -site.clicks(s[0]))[:MAX_SOURCES]
                if k in frame:
                    r["frame"] = frame[k]


def sections(site: Site) -> list[dict]:
    """هر بخش سایت چه می‌دهد: چند صفحه دارد، چندتا قابل ایندکس است و چندتا واقعاً در گوگل دیده می‌شود."""
    out = {}
    for url in site.everything:
        page = site.pages.get(url)
        if page and (page["code"] != 200 or "file" in page) and not site.known_to_google(url):
            continue
        row = out.setdefault(site.kind(url), {"pages": 0, "mapped": 0, "read": 0, "indexable": 0, "seen": 0, "clicks": 0, "words": []})
        row["pages"] += 1
        row["mapped"] += url in site.mapped
        row["seen"] += site.known_to_google(url)
        row["clicks"] += site.clicks(url)
        if page and site.html(page):
            row["read"] += 1
            row["indexable"] += site.indexable(url)
            row["words"].append(page.get("words", 0))
    return sorted(({"kind": k, "label": site.label(k), **{**r, "words": int(median(r["words"])) if r["words"] else None}} for k, r in out.items()), key=lambda r: (-r["clicks"], -r["pages"]))
