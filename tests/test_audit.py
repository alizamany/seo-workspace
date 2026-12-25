"""ممیزی فنی روی یک سایت ساختگی که خطاهای رایج را عمداً دارد."""
import gzip
import io
import json
import shutil
import threading
import time
import unittest
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from urllib.parse import quote, unquote, urlsplit

import test_workspace as base  # پوشهٔ موقت و مسیر ماژول‌ها همان‌جا آماده می‌شود

import agent
import audit
import auto
import client_report
import crawl
import findings
import intake
import keywords as kw
import mcp_client
import pack_context
import remedies
import workspace as ws
from robots import GOOGLE, Robots

WORDS = ("کفش کوهنوردی سبک برای مسیر سنگلاخ با زیره عاج دار و رویه ضد آب که پا را در سرازیری نگه می دارد " * 6).split()


def text(seed: int, count: int = 120) -> str:
    """متنی که برای هر seed واژه‌های دیگری دارد، تا صفحه‌ها تکراری حساب نشوند."""
    return " ".join(f"{WORDS[(seed * 7 + i) % len(WORDS)]}{(seed * 31 + i) % 97}" for i in range(count))


def page(title="", body="", head="", kind="page-id-1", h1=None, links=(), menu=True, seed=0, canonical=None, count=120) -> str:
    nav = '<nav class="menu"><a href="/">خانه</a> <a href="/shop/">فروشگاه</a> <a href="/blog/">بلاگ</a> <a href="/old-menu/">راهنما</a></nav>' if menu else ""
    return (f'<!doctype html><html lang="fa"><head><title>{title}</title><meta name="description" content="توضیح {title}">'
            f'{canonical and chr(60) + "link rel=canonical href=" + chr(34) + canonical + chr(34) + ">" or ""}{head}</head><body class="{kind}">{nav}<main>'
            f'{"" if h1 == "" else f"<h1>{h1 or title}</h1>"}<p>{text(seed, count)}</p>{"".join(f"<p><a href={chr(34)}{u}{chr(34)}>{t}</a></p>" for u, t in links)}{body}</main></body></html>')


class Shop(BaseHTTPRequestHandler):
    """فروشگاه کوهنوردی وردپرسی با خطاهای عمدی."""
    asked: Counter = Counter()
    refuse_after = 0          # بعد از این تعداد درخواست، همه‌چیز ۴۰۳
    slow = 0.0
    robots = "User-agent: *\nDisallow: /private/\nDisallow: /*?orderby=\n"
    extra: dict = {}
    swap: dict = {}           # اصلاحی که برنامه‌نویس در همهٔ صفحه‌ها انجام داده

    def do_GET(self):
        cls, path = type(self), unquote(self.path)
        cls.asked[path] += 1
        time.sleep(cls.slow)
        if cls.refuse_after and sum(cls.asked.values()) > cls.refuse_after:
            return self.send(403, "<title>403</title>")
        site = f"http://127.0.0.1:{self.server.server_port}"
        if path == "/robots.txt":
            return self.send(200, f"{cls.robots}Sitemap: {site}/sitemap_index.xml\n", "text/plain")
        if path in cls.extra:
            return self.send(*cls.extra[path])
        moved = {"/old-menu/": (301, "/guide/"), "/chain-1/": (301, "/chain-2/"), "/chain-2/": (302, "/product/tent/"), "/loop-1/": (301, "/loop-2/"), "/loop-2/": (301, "/loop-1/"),
                 "/temporary/": (302, "/guide/"), "/dead-end/": (301, "/product/gone/"), "/guide": (301, "/guide/"), "/کمپ/": (301, "/کمپ-تابستانی/")}
        if path in moved:
            code, to = moved[path]
            self.send_response(code)
            self.send_header("Location", to.encode().decode("latin-1"))  # بعضی سرورها فارسی خام می‌فرستند
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if path == "/sitemap_index.xml":
            return self.send(200, f"<sitemapindex><sitemap><loc>{site}/pages.xml</loc></sitemap><sitemap><loc>{site}/lost.xml</loc></sitemap></sitemapindex>", "application/xml")
        if path == "/pages.xml":
            urls = ["/", "/guide/", "/product/tent/", "/product/boots/", "/product/gone/", "/chain-1/", "/hidden/", "/alone/", "/private/list/", "/کمپ-تابستانی/", "/away/"]
            return self.send(200, "<urlset>" + "".join(f"<url><loc>{site}{quote(u)}</loc></url>" for u in urls) + "</urlset>", "application/xml")
        products = [(f"/product/p{i}/", f"چادر شمارهٔ {i}") for i in range(1, 9)]
        pages = {
            "/": page("فروشگاه کوه", kind="home", canonical=f"{site}/", links=[("/product/tent/", "چادر دونفره"), ("/product/gone/", "کیسه خواب قدیمی"), ("/chain-1/", "چادر"), ("/loop-1/", "حلقه"), ("/temporary/", "موقت"), ("/dead-end/", "بن‌بست"), ("/hidden/", "پنهان"), ("/away/", "رفته"), ("/کمپ/", "کمپ"), ("/broken/", "خراب"), ("/flaky/", "لحظه‌ای"), ("/empty/", "خالی"),
                      ("/cart/?add-to-cart=5", "خرید"), ("/files/catalog.pdf", "کاتالوگ"), ("mailto:a@example.com", "ایمیل"), ("https://example.org/", "بیرون"), ("/twin-1/", "دوقلو"), ("/twin-2/", "دوقلوی دیگر")], seed=1),
            "/shop/": page("همهٔ محصول‌ها", kind="archive post-type-archive-product", links=[*products, ("/shop/page/2/", "۲"), ("/shop/?orderby=price", "ارزان‌ترین"), ("/shop/?color=red", "قرمز")], seed=2),
            "/shop/page/2/": page("همهٔ محصول‌ها", kind="archive post-type-archive-product paged", canonical=f"{site}/shop/", seed=3),
            "/shop/?color=red": page("همهٔ محصول‌ها", kind="archive post-type-archive-product", seed=2),
            "/blog/": page("بلاگ", kind="blog", links=[("/post-1/", "یک")], seed=4),
            "/guide/": page("راهنمای خرید", kind="page page-id-7", canonical=f"{site}/guide/", seed=5, head='<script type="application/ld+json">{"@type":"Article"}</script>'),
            "/post-1/": page("نوشتهٔ یک", kind="single single-post", links=[("/post-2/", "دو")], seed=6),
            "/post-2/": page("نوشتهٔ دو", kind="single single-post", links=[("/post-3/", "سه")], seed=7),
            "/post-3/": page("نوشتهٔ سه", kind="single single-post", links=[("/post-4/", "چهار")], seed=8),
            "/post-4/": page("نوشتهٔ چهار", kind="single single-post", seed=9),
            "/product/tent/": page("چادر دونفره", kind="single single-product", canonical=f"{site}/product/tent/", seed=10, head='<script type="application/ld+json">{"@type":"Product"}</script>'),
            "/product/boots/": page("کفش کوه", kind="single single-product", seed=11, head='<script type="application/ld+json">{"@type":"Product",}</script>'),
            "/hidden/": page("پنهان", kind="page page-id-9", head='<meta name="robots" content="noindex, follow">', seed=12),
            "/away/": page("رفته", kind="page page-id-10", canonical=f"{site}/guide/", seed=13),
            "/alone/": page("تنها", kind="page page-id-11", seed=14),
            "/کمپ-تابستانی/": page("کمپ تابستانی", kind="page page-id-12", seed=15),
            "/twin-1/": page("دوقلو", kind="page page-id-13", seed=16), "/twin-2/": page("دوقلو", kind="page page-id-14", seed=16),
            "/empty/": '<!doctype html><html><head><title>اپ</title></head><body><div id="root"></div></body></html>',
            **{u: page(t, kind="single single-product", h1="محصول", seed=20 + i, count=30) for i, (u, t) in enumerate(products)},
        }
        if path == "/flaky/" and cls.asked[path] == 1 or path == "/broken/":
            return self.send(500, "<title>خطا</title>")
        if path == "/flaky/":
            return self.send(200, page("لحظه‌ای", kind="page page-id-20", seed=40))
        self.send(200, pages[path]) if path in pages else self.send(404, page("پیدا نشد", kind="error404", seed=50))

    def send(self, code, body, kind="text/html; charset=utf-8"):
        for old, new in type(self).swap.items():
            body = body.replace(old, new)
        raw = gzip.compress(body.encode())
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    protocol_version = "HTTP/1.1"
    wbufsize = 65536          # سرآیند و بدنه با هم بروند؛ وگرنه هر صفحه ۴۰ هزارم ثانیه معطل می‌شود

    def log_message(self, *_):
        pass


class RobotsRules(unittest.TestCase):
    def test_reads_like_google(self):
        rules = Robots("User-agent: *\nDisallow: /wp-admin/\nAllow: /wp-admin/admin-ajax.php\nDisallow: /*?orderby=\nDisallow: /*.pdf$\nDisallow: /فروش/\n\nUser-agent: Googlebot\nUser-agent: bingbot\nDisallow: /no-google/\nSitemap: https://a.test/map.xml")
        site = "https://a.test"
        self.assertEqual(rules.closes(f"{site}/no-google/x"), "Disallow: /no-google/")
        self.assertEqual(rules.closes(f"{site}/wp-admin/"), "", "گروه خود گوگل جای * را می‌گیرد")
        self.assertEqual(rules.closes(f"{site}/wp-admin/", "x"), "Disallow: /wp-admin/")
        self.assertEqual(rules.closes(f"{site}/wp-admin/admin-ajax.php", "x"), "")
        self.assertEqual(rules.closes(f"{site}/shop/?orderby=price", "x"), "Disallow: /*?orderby=")
        self.assertEqual(rules.closes(f"{site}/a.pdf", "x"), "Disallow: /*.pdf$")
        self.assertEqual(rules.closes(f"{site}/a.pdf?x=1", "x"), "")
        self.assertTrue(rules.closes(f"{site}/{quote('فروش')}/a", "x"))
        self.assertEqual(rules.sitemaps, ["https://a.test/map.xml"])
        self.assertEqual(Robots("").closes(site, GOOGLE), "")


class Whole(unittest.TestCase):
    def setUp(self):
        class Mine(Shop):
            asked, extra, swap = Counter(), {}, {}
        self.shop = Mine
        self.web = ThreadingHTTPServer(("127.0.0.1", 0), Mine)
        self.web.daemon_threads = True
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)
        self.site = f"http://127.0.0.1:{self.web.server_port}"
        for patch in (mock.patch.object(kw, "_check_public", lambda project, url: None), mock.patch.object(crawl, "GAP", 0.0)):
            patch.start()
            self.addCleanup(patch.stop)
        self.project = {"slug": "hike", "site_url": f"{self.site}/", "sample": False, "country": ""}
        self.folder = base.TMP / f"crawl-{self.id().rsplit('.', 1)[-1]}"

    def crawl(self, limit=500, known=None, run="a"):
        line = crawl.Line(self.project)
        try:
            survey, mapped = crawl.survey(line, f"{self.site}/")
        finally:
            line.close()
        state = {"home": f"{self.site}/", "limit": limit, "read": 0, "errors": 0, "source": "crawl", "status": "done", "started": "2026-12-24T00:00:00+00:00", "survey": survey}
        store = crawl.Store(self.folder, run)
        work = crawl.Crawl(self.project, state, store, Robots(survey["robots"]["text"]), f"{self.site}/")
        work.grace = 0.0
        work.push(f"{self.site}/", 0)
        for url in mapped:
            work.push(url, 25)
        work.read()
        return findings.Site(self.project, state, store, {"map": mapped, **(known or {})})

    def test_crawl(self):
        site = self.crawl()
        at = lambda path: site.pages[crawl.address(f"{self.site}/", path)]
        self.assertEqual(at("/product/tent/")["title"], "چادر دونفره")
        self.assertEqual(at("/product/gone/")["code"], 404)
        self.assertEqual(at("/flaky/")["code"], 200, "خطای لحظه‌ای یک بار دیگر امتحان می‌شود")
        self.assertEqual(self.shop.asked["/broken/"], 2)
        self.assertEqual(at("/کمپ/")["to"], crawl.address(f"{self.site}/", "/کمپ-تابستانی/"))
        self.assertEqual(at("/private/list/")["closed"], "Disallow: /private/")
        self.assertEqual(self.shop.asked["/private/list/"], 0, "robots.txt رعایت می‌شود")
        self.assertFalse([p for p in self.shop.asked if "add-to-cart" in p or p.endswith(".pdf") or "orderby" in p])
        self.assertEqual({n for n in self.shop.asked.values() if n > 3}, set())
        self.assertEqual(site.run["left"], 0)


class Runs(unittest.TestCase):
    """مسیر کامل: شروع، نتیجه، رفع مشکل، بررسی دوباره و ممیزی بعدی."""

    def setUp(self):
        class Mine(Shop):
            asked, extra, swap, refuse_after = Counter(), {}, {}, 0
        self.shop = Mine
        self.web = ThreadingHTTPServer(("127.0.0.1", 0), Mine)
        self.web.daemon_threads = True
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)
        self.site = f"http://127.0.0.1:{self.web.server_port}"
        self.slug = f"audit-{self.id().rsplit('_', 1)[-1]}"
        shutil.rmtree(ws.PROJECTS / self.slug, ignore_errors=True)
        ws.create_project({"slug": self.slug, "name": "کوه", "site_url": f"{self.site}/", "language": "fa", "mode": "optimize"})
        self.older, self.states = {"/product/gone/": (300, 9000, 5.0), "/alone/": (80, 2000, 9.0)}, {"/alone/": "Crawled - currently not indexed"}
        self.calls, self.numbers = [], {"/": (50, 900, 8.0), "/product/tent/": (120, 3000, 5.1), "/product/gone/": (30, 700, 6.2), "/hidden/": (25, 400, 9.0), "/guide/#top": (3, 90, 20.0), "/guide/": (5, 100, 20.0)}
        for patch in (mock.patch.object(kw, "_check_public", lambda project, url: None), mock.patch.object(crawl, "GAP", 0.0), mock.patch.object(mcp_client, "call", self.google), mock.patch.object(mcp_client, "configured", lambda *_: True), mock.patch.object(audit, "SAVE_EVERY", 0.05)):
            patch.start()
            self.addCleanup(patch.stop)

    def google(self, tool, args, server="marketmetrik"):
        self.calls.append((tool, args))
        if tool == "gsc_sitemaps":
            return {"site_url": args["site_url"], "sitemaps": [{"path": f"{self.site}/sitemap_index.xml", "last_downloaded": f"{date.today()}T00:00:00Z", "errors": "0", "warnings": "2", "submitted": 11}]}
        if tool == "gsc_inspect_url":
            said = self.states.get(args["url"].removeprefix(self.site), "Submitted and indexed")
            return {"coverage_state": said, "verdict": "PASS" if said.startswith("Sub") else "NEUTRAL", "google_canonical": args["url"], "last_crawl_time": "2026-12-20T00:00:00Z", "inspection_link": "https://example.com/i"}
        rows = dict(self.numbers)
        if (date.fromisoformat(args["end_date"]) - date.fromisoformat(args["start_date"])).days > 100:
            rows |= self.older
        return {"site_url": args["site_url"], "row_count": len(rows), "top_rows": [{"page": self.site + p, "clicks": c, "impressions": i, "position": q} for p, (c, i, q) in rows.items()]}

    def wait(self):
        for _ in range(400):
            run = audit.progress(self.slug)["run"]
            self.assertNotEqual(run["stopped"], "restart", "کاری که در حال اجراست یا همین الان تمام شده، نیمه‌کاره نیست")
            if run["status"] != "running":
                return audit.view(self.slug)
            time.sleep(0.02)
        self.fail("ممیزی تمام نشد")

    def found(self, view, rule):
        return next((f for f in view["result"]["found"] if f["id"] == rule), None)

    def test_whole_path(self):
        self.assertIsNone(audit.view(self.slug)["result"])
        self.states["/guide/"] = "Crawled - currently not indexed"
        audit.start(self.slug, 500)
        with self.assertRaisesRegex(ws.WorkspaceError, "همین الان"):
            audit.start(self.slug, 500)
        view = self.wait()
        self.assertEqual((view["run"]["status"], view["run"]["message"]), ("done", ""))
        out = view["result"]
        self.assertEqual(self.found(view, "noindex")["level"], "critical")
        for rule, where in (("google_out", "/guide/"), ("vanished", "/alone/")):
            self.assertEqual([(r["url"], r["note"]) for r in self.found(view, rule)["rows"]], [(self.site + where, "گوگل: خوانده شده ولی ایندکس نشده")])
        self.assertEqual(self.found(view, "map_google")["rows"][0]["note"], "2 هشدار", "عدد سرچ کنسول متنی است و 0 نباید خطا حساب شود")
        self.assertEqual(out["facts"]["clicks"], 233, "کلیک لینک‌های # مال همان صفحه است")
        self.assertEqual(view["watch"]["pages"], [self.site + p for p in ("/", "/product/tent/", "/guide/")])
        self.assertEqual(audit.alerts(self.slug)[0]["text"], "ممیزی فنی: صفحهٔ حذف‌شده‌ای که در گوگل بازدید یا نمایش داشته و 1 مشکل بحرانی دیگر")
        self.assertEqual({t for t, _ in self.calls}, {"gsc_query", "gsc_sitemaps", "gsc_inspect_url"})

        # رفع چند مشکل در سایت، بعد «بررسی دوباره» همان مورد
        audit.mark(self.slug, "noindex", "done", "ali")
        self.assertEqual(len(audit.alerts(self.slug)), 1)
        self.shop.extra["/hidden/"] = (200, page("پنهان", kind="page page-id-9", seed=12))
        audit.recheck(self.slug, "noindex")
        view = self.wait()
        self.assertIsNone(self.found(view, "noindex"))
        self.assertIn("noindex", [f["id"] for f in view["result"]["fixed"]])
        self.shop.extra["/broken/"] = (200, page("درست شد", kind="page page-id-21", seed=41))
        audit.recheck(self.slug, "server")
        self.assertEqual([audit.progress(self.slug)["run"][k] for k in ("status", "rule")], ["running", "server"])
        view = self.wait()
        self.assertEqual([f["count"] for f in view["result"]["fixed"] if f["id"] == "server"], [1], "بدون «انجام شد» هم، چیزی که در بررسی دوباره سالم است رفع‌شده ثبت می‌شود")
        before = self.found(view, "moved_linked")
        self.assertIn({"url": f"{self.site}/old-menu/", "frame": "راهنما"}, [{k: r[k] for k in ("url", "frame") if k in r} for r in before["rows"]])
        self.assertIn("منو یا فوتر", before["cause"])
        self.shop.swap["/old-menu/"] = "/guide/"
        asked = sum(self.shop.asked.values())
        audit.recheck(self.slug, "moved_linked")
        view = self.wait()
        self.assertNotIn(f"{self.site}/old-menu/", [r["url"] for r in self.found(view, "moved_linked")["rows"]], "منوی اصلاح‌شده در دو نمونه، برای همهٔ صفحه‌ها حساب می‌شود")
        self.assertLessEqual(sum(self.shop.asked.values()) - asked, 12)

        # «عمدی است» و برگرداندنش
        chosen = next(r["url"] for r in self.found(view, "thin")["rows"] if not r["url"].endswith("/p1/"))  # p1 در ممیزی بعد حذف می‌شود
        audit.skip(self.slug, "thin", [chosen], True)
        self.assertEqual((self.found(audit.view(self.slug), "thin")["count"], len(audit.detail(self.slug, "thin")["aside_rows"])), (7, 1))
        audit.skip(self.slug, "thin", [chosen], False)
        self.assertEqual(self.found(audit.view(self.slug), "thin")["count"], 8)
        audit.skip(self.slug, "thin", [chosen], True)
        audit.mark(self.slug, "schema_none", "waived")

        # ممیزی بعدی: چه چیزی تازه است و چه چیزی رفع شده
        self.shop.extra["/product/p1/"] = (404, "<title>x</title>")
        self.shop.swap["/chain-1/"] = "/product/tent/"
        audit.start(self.slug, 500)
        view = self.wait()
        self.assertTrue(view["result"]["since"])
        self.assertEqual([self.found(view, "gone_linked")[k] for k in ("count", "fresh", "less")], [2, 1, 0])
        self.assertIn("chains", [f["id"] for f in view["result"]["fixed"]])
        self.assertEqual(self.found(view, "schema_none")["state"], "waived")
        self.assertEqual(self.found(view, "thin")["aside"], 1, "آدرس عمدی در ممیزی بعد هم حساب نمی‌شود")
        self.assertEqual(len(view["history"]), 2)
        self.assertEqual(len(list((ws.PROJECTS / self.slug / "audit").glob("*.jsonl"))), 1)

    def test_exports(self):
        audit.start(self.slug, 500)
        self.wait()
        detail = audit.detail(self.slug, "gone_linked")
        self.assertIn("/product/gone/", detail["ticket"])
        self.assertIn("کیسه خواب قدیمی", detail["ticket"])
        book = zipfile.ZipFile(io.BytesIO(audit.excel(self.slug)))
        sheets = book.read("xl/workbook.xml").decode()
        for name in ("کارها", "آدرس‌ها", "ریدایرکت و لینک", "بخش‌های سایت", "همهٔ صفحه‌ها"):
            self.assertIn(name, sheets)
        text = audit.markdown(self.slug)
        self.assertIn("| 1 | بحرانی |", text)
        self.assertNotRegex(text, r"\{|None")
        self.assertEqual(audit.brief(self.slug)["whole_site"], True)

    def test_in_other_parts(self):
        """مرحلهٔ پروژه، تسک مدل، وضعیت برای کانکتور، گزارش کارفرما و صفحهٔ همهٔ پروژه‌ها."""
        step = lambda: next(s for s in intake.workflow(self.slug)["steps"] if s["id"] == "audit")  # noqa: E731
        self.assertEqual([step()[k] for k in ("done", "started", "state")], [False, False, "هنوز اجرا نشده"])
        with self.assertRaisesRegex(ws.WorkspaceError, "ممیزی فنی"):
            pack_context.build_pack(self.slug, {"playbook": "technical-audit"})
        audit.start(self.slug, 500)
        self.wait()
        self.assertEqual([step()[k] for k in ("done", "started")], [False, True])
        self.assertIn("2 مشکل بحرانی", step()["state"])
        text = pack_context.build_pack(self.slug, {"playbook": "technical-audit"})["markdown"]
        self.assertNotRegex(text, r"\{\{|\}\}|\[خالی\]|<!--(?!more-->)")
        self.assertIn("## ممیزی فنی سایت", text)
        self.assertEqual(json.loads(agent._status({"username": "a", "role": "admin", "projects": ["*"]}, {"project": self.slug}))["technical_audit"]["open"][0]["level"], "critical")
        for rule in ("noindex", "title_same", "h1_none", "schema_none", "chains"):
            audit.mark(self.slug, rule, "done", "ali")
        audit.mark(self.slug, "gone_traffic", "waived")
        self.assertTrue(step()["done"], "مشکل بحرانی باز نمانده است")
        data = {"totals": None, "view": {"current": [str(date.today()), str(date.today())]}, "views": [], "pages": {"losers": []}, "project": ws.load_project(self.slug)}
        with mock.patch.object(client_report.actions, "suggest", lambda *_: []):
            work = {lang: client_report.drafts(self.slug, data, lang)["work"].split("\n") for lang in ("fa", "de", "en")}
            self.assertEqual(client_report.drafts(self.slug, {**data, "view": {"current": ["2999-01-01", "2999-01-02"]}}, "en")["work"], "", "کار بیرون از بازهٔ گزارش")
        self.assertEqual([len(rows) for rows in work.values()], [4, 4, 4], "Title و H1 برای کارفرما یک کارند")
        self.assertTrue(any(r.endswith("Redirects from old addresses corrected") for r in work["en"]), work["en"])
        self.assertTrue(any("(3 Fälle)" in r and "Seitentitel" in r for r in work["de"]), work["de"])
        self.assertEqual({remedies.work(r) for r in findings.RULES} | {f"sp_{t[0]}" for t in client_report.speed.TEXT.values()}, set(client_report.WORDS["de"]["tech"]))
        self.assertEqual(len({tuple(client_report.WORDS[lang]["tech"]) for lang in client_report.WORDS}), 1)

        audit.mark(self.slug, "gone_traffic", "")
        project = ws.load_project(self.slug)
        self.assertEqual([a["tab"] for a in auto.overview([project])[0]["alerts"]], ["audit"])
        self.assertEqual(auto.overview([project], staff=False)[0]["alerts"], [], "هشدار فنی برای کارفرما نیست")

    def test_stop_and_resume(self):
        self.shop.slow = 0.03
        self.addCleanup(setattr, self.shop, "slow", 0.0)
        audit.start(self.slug, 500)
        while not (audit.progress(self.slug)["run"] or {}).get("read"):
            time.sleep(0.01)
        self.assertEqual(audit.progress(self.slug)["run"]["stage"], "crawl")
        audit.stop(self.slug)
        view = self.wait()
        self.assertEqual((view["run"]["status"], view["run"]["stopped"], view["result"]), ("paused", "user", None))
        read, asked = view["run"]["read"], Counter(self.shop.asked)
        self.assertLess(read, 30)
        # سرور وسط کار خاموش شده باشد هم همان‌جا متوقف دیده می‌شود
        state = audit.load(self.slug)
        audit._change(self.slug, run={**state["run"], "status": "running"})
        self.assertEqual(audit.view(self.slug)["run"]["stopped"], "restart")
        audit.resume(self.slug)
        view = self.wait()
        self.assertEqual((view["run"]["status"], view["run"]["read"]), ("done", 38))
        self.assertEqual(self.found(view, "gone_linked")["count"], 1)
        again = {p for p, n in self.shop.asked.items() if n > asked[p] and asked[p]}
        self.assertLessEqual(again - {"/broken/", "/flaky/", "/robots.txt"}, {"/product/tent", "/shop", "/guide", "/post-1", "/product/boots"}, "صفحهٔ خوانده‌شده دوباره باز نمی‌شود")

    def test_refused(self):
        hurry = mock.patch.object(crawl.Crawl, "__init__", self.hasty(crawl.Crawl.__init__))
        hurry.start()
        self.addCleanup(hurry.stop)
        self.shop.refuse_after = 1
        audit.start(self.slug, 500)
        view = self.wait()
        self.assertEqual((view["run"]["status"], view["result"]), ("blocked", None))
        self.assertIn("403", view["run"]["message"])
        self.assertLess(sum(self.shop.asked.values()), 20, "سایتی که راه نمی‌دهد دور زده نمی‌شود")
        # وسط کار راه ندهد: خوانده‌شده‌ها می‌ماند و کاربر تصمیم می‌گیرد
        self.shop.asked.clear()
        self.shop.refuse_after = 22
        audit.start(self.slug, 500)
        view = self.wait()
        self.assertEqual((view["run"]["status"], view["run"]["stopped"]), ("paused", "blocked"))
        self.shop.refuse_after = 0
        audit.finish(self.slug)
        view = self.wait()
        self.assertEqual(view["run"]["status"], "done")
        self.assertIn(["صفحه‌هایی که هیچ لینک داخلی ندارند", "همهٔ سایت خوانده نشده است"], view["result"]["unchecked"])

    @staticmethod
    def hasty(build):
        def init(self, *args, **more):
            build(self, *args, **more)
            self.grace = 0.0
        return init

    def test_without_crawl(self):
        # بیشتر آدرس‌هایی که از گوگل افتاده‌اند فقط جابه‌جا شده‌اند؛ فقط چیزی مشکل است که گوگل خودش گفته باشد
        self.older |= {"/moved/": (40, 900, 6.0), "/moved": (15, 300, 6.0), "/dead/": (25, 700, 8.0), "/forgot/": (30, 600, 7.0), "/quiet/": (12, 100, 9.0), "/few/": (4, 90, 9.0)}
        self.states |= {"/moved/": "Page with redirect", "/dead/": "Not found (404)", "/forgot/": "URL is unknown to Google"}
        audit.console_only(self.slug)
        view = self.wait()
        self.assertEqual((view["run"]["status"], view["run"]["source"], view["run"]["message"]), ("done", "console", ""))
        ids = {f["id"] for f in view["result"]["found"]}
        rows = {r["url"].removeprefix(self.site): r for r in self.found(view, "vanished")["rows"]}
        self.assertEqual({p: r["past"] for p, r in rows.items()}, {"/alone/": 80, "/forgot/": 30, "/quiet/": 12})
        self.assertIn("ببینید صفحه هنوز هست", rows["/forgot/"]["note"])
        self.assertEqual([r["url"] for r in self.found(view, "gone_traffic")["rows"]], [f"{self.site}/dead/"])
        self.assertNotIn("google_out", ids, "یک صفحه در دو یافته تکرار نمی‌شود")
        asked = [a["url"].removeprefix(self.site) for t, a in self.calls if t == "gsc_inspect_url"]
        self.assertEqual((asked.count("/moved/"), "/moved" in asked, "/few/" in asked), (1, False, False))
        self.assertEqual(view["result"]["facts"]["seen"], 5)
        with mock.patch.object(audit, "ALONE", 2):
            audit.console_only(self.slug)
            view = self.wait()
        self.assertIn("وضعیت 2 صفحه", view["run"]["message"])
        self.assertIn("3 صفحهٔ کم‌کلیک‌تر", view["run"]["message"])
        self.assertNotIn("title_none", ids)
        self.assertNotIn("صفحه‌هایی که خطای سرور می‌دهند", view["result"]["healthy"], "چیزی که خوانده نشده سالم حساب نمی‌شود")
        self.assertEqual(sum(self.shop.asked.values()), 0, "در این حالت سایت باز نمی‌شود")
        with self.assertRaisesRegex(ws.WorkspaceError, "Address"):
            audit.table(self.slug, "a,b\n1,2")
        sheet = ['"Address","Content Type","Status Code","Status","Indexability","Indexability Status","Title 1","Meta Description 1","H1-1","H1-2","Meta Robots 1","X-Robots-Tag 1","Canonical Link Element 1","Word Count","Size (bytes)","Crawl Depth","Unique Inlinks","Response Time","Redirect URL"']
        line = lambda path, code=200, title="", robots="", canonical="", to="", links=3, kind="text/html; charset=UTF-8": sheet.append(",".join(f'"{v}"' for v in (self.site + path, kind, code, "OK", "", "", title, "", title, "", robots, "", canonical, 300, 40000, 2, links, "0.412", to)))
        line("/", title="کوه")
        line("/product/tent/", title="چادر", canonical=f"{self.site}/product/tent/")
        line("/hidden/", title="پنهان", robots="noindex")
        line("/product/gone/", 404, links=4)
        line("/old/", 301, to=f"{self.site}/product/tent/")
        line("/logo.png", 404, kind="image/png")
        sheet.append('"https://other.example/","text/html",200' + "," * 16)
        audit.table(self.slug, "\ufeff" + "\n".join(sheet))
        view = self.wait()
        self.assertEqual((view["run"]["source"], view["run"]["read"]), ("table", 5))
        self.assertIn("1 ردیف", view["run"]["message"])
        self.assertEqual(self.found(view, "noindex")["level"], "critical")
        self.assertEqual(self.found(view, "gone_linked")["rows"][0]["in"], [4, 0])
        self.assertEqual(self.found(view, "files")["count"], 1)
        self.assertIn(["JSON-LD نامعتبر", findings.NO_CRAWL], view["result"]["unchecked"])
        with self.assertRaisesRegex(ws.WorkspaceError, "فایل تازه"):
            audit.recheck(self.slug, "noindex")

    def test_watch(self):
        audit.start(self.slug, 500)
        self.wait()
        project, later = ws.load_project(self.slug), datetime.now(timezone.utc) + timedelta(hours=21)
        self.assertEqual([audit.watching(project), audit.watching(project, later)], [False, True], "روزی یک بار؛ خود ممیزی هم سر زدن است")
        audit.set_watch(self.slug, False)
        self.assertFalse(audit.watching(project, later))
        audit.set_watch(self.slug, True)
        with mock.patch.object(audit, "watching", lambda p, now=None: p["slug"] == self.slug), mock.patch.object(audit, "watch") as seen, mock.patch.object(auto, "run"):
            seen.side_effect = KeyError("x")
            auto.round_all()  # خطای یکی جلوی بقیه را نمی‌گیرد
        seen.assert_called_once_with(self.slug)
        self.assertEqual(audit.watch(self.slug), {"errors": []})
        self.assertEqual(audit.load(self.slug)["watch"]["alarms"], [])
        self.shop.extra["/product/tent/"] = (200, page("چادر", head='<meta name="robots" content="noindex">'))
        audit.watch(self.slug)
        self.assertEqual([a["what"] for a in audit.load(self.slug)["watch"]["alarms"]], ["noindex شده است"])
        self.assertIn("noindex شده است", audit.alerts(self.slug)[0]["text"])
        self.shop.extra.clear()
        self.shop.robots = "User-agent: *\nDisallow: /guide/\n"
        audit.watch(self.slug)
        self.assertEqual([a["what"] for a in audit.load(self.slug)["watch"]["alarms"]], ["در robots.txt بسته شده است"])
        self.shop.refuse_after = 1
        audit.watch(self.slug)
        asked = sum(self.shop.asked.values())
        self.assertTrue(audit.load(self.slug)["watch"]["blocked"])
        audit.watch(self.slug)
        self.assertEqual(sum(self.shop.asked.values()), asked, "سایتی که راه نداده هر روز دوباره امتحان نمی‌شود")
