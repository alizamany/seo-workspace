"""python -m unittest discover tests"""
import json
import re
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp())
for name in ("projects/sample-site", "playbooks", "templates"):
    shutil.copytree(REPO / name, TMP / name)
shutil.copy(REPO / "AGENTS.md", TMP)
os.environ["SEO_WORKSPACE_ROOT"] = str(TMP)
sys.path[:0] = [str(REPO / "scripts"), str(REPO / "app")]

import answers  # noqa: E402
import clusters  # noqa: E402
import fetch  # noqa: E402
import intake  # noqa: E402
import keywords as kw  # noqa: E402
import mcp_client  # noqa: E402
import normalize as nz  # noqa: E402
import oauth  # noqa: E402
import pack_context as pc  # noqa: E402
import render_html  # noqa: E402
import reportage  # noqa: E402
import review  # noqa: E402
import server  # noqa: E402
import tracker  # noqa: E402
import workspace as ws  # noqa: E402

SITE = "sc-domain:test.com"
CALLS = []


class FakeMcp(BaseHTTPRequestHandler):
    """سرور MCP ساختگی: نشست، پاسخ SSE و ابزار gsc_query."""

    def do_POST(self):
        message = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if message["method"] == "notifications/initialized":
            self.send_response(202)
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if message["method"] == "initialize":
            result = {"protocolVersion": "2025-06-18"}
        else:
            assert self.headers["Mcp-Session-Id"] == "s1" and self.headers["X-Api-Key"] == "k"
            args = message["params"]["arguments"]
            CALLS.append(message["params"])
            data = {"site_url": args["site_url"], "range": [args["start_date"], args["end_date"]], "filters": [],
                    "top_rows": [{"page": "https://test.com/", "clicks": 0, "impressions": 90, "ctr": 0, "position": 12}]}
            result = {"content": [{"type": "text", "text": json.dumps(data)}]}
        body = ("event: message\ndata: " + json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}) + "\n\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Mcp-Session-Id", "s1")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def serve(handler):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def tearDownModule():
    shutil.rmtree(TMP)


class Analysis(unittest.TestCase):
    def test_query_key_merges_persian_spellings(self):
        self.assertEqual(nz.query_key("كوله‌پشتي ۲۰"), nz.query_key("کوله پشتی 20"))
        self.assertNotEqual(nz.query_key("کفش زنانه"), nz.query_key("کفش مردانه"))

    def test_cannibalization_groups_variants_and_ignores_fragments(self):
        row = lambda q, p, i: {"query": q, "page": p, "clicks": 1, "impressions": i, "position": 5}  # noqa: E731
        cases = nz.cannibalization_view(None, {"top_rows": [
            row("کوله پشتی", "https://a/1", 60), row("کوله‌پشتی", "https://a/2", 40),
            row("چادر", "https://a/1#x", 50), row("چادر", "https://a/1", 50),
            row("طناب", "https://a/1", 95), row("طناب", "https://a/2", 5)]}, 30)
        self.assertEqual([(c["query"], c["strength"]) for c in cases], [("کوله پشتی", "قوی"), ("طناب", "ضعیف")])

    def test_sample_dashboard(self):
        data = nz.build_dashboard("sample-site")
        deltas = [r["clicks_delta"] for r in data["pages"]["losers"]]
        self.assertEqual(deltas, sorted(deltas))
        self.assertIn("راهنمای-خرید", data["pages"]["losers"][0]["label"])
        self.assertEqual([r["impressions"] for r in data["zero_click"]], [1240, 760, 410])
        self.assertEqual(sum(r["clicks"] for r in data["daily"]["current"]), data["totals"]["current"]["clicks"])


class Packs(unittest.TestCase):
    def test_every_playbook_is_fully_filled(self):
        made = reportage.create("sample-site", "/product-category/hiking-shoes/", "کفش کوهنوردی")["id"]
        self.addCleanup(reportage.remove, "sample-site", made)
        for book in pc.load_playbooks():
            needed = {"query": "خرید کفش کوهنوردی", "url": "https://example.com/product-category/hiking-shoes/"} | ({"cluster": kw.view("sample-site")["clusters"][0]["id"]} if "cluster" in book["required"] else {}) | ({"reportage": made} if "reportage" in book["required"] else {})
            for options in (needed, {}):
                if book["required"] and not options:
                    with self.assertRaises(ws.WorkspaceError):
                        pc.build_pack("sample-site", {"playbook": book["id"]})
                    continue
                text = pc.build_pack("sample-site", {"playbook": book["id"], **options})["markdown"]
                self.assertNotRegex(text, r"\{\{|\}\}|\[خالی\]|<!--")
                self.assertEqual(text.split("\n## ")[1].split("\n")[0], "Prompt Header (دستور اجرا)")

    def test_limits_and_export_name(self):
        result = pc.export_pack("sample-site", {"playbook": "content-refresh", "limit_pages": 2, "limit_cannibal": 1})
        self.assertRegex(result["files"][0], r"^exports/sample-site-content-refresh-\d{8}-\d{6}\.md$")
        losing = result["markdown"].split("## صفحه‌های رو به افت\n")[1].split("\n## ")[0]
        self.assertEqual(losing.count("\n| "), 3)
        self.assertIn("ردیف دیگر", losing)

    def test_html_is_escaped(self):
        self.assertNotIn("<img", render_html.to_html("| a |\n|---|\n| <img src=x> |\n\n<img src=x>\n\n`<img>`"))


class Intake(unittest.TestCase):
    URL = "https://test.com/shoes/"

    def make(self, **data):
        shutil.rmtree(TMP / "projects/test", ignore_errors=True)
        project = ws.create_project({"slug": "test", "name": "تست", "language": "fa", "site_url": "sc-domain:test.com", **data})
        self.addCleanup(shutil.rmtree, TMP / "projects/test", True)
        return project

    def test_new_project_without_search_console(self):
        project = self.make(mode="new", gsc="no", site_url="www.Test.com")
        self.assertEqual((project["site_url"], project["gsc"]), ("sc-domain:test.com", False))
        intake.answer("test", {"business_model": "فروشگاه", "products": "کفش\n- کوله", "seeds": "کفش کوه\nکوله پشتی", "competitors": "a.com", "client_notes": "# معرفی\nمتن کارفرما"})
        text = ws.read_doc("test", "context.md")
        for part in ("- مدل کسب‌وکار: فروشگاه", "به ترتیب اولویت: کفش، کوله", "- رقبا: a.com", "- عبارت‌های بذر: کفش کوه، کوله پشتی", "## یادداشت کارفرما\n\n### معرفی"):
            self.assertIn(part, text)
        intake.answer("test", {"business_model": "چیز دیگر"})
        self.assertNotIn("چیز دیگر", ws.read_doc("test", "context.md"))
        self.assertEqual(ws.load_project("test")["seeds"], ["کفش کوه", "کوله پشتی"])
        flow = intake.workflow("test")
        self.assertEqual([s["id"] for s in flow["steps"]], ["context", "seeds", "keywords", "rivals", "map", "structure", "brief", "gsc"])
        for book in ("seed-ideas", "site-structure"):
            self.assertIn("هنوز در سرچ کنسول داده ندارد" if book == "site-structure" else "متن کارفرما", pc.build_pack("test", {"playbook": book})["markdown"])
        for blocked in (lambda: kw.from_gsc("test"), lambda: fetch.fetch("test", "daily", fetch.periods(28))):
            with self.assertRaises(ws.WorkspaceError):
                blocked()

    def test_answers_are_kept_and_escaped(self):
        self.make()
        kept = answers.add("test", "page-review", self.URL, "# برنامه\n<img src=x onerror=1>")
        self.assertNotIn("<img", answers.view("test", "page-review")[0]["html"])
        self.assertEqual(answers.view("test", "brief"), [])
        review.add("test", self.URL)
        self.assertTrue(review.view("test")["pages"][0]["answered"])
        answers.remove("test", kept["id"])
        self.assertEqual(answers.load("test"), [])
        with self.assertRaises(ws.WorkspaceError):
            answers.add("test", "brief", "", "  ")

    def test_seo_signal_projects_are_suggested(self):
        self.make()
        listed = [{"id": "1", "name": "الف", "site_url": "https://www.test.com/", "keywords": 2, "targets": [{"country": "irn"}]},
                  {"id": "2", "name": "ب", "site_url": "sc-domain:other.com", "keywords": 9, "targets": []}]
        replies = {"ranktracker_projects": listed, "ranktracker_latest": {"items": []},
                   "ranktracker_project": {"keywords": [{"keyword": "کفش کوه"}, {"keyword": "كفش كوه"}, {"keyword": "چادر"}]}}
        original, mcp_client.call = mcp_client.call, lambda tool, args, server="marketmetrik": {"ok": True, "data": replies[tool]}
        tracker._cache.clear()
        try:
            found = tracker.suggest("test")
            self.assertEqual([[p["id"] for p in found[k]] for k in ("mine", "others")], [["1"], ["2"]])
            self.assertEqual([s["host"] for s in tracker.sites()], ["other.com"])
            self.assertEqual(tracker.add_all("test", ["1", "999"])["added"], 2)
            self.assertTrue(all(r["added"] for r in tracker.rows("test", "1")))
            with self.assertRaises(ws.WorkspaceError):
                tracker.add_all("test", ["999"])
        finally:
            mcp_client.call = original
            tracker._cache.clear()

    def test_review_finds_ranking_drop(self):
        self.make(mode="optimize")
        intake.answer("test", {"work_started": "2026-06-01", "problem_pages": "/shoes | افت دارد\nhttps://other.com/x"})
        kw.add_pages("test", [self.URL])
        with self.subTest("آدرس شناخته‌شده"):
            review.remove("test", review.load("test")["pages"][0]["url"])
            self.assertEqual(review.add("test", "/shoes | افت دارد\nhttps://other.com/x"), {"added": 1, "skipped": ["https://other.com/x"]})
            self.assertEqual(review.load("test")["pages"][0]["url"], self.URL)
        self.assertEqual(review.spans(ws.load_project("test"), "start", date(2026, 12, 23))["previous"], ["2026-05-04", "2026-05-31"])
        with self.assertRaises(ws.WorkspaceError):
            review.spans({"work_started": "2025-01-10"}, "start", date(2026, 12, 23))

        def fake(tool, args, server="marketmetrik"):
            if tool == "gsc_inspect_url":
                return {"verdict": "NEUTRAL", "coverage_state": "Crawled - currently not indexed", "canonical_mismatch": True, "google_canonical": "https://test.com/other/", "last_crawl_time": "2020-01-01T00:00:00Z"}
            self.assertEqual(args["page_regex"], "^https://test\\.com/shoes/(#.*)?$")
            if tool == "gsc_compare_periods":
                lost = {"query": "کفش کوه", "clicks_prev": 60, "clicks_cur": 0, "clicks_delta": -60, "impr_prev": 900, "impr_cur": 0, "pos_prev": 4, "pos_cur": None, "status": "lost"}
                return {"site_url": args["site_url"], "losers": [], "winners": [], "lost": [lost], "new": [], "csv": "https://mcp.test/x.csv"}
            if args["dimensions"] == ["device"]:
                return {"site_url": args["site_url"], "row_count": 1, "top_rows": [{"device": "MOBILE", "clicks": 30, "impressions": 900, "position": 5}]}
            days, start = [], date.fromisoformat(args["start_date"])
            while start.isoformat() <= args["end_date"]:
                recent = (date.fromisoformat(args["end_date"]) - start).days < 28
                days.append({"date": start.isoformat(), "clicks": 2 if recent else 10, "impressions": 100, "position": 12 if recent else 5})
                start += timedelta(days=1)
            return {"site_url": args["site_url"], "row_count": len(days), "top_rows": days}
        sheet = "\ufeffquery,clicks_prev,clicks_cur,clicks_delta,impr_prev,impr_cur,pos_prev,pos_cur,status\nکفش کوه,60,0,-60,900,0,4,,lost\nعبارت پرورودی,40,9,-31,95,90,2.5,3,changed\nتست شاپ,5,8,3,9,20,1,1,changed\nکفش تازه,0,0,0,0,30,,12,new\n"
        original = mcp_client.call, mcp_client.download
        mcp_client.call, mcp_client.download = fake, lambda url, limit: sheet.encode()
        try:
            review.fetch_page("test", self.URL)
        finally:
            mcp_client.call, mcp_client.download = original
        full = review.detail("test", self.URL)["report"]
        self.assertTrue(full["fresh"] and full["complete"])
        self.assertEqual({k: [r["label"] for r in full["groups"][k]] for k in ("losers", "winners", "lost", "new", "near")},
                         {"losers": ["کفش کوه", "عبارت پرورودی"], "winners": ["تست شاپ"], "lost": ["کفش کوه"], "new": ["کفش تازه"], "near": ["کفش تازه"]})
        # جمع علت‌ها دقیقاً همان تغییر کلیک صفحه است، با سهم عبارت‌هایی که گوگل پنهان می‌کند
        self.assertEqual(sum(c["delta"] for c in full["causes"]), 56 - 280)
        self.assertEqual(full["causes"][-1], {"title": review.HIDDEN, "count": None, "delta": -136, "examples": []})
        report = review.view("test")["pages"][0]["report"]
        self.assertEqual((report["current"]["clicks"], report["previous"]["clicks"], len(report["weeks"])), (56, 280, 28))
        titles = " ".join(f["title"] for f in report["findings"])
        for part in ("ایندکس‌شده نمی‌داند", "صفحهٔ دیگری را اصلی", "افت کلیک 80", "افت جایگاه", "عبارت کلیک‌دار"):
            self.assertIn(part, titles)
        pack = pc.build_pack("test", {"playbook": "page-review", "url": self.URL})
        self.assertIn("کفش کوه", pack["markdown"])
        self.assertNotIn("بررسی صفحه", pack["missing"])
        for part in ("عبارت پرورودی", "## عبارت‌های رو به افت", "## عبارت‌های رو به رشد", "دیگر دیده نمی‌شوند", "تغییر کلیک از کجا آمده"):
            self.assertIn(part, pack["markdown"])
        self.assertIn("فقط همین آدرس، بدون زیرصفحه‌ها", pack["markdown"])

    def test_page_review_stays_in_scope(self):
        dash = nz.build_dashboard("sample-site")
        every = list(pc.SECTIONS)
        for scope, url in (("exact", dash["pages"]["losers"][1]["url"]), ("under", "https://example.com/product-category/*")):
            pack = pc.Pack("sample-site", {"playbook": "page-review", "url": url, "sections": every})
            self.assertLessEqual(set(pack.sections), set(pc.SCOPED_SECTIONS[scope]))
            seen = [r["url"] for r in pack.data["pages"]["losers"]] + [r["page"] for k in ("query_page", "striking", "low_ctr", "zero_click") for r in pack.data[k]]
            self.assertTrue(seen)
            self.assertTrue(all(review.covers(url, u) for u in seen), seen)
            self.assertLess(len(pack.data["query_page"]), len(dash["query_page"]))
            self.assertNotIn(pc.SECTIONS["page_queries"], pack.build()["missing"])
        # پلی‌بوک‌های دیگر همچنان کل سایت را می‌بینند
        self.assertEqual(len(pc.Pack("sample-site", {"playbook": "content-refresh"}).data["query_page"]), len(dash["query_page"]))

    def test_reportage_media_and_pack(self):
        self.make()
        made = reportage.create("test", "/shoes", "کفش کوه")["id"]
        plan = lambda host, price, traffic, **more: {"plan_id": 1, "website": host, "url": f"https://www.{host}/", "plan_title": "پایه", "price": price, "discounted_price": price, "organic_traffic": traffic, "index_rate": 95, "max_word": 1200, "max_follow_back_link": 3, **more}
        plans = [plan("a.com", 5_000_000, 9000), plan("a.com", 3_000_000, 9000), plan("empty.com", 90_000, 0, index_rate=31)]
        media = [{"domain": "www.a.com", "price": 1, "ranks": [{"keyword": "خرید کفش کوه", "rank": 7, "url": "/x"}, {"keyword": "قیمت گچ مو", "rank": 1, "url": "/y"}]},
                 {"domain": "shop.com", "price": 5, "ranks": [{"keyword": "کفش", "rank": 3, "url": "/product/x"}]}, {"domain": "far.com", "price": 5, "ranks": [{"keyword": "قیمت گچ مو", "rank": 1, "url": "/"}]}]
        calls = []

        def fake(tool, args, server="marketmetrik"):
            calls.append(tool)
            self.assertIn(tool, mcp_client.SERVERS[server]["tools"])
            if tool == "reportage_suggest":
                return {"ok": True, "data": media, "meta": {"daily": {"remaining": 9}}}
            found = [p for p in plans if args.get("query", "") in p["url"] and p["price"] <= args.get("max_price", 1e9)]
            return {"total_matches": len(found), "plans": found}
        original = mcp_client.call, mcp_client.configured
        mcp_client.call, mcp_client.configured = fake, lambda server="marketmetrik": True
        try:
            found = reportage.topical("test", made)
            self.assertEqual([m["host"] for m in found["rows"]], ["a.com", "shop.com"])
            self.assertEqual((found["hidden"], found["rows"][0]["price"], len(found["rows"][0]["ranks"])), (1, 3_000_000, 1))
            self.assertIn("شاید فروشگاه رقیب باشد", found["rows"][1]["flags"])
            reportage.topical("test", made)
            self.assertEqual(calls.count("reportage_suggest"), 1)  # بار دوم سهمیه مصرف نمی‌شود
            self.assertEqual(reportage.search("test", made, {"max_price": "۵۰"})["loosen"], [{"key": "max_price", "title": "حداکثر قیمت", "count": 3}])
            self.assertEqual(len(next(m for m in reportage.search("test", made, {})["rows"] if m["host"] == "empty.com")["flags"]), 2)
        finally:
            mcp_client.call, mcp_client.configured = original
        for text, value in (("۲٫۵ میلیون تومان", 2_500_000), ("۷۰۰ هزار", 700_000), ("۷٬۰۰۰٬۰۰۰", 7_000_000), ("2,500", 2500), ("91.5%", 92), ("نامعلوم", None), (0, 0)):
            self.assertEqual(reportage._number(text), value, text)
        for tool in ("create_cart", "update_cart"):
            self.assertNotIn(tool, mcp_client.SERVERS["triboon"]["tools"])
        reportage.choose("test", made, found["rows"][0])
        table = "| website | domain | price | max_word |\n|---|---|---|---|\n| ب | [b.com](https://b.com/) | ۲٫۵ میلیون | 900 |\n| بد | بدون دامنه | 1 | |"
        self.assertEqual(reportage.import_media("test", made, f"توضیح\n{table}")["added"], 1)
        with self.assertRaises(ws.WorkspaceError):
            reportage.import_media("test", made, "بدون جدول")
        with self.assertRaises(ws.WorkspaceError):
            reportage.publish("test", made, "b.com", "https://other.com/x")
        reportage.publish("test", made, "b.com", "https://www.b.com/x")
        shown = reportage.view("test")["items"][0]
        self.assertEqual((shown["total"], shown["state"]), (5_500_000, "1 از 2 منتشر شده"))
        text = pc.build_pack("test", {"playbook": "reportage-article", "reportage": made, "medium": "b.com"})["markdown"]
        self.assertIn("برای رسانهٔ b.com", text)
        self.assertNotIn("a.com", text)
        with self.assertRaises(ws.WorkspaceError):
            reportage.create("test", "https://other.com/", "کفش")

    def test_page_scope(self):
        self.make(mode="optimize")
        review.add("test", "/\n/*\n/blog/*\nhttps://test.com/blog?x=1*")
        urls = [p["url"] for p in review.load("test")["pages"]]
        self.assertEqual(urls, ["https://test.com/", "https://test.com/*", "https://test.com/blog/*"])
        hits = lambda url: [p for p in ("https://test.com/", "https://test.com/a/", "https://test.com/blog", "https://test.com/blog/x/", "https://test.com/blogger/", "https://test.com.evil.io/") if re.match(review.pattern(url), p)]
        self.assertEqual(hits(urls[0]), ["https://test.com/"])
        self.assertEqual(len(hits(urls[1])), 5)
        self.assertEqual(hits(urls[2]), ["https://test.com/blog", "https://test.com/blog/x/"])
        self.assertTrue(review.covers(urls[2], "https://www.test.com/blog/"))
        self.assertFalse(review.covers(urls[2], "https://test.com/blogger/"))
        self.assertFalse(review.covers(urls[0], "https://test.com/blog"))


class Storage(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(TMP / "projects/test", ignore_errors=True)
        ws.create_project({"slug": "test", "name": "تست", "site_url": SITE, "language": "de"})

    def test_new_project_pack_has_no_blanks(self):
        result = pc.build_pack("test", {"playbook": "monthly-report"})
        self.assertNotIn("[خالی]", result["markdown"])
        self.assertIn("مدل کسب‌وکار", result["unknown"])
        self.assertIn("آلمانی", result["markdown"])

    def test_seed_updates_only_untouched_files(self):
        with tempfile.TemporaryDirectory() as folder:
            original, ws.ROOT = ws.ROOT, Path(folder)
            try:
                old = ws.ROOT / "playbooks/brief.md"
                old.parent.mkdir()
                old.write_text("old")
                (ws.ROOT / "projects/sample-site").mkdir(parents=True)
                (ws.ROOT / "projects/sample-site/context.md").write_text("mine")
                ws.seed()
                self.assertIn("title:", old.read_text("utf-8"))
                self.assertEqual((ws.ROOT / "playbooks/brief.md.bak").read_text(), "old")
                self.assertEqual((ws.ROOT / "projects/sample-site/context.md").read_text(), "mine")
                old.write_text("edited")
                ws.seed()
                self.assertEqual(old.read_text(), "edited")
            finally:
                ws.ROOT = original

    def test_bad_slugs(self):
        for slug in ("../x", "A", "", "a/b"):
            with self.assertRaises(ws.WorkspaceError):
                ws.project_dir(slug)

    def test_import_from_chat_text_and_wrong_site(self):
        good = {"site_url": SITE, "range": ["2026-01-01", "2026-01-28"], "filters": [], "top_rows": [{"date": "2026-01-01", "clicks": 1, "impressions": 2}]}
        text = f"نتیجه [۱]:\n```json\n{json.dumps(good)}\n```\n{json.dumps({**good, 'site_url': 'sc-domain:other.com'})}"
        result = fetch.import_text("test", text)
        self.assertEqual((result["saved"], len(result["errors"])), (["daily"], 1))

    def test_raw_file_dropped_in_folder(self):
        raw = {"site_url": SITE, "range": ["2026-01-01", "2026-01-28"], "striking_distance": []}
        (TMP / "projects/test/snapshots/opportunities.json").write_text(json.dumps(raw))
        (TMP / "projects/test/snapshots/broken.json").write_text("{")
        self.assertEqual([s["meta"]["kind"] for s in ws.list_snapshots("test")], ["opportunities"])

    def test_mcp_fetch_uses_cache(self):
        httpd, url = serve(FakeMcp)
        os.environ.update(MARKETMETRIK_MCP_URL=url, MARKETMETRIK_MCP_HEADER="X-Api-Key: k")
        try:
            CALLS.clear()
            span = fetch.periods(28, today=date(2026, 2, 1))
            self.assertEqual(span, {"current": ["2026-01-03", "2026-01-30"], "previous": ["2025-12-06", "2026-01-02"]})
            cached = [fetch.fetch("test", "pages", span)["from_cache"] for _ in range(2)]
            self.assertEqual((cached, len(CALLS)), ([False, True], 1))
            fetch.fetch("test", "pages", span, force=True)
            self.assertEqual(len(CALLS), 2)
            fetch.fetch("test", "keyword_current", span, query="c++ (x)")
            self.assertEqual(CALLS[-1]["arguments"]["query_regex"], r"^c\+\+ \(x\)$")
            with self.assertRaises(ws.WorkspaceError):
                mcp_client.call("gsc_disconnect", {})
            self.assertEqual(len(CALLS), 3)
        finally:
            httpd.shutdown()
            del os.environ["MARKETMETRIK_MCP_URL"], os.environ["MARKETMETRIK_MCP_HEADER"]


class FakeOauth(BaseHTTPRequestHandler):
    """سرور MCP با ورود مرورگری. مثل تریبون نشانی مشخصات در پاسخ 401 وجود ندارد؛ PKCE، resource و چرخش توکن را واقعاً بررسی می‌کند."""
    codes, access, renew, tools, change = {}, "", "", [], {}

    def reply(self, status, data=None, **headers):
        body = json.dumps(data or {}).encode()
        self.send_response(status)
        for name, value in {"Content-Type": "application/json", "Content-Length": str(len(body)), **headers}.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        cls, base = FakeOauth, f"http://{self.headers['Host']}"
        path, _, query = self.path.partition("?")
        if path == "/.well-known/oauth-protected-resource":
            return self.reply(200, {"resource": base, "authorization_servers": [base], "scopes_supported": ["mcp"], **cls.change})
        if path == "/.well-known/oauth-authorization-server":
            return self.reply(200, {"issuer": base, "authorization_endpoint": f"{base}/authorize", "token_endpoint": f"{base}/token",
                                    "registration_endpoint": f"{base}/register", "code_challenge_methods_supported": ["S256"], **cls.change})
        if path == "/authorize":
            asked = {k: v[0] for k, v in server.parse_qs(query).items()}
            assert asked["client_id"] == "c1" and asked["resource"] == base
            cls.codes["code1"] = asked
            return self.reply(302, Location=f"{asked['redirect_uri']}?code=code1&state={asked['state']}")
        self.reply(404)

    def do_POST(self):
        cls, raw = FakeOauth, self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/register":
            assert json.loads(raw)["redirect_uris"][0].endswith("/oauth/callback")
            return self.reply(201, {"client_id": "c1"})
        if self.path == "/token":
            form = {k: v[0] for k, v in server.parse_qs(raw.decode()).items()}
            if form["grant_type"] == "authorization_code":
                asked = cls.codes.pop(form["code"])
                proof = server.base64.urlsafe_b64encode(server.hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
                good = proof == asked["code_challenge"] and form["redirect_uri"] == asked["redirect_uri"]
            else:
                good = form["refresh_token"] == cls.renew
            if not good:
                return self.reply(400, {"error": "invalid_grant"})
            cls.count = getattr(cls, "count", 0) + 1
            cls.access, cls.renew = f"secret-access-{cls.count}", f"secret-renew-{cls.count}"
            return self.reply(200, {"access_token": cls.access, "token_type": "Bearer", "refresh_token": cls.renew, "expires_in": 3600})
        if not cls.access or self.headers["Authorization"] != f"Bearer {cls.access}":
            return self.reply(401, WWW_Authenticate=f'Bearer scope="mcp", resource_metadata="http://{self.headers["Host"]}/.well-known/oauth-protected-resource/mcp"')
        message = json.loads(raw)
        if message["method"] == "tools/call":
            cls.tools.append(message["params"]["name"])
        self.reply(200, {"jsonrpc": "2.0", "id": message.get("id"), "result": {"content": [{"type": "text", "text": '{"items": []}'}]}})


class FakeSignal(BaseHTTPRequestHandler):
    """سئو سیگنال ساختگی با همان ساختار پاسخ واقعی."""
    fail = False

    def do_POST(self):
        message = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.headers["X-Api-Key"] == "a@b.c:tok"
        params = message.get("params", {})
        reply = {"ok": True, "data": [{"id": "1"}]}
        if message["method"] == "tools/call" and params["name"] != "gsc_sites":
            CALLS.append(params)
            asked = params["arguments"].get("keywords") or ["كفش كوه", "کفش کوه چیست"]
            reply = {"ok": True, "data": {"keyword_list": [{"word": w, "search_volume": 100 * (i + 1), "competition": "معمولی"} for i, w in enumerate(asked[:2])],
                                          "intent_keywords": [{"word": "خرید کفش کوه", "search_volume": 50, "competition": 0}], "related_keywords": []},
                     "meta": {"daily": {"remaining": 90}, "plan_limit": 1000, "plan_usage": 10}}
        result = {"content": [{"type": "text", "text": json.dumps(reply)}]}
        if FakeSignal.fail and message["method"] == "tools/call":
            result = {"isError": True, "content": [{"type": "text", "text": json.dumps({"ok": False, "error": {"message": "x", "hint": {"tell_user": "سقف امروز پر شده است."}}})}]}
        body = json.dumps({"jsonrpc": "2.0", "id": message.get("id"), "result": result}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class Keywords(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(TMP / "projects/test", ignore_errors=True)
        (TMP / ".connections.json").unlink(missing_ok=True)
        ws.create_project({"slug": "test", "name": "تست", "site_url": SITE, "language": "fa", "brand_terms": "کوه‌یار"})

    def find(self, keyword):
        return next(c for c in kw.view("test")["clusters"] if keyword in [k["keyword"] for k in c["keywords"]])

    def test_grouping_by_intent(self):
        kw.import_text("test", "خرید کفش کوه\nقیمت کفش کوه\nکفش‌های کوه\nکفش کوه چیست\nبهترین کفش کوه\nکفش کوه تهران\nفروشگاه کوهیار")
        self.assertEqual({k["keyword"] for k in self.find("خرید کفش کوه")["keywords"]}, {"خرید کفش کوه", "قیمت کفش کوه", "کفش‌های کوه"})
        self.assertEqual([self.find(k)["intent"] for k in ("خرید کفش کوه", "کفش کوه چیست", "بهترین کفش کوه", "کفش کوه تهران", "فروشگاه کوهیار")],
                         ["تراکنشی", "اطلاعاتی", "تجاری", "محلی", "ناوبری"])
        german = [clusters.analyse(k) for k in ("e-bike kaufen", "e-bike test", "was ist ein e-bike", "e-bike wien")]
        self.assertEqual([g["bucket"] for g in german], ["deal", "best", "info", "local"])

    def test_targets(self):
        row = lambda q, p, i, pos: {"query": q, "page": "https://test.com" + p, "clicks": 1, "impressions": i, "position": pos}  # noqa: E731
        kw.load_gsc("test", [row("کفش کوه", "/product-category/shoes/", 100, 3), row("کفش کوه مردانه", "/product-category/shoes/", 90, 8),
                             row("خرید چادر", "/blog/tent/", 80, 9), row("خرید چادر", "/product-category/tents/", 30, 15), row("خرید طناب", "/", 70, 12), row("کم", "/x/", 2, 1)],
                    ["2026-01-01", "2026-03-31"])
        shoes = self.find("کفش کوه")
        self.assertEqual(shoes, self.find("کفش کوه مردانه"))   # یک صفحه برای هر دو: ادغام با شاهد
        self.assertEqual((shoes["target_url"], shoes["url_status"], shoes["position"]), ("https://test.com/product-category/shoes/", "موجود", 5.4))
        tent, rope = self.find("خرید چادر"), self.find("خرید طناب")
        self.assertEqual((tent["target_url"], tent["issues"]), ("https://test.com/product-category/tents/", ["intent_mismatch", "cannibalization"]))
        self.assertEqual((rope["work_type"], rope["issues"]), ("جدید", ["homepage_targeting"]))
        targets = [c["target_url"] for c in kw.view("test")["clusters"]]
        self.assertEqual(len(targets), len(set(targets)))
        self.assertEqual(kw.view("test")["count"], 4)

    def test_content_site_follows_ranking_page(self):
        row = lambda q, i: {"query": q, "page": "https://test.com/blog/telegram/", "clicks": 1, "impressions": i, "position": 6}  # noqa: E731
        kw.import_text("test", "تلگرام ویندوز")
        kw.edit_cluster("test", self.find("تلگرام ویندوز")["id"], {"priority": 3})
        kw.load_gsc("test", [row("تلگرام ویندوز", 900), row("تلگرام لپ تاپ", 500), row("نحوه نصب تلگرام", 300)], ["2026-01-01", "2026-03-31"])
        found = kw.view("test")
        self.assertEqual((len(found["clusters"]), found["issues"]), (1, []))
        item = found["clusters"][0]
        self.assertEqual((item["section"], item["work_type"], item["intent"], item["priority"]), ("بلاگ", "بهینه‌سازی سریع", "اطلاعاتی", 3))
        kw.edit_cluster("test", item["id"], {"priority": 1})
        self.assertEqual(kw.view("test")["clusters"][0]["priority"], 1)

    def test_pages_without_crawling(self):
        xml = '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://test.com/%da%a9%d8%aa/</loc><image:loc>https://test.com/a.jpg</image:loc></url></urlset>'
        rendered = "URL Images Last Mod.\nhttps://test.com/کت/\t3\t2026-01-01\nhttps://test.com/b/ 0 2026-01-01\nhttps://other.com/c/"
        self.assertEqual(kw.pages_from_text("test", xml)["added"], 1)
        self.assertEqual(kw.pages_from_text("test", rendered), {"found": 2, "added": 1, "failed": 0})
        self.assertEqual(kw.load("test")["pages"], ["https://test.com/%DA%A9%D8%AA/", "https://test.com/b/"])
        with self.assertRaisesRegex(ws.WorkspaceError, "فهرستِ نقشه"):
            kw.pages_from_text("test", "https://test.com/category-sitemap.xml")
        httpd, url = serve(FakeMcp)
        os.environ.update(MARKETMETRIK_MCP_URL=url, MARKETMETRIK_MCP_HEADER="X-Api-Key: k")
        try:
            self.assertEqual(kw.pages_from_gsc("test")["added"], 1)
        finally:
            httpd.shutdown()
            del os.environ["MARKETMETRIK_MCP_URL"], os.environ["MARKETMETRIK_MCP_HEADER"]

        def blocked(project, url):
            raise urllib.error.HTTPError(url, 418, "", {}, None)
        original, kw._get = kw._get, blocked
        try:
            with self.assertRaisesRegex(ws.WorkspaceError, "فایروال"):
                kw.read_sitemap("test", "https://test.com/category-sitemap.xml")
        finally:
            kw._get = original

    def test_sitemap_index(self):
        files = {"https://test.com/sitemap.xml": b"<sitemapindex><loc>https://test.com/a.xml</loc></sitemapindex>",
                 "https://test.com/a.xml": "<urlset><loc>https://test.com/x/?a=1&amp;b=2</loc><loc>https://test.com/p.jpg</loc><loc>https://other.com/</loc></urlset>".encode()}
        original, kw._get = kw._get, lambda project, url: files[url]
        try:
            self.assertEqual(kw.read_sitemap("test"), {"found": 2, "added": 1, "failed": 0})
        finally:
            kw._get = original
        self.assertEqual(kw.load("test")["pages"], ["https://test.com/x/?a=1&b=2"])

    def test_edits_survive_and_are_checked(self):
        kw.import_text("test", "خرید کفش کوه")
        cid = self.find("خرید کفش کوه")["id"]
        kw.edit_cluster("test", cid, {"target_url": "https://www.test.com/a/", "status": "تأییدشده", "priority": 3})
        kw.import_text("test", "قیمت کفش کوه")
        kept = self.find("قیمت کفش کوه")
        self.assertEqual((kept["target_url"], kept["status"], kept["priority"]), ("https://www.test.com/a/", "تأییدشده", 3))
        for bad in ({"target_url": "https://other.com/"}, {"target_url": "javascript:x"}, {"status": "x"}):
            with self.assertRaises(ws.WorkspaceError):
                kw.edit_cluster("test", cid, bad)

    def test_import_tables(self):
        kw.import_text("test", "Keyword;Search volume\nWanderschuhe;1.300\nWanderschuhe Damen;90")
        self.assertEqual(self.find("Wanderschuhe")["volume"], 1300)
        reviewed = "اصلاح‌ها:\n\n| keyword | cluster | section | target_url |\n|---|---|---|---|\n| Wanderschuhe Damen | Schuhe | دسته | `/schuhe/` |\n| Wanderschuhe | Schuhe | دسته | https://evil.com/ |"
        self.assertEqual(kw.import_text("test", reviewed)["clustered"], 2)
        merged = self.find("Wanderschuhe")
        self.assertEqual((merged["name"], merged["target_url"], len(merged["keywords"])), ("Schuhe", "/schuhe/", 2))
        self.assertEqual(kw.import_text("test", "https://test.com/a/\nhttps://other.com/b/")["pages"], 1)

    def test_seosignal_connection_cache_and_errors(self):
        httpd, url = serve(FakeSignal)
        try:
            CALLS.clear()
            FakeSignal.fail = True
            with self.assertRaisesRegex(ws.WorkspaceError, "سقف امروز"):
                mcp_client.connect("seosignal", url, "a@b.c:tok")
            self.assertFalse(mcp_client.configured("seosignal"))
            FakeSignal.fail = False
            self.assertEqual(mcp_client.connect("seosignal", url, "a@b.c:tok"), 1)
            self.assertEqual((TMP / ".connections.json").stat().st_mode & 0o777, 0o600)
            self.assertNotIn("tok", json.dumps(server.state({})))
            first, second = (kw.research("test", "کفش کوه", "similar") for _ in range(2))
            self.assertEqual((first["from_cache"], second["from_cache"], len(CALLS)), (False, True, 1))
            self.assertEqual([r["keyword"] for r in first["rows"]], ["کفش کوه چیست", "کفش کوه", "خرید کفش کوه"])
            kw.add("test", first["rows"][:1])
            kw.import_text("test", "چادر\nطناب\nزیرانداز")
            self.assertEqual(kw.fill_volumes("test"), {"filled": 2, "asked": 3, "left": 0})
            self.assertEqual(kw.fill_volumes("test")["asked"], 0)   # عبارت بی‌نتیجه دوباره سهمیه مصرف نمی‌کند
            with self.assertRaises(ws.WorkspaceError):
                mcp_client.call("reportage_buyer", {}, "seosignal")
        finally:
            httpd.shutdown()
            (TMP / ".connections.json").unlink(missing_ok=True)

    def test_sitemap_stays_on_public_project_domain(self):
        project = ws.load_project("test")
        for url in ("https://other.com/sitemap.xml", "file:///etc/passwd", "http://localhost/x"):
            with self.assertRaises(ws.WorkspaceError):
                kw._check_public(project, url)
        with self.assertRaisesRegex(ws.WorkspaceError, "داخلی"):
            original, kw.socket.getaddrinfo = kw.socket.getaddrinfo, lambda *a: [(0, 0, 0, "", ("172.18.0.2", 443))]
            try:
                kw._check_public(project, "https://test.com/sitemap.xml")
            finally:
                kw.socket.getaddrinfo = original

    def test_brief_marks_cluster(self):
        kw.import_text("test", "خرید کفش کوه")
        cid = self.find("خرید کفش کوه")["id"]
        text = pc.export_pack("test", {"playbook": "category-brief", "cluster": cid})["markdown"]
        self.assertIn("خوشهٔ «خرید کفش کوه»", text)
        self.assertNotRegex(text, r"\{\{|\}\}")
        self.assertEqual(self.find("خرید کفش کوه")["status"], "بریف آماده")


class Http(unittest.TestCase):
    def test_security(self):
        httpd, url = serve(server.Handler)

        def status(path, headers=None, data=None):
            try:
                return urllib.request.urlopen(urllib.request.Request(url + path, data, headers or {})).status
            except urllib.error.HTTPError as exc:
                exc.close()
                return exc.code
        self.assertEqual(status("/api/state"), 200)
        self.assertEqual(status("/api/state", {"Host": "evil.com"}), 403)
        self.assertEqual(status("/api/projects", {"Origin": "https://evil.com", "Content-Type": "application/json"}, b"{}"), 403)
        self.assertEqual(status("/api/projects", {"Content-Type": "text/plain"}, b"{}"), 403)
        self.assertEqual(status("/../server.py"), 404)
        self.assertEqual(status("/exports/%2e%2e/AGENTS.md"), 404)
        httpd.shutdown()

    def test_browser_login(self):
        remote, far = serve(FakeOauth)
        httpd, url = serve(server.Handler)
        saved = lambda: json.loads((TMP / ".connections.json").read_text("utf-8"))["triboon"]

        def get(address, data=None):
            request = urllib.request.Request(address, json.dumps(data).encode() if data is not None else None, {"Content-Type": "application/json"} if data is not None else {})
            try:
                with oauth.OPENER.open(request) as response:
                    return response.status, response.read().decode(), response.headers
            except urllib.error.HTTPError as exc:
                with exc:
                    return exc.code, exc.read().decode(), exc.headers
        begin = lambda: json.loads(get(f"{url}/api/connections/triboon", {"url": f"{far}/mcp"})[1])
        try:
            back = get(begin()["login"])[2]["Location"]
            self.assertTrue(back.startswith(f"{url}/oauth/callback?code="))
            self.assertFalse(mcp_client.configured("triboon"))
            status, _, headers = get(back)
            self.assertEqual((status, headers["Location"]), (303, "/#/connections"))
            result = lambda: json.loads(get(f"{url}/api/login-result")[1])["result"]
            self.assertEqual([result(), result()], [{"ok": True, "server": "triboon"}, None])
            self.assertEqual((TMP / ".connections.json").stat().st_mode & 0o777, 0o600)
            state = get(f"{url}/api/state")[1]
            self.assertIn('"logins": ["triboon"]', state)
            self.assertNotIn("secret", state)
            get(back)  # همان نشانی برگشت دوباره پذیرفته نمی‌شود
            self.assertFalse(result()["ok"])
            # توکن رو به پایان، و توکنی که سرور زودتر باطل کرده، هر دو بی‌صدا تازه می‌شوند
            ws.save_connection("triboon", saved()["url"], "", {**saved()["grant"], "until": 1})
            mcp_client.call("search_plans", {}, "triboon")
            self.assertEqual(saved()["grant"]["access"], "secret-access-2")
            FakeOauth.access = "revoked"
            mcp_client.call("search_plans", {}, "triboon")
            self.assertEqual(saved()["grant"]["access"], "secret-access-3")
            with self.assertRaises(ws.WorkspaceError):
                mcp_client.call("create_cart", {}, "triboon")
            self.assertEqual(set(FakeOauth.tools), {"list_taxonomy", "search_plans"})
            FakeOauth.access = FakeOauth.renew = "gone"
            with self.assertRaisesRegex(ws.WorkspaceError, "دوباره وارد شوید"):
                mcp_client.call("search_plans", {}, "triboon")
            self.assertIn("login", json.loads(get(f"{url}/api/connections/triboon", {})[1]))  # ورود دوباره بدون نوشتن آدرس
            for change in ({"resource": "https://other.com/mcp"}, {"code_challenge_methods_supported": ["plain"]}, {"issuer": "https://other.com"}, {"token_endpoint": "http://10.0.0.5/token"}):
                FakeOauth.change = change
                self.assertIn("error", begin(), change)
            for address in ("https://10.0.0.5/x", "http://site.com/x", "javascript:alert(1)", "https://user@site.com/x", "http://127.0.0.1:1/x"):
                with self.assertRaises(ws.WorkspaceError):
                    oauth._check(address, False)
        finally:
            FakeOauth.change = {}
            remote.shutdown()
            httpd.shutdown()
            (TMP / ".connections.json").unlink(missing_ok=True)

    def test_server_mode_needs_password(self):
        httpd, url = serve(server.Handler)
        httpd.password = "a-long-password"
        os.environ["ALLOWED_HOSTS"] = "seo.test"

        def status(path, password=None, **headers):
            if password:
                headers["Authorization"] = "Basic " + server.base64.b64encode(f"me:{password}".encode()).decode()
            try:
                return urllib.request.urlopen(urllib.request.Request(url + path, headers={"Host": "seo.test", **headers})).status
            except urllib.error.HTTPError as exc:
                exc.close()
                return exc.code
        try:
            self.assertEqual([status("/healthz"), status("/"), status("/api/state"), status("/exports/x.md"), status("/oauth/callback?code=x&state=y")], [200, 401, 401, 401, 401])
            self.assertEqual([status("/api/state", "wrong"), status("/api/state", "a-long-password")], [401, 200])
            self.assertEqual(status("/api/state", "a-long-password", Origin="https://evil.com"), 403)
        finally:
            del os.environ["ALLOWED_HOSTS"]
            httpd.shutdown()


if __name__ == "__main__":
    unittest.main()
