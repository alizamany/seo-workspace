"""python -m unittest discover tests"""
import base64
import hashlib
import io
import json
import re
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

REPO = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp())
for name in ("projects/sample-site", "playbooks", "templates"):
    shutil.copytree(REPO / name, TMP / name)
shutil.copy(REPO / "AGENTS.md", TMP)
os.environ["SEO_WORKSPACE_ROOT"] = str(TMP)
sys.path[:0] = [str(REPO / "scripts"), str(REPO / "app")]

import actions  # noqa: E402
import agent  # noqa: E402
import answers  # noqa: E402
import auto  # noqa: E402
import backup  # noqa: E402
import client_report  # noqa: E402
import clusters  # noqa: E402
import connect as connector  # noqa: E402
import content  # noqa: E402
import fetch  # noqa: E402
import focus  # noqa: E402
import followup  # noqa: E402
import intake  # noqa: E402
import keywords as kw  # noqa: E402
import links  # noqa: E402
import mcp_client  # noqa: E402
import models  # noqa: E402
import nextstep  # noqa: E402
import normalize as nz  # noqa: E402
import oauth  # noqa: E402
import onpage  # noqa: E402
import pack_context as pc  # noqa: E402
import ranks  # noqa: E402
import render_html  # noqa: E402
import reportage  # noqa: E402
import structure  # noqa: E402
import review  # noqa: E402
import rollout  # noqa: E402
import runs  # noqa: E402
import schedule  # noqa: E402
import server  # noqa: E402
import tasks  # noqa: E402
import tracker  # noqa: E402
import users  # noqa: E402
import wordpress  # noqa: E402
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

    def test_each_page_of_a_query_comes_once(self):
        """املای دیگرِ عبارت، صفحه را دوباره نمی‌آورد و لینک پرش نمایش را دوبرابر نمی‌کند."""
        row = lambda query, path, clicks, views, position: {"query": query, "page": f"https://x.com{path}", "clicks": clicks, "impressions": views, "ctr": 0, "position": position}
        rows = [row("کفش کوه", "/", 17, 800, 12.0), row("كفش‌کوه", "/", 0, 200, 10.0), row("کفش کوه", "/#toc", 1, 90, 12.0), row("کفش کوه", "/shoes/", 1, 250, 15.9), row("چادر", "/tents/", 5, 90, 3.0)]
        found = nz.keyword_view("sample-site", "کفش کوه", {"view": None, "queries": {k: [] for k in ("losers", "winners", "new")}, "query_page": rows})["pages"]
        self.assertEqual(found["previous"], None)
        self.assertEqual(found["current"], [{"page": "https://x.com/", "clicks": 18, "impressions": 1000, "ctr": 1.8, "position": 11.6}, {"page": "https://x.com/shoes/", "clicks": 1, "impressions": 250, "ctr": 0.4, "position": 15.9}])

    def test_cannibalization_groups_variants_and_ignores_fragments(self):
        row = lambda q, p, i: {"query": q, "page": p, "clicks": 1, "impressions": i, "position": 5}  # noqa: E731
        cases = nz.cannibalization_view(None, {"top_rows": [
            row("کوله پشتی", "https://a/1", 60), row("کوله‌پشتی", "https://a/2", 40),
            row("چادر", "https://a/1#x", 50), row("چادر", "https://a/1", 50),
            row("طناب", "https://a/1", 95), row("طناب", "https://a/2", 5)]}, 30)
        self.assertEqual([(c["query"], c["strength"]) for c in cases], [("کوله پشتی", "قوی"), ("طناب", "ضعیف")])

    def test_vanished_row_is_listed_once(self):
        row = lambda name, before, now: {"page": f"https://test.com/{name}/", "clicks_prev": before, "clicks_cur": now, "clicks_delta": now - before, "impr_prev": 90, "impr_cur": 9 * now, "impr_delta": 9 * now - 90, "pos_prev": 4, "pos_cur": None if not now else 5, "pos_delta": None}
        gone, less = row("gone", 30, 0), row("less", 20, 12)
        found = nz.compare_view({"losers": [gone, less], "lost": [gone], "winners": [], "new": []}, "page")
        self.assertEqual([(r["url"], r["clicks_delta"]) for r in found["losers"]], [(gone["page"], -30), (less["page"], -8)])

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
        reportage.choose("sample-site", made, {"host": "media.com", "follow": 2})
        reportage.suggest_anchors("sample-site", made)
        reportage.set_title("sample-site", made, "media.com", "راهنمای کفش")
        brief = answers.add("sample-site", "reportage-brief", tasks.subject("sample-site", {"playbook": "reportage-brief", "reportage": made}), "بریف")["id"]
        self.addCleanup(answers.remove, "sample-site", brief)
        reportage.approve("sample-site", made, "media.com", brief)
        with self.assertRaisesRegex(ws.WorkspaceError, "اول در «ممیزی فنی»"):  # بدون ممیزی داده‌ای برای این تسک نیست؛ بسته‌اش در test_audit.py سنجیده می‌شود
            pc.build_pack("sample-site", {"playbook": "technical-audit"})
        for book in (b for b in pc.load_playbooks() if b["id"] != "technical-audit"):
            needed = {"query": "خرید کفش کوهنوردی", "url": "https://example.com/product-category/hiking-shoes/"} | ({"cluster": kw.view("sample-site")["clusters"][0]["id"]} if "cluster" in book["required"] else {}) | ({"reportage": made} if "reportage" in book["required"] else {})
            for options in (needed, {}):
                if book["required"] and not options:
                    with self.assertRaises(ws.WorkspaceError):
                        pc.build_pack("sample-site", {"playbook": book["id"]})
                    continue
                text = pc.build_pack("sample-site", {"playbook": book["id"], **options})["markdown"]
                self.assertNotRegex(text, r"\{\{|\}\}|\[خالی\]|<!--(?!more-->)")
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
        self.assertEqual([s["id"] for s in flow["steps"]], ["context", "seeds", "keywords", "rivals", "map", "structure", "site", "brief", "content", "gsc", "follow"])
        for book in ("seed-ideas", "site-structure"):
            self.assertIn("هنوز در سرچ کنسول داده ندارد" if book == "site-structure" else "متن کارفرما", pc.build_pack("test", {"playbook": book})["markdown"])
        for blocked in (lambda: kw.from_gsc("test"), lambda: fetch.fetch("test", "daily", fetch.periods(28))):
            with self.assertRaises(ws.WorkspaceError):
                blocked()

    def steps(self):
        return {s["id"]: s for s in intake.workflow("test")["steps"]}

    def test_stages_follow_real_work(self):
        self.make(mode="new", gsc="no")
        steps = self.steps()
        self.assertFalse(any(s["done"] for s in steps.values()))
        self.assertEqual((steps["map"]["needs"], steps["keywords"]["needs"]), ("keywords", ""))
        # جدول مدل بذر را کامل می‌کند، ولی تحقیق کلمه هنوز انجام نشده است
        kw.import_text("test", "| keyword |\n|---|\n| کفش کوه |\n| کوله پشتی |")
        steps = self.steps()
        self.assertEqual([steps[k]["done"] for k in ("seeds", "keywords", "map")], [True, False, False])
        original, mcp_client.call = mcp_client.call, lambda tool, args, server="marketmetrik": {"ok": True, "data": {
            "keyword_list": [{"word": "کفش کوه مردانه", "search_volume": 500}], "domain_ctr": {"domain": ["www.rival.com (35%)", "test.com (20%)", "fa.wikipedia.org (5%)", "سایر (40%)"]}}}
        try:
            kw.research("test", "کفش کوه", "similar")
            found = kw.view("test")["rivals"]
            self.assertEqual([(r["host"], r["general"], r["looked"]) for r in found], [("rival.com", False, False), ("fa.wikipedia.org", True, False)])
            self.assertEqual(found[0]["searches"], [{"seed": "کفش کوه", "share": 35}])
            self.assertEqual([self.steps()[k]["done"] for k in ("keywords", "rivals")], [True, False])
            for bad in ("سایر (12%)", "رقیب ما", ""):
                with self.assertRaises(ws.WorkspaceError):
                    kw.research("test", bad, "competitor")
            self.assertFalse(self.steps()["rivals"]["done"])
            self.assertEqual(kw.research("test", "https://www.Rival.com/page (35%)", "competitor")["seed"], "rival.com")
            self.assertTrue(kw.view("test")["rivals"][0]["looked"])
        finally:
            mcp_client.call = original
        self.assertTrue(self.steps()["rivals"]["done"])
        ids = [c["id"] for c in kw.view("test")["clusters"]]
        kw.edit_cluster("test", ids[0], {"status": "منتشرشده"})
        self.assertEqual(kw.approve("test", ids + ["نیست"])["approved"], len(ids) - 1)
        self.assertEqual({c["status"] for c in kw.view("test")["clusters"]}, {"منتشرشده", "تأییدشده"})
        self.assertTrue(self.steps()["map"]["done"])

    def test_rival_names_become_plain_domains(self):
        for text, host in (("rival.example (11%)", "rival.example"), ("https://www.a-b.co.uk/x?y=1", "a-b.co.uk"), ("a.com، توضیح", "a.com"), ("xn--mgb.xn--mgba3a4f16a", "xn--mgb.xn--mgba3a4f16a"),
                           ("سایر (12%)", ""), ("شرکت نمونه", ""), ("3.5", ""), (None, "")):
            self.assertEqual(kw.host_of(text), host)

    def looked(self, kind, seed, rows):
        """یک تحقیق ذخیره‌شده، بدون صدا زدن سئو سیگنال."""
        folder = ws.project_dir("test") / "research"
        folder.mkdir(exist_ok=True)
        (folder / f"{len(list(folder.iterdir()))}.json").write_text(json.dumps({"at": "2026-12-20T00:00:00+00:00", "seed": seed, "kind": kind, "rivals": [], "trend": [], "rows": rows}), "utf-8")

    def groups(self):
        return {c["name"]: [k["keyword"] for k in c["keywords"][1:]] for c in kw.view("test")["clusters"]}

    def test_price_time_words_do_not_make_a_page(self):
        self.make(mode="new", gsc="no")
        kw.import_text("test", "keyword,volume\nکفش کوه,900\nقیمت روز کفش کوه,90\nقیمت امروز کفش کوه,80\nقیمت هر تن کفش کوه,70\nقیمت کفش کوه ۱۴۰۵,60\nبرنامه روز کوه,50")
        self.assertEqual({k: len(v) for k, v in self.groups().items()}, {"کفش کوه": 4, "برنامه روز کوه": 0})

    def test_rival_pages_join_clusters(self):
        self.make(mode="new", gsc="no")
        kw.import_text("test", "keyword,volume\nکفش کوه,900\nپوتین کوه,500\nکفش کوه بچگانه,300\nکوله کوه,200\nچراغ پیشانی,150\nکفش کوه چیست,100\nهدلامپ,90")
        page = lambda word, rank, path: {"keyword": word, "volume": 1, "rank": rank, "page": path}
        self.looked("competitor", "a.com", [page("کفش کوه", 2, "/shoes/"), page("پوتین کوه", 4, "/shoes/"), page("کفش کوه بچگانه", 9, "/shoes/"), page("کوله کوه", 3, "/"), page("چراغ پیشانی", 5, "/lamp"),
                                            page("کفش کوه چیست", 1, "/shoes/"), page("هدلامپ", 8, "/lamp/")])
        # یک رقیب: فقط وقتی هر دو بالای نتایج‌اند و واژهٔ مشترک دارند؛ صفحهٔ اصلی شاهد نیست
        self.assertEqual(self.groups(), {"کفش کوه": ["پوتین کوه"], "کفش کوه بچگانه": [], "کوله کوه": [], "چراغ پیشانی": [], "کفش کوه چیست": [], "هدلامپ": []})
        self.looked("competitor", "b.com", [page("چراغ پیشانی", 7, "/headlamp"), page("هدلامپ", 9, "https://b.com/headlamp/?x=1"), page("کفش کوه", 1, "/s/"), page("کفش کوه چیست", 3, "/s/"), page("کفش کوه بچگانه", 3, "/kids/")])
        self.assertEqual(self.groups()["چراغ پیشانی"], ["هدلامپ"])
        view = kw.view("test")
        self.assertEqual([(i["type"], i["keywords"]) for i in view["issues"]], [("same_results", "کفش کوه چیست")])
        self.assertIn("a.com", next(k for c in view["clusters"] for k in c["keywords"] if k["keyword"] == "هدلامپ")["joined"])
        # رقیب سوم دو صفحهٔ جدا دارد، ولی هنوز دو به یک یکی‌اند؛ با رقیب چهارم برابر می‌شوند و جدا می‌مانند
        for host, count in (("c.com", 1), ("d.com", 0)):
            self.looked("competitor", host, [page("چراغ پیشانی", 1, "/one/"), page("هدلامپ", 1, "/two/")])
            self.assertEqual(len(self.groups()["چراغ پیشانی"]), count)

    def test_shared_results_join_but_settled_clusters_stay(self):
        self.make(mode="new", gsc="no")
        kw.import_text("test", "keyword,volume\nکفش کوه,900\nپوتین طبیعت گردی,500\nبوت زمستانی,300")
        near = [{"keyword": "پوتین طبیعت گردی", "similarity": 6}, {"keyword": "بوت زمستانی", "similarity": 3}, {"keyword": "کفش کوه", "similarity": 10}]
        kw.approve("test", [next(c["id"] for c in kw.view("test")["clusters"] if c["name"] == "پوتین طبیعت گردی")])
        self.looked("topical", "کفش كوه", near)
        self.assertEqual(len(self.groups()), 3)
        self.assertEqual([i["type"] for i in kw.view("test")["issues"] if i["type"] != "no_data"], ["same_results"])
        store = kw.load("test")
        store["clusters"] = {}
        kw._save("test", store)
        self.assertEqual(self.groups(), {"کفش کوه": ["پوتین طبیعت گردی"], "بوت زمستانی": []})

    def test_own_pages_outweigh_rivals(self):
        rows = {k: {"keyword": k, "variants": [k], "volume": 10, "sources": [], "pages": [{"page": f"https://test.com/{n}/", "impressions": 50, "clicks": 1, "position": 8}]} for n, k in (("a", "کفش کوه"), ("b", "پوتین کوه"))}
        project = {"brand_terms": [], "language": "fa", "slug": "test", "min_impressions": 30}
        near = {"results": {"کفش کوه": {"پوتین کوه": 9}, "پوتین کوه": {"کفش کوه": 9}}}
        self.assertEqual(len(kw.clusters.build(project, {"keywords": rows, "clusters": {}, "pages": []}, near)["clusters"]), 2)
        for row in rows.values():
            row["pages"] = []
        self.assertEqual(len(kw.clusters.build(project, {"keywords": rows, "clusters": {}, "pages": []}, near)["clusters"]), 1)

    def test_unrelated_keywords_leave_the_map(self):
        self.make(mode="new", gsc="no")
        kw.import_text("test", "کفش کوه\nکفش عروس\nکفش مجلسی")
        kw.import_text("test", "| keyword | cluster | section | target_url |\n|---|---|---|---|\n| کفش عروس | `حذف شود` | سایر | |\n| کفش مجلسی | حذف شود | | |")
        view = kw.view("test")
        self.assertEqual(([c["name"] for c in view["clusters"]], sorted(k["keyword"] for k in view["junk"])), (["کفش کوه"], ["کفش عروس", "کفش مجلسی"]))
        self.assertEqual((view["count"], view["needs_volume"]), (3, 1))
        kw.approve("test", [c["id"] for c in view["clusters"]])
        self.assertEqual((self.steps()["map"]["done"], [b["name"] for b in intake.briefs("test")]), (True, ["کفش کوه"]))
        kw.move("test", [k["key"] for k in view["junk"]], "")
        self.assertEqual(len(kw.view("test")["clusters"]), 3)

    def test_merging_clusters_keeps_the_decided_one(self):
        self.make(mode="new", gsc="no")
        kw.import_text("test", "keyword,volume\nکفش کوه,900\nپوتین کوه,500\nچادر,100")
        ids = {c["name"]: c["id"] for c in kw.view("test")["clusters"]}
        kw.edit_cluster("test", ids["پوتین کوه"], {"status": "تأییدشده", "target_url": "/boots/"})
        with self.assertRaises(ws.WorkspaceError):
            kw.merge("test", [ids["چادر"]])
        with self.assertRaises(ws.WorkspaceError):
            kw.merge("test", list(ids.values()), "حذف شود")
        self.assertEqual(kw.merge("test", [ids["کفش کوه"], ids["پوتین کوه"]]), {"name": "کفش کوه", "merged": 2})
        item = next(c for c in kw.view("test")["clusters"] if c["name"] == "کفش کوه")
        self.assertEqual((len(item["keywords"]), item["status"], item["target_url"]), (2, "تأییدشده", "/boots/"))
        with self.assertRaises(ws.WorkspaceError):   # نام خوشهٔ دیگری که انتخاب نشده است
            kw.move("test", ["چادر"], "چادر")
            kw.import_text("test", "الف\nب")
            kw.merge("test", [c["id"] for c in kw.view("test")["clusters"] if c["name"] in ("الف", "ب")], "چادر")

    def test_stage_can_be_passed_and_returns_when_done(self):
        self.make(mode="new", gsc="no")
        self.assertTrue(intake.pass_step("test", "seeds")["steps"][1]["passed"])
        self.assertFalse(self.steps()["keywords"]["passed"])
        kw.import_text("test", "کفش کوه")
        self.assertEqual([self.steps()["seeds"][k] for k in ("done", "passed")], [True, False])
        with self.assertRaises(ws.WorkspaceError):
            intake.pass_step("test", "../x")

    ANSWER = """منطق دسته‌بندی…

| keyword | page_title | section | target_url | parent_url | wave |
|---|---|---|---|---|---|
| كفش كوه | کفش | دسته | `/shoes/` | / | 1 |
| کفش کوه زنانه | کفش زنانه | دسته | https://test.com/shoes/women/ | /shoes/ | موج ۲ |
| راهنمای خرید کفش کوه | راهنمای کفش | بلاگ | /blog/shoe-guide/ | /blog/ | 3 |
| کوله پشتی | - | سایر | - | - | - |
| چادر | چادر | دسته | https://evil.example/ | / | 1 |
| - | بلاگ | بلاگ | /blog/ | / | 1 |
| - | صفحهٔ اصلی | صفحه اصلی | / | - | 1 |

| از | به |
|---|---|
| راهنمای خرید کفش کوه | /shoes/ |
"""

    def site(self, text=None):
        self.make(mode="new", gsc="no")
        kw.import_text("test", "keyword,volume\nکفش کوه,900\nکفش کوه زنانه,300\nراهنمای خرید کفش کوه,200\nکوله پشتی,500\nچادر,100")
        return structure.import_answer("test", text or self.ANSWER)

    def page(self, title):
        return next(r for r in structure.view("test")["rows"] if r["title"] == title)

    def test_site_structure_comes_from_the_answer_table(self):
        self.assertEqual(self.site(), {"placed": 3, "extra": 1, "skipped": 1, "rejected": 1})
        self.assertEqual(len(kw.load("test")["keywords"]), 5)
        site = structure.view("test")
        self.assertEqual([(r["title"], r["label"], r["depth"], r["wave"], r["exists"]) for r in site["rows"]],
                         [("صفحهٔ اصلی", "/", 0, 1, False), ("کفش", "/shoes/", 1, 1, False), ("کفش زنانه", "/shoes/women/", 2, 2, False), ("چادر", "/چادر/", 1, 1, False),
                          ("بلاگ", "/blog/", 1, 1, False), ("راهنمای کفش", "/blog/shoe-guide/", 2, 3, False)])
        # آدرس سایت دیگر پذیرفته نمی‌شود و خوشه‌اش برای تصمیم کاربر می‌ماند
        self.assertEqual([(i["type"], [c["name"] for c in i["clusters"]]) for i in site["issues"] if i["type"] == "missing"], [("missing", ["چادر"])])
        self.assertEqual([c["name"] for c in site["skipped"]], ["کوله پشتی"])
        # همان جدول از بخش ورود دستی کلمات هم ساختار حساب می‌شود، نه عبارت تازه
        self.assertEqual(server.KEYWORD_ACTIONS["import"]("test", {"text": self.ANSWER})["placed"], 3)
        with self.assertRaises(ws.WorkspaceError):
            structure.import_answer("test", "| keyword | target_url |\n|---|---|\n| ناشناخته | /x/ |")

    def test_structure_is_done_only_when_approved(self):
        self.make(mode="new", gsc="no")
        kw.import_text("test", "کفش کوه\nکوله پشتی")
        pc.export_pack("test", {"playbook": "site-structure"})
        answers.add("test", "site-structure", "", "ساختار")
        step = self.steps()["structure"]
        self.assertEqual((step["tab"], step["done"], step["started"]), ("structure", False, False))
        structure.approve("test")
        self.assertTrue(self.steps()["structure"]["done"])
        self.assertEqual({r["label"] for r in structure.view("test")["rows"]}, {"/", "/کفش-کوه/", "/کوله-پشتی/"})
        # خوشه‌ای که بعد از تأیید اضافه شده، مرحله را دوباره باز می‌کند
        kw.import_text("test", "چادر")
        self.assertIn("1 خوشهٔ تازه", self.steps()["structure"]["state"])
        structure.place("test", [structure.view("test")["issues"][0]["clusters"][0]["id"]])
        self.assertTrue(self.steps()["structure"]["done"])

    def test_two_clusters_on_one_address_must_be_settled(self):
        self.site("| keyword | target_url |\n|---|---|\n| کفش کوه | /shoes/ |\n| کفش کوه زنانه | /Shoes |\n| راهنمای خرید کفش کوه | /guide/ |\n| کوله پشتی | /bags/ |\n| چادر | /tents/ |")
        issue = structure.view("test")["issues"][0]
        self.assertEqual((issue["type"], len(issue["clusters"])), ("same_url", 2))
        with self.assertRaises(ws.WorkspaceError):
            structure.approve("test")
        structure.save("test", {"key": issue["key"], "cluster": issue["clusters"][1]["id"], "url": "/shoes/women/"})
        self.assertEqual(self.page("کفش کوه زنانه")["parent"], "/shoes/")
        self.assertEqual(structure.approve("test")["pages"], 6)

    def test_moving_a_page_takes_its_children_along(self):
        self.site()
        shoes = self.page("کفش")["key"]
        for parent in (self.page("کفش زنانه")["key"], shoes):
            with self.assertRaises(ws.WorkspaceError):
                structure.save("test", {"key": shoes, "parent": parent})
        for url in ("/blog", "boots", "//evil.example/"):
            with self.assertRaises(ws.WorkspaceError):
                structure.save("test", {"key": shoes, "url": url})
        structure.save("test", {"key": shoes, "url": "/boots/", "wave": 3, "title": "بوت"})
        self.assertEqual((self.page("کفش زنانه")["parent"], self.page("کفش زنانه")["label"]), ("/boots/", "/boots/women/"))
        self.assertEqual([(i["title"], i["need"]) for i in structure.view("test")["issues"] if i["type"] == "late_parent"], [("بوت", 2)])
        structure.drop_page("test", "/blog/")
        self.assertEqual(self.page("راهنمای کفش")["parent"], "/")
        structure.skip("test", [self.page("بوت")["clusters"][0]["id"]], True)
        self.assertEqual(self.page("کفش زنانه")["parent"], "/")
        self.assertNotIn("کفش کوه", [b["name"] for b in intake.briefs("test")])

    def test_parent_loops_and_missing_parents_stay_visible(self):
        self.site("| keyword | target_url | parent_url |\n|---|---|---|\n| کفش کوه | /a/ | /b/ |\n| کفش کوه زنانه | /b/ | /a/ |\n| چادر | /c/ | /gone/ |")
        site = structure.view("test")
        self.assertEqual(len(site["rows"]), 6)
        self.assertEqual([(i["url"], i["titles"]) for i in site["issues"] if i["type"] == "lost_parent"], [("/gone/", ["چادر"])])

    def test_briefs_follow_the_structure(self):
        self.site()
        self.assertEqual([(b["name"], b["wave"]) for b in intake.briefs("test")], [("کفش کوه", 1), ("چادر", 1), ("کفش کوه زنانه", 2), ("راهنمای خرید کفش کوه", 3)])
        text = pc.build_pack("test", {"playbook": "category-brief", "cluster": self.page("کفش زنانه")["clusters"][0]["id"]})["markdown"]
        self.assertIn("| صفحهٔ والد | کفش (`/shoes/`) |", text)
        self.assertNotIn("کوله پشتی", text)
        again = pc.build_pack("test", {"playbook": "site-structure"})["markdown"]
        self.assertIn("با 4 خوشه", again)
        self.assertIn("## ساختار فعلی سایت", again)

    def test_structure_prompt_has_every_cluster(self):
        self.make(mode="new", gsc="no")
        words = ["".join(chr(0x628 + (i // 5**n) % 5) for n in range(4)) for i in range(120)]
        kw.import_text("test", "keyword\n" + "\n".join(words))
        pack = pc.build_pack("test", {"playbook": "site-structure"})
        self.assertEqual(pack["markdown"].count("\n| M-"), len(kw.view("test")["clusters"]))
        self.assertNotIn("ساختار فعلی سایت", pack["markdown"])
        self.assertNotIn("ساختار فعلی سایت", " ".join(pack["missing"]))

    def test_keyword_tables_in_long_answers(self):
        self.make()
        # جدول کپی‌شده از خود صفحهٔ مدل با Tab می‌آید و متن و جدول بعد از آن کلمه نیست
        kw.import_text("test", "مقدمه\nkeyword\tcluster\nکفش\tکفش\nکوله\tکوله\nلینک‌ها:\nاز\tبه\nالف\tب")
        self.assertEqual({k["keyword"] for k in kw.load("test")["keywords"].values()}, {"کفش", "کوله"})
        kw.import_text("test", "| عبارت | توضیح |\n|---|---|\n| نمونه | x |\n\n| keyword | cluster |\n|---|---|\n| چادر | چادر |\n\nموج دوم\n\n| keyword | cluster |\n|---|---|\n| زیرانداز | چادر |")
        self.assertEqual({k["keyword"] for k in kw.load("test")["keywords"].values()}, {"کفش", "کوله", "چادر", "زیرانداز"})

    def test_brief_queue_moves_on_after_an_answer(self):
        self.make(mode="new", gsc="no")
        kw.import_text("test", "keyword,volume\nکفش کوه,900\nکوله پشتی,500\nچادر,100")
        chosen = next(c for c in kw.view("test")["clusters"] if c["name"] == "چادر")
        kw.approve("test", [chosen["id"]])
        self.assertEqual([b["name"] for b in intake.briefs("test")], ["چادر", "کفش کوه", "کوله پشتی"])
        server.keep_answer({"playbook": "category-brief", "subject": "چادر", "text": "بریف", "cluster": chosen["id"]}, "test", "add")
        flow = intake.workflow("test")
        self.assertEqual([b["name"] for b in flow["next_briefs"]], ["کفش کوه", "کوله پشتی"])
        self.assertIn("1 از 3", next(s for s in flow["steps"] if s["id"] == "brief")["state"])
        # جواب پلی‌بوک دیگر، بریف خوشه حساب نمی‌شود
        server.keep_answer({"playbook": "map-review", "text": "x", "cluster": flow["next_briefs"][0]["id"]}, "test", "add")
        self.assertEqual(len(intake.workflow("test")["next_briefs"]), 2)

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
        reportage.suggest_anchors("test", made)
        reportage.set_title("test", made, "b.com", "عنوان")
        reportage.approve("test", made, "b.com", answers.add("test", "reportage-brief", tasks.subject("test", {"playbook": "reportage-brief", "reportage": made, "medium": "b.com"}), "بریف")["id"])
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
                proof = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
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
                             row("خرید چادر", "/blog/tent/", 180, 9), row("خرید چادر", "/product-category/tents/", 60, 15), row("خرید طناب", "/", 170, 12), row("کم", "/x/", 2, 1)],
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

    def test_word_forms_share_a_cluster_and_settled_ones_keep_their_id(self):
        kw.import_text("test", "keyword,volume\nکیف دانشگاهی,300\nکیف دانشگاه,90\nتولیدی کیف,50\nتولید کننده کیف,40\nبزرگترین تولیدی کیف,30\nکفش مشکی,20\nکفش مشک,10")
        names = sorted(sorted(k["keyword"] for k in c["keywords"]) for c in kw.view("test")["clusters"])
        self.assertEqual(names, [["بزرگترین تولیدی کیف", "تولید کننده کیف", "تولیدی کیف"], ["کفش مشک"], ["کفش مشکی"], ["کیف دانشگاه", "کیف دانشگاهی"]])
        # خوشهٔ کوچک‌تر وقتی تأیید شده باشد شناسه‌اش را نگه می‌دارد و صورت دیگر به آن می‌پیوندد
        (ws.project_dir("test") / "keywords.json").unlink()
        kw.import_text("test", "keyword,volume\nکیف دانشگاه,90")
        mine = self.find("کیف دانشگاه")["id"]
        kw.approve("test", [mine])
        kw.import_text("test", "keyword,volume\nکیف دانشگاهی,300")
        self.assertEqual((self.find("کیف دانشگاهی")["id"], self.find("کیف دانشگاهی")["status"]), (mine, "تأییدشده"))

    def test_small_clusters_stay_on_the_page_google_shows(self):
        row = lambda q, p, i, pos: {"query": q, "page": "https://test.com" + p, "clicks": 1, "impressions": i, "position": pos}  # noqa: E731
        kw.load_gsc("test", [row("کفش کوه", "/product-category/shoes/", 900, 6), row("پوتین برفی", "/product-category/shoes/page/2/", 60, 38), row("پوتین ضد آب", "/product-category/shoes/", 700, 41),
                             row("گتر شیک", "/", 90, 8), row("چادر حرفه ای کوه", "/", 400, 22), row("چادر حرفه ای کوه", "/چادر-حرفه-ای-کوه/", 100, 25)], ["2026-01-01", "2026-03-31"])
        shoes, small, big, home, named = (self.find(q) for q in ("کفش کوه", "پوتین برفی", "پوتین ضد آب", "گتر شیک", "چادر حرفه ای کوه"))
        self.assertEqual((small["under"], small["target_url"], small["work_type"]), ({"id": shoes["id"], "name": "کفش کوه"}, "https://test.com/product-category/shoes/", "بدون اقدام"))
        self.assertEqual((big["under"], big["work_type"]), (None, "جدید"))                       # تقاضا زیاد است و صفحهٔ فعلی جواب نمی‌دهد
        self.assertEqual((home["under"]["id"], home["section"]), ("", "صفحه اصلی"))
        self.assertEqual(named["target_url"], kw.canonical("https://test.com/چادر-حرفه-ای-کوه/"))  # صفحه‌ای به همین نام هست
        self.assertEqual([b["name"] for b in intake.briefs("test") if b["name"] in ("پوتین برفی", "گتر شیک")], [])

    def test_brief_covers_the_topics_that_stay_on_its_page(self):
        row = lambda q, i, pos: {"query": q, "page": "https://test.com/product-category/shoes/", "clicks": 1, "impressions": i, "position": pos}  # noqa: E731
        kw.load_gsc("test", [row("کفش کوه", 900, 6), row("پوتین برفی", 60, 38)], ["2026-01-01", "2026-03-31"])
        shoes, small = self.find("کفش کوه"), self.find("پوتین برفی")
        self.assertEqual(small["under"]["id"], shoes["id"])
        text = pc.build_pack("test", {"playbook": "category-brief", "cluster": shoes["id"]})["markdown"]
        inside = text.split("موضوع‌های زیرمجموعه", 1)[1].split("###", 1)[0]
        self.assertIn("پوتین برفی", inside)
        # صفحهٔ جدا برای همان موضوع با آدرس پیشنهادی ساخته می‌شود و از زیرمجموعه بیرون می‌آید
        self.assertEqual(small["fresh"], "/product-category/پوتین-برفی/")
        kw.edit_cluster("test", small["id"], {"target_url": small["fresh"]})
        alone = self.find("پوتین برفی")
        self.assertEqual((alone["under"], alone["target_url"], alone["work_type"]), (None, "/product-category/پوتین-برفی/", "جدید"))

    def test_shop_articles_at_the_root_are_blog(self):
        shop = [f"https://test.com/product/{i}/" for i in range(12)]
        posts = [f"https://test.com/نگهداری-کفش-{i}/" for i in "الفبپتثجچحخد"]
        kind = clusters.kinds_of(shop + posts + ["https://test.com/blog/", "https://test.com/درباره-ما/", "https://test.com/خرید-عمده-کفش/"])
        self.assertEqual([kind(u) for u in (posts[0], "https://test.com/درباره-ما/", "https://test.com/خرید-عمده-کفش/", shop[0])], ["بلاگ", "سایر", "لندینگ", "محصول"])
        self.assertEqual(clusters.kinds_of(shop + posts + ["https://test.com/blog/one/"])(posts[0]), "سایر")   # سایت پوشهٔ بلاگ دارد
        self.assertEqual(clusters.kinds_of(posts)(posts[0]), "سایر")                                            # فروشگاه نیست

    def test_unrelated_searches_are_only_flagged(self):
        kw.import_text("test", "کفش کوه\nat work\nالزامات کلاس دهم\nکفش زمستانی nike")
        flagged = {i["keywords"] for i in kw.view("test")["issues"] if i["type"] == "off_topic"}
        self.assertEqual((flagged, kw.view("test")["count"]), ({"at work", "الزامات کلاس دهم"}, 4))
        kw.approve("test", [self.find("at work")["id"]])
        self.assertNotIn("at work", {i["keywords"] for i in kw.view("test")["issues"] if i["type"] == "off_topic"})

    def test_approved_cluster_keeps_its_page_with_new_data(self):
        def fresh(first, second):
            row = lambda page, i, pos: {"query": "خرید چادر کوهستان", "page": f"https://test.com/{page}/", "clicks": 1, "impressions": i, "position": pos}  # noqa: E731
            kw.load_gsc("test", [row("mountain", *first), row("camping", *second)], ["2026-01-01", "2026-03-31"])
            return self.find("خرید چادر کوهستان")
        before = fresh((900, 8), (300, 14))
        self.assertEqual(before["target_url"], "https://test.com/mountain/")
        self.assertEqual(fresh((100, 15), (900, 6))["target_url"], "https://test.com/camping/")   # پیشنهاد تأییدنشده با داده عوض می‌شود
        fresh((900, 8), (300, 14))
        kw.approve("test", [before["id"]])
        after = fresh((100, 15), (900, 6))
        self.assertEqual((after["target_url"], after["position"], after["confidence"]), ("https://test.com/mountain/", 15, 5))
        kw.edit_cluster("test", before["id"], {"target_url": ""})                                    # برگشت به پیشنهاد خودکار
        self.assertEqual(self.find("خرید چادر کوهستان")["target_url"], "https://test.com/camping/")
        kw.edit_cluster("test", before["id"], {"status": ""})
        kw.mark_brief("test", before["id"])
        self.assertEqual(fresh((900, 8), (300, 14))["target_url"], "https://test.com/camping/")
        kw.edit_cluster("test", before["id"], {"status": clusters.STATUSES[0]})
        self.assertEqual(self.find("خرید چادر کوهستان")["target_url"], "https://test.com/mountain/")

    def test_missing_volume_is_a_question_only_when_it_is_rare(self):
        asked = lambda: [i["keywords"] for i in kw.view("test")["issues"] if i["type"] == "no_data"]  # noqa: E731
        kw.import_text("test", "کفش کوه\nچادر سبک\nکیسه خواب")
        self.assertEqual((asked(), [c["issues"] for c in kw.view("test")["clusters"]]), ([], [[], [], []]))
        kw.import_text("test", "keyword,volume\nکفش کوه,900\nچادر سبک,300")
        self.assertEqual(asked(), ["کیسه خواب"])

    def test_later_pages_of_a_listing_are_the_same_page(self):
        for url, want in (("/shop/page/3/", "/shop/"), ("/shop/page/2", "/shop"), ("/shop/?paged=2&color=red", "/shop/?color=red"), ("/shop/?page=2", "/shop/"), ("/page/2/", "/"), ("/pages/2/", "/pages/2/"), ("/a/#x", "/a/")):
            self.assertEqual(nz.listing("https://test.com" + url), "https://test.com" + want)
        twin = {"query": "کفش", "impressions": 100, "pages": [{"page": "https://test.com/shop/", "share": 60, "clicks": 1, "position": 5}, {"page": "https://test.com/shop/page/2/", "share": 40, "clicks": 0, "position": 9}]}
        self.assertEqual(nz.cannibalization_view({"cannibalization": [twin]}, None, 10), [])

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
        original, kw.download = kw.download, blocked
        try:
            with self.assertRaisesRegex(ws.WorkspaceError, "فایروال"):
                kw.read_sitemap("test", "https://test.com/category-sitemap.xml")
        finally:
            kw.download = original

    def test_sitemap_index(self):
        # آدرسی که خود سایت در robots.txt گفته مقدم است؛ دامنهٔ دیگر خوانده نمی‌شود
        files = {"https://test.com/robots.txt": b"User-agent: *\nSitemap: https://test.com/maps/all.xml\nSitemap: https://other.com/x.xml\n",
                 "https://test.com/maps/all.xml": b"<sitemapindex><loc>https://test.com/a.xml</loc></sitemapindex>",
                 "https://test.com/a.xml": "<urlset><loc>https://test.com/x/?a=1&amp;b=2</loc><loc>https://test.com/p.jpg</loc><loc>https://other.com/</loc></urlset>".encode()}

        def fake(project, url, limit=0):
            if url not in files:
                raise urllib.error.HTTPError(url, 404, "", {}, None)
            return files[url], {}, url
        original, kw.download = kw.download, fake
        try:
            self.assertEqual(kw.read_sitemap("test"), {"found": 2, "added": 1, "failed": 0})
            files["https://test.com/sitemap.xml"] = files.pop("https://test.com/maps/all.xml")
            self.assertEqual(kw.read_sitemap("test"), {"found": 2, "added": 0, "failed": 0}, "نقشهٔ اعلام‌شده نبود؛ نام‌های معمول امتحان می‌شوند")
        finally:
            kw.download = original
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
            server.REQUEST.user = users.LOCAL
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

    def test_every_read_answers_on_new_projects(self):
        """هر درخواست خواندنی روی پروژهٔ خالی یا تازه‌شروع‌شده جواب یا پیام روشن می‌دهد، نه خطای داخلی."""
        for slug, mode, gsc in (("bare", "new", "no"), ("begun", "optimize", "yes")):
            shutil.rmtree(TMP / "projects" / slug, ignore_errors=True)
            ws.create_project({"slug": slug, "name": slug, "site_url": f"https://{slug}.example/", "language": "fa", "mode": mode, "gsc": gsc})
            self.addCleanup(shutil.rmtree, TMP / "projects" / slug, True)
        kw.import_text("begun", "keyword,volume\nکفش کوه,900\nچادر سبک,\nراهنمای خرید چادر,50")
        httpd, url = serve(server.Handler)
        self.addCleanup(httpd.shutdown)
        broken, good = [], set()
        for method, pattern, *_ in server.ROUTES:
            for slug in ("bare", "begun") if method == "GET" else ():
                path = pattern.pattern.strip("^$").replace("([^/]+)", slug).replace("([a-z0-9.-]+)", "x.jpg").replace("([0-9]+)", "1").replace("([0-9a-f]{12})", "0" * 12)
                try:
                    with urllib.request.urlopen(url + path) as answer:
                        good.add(path) if answer.status == 200 else None
                except urllib.error.HTTPError as exc:
                    with exc:
                        broken += [path] if exc.code >= 500 else []
        self.assertEqual(broken, [])
        self.assertLessEqual({"/api/backup.zip", "/api/overview", "/api/projects/begun/links", "/api/projects/begun/calendar", "/api/projects/bare/report"}, good)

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

    def test_accounts_roles_and_project_access(self):
        """همهٔ مسیرها: بی‌ورود، با نقش کمتر، و پروژه‌ای که برای کاربر باز نیست."""
        shutil.rmtree(TMP / "projects/test", ignore_errors=True)
        ws.create_project({"slug": "test", "name": "تست", "site_url": SITE, "language": "fa"})
        for name in (".users.json", ".sessions.json"):
            (TMP / name).unlink(missing_ok=True)
        users._fails.clear()
        users.ensure_first("server-password-1")
        httpd, url = serve(server.Handler)
        httpd.login = True
        os.environ["ALLOWED_HOSTS"] = "seo.test, app.test"

        def ask(path, body=None, sid="", method="", **headers):
            headers = {"Host": "seo.test", "Content-Type": "application/json", **({"Cookie": f"a=b; __Host-sid={sid}"} if sid else {}), **headers}
            request = urllib.request.Request(url + path, None if body is None else json.dumps(body).encode(), headers, method=method or None)
            try:
                with urllib.request.urlopen(request) as r:
                    return r.status, json.loads(r.read()) if "json" in r.headers["Content-Type"] else {}, r.headers.get("Set-Cookie") or ""
            except urllib.error.HTTPError as exc:
                with exc:
                    return exc.code, json.loads(exc.read()), ""

        def enter(path, body):
            status, _, cookie = ask(path, body)
            self.assertEqual(status, 200)
            self.assertTrue(all(part in cookie for part in ("__Host-sid=", "HttpOnly", "Secure", "SameSite=Lax", "Path=/")))
            return cookie.split(";")[0].split("=", 1)[1]
        sample = {"/api/projects/([^/]+)": "/api/projects/test"}
        concrete = [(verb, re.sub(r"\(\[[^)]*\)|\(([a-z]+)\|[^)]*\)", lambda m: m[1] or ("x" if "a-z" in m[0] else "0" * 12 if "{12}" in m[0] else "1"), pattern.pattern.strip("^$").replace(*next(iter(sample.items())))), role, scoped) for verb, pattern, _, role, scoped in server.ROUTES]
        try:
            self.assertEqual([ask("/healthz")[0], ask("/")[0], ask("/js/main.js")[0], ask("/exports/sample-site-brief-20260101-000000.md")[0]], [200, 200, 200, 401])
            for verb, path, role, _ in concrete:
                if role != "public":
                    self.assertEqual(ask(path, None if verb == "GET" else {}, method=verb)[0], 401, path)
            admin = enter("/api/login", {"username": "ADMIN", "password": "server-password-1"})
            self.assertEqual(ask("/api/state", sid=admin, Host="app.test")[0], 200)
            self.assertEqual(ask("/api/state", sid=admin, Origin="https://evil.com")[0], 403)
            # تا حساب خودش را نسازد، هیچ کار دیگری باز نیست
            self.assertTrue(ask("/api/state", sid=admin)[1]["user"]["must_change"])
            self.assertEqual(ask("/api/users", sid=admin)[0], 403)
            self.assertEqual(ask("/api/account", {"username": "ali", "password": "server-password-1"}, admin)[0], 400)
            self.assertEqual(ask("/api/account", {"username": "ali", "name": "علی", "password": "a-new-password"}, admin)[0], 200)
            self.assertEqual(ask("/api/users", sid=admin)[0], 200)
            self.assertEqual(ask("/api/login", {"username": "admin", "password": "server-password-1"})[0], 403)

            def invited(role, projects, name):
                token = ask("/api/users/invite", {"role": role, "projects": projects}, admin)[1]["token"]
                self.assertEqual(ask("/api/link", {"token": token})[1]["kind"], "invite")
                sid = enter("/api/link", {"token": token, "username": name, "password": "another-pass-9"})
                self.assertEqual(ask("/api/link", {"token": token, "username": name + "2", "password": "another-pass-9"})[0], 403)
                return sid
            editor, viewer = invited("editor", ["sample-site"], "editor@x.com"), invited("viewer", ["test"], "client")
            self.assertEqual([p["slug"] for p in ask("/api/state", sid=editor)[1]["projects"]], ["sample-site"])
            self.assertEqual([p["slug"] for p in ask("/api/overview", sid=viewer)[1]["projects"]], ["test"])
            for verb, path, role, scoped in concrete:
                body = None if verb == "GET" else {}
                if scoped or role == "admin":
                    self.assertEqual(ask(path, body, editor, verb)[0], 403, path)
                if role in ("editor", "admin"):
                    self.assertEqual(ask(path, body, viewer, verb)[0], 403, path)
            self.assertEqual([ask(f"/api/projects/test/{p}", sid=viewer)[0] for p in ("dashboard", "actions", "review")], [200, 200, 200])
            made = pc.export_pack("test", {"playbook": "brief"})["files"][0]
            self.assertEqual([ask("/" + made, sid=s)[0] for s in (admin, editor, viewer)], [200, 403, 403])
            self.assertEqual(ask("/oauth/callback?code=x&state=y", sid=editor)[0], 200)
            self.assertNotIn("result", server.LOGIN)
            # تغییر دسترسی و حذف همان لحظه اثر دارد؛ آخرین مدیر می‌ماند
            ask("/api/users/access", {"username": "client", "role": "viewer", "projects": ["sample-site"]}, admin)
            self.assertEqual(ask("/api/projects/test/dashboard", sid=viewer)[0], 403)
            self.assertEqual([ask("/api/users/remove", {"username": n}, admin)[0] for n in ("client", "ali")], [200, 400])
            self.assertEqual(ask("/api/state", sid=viewer)[0], 401)
            self.assertEqual(ask("/api/users/access", {"username": "ali", "role": "editor", "projects": ["test"]}, admin)[0], 400)
            token = ask("/api/users/reset", {"username": "editor@x.com"}, admin)[1]["token"]
            self.assertEqual(ask("/api/state", sid=editor)[0], 200)
            fresh = enter("/api/link", {"token": token, "password": "reset-pass-77"})
            self.assertEqual([ask("/api/state", sid=s)[0] for s in (editor, fresh)], [401, 200])
            self.assertEqual(ask("/api/logout", {}, fresh)[0], 200)
            self.assertEqual(ask("/api/state", sid=fresh)[0], 401)
            stored = (TMP / ".users.json").read_text() + (TMP / ".sessions.json").read_text()
            for secret in ("a-new-password", "reset-pass-77", admin, token):
                self.assertNotIn(secret, stored)
            self.assertEqual((TMP / ".users.json").stat().st_mode & 0o777, 0o600)
            codes = [ask("/api/login", {"username": "ali", "password": "wrong"}, **{"X-Forwarded-For": "1.1.1.1, 9.9.9.9"})[0] for _ in range(11)]
            self.assertEqual((codes[0], codes[-1]), (403, 429))
            self.assertEqual(ask("/api/login", {"username": "ali", "password": "a-new-password"}, **{"X-Forwarded-For": "8.8.8.8"})[0], 200)
        finally:
            del os.environ["ALLOWED_HOSTS"]
            httpd.shutdown()


class Actions(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(TMP / "projects/test", ignore_errors=True)
        ws.create_project({"slug": "test", "name": "تست", "site_url": SITE, "language": "fa", "brand_terms": "کوه‌یار"})
        self.addCleanup(shutil.rmtree, TMP / "projects/test", True)

    def test_one_row_per_page_without_double_counting(self):
        found = actions.suggest("sample-site")
        self.assertEqual(len(found), len({i["id"] for i in found}))
        self.assertEqual([i["gain"] for i in found if "technical" not in i["kinds"]], sorted((i["gain"] for i in found if "technical" not in i["kinds"]), reverse=True))
        page = next(i for i in found if "راهنمای-خرید" in i["label"])
        self.assertEqual((page["kinds"][0], page["gain"]), ("recover", 176))
        for item in found:
            for r in item["reasons"]:
                if r["query"]:
                    self.assertNotIn(nz.query_key("کوه‌یار"), nz.query_key(r["query"]))

    def test_done_action_is_measured_against_the_site(self):
        page = "https://test.com/a/"
        asked, today = [], date.today()
        done = today - timedelta(days=25)

        def fake(tool, args, server="marketmetrik"):
            asked.append(args)
            rows, day = [], date.fromisoformat(args["start_date"])
            while day <= date.fromisoformat(args["end_date"]):
                rows.append({"date": day.isoformat(), "clicks": (20 if day > done else 10) if "page_regex" in args else 100, "impressions": 200, "position": 5})
                day += timedelta(days=1)
            return {"site_url": SITE, "top_rows": rows}
        original, mcp_client.call = mcp_client.call, fake
        try:
            actions.change("test", {"url": page, "status": "done", "done_at": done.isoformat(), "note": "Title عوض شد"})
            self.assertEqual(actions.measure("test"), {"measured": 1, "errors": []})
            result = actions.view("test")["done"][0]["result"]
            self.assertEqual((result["level"], result["page_pct"], result["site_pct"], result["days"]), ("good", 100.0, 0.0, 21))
            self.assertEqual(actions.measure("test")["measured"], 0)
            self.assertEqual(len(asked), 2)
            # روز انجام در هیچ‌کدام از دو بازه نیست و پنجره‌ها هفتهٔ کامل‌اند
            span = actions.window(done.isoformat())
            self.assertTrue(span["before"][1] < done.isoformat() < span["after"][0])
            self.assertIsNone(actions.window((today - timedelta(days=15)).isoformat()))
            actions.change("test", {"url": page, "status": "todo", "note": ""})
            self.assertEqual(actions.load("test"), {})
        finally:
            mcp_client.call = original
        with self.assertRaises(ws.WorkspaceError):
            actions.change("test", {"url": "https://other.com/", "status": "doing"})
        with self.assertRaises(ws.WorkspaceError):
            actions.change("test", {"url": page, "status": "done", "done_at": (today + timedelta(days=1)).isoformat()})

    def test_daily_refresh_prunes_only_its_own_files(self):
        base = ws.project_dir("test") / "snapshots"
        data = {"site_url": SITE, "range": ["2026-01-01", "2026-01-28"], "top_rows": []}
        for index, (day, extra) in enumerate([("2026-01-05", {"auto": True}), ("2026-01-06", {"auto": True}), ("2026-01-07", {}), ("2026-02-01", {"auto": True}), ("2026-02-02", {"auto": True}), ("2026-02-03", {"auto": True}), ("2026-02-04", {"auto": True})]):
            ws.write_text(base / day / f"{index}.json", json.dumps({"meta": {"kind": "pages", "tool": "gsc_query", "args": {}, "key": str(index), "source": "mcp", "fetched_at": f"{day}T03:00:00+00:00", **extra}, "data": data}))
        self.assertEqual(auto.prune("test"), 2)
        self.assertEqual(sorted(s["file"][:10] for s in ws.list_snapshots("test")), ["2026-01-05", "2026-01-07", "2026-02-01", "2026-02-03", "2026-02-04"])
        project, now = ws.load_project("test"), datetime(2026, 3, 1, 9, tzinfo=timezone.utc)
        self.assertTrue(auto.due(project, now))
        for ok, at, expected in ((True, "2026-03-01T01:00:00+00:00", False), (True, "2026-02-28T23:00:00+00:00", True), (False, "2026-03-01T06:00:00+00:00", False), (False, "2026-03-01T04:00:00+00:00", True)):
            ws.write_text(ws.project_dir("test") / "auto.json", json.dumps({"ok": ok, "at": at, "errors": []}))
            self.assertEqual(auto.due(project, now), expected)
        self.assertFalse(auto.due(ws.update_project("test", {"auto_fetch": "no"}), now))
        self.assertFalse(auto.due(ws.load_project("sample-site"), now))

    def test_one_broken_project_does_not_stop_the_rest(self):
        ws.create_project({"slug": "another", "name": "دیگر", "site_url": SITE, "language": "fa"})
        self.addCleanup(shutil.rmtree, TMP / "projects/another", True)
        seen, saved = [], (auto.run, mcp_client.configured)

        def broken(slug):
            seen.append(slug)
            raise KeyError("x")
        auto.run, mcp_client.configured = broken, lambda *_: True
        try:
            auto.round_all()
            auto.round_all()
        finally:
            auto.run, mcp_client.configured = saved
        self.assertEqual(sorted(s for s in seen if s in ("test", "another")), ["another", "test"])

    def test_alerts_ignore_small_sites(self):
        days = lambda a, b: [{"date": (date(2026, 1, 1) + timedelta(days=i)).isoformat(), "clicks": a if i < 7 else b} for i in range(14)]  # noqa: E731
        data = {"daily": {"current": days(20, 10)}, "totals": {"current": {"clicks": 700}, "previous": {"clicks": 1000}}, "pages": {"losers": []}, "project": {"site_url": SITE}}
        self.assertEqual(len(auto.alerts(data)), 2)
        self.assertEqual(auto.alerts({**data, "daily": {"current": days(2, 0)}, "totals": {"current": {"clicks": 7}, "previous": {"clicks": 20}}}), [])


class FakeModels(BaseHTTPRequestHandler):
    """هر سه API با همان شکل پاسخ واقعی؛ answer متن جواب و how نوع پایان را تعیین می‌کند."""
    answer, how, seen = "", "ok", []
    KEY = "test-key-0000000000"

    def do_GET(self):
        if self.KEY not in (self.headers.get("x-api-key"), self.headers.get("x-goog-api-key"), (self.headers.get("Authorization") or "")[7:]):
            return self.out(401, json.dumps({"error": {"message": f"Incorrect API key provided: {self.KEY}"}}))
        lists = {"/claude": {"data": [{"id": "claude-opus-5-6", "display_name": "Claude Opus 5.6", "max_tokens": 128000}, {"id": "claude-haiku-4-5", "display_name": "Claude Haiku 4.5", "max_tokens": 32000}]},
                 "/openai": {"data": [{"id": i, "created": n} for n, i in enumerate(("gpt-6-luna", "gpt-6.3-astra", "gpt-5-2025-08-07", "gpt-image-2", "text-embedding-3-small", "gpt-7-new"))]},
                 "/gemini": {"models": [{"name": f"models/{i}", "displayName": i, "outputTokenLimit": 65536, "supportedGenerationMethods": m} for i, m in (
                     ("gemini-3.8-flash", ["generateContent"]), ("gemini-flash-latest", ["generateContent"]), ("gemini-embedding-2", ["embedContent"]), ("gemini-3.8-flash-tts", ["generateContent"]))]}}
        return self.out(200, json.dumps(lists["/" + self.path.split("/")[1]]))

    def do_POST(self):
        body, name = json.loads(self.rfile.read(int(self.headers["Content-Length"]))), self.path.split("/")[1]
        self.seen.append((name, self.path, body, dict(self.headers)))
        how, half = self.how, len(self.answer) // 2
        parts = [self.answer[:half], self.answer[half:]] if how == "ok" else [self.answer[:half]]
        if how == "quota":
            return self.out(429, json.dumps({"error": {"code": "insufficient_quota", "message": "You exceeded your current quota, please check your plan and billing details."}}))
        if name == "claude":
            events = [{"type": "message_start", "message": {"usage": {"input_tokens": 90, "cache_read_input_tokens": 10}}}, {"type": "ping"}, {"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "پنهان"}},
                      *({"type": "content_block_delta", "delta": {"type": "text_delta", "text": t}} for t in parts)]
            end = {"ok": "end_turn", "cut": "max_tokens", "refused": "refusal"}.get(how)
            events += [{"type": "message_delta", "delta": {"stop_reason": end}, "usage": {"output_tokens": 50}}, {"type": "message_stop"}] if end else []
        elif name == "openai":
            events = [{"type": "response.created", "response": {}}, *({"type": "response.output_text.delta", "delta": t} for t in parts)]
            events += {"ok": [{"type": "response.completed", "response": {"usage": {"input_tokens": 100, "output_tokens": 50}}}], "cut": [{"type": "response.incomplete", "response": {"incomplete_details": {"reason": "max_output_tokens"}, "usage": None}}],
                       "refused": [{"type": "response.refusal.delta", "delta": "no"}, {"type": "response.completed", "response": {}}]}.get(how, [])
        else:
            events = [{"candidates": [{"content": {"parts": [{"text": "پنهان", "thought": True}, {"text": t}]}}]} for t in parts]
            events += {"refused": [{"promptFeedback": {"blockReason": "SAFETY"}}]}.get(how) or [{"candidates": [{"finishReason": {"ok": "STOP", "cut": "MAX_TOKENS"}[how]}], "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 40, "thoughtsTokenCount": 10}}] if how != "drop" else []
        return self.out(200, "".join(f"data: {json.dumps(e, ensure_ascii=False)}\r\n\r\n" for e in events), "text/event-stream")

    def out(self, status, text, mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.end_headers()
        self.wfile.write(text.encode())

    def log_message(self, *_):
        pass


class Models(unittest.TestCase):
    TABLE = "## منو\n\nمتن\n\n| keyword | page_title | section | target_url | parent_url | wave |\n|---|---|---|---|---|---|\n| چادر کوه | چادر | دسته | /tent/ | / | 1 |\n| کیسه خواب | کیسه خواب | دسته | /sleeping-bag/ | / | 2 |"

    def setUp(self):
        shutil.rmtree(TMP / "projects/fresh", ignore_errors=True)
        ws.create_project({"slug": "fresh", "name": "تازه", "site_url": "https://fresh.example/", "language": "fa", "mode": "new", "gsc": "no"})
        kw.import_text("fresh", "keyword,volume\nچادر کوه,900\nکیسه خواب,700")
        self.fake, base = serve(FakeModels)
        saved = {p: s["base"] for p, s in models.PROVIDERS.items()}
        for p, s in models.PROVIDERS.items():
            s["base"] = f"{base}/{p}"
        FakeModels.answer, FakeModels.how, FakeModels.seen = self.TABLE, "ok", []

        def clean():
            self.fake.shutdown()
            self.fake.server_close()
            for p, b in saved.items():
                models.PROVIDERS[p]["base"] = b
            (TMP / ".models.json").unlink(missing_ok=True)
            runs._runs.clear()
            shutil.rmtree(TMP / "projects/fresh", ignore_errors=True)
        self.addCleanup(clean)

    def finish(self, run):
        for _ in range(200):
            now = next(r for r in runs.view("fresh", run["playbook"]) if r["id"] == run["id"])
            if now["status"] != "running":
                return now
            threading.Event().wait(0.02)
        raise AssertionError("اجرا تمام نشد")

    def test_keys_are_checked_first_and_never_shown(self):
        with self.assertRaisesRegex(ws.WorkspaceError, "درست نیست") as wrong:
            models.connect("openai", "wrong-key-0000000000")
        self.assertNotIn(FakeModels.KEY, str(wrong.exception))
        for bad in ("", "short", "with space 000000000", "line\nbreak-000000000"):
            with self.assertRaises(ws.WorkspaceError):
                models.connect("claude", bad)
        self.assertEqual(models.connected(), {})
        for provider in models.PROVIDERS:
            models.connect(provider, f" {FakeModels.KEY} ")
        found = models.listing()
        self.assertEqual({p: [m["id"] for m in f["models"]] for p, f in found.items()},
                         {"claude": ["claude-opus-5-6", "claude-haiku-4-5"], "openai": ["gpt-7-new", "gpt-6.3-astra", "gpt-6-luna"], "gemini": ["gemini-flash-latest", "gemini-3.8-flash"]})
        self.assertEqual({p: f["model"] for p, f in found.items()}, {"claude": "claude-opus-5-6", "openai": "gpt-6.3-astra", "gemini": "gemini-flash-latest"})
        self.assertNotIn(FakeModels.KEY, json.dumps([found, models.connected()]))
        self.assertEqual((TMP / ".models.json").stat().st_mode & 0o777, 0o600)
        models.choose("openai", "gpt-6-luna")
        models.connect("openai", FakeModels.KEY)  # کلید تازه مدل انتخاب‌شده را عوض نمی‌کند
        self.assertEqual(models.connected()["openai"]["model"], "gpt-6-luna")
        with self.assertRaises(ws.WorkspaceError):
            models.choose("openai", "gpt-image-2")
        models.disconnect("openai")
        self.assertNotIn("openai", models.connected())

    def test_every_provider_answers_and_the_answer_is_kept(self):
        for provider in models.PROVIDERS:
            models.connect(provider, FakeModels.KEY)
            done = self.finish(runs.start("fresh", provider, "متن بسته", "site-structure", ""))
            self.assertEqual((done["status"], done["usage"], done["chars"]), ("done", [100, 50], len(self.TABLE)), provider)
            self.assertEqual(answers.load("fresh")[0]["text"], self.TABLE)
            self.assertEqual(answers.load("fresh")[0]["id"], done["answer"])
        self.assertFalse(structure.load("fresh")["imported_at"])  # جدول فقط با کلیک کاربر وارد می‌شود
        claude, openai, gemini = FakeModels.seen
        self.assertEqual((claude[2]["max_tokens"], claude[2]["fallbacks"], claude[3]["Anthropic-Beta"]), (64000, "default", "server-side-fallback-2026-07-01"))
        self.assertEqual((openai[2]["store"], openai[2]["input"], openai[1]), (False, "متن بسته", "/openai/responses"))
        self.assertEqual((gemini[1], gemini[2]["generationConfig"]), ("/gemini/models/gemini-flash-latest:streamGenerateContent?alt=sse", {"maxOutputTokens": 65536}))
        models.choose("claude", "claude-haiku-4-5")
        self.finish(runs.start("fresh", "claude", "متن", "site-structure", ""))
        self.assertEqual(("fallbacks" in FakeModels.seen[-1][2], FakeModels.seen[-1][2]["max_tokens"]), (False, 32000))

    def test_incomplete_answers_are_shown_but_not_saved(self):
        for provider in models.PROVIDERS:
            models.connect(provider, FakeModels.KEY)
            for how, status, word in (("cut", "cut", "سقف طول"), ("drop", "cut", "قطع شد"), ("refused", "failed", "جواب نداد"), ("quota", "failed", "اعتبار")):
                FakeModels.how = how
                done = self.finish(runs.start("fresh", provider, "متن", "site-structure", ""))
                self.assertEqual((done["status"], bool(done["text"])), (status, status == "cut"), (provider, how))
                self.assertIn(word, done["message"])
        self.assertEqual(answers.load("fresh"), [])

    def test_a_second_click_does_not_pay_twice(self):
        models.connect("openai", FakeModels.KEY)
        gate, ask = threading.Event(), models.ask
        models.ask = lambda *a: (gate.wait(5), (yield from ask(*a)))
        try:
            first = runs.start("fresh", "openai", "متن", "site-structure", "")
            self.assertEqual(runs.start("fresh", "openai", "متن", "site-structure", "")["id"], first["id"])
            others = [runs.start("fresh", "openai", "متن", "brief", s) for s in ("الف", "ب")]
            with self.assertRaises(ws.WorkspaceError):
                runs.start("fresh", "openai", "متن", "brief", "پ")
            runs.change("fresh", "stop", others[0]["id"])
            with self.assertRaises(ws.WorkspaceError):
                runs.change("sample-site", "stop", first["id"])
        finally:
            gate.set()
        self.assertEqual([self.finish(r)["status"] for r in (first, *others)], ["done", "stopped", "done"])
        models.ask = ask
        self.assertEqual(len(FakeModels.seen), 3)

    def test_region_and_unknown_errors_are_explained(self):
        explain = lambda s, e, p="openai": models._problem(p, s, json.dumps(e).encode(), "secret-key-1")  # noqa: E731
        self.assertIn("از کشوری", explain(403, {"error": {"code": "unsupported_country_region_territory", "message": "Country, region, or territory not supported"}}))
        self.assertIn("از کشوری", explain(400, [{"error": {"message": "User location is not supported for the API use."}}], "gemini"))
        self.assertIn("سقف درخواست", explain(429, {"error": {"status": "RESOURCE_EXHAUSTED", "message": "You exceeded your current quota, please check your plan and billing details."}}, "gemini"))
        text = explain(400, {"error": {"message": "Bad field for secret-key-1"}})
        self.assertIn("Bad field", text)
        self.assertNotIn("secret-key-1", text)
        self.assertIn("الان جواب نمی‌دهد", models._problem("claude", 529, b"<html>"))

    def test_routes_run_a_pack_and_guard_roles(self):
        shutil.rmtree(TMP / "projects/other", ignore_errors=True)
        ws.create_project({"slug": "other", "name": "دیگر", "site_url": "https://other.example/", "language": "fa", "mode": "new", "gsc": "no"})
        self.addCleanup(shutil.rmtree, TMP / "projects/other", True)
        self.addCleanup(lambda: [(TMP / n).unlink(missing_ok=True) for n in (".users.json", ".sessions.json")])
        for n in (".users.json", ".sessions.json"):
            (TMP / n).unlink(missing_ok=True)
        users.ensure_first("server-password-1")
        users.change("admin", {"username": "boss", "password": "my-own-password-9"})
        ed = users.use_link(users.invite("editor", ["fresh"]), {"username": "edi", "password": "my-own-password-8"})
        view = users.use_link(users.invite("viewer", ["fresh"]), {"username": "vio", "password": "my-own-password-7"})
        admin = users.login("boss", "my-own-password-9")
        httpd, url = serve(server.Handler)
        httpd.login = True
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

        def call(method, path, body=None, cookie="", bearer="", **headers):
            request = urllib.request.Request(url + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json", **({"Cookie": f"sid={cookie}"} if cookie else {}), **({"Authorization": f"Bearer {bearer}"} if bearer else {}), **headers}, method=method)
            try:
                with urllib.request.urlopen(request) as response:
                    return response.status, json.loads(response.read() or b"null")
            except urllib.error.HTTPError as exc:
                with exc:
                    return exc.code, json.loads(exc.read() or b"null")

        # ---- کلید API فقط با مدیر
        for who in (ed, view, ""):
            self.assertIn(call("POST", "/api/models/openai", {"key": FakeModels.KEY}, who)[0], (401, 403))
            self.assertIn(call("GET", "/api/models", None, who)[0], (401, 403))
        self.assertEqual(call("POST", "/api/models/openai", {"key": FakeModels.KEY}, admin)[1]["model"], "gpt-6.3-astra")
        status, state = call("GET", "/api/state", None, ed)
        self.assertEqual(state["models"], {"openai": {"model": "gpt-6.3-astra", "name": "gpt-6.3-astra"}})
        self.assertNotIn(FakeModels.KEY, json.dumps(state))
        start = {"provider": "openai", "playbook": "site-structure", "subject": ""}
        self.assertEqual([call("POST", f"/api/projects/{s}/runs/start", start, c)[0] for s, c in (("fresh", view), ("other", ed))], [403, 403])
        self.assertEqual(call("POST", "/api/projects/fresh/runs/start", {**start, "provider": "gemini"}, ed)[0], 400)
        status, run = call("POST", "/api/projects/fresh/runs/start", start, ed)
        self.assertEqual((status, self.finish(run)["status"]), (200, "done"))
        self.assertIn("کیورد مپ", FakeModels.seen[-1][2]["input"])
        self.assertEqual(call("GET", "/api/projects/fresh/runs?playbook=site-structure", None, ed)[1]["runs"][0]["id"], run["id"])

        # ---- MCP برای Antigravity
        rpc = lambda method, params=None, **k: call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}, **k)  # noqa: E731
        self.assertEqual([rpc("tools/list", **k)[0] for k in ({}, {"cookie": admin}, {"bearer": "sw_wrong"})], [401, 401, 401])
        self.assertEqual(call("POST", "/api/keys/add", {}, view)[0], 403)
        key = call("POST", "/api/keys/add", {}, ed)[1]["token"]
        self.assertNotIn(key, (TMP / ".users.json").read_text("utf-8"))
        self.assertEqual(rpc("initialize", {"protocolVersion": "2025-06-18"}, bearer=key)[1]["result"]["protocolVersion"], "2025-06-18")
        icons = rpc("initialize", {"protocolVersion": "2025-11-25"}, bearer=key)[1]["result"]["serverInfo"]["icons"]
        self.assertTrue(all((server.STATIC / urllib.parse.urlsplit(i["src"]).path.lstrip("/")).is_file() for i in icons))
        self.assertEqual(rpc("initialize", {"protocolVersion": "2099-01-01"}, bearer=key)[1]["result"]["protocolVersion"], agent.VERSIONS[0])
        self.assertEqual(call("POST", "/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"}, bearer=key), (202, None))
        self.assertEqual(call("GET", "/mcp", bearer=key)[0], 405)
        self.assertEqual(rpc("tools/list", bearer=key, Origin="https://evil.example")[0], 403)
        self.assertEqual(call("GET", "/api/state", bearer=key)[0], 401)  # کلید فقط برای /mcp است
        self.assertEqual({t["name"] for t in rpc("tools/list", bearer=key)[1]["result"]["tools"]}, set(agent.CALLS))
        self.assertEqual(rpc("resources/list", bearer=key)[1]["error"]["code"], -32601)

        def tool(name, **args):
            result = rpc("tools/call", {"name": name, "arguments": args}, bearer=key)[1]["result"]
            return result["isError"], result["content"][0]["text"]
        self.assertEqual([p["project"] for p in json.loads(tool("list_projects")[1])], ["fresh"])
        self.assertTrue(tool("project_status", project="other")[0])
        self.assertTrue(tool("project_status", project="../fresh")[0])
        found = json.loads(tool("project_status", project="fresh")[1])
        self.assertIn("site-structure", [t["task"] for t in found["tasks"]])
        self.assertNotIn("reportage-media", [t["task"] for t in found["tasks"]])
        failed, text = tool("get_task", project="fresh", task="site-structure")
        self.assertFalse(failed)
        self.assertIn('save_answer with project="fresh", task="site-structure"', text)
        self.assertIn("چادر کوه", text)
        self.assertTrue(tool("get_task", project="fresh", task="category-brief")[0])  # خوشه لازم است
        self.assertTrue(tool("save_answer", project="fresh", task="site-structure", text="بدون جدول")[0])
        before = len(answers.load("fresh"))
        failed, text = tool("save_answer", project="fresh", task="site-structure", text=self.TABLE)
        self.assertFalse(failed, text)
        plan = structure.view("fresh")
        self.assertEqual((plan["imported"], plan["approved"], len(answers.load("fresh"))), (True, False, before + 1))
        self.assertIn("/tent/", [r["key"] for r in plan["rows"]])
        page = found["pages"][0]
        self.assertFalse(tool("save_answer", project="fresh", task="category-brief", cluster=page["cluster"], text="# بریف")[0])
        self.assertTrue(next(b for b in intake.briefs("fresh") if b["id"] == page["cluster"])["ready"])
        self.assertEqual(answers.load("fresh")[0]["subject"], page["name"])

        # ---- تغییر دسترسی، تغییر نام و باطل کردن فوراً اثر می‌کند
        users.set_access("edi", "viewer", ["fresh"])
        self.assertEqual(rpc("tools/list", bearer=key)[0], 403)
        users.set_access("edi", "editor", ["other"])
        self.assertEqual([p["project"] for p in json.loads(tool("list_projects")[1])], ["other"])
        users.change("edi", {"username": "edit", "current": "my-own-password-8"})
        self.assertEqual(rpc("ping", bearer=key)[0], 200)
        mine = call("GET", "/api/keys", None, ed)[1]
        self.assertEqual((len(mine["keys"]), mine["url"].endswith("/mcp"), bool(mine["keys"][0]["used"])), (1, True, True))
        self.assertEqual(call("GET", "/api/keys", None, admin)[1]["keys"], [])
        call("POST", "/api/keys/drop", {"id": mine["keys"][0]["id"]}, admin)  # کلید کس دیگری را نمی‌بندد
        self.assertEqual(rpc("ping", bearer=key)[0], 200)
        call("POST", "/api/keys/drop", {"id": mine["keys"][0]["id"]}, ed)
        self.assertEqual(rpc("ping", bearer=key)[0], 401)
        key = users.add_key("edit")
        users.use_link(users.reset("edit"), {"password": "a-new-password-5"})
        self.assertEqual(rpc("ping", bearer=key)[0], 401)
        key = users.add_key("edit")
        users.remove("edit")
        self.assertEqual(rpc("ping", bearer=key)[0], 401)


class Connector(unittest.TestCase):
    """کانکتور Claude، ChatGPT و Gemini: ثبت برنامه، اجازهٔ کاربر، توکن، و اینکه تأیید کاربر دست نمی‌خورد."""
    CLAUDE = "https://claude.ai/api/mcp/auth_callback"
    GEMINI = [f"https://oauth-redirect{host}.googleusercontent.com/{path}/user_bound_custom-mcp-0a1b2c" for host in ("", "-sandbox", "-test") for path in "ra"]
    VERIFIER = "v" * 50

    def setUp(self):
        for slug in ("fresh", "other"):
            shutil.rmtree(TMP / "projects" / slug, ignore_errors=True)
            ws.create_project({"slug": slug, "name": slug, "site_url": f"https://{slug}.example/", "language": "fa", "mode": "new", "gsc": "no"})
            self.addCleanup(shutil.rmtree, TMP / "projects" / slug, True)
        kw.import_text("fresh", "keyword,volume\nچادر کوه,900\nکیسه خواب,700")
        drop = lambda: [(TMP / n).unlink(missing_ok=True) for n in (".users.json", ".sessions.json")]  # noqa: E731
        drop()
        self.addCleanup(drop)
        users.ensure_first("server-password-1")
        users.change("admin", {"username": "boss", "password": "my-own-password-9"})
        self.ed = users.use_link(users.invite("editor", ["fresh"]), {"username": "edi", "password": "my-own-password-8"})
        self.vio = users.use_link(users.invite("viewer", ["fresh"]), {"username": "vio", "password": "my-own-password-7"})
        httpd, self.url = serve(server.Handler)
        httpd.login = True
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

    def call(self, method, path, body=None, form=None, **headers):
        """وضعیت، بدنه و هدرها. form یعنی application/x-www-form-urlencoded."""
        data = urllib.parse.urlencode(form).encode() if form is not None else None if body is None else json.dumps(body).encode()
        kind = "application/x-www-form-urlencoded" if form is not None else "application/json"
        request = urllib.request.Request(self.url + path, data, {"Content-Type": kind, **{k.replace("_", "-"): v for k, v in headers.items()}}, method=method)
        try:
            with oauth.OPENER.open(request) as response:
                status, raw, got = response.status, response.read(), response.headers
        except urllib.error.HTTPError as exc:
            with exc:
                status, raw, got = exc.code, exc.read(), exc.headers
        return status, json.loads(raw or b"null") if "json" in got.get("Content-Type", "") else raw.decode(), got

    def register(self, *uris, **more):
        return self.call("POST", "/oauth/register", {"redirect_uris": list(uris), "client_name": "Claude", **more})[:2]

    def ask(self, client, uri=None, **more):
        proof = base64.urlsafe_b64encode(hashlib.sha256(self.VERIFIER.encode()).digest()).rstrip(b"=").decode()
        return {"client_id": client, "redirect_uri": uri or self.CLAUDE, "response_type": "code", "code_challenge": proof, "code_challenge_method": "S256", "state": "s&1", "resource": f"{self.url}/mcp", "scope": "projects", **more}

    def allow(self, client, uri=None, cookie=None, **more):
        status, got, _ = self.call("POST", "/api/connect/allow", self.ask(client, uri, **more), Cookie=f"sid={cookie or self.ed}")
        self.assertEqual(status, 200, got)
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(got["url"]).query))

    def token(self, client, **form):
        return self.call("POST", "/oauth/token", form={"client_id": client, **form})[:2]

    def connect(self, uri=None, cookie=None):
        client = self.register(uri or self.CLAUDE, token_endpoint_auth_method="none")[1]["client_id"]
        status, pair = self.token(client, grant_type="authorization_code", code=self.allow(client, uri, cookie)["code"], redirect_uri=uri or self.CLAUDE, code_verifier=self.VERIFIER)
        self.assertEqual(status, 200, pair)
        return client, pair

    def rpc(self, access, method="ping", **params):
        return self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, Authorization=f"Bearer {access}")

    def tool(self, access, name, **args):
        result = self.rpc(access, "tools/call", name=name, arguments=args)[1]["result"]
        return result["isError"], result["content"][0]["text"]

    def test_discovery_and_registration(self):
        status, _, headers = self.call("POST", "/mcp", {})
        about = re.search(r'resource_metadata="([^"]+)"', headers["WWW-Authenticate"])[1]
        self.assertEqual((status, about), (401, f"{self.url}/.well-known/oauth-protected-resource/mcp"))
        self.assertIn("invalid_token", self.rpc("sa_wrong")[2]["WWW-Authenticate"])
        found = self.call("GET", about.removeprefix(self.url))[1]
        self.assertEqual((found["resource"], found["authorization_servers"]), (f"{self.url}/mcp", [self.url]))
        server_info = self.call("GET", "/.well-known/oauth-authorization-server")[1]
        self.assertEqual((server_info["issuer"], server_info["code_challenge_methods_supported"]), (self.url, ["S256"]))
        self.assertEqual(self.call("GET", "/.well-known/openid-configuration")[0], 404)
        before = (TMP / ".users.json").read_text("utf-8")

        good = {"Claude": [self.CLAUDE], "ChatGPT": ["https://chatgpt.com/connector_platform_oauth_redirect"], "Gemini": self.GEMINI, "": ["http://localhost:4100/callback"]}
        for app, uris in good.items():
            status, got = self.register(*uris)
            self.assertEqual((status, got["redirect_uris"], bool(got["client_secret"])), (201, uris, True))
            look = connector.look(self.ask(got["client_id"], uris[-1]), self.url)
            self.assertEqual((look["app"], look["local"]), (app or "Claude", not app))
        self.assertNotIn("client_secret", self.register(self.CLAUDE, token_endpoint_auth_method="none")[1])
        self.assertEqual(self.register(self.CLAUDE, "https://evil.example/")[1]["redirect_uris"], [self.CLAUDE])
        for bad in ("https://evil.example/api/mcp/auth_callback", "https://claude.ai.evil.example/api/mcp/auth_callback", "https://claude.ai/api/mcp/auth_callback/../x", "https://claude.ai/api/mcp/auth_callback\n",
                    "https://oauth-redirect.googleusercontent.com/r/some-other-project", "http://localhost.evil.example/callback", "http://localhost@evil.example/", "javascript:alert(1)", "https://chatgpt.com/connector/oauth/a/b"):
            self.assertEqual(self.register(bad)[1].get("error"), "invalid_redirect_uri", bad)
        self.assertEqual(self.register(self.CLAUDE, self.GEMINI[0])[0], 400)  # دو برنامه در یک ثبت
        for body in ([], {"redirect_uris": "x"}, {"redirect_uris": [1]}, {}):
            self.assertEqual(self.call("POST", "/oauth/register", body)[0], 400)
        self.assertEqual(self.call("POST", "/oauth/register", {"redirect_uris": [self.CLAUDE], "x": "y" * 70000})[0], 400)
        kept, now = json.loads(before), json.loads((TMP / ".users.json").read_text("utf-8"))
        self.assertEqual({**kept, "seal": 0}, {**now, "seal": 0})  # ثبت برنامه چیزی ذخیره نمی‌کند

    def test_permission_page(self):
        client = self.register(self.CLAUDE)[1]["client_id"]
        status, _, headers = self.call("GET", "/oauth/authorize?" + urllib.parse.urlencode(self.ask(client)))
        self.assertEqual((status, headers["Location"].startswith("/#/connect?client_id=")), (303, True))
        look = lambda cookie="", **more: self.call("POST", "/api/connect/look", self.ask(client, **more), Cookie=f"sid={cookie}")[:2]  # noqa: E731
        self.assertEqual(look()[0], 401)
        self.assertEqual(look(self.ed), (200, {"app": "Claude", "local": False, "host": "claude.ai", "can": True, "projects": ["fresh"]}))
        self.assertFalse(look(self.vio)[1]["can"])
        self.assertEqual(self.call("POST", "/api/connect/allow", self.ask(client), Cookie=f"sid={self.vio}")[0], 403)
        self.assertEqual(self.call("POST", "/api/connect/allow", self.ask(client), Cookie=f"sid={self.ed}", Origin="https://claude.ai")[0], 403)
        for more in ({"uri": self.GEMINI[0]}, {"uri": "https://evil.example/"}, {"client_id": client[:-2] + "xx"}, {"client_id": "é"}, {"response_type": "token"}, {"code_challenge_method": "plain"}, {"code_challenge": ""}, {"resource": "https://other.example/mcp"}):
            self.assertEqual(look(self.ed, **more)[0], 400, more)
        back = self.allow(client)
        self.assertEqual((back["state"], back["iss"], set(back)), ("s&1", self.url, {"code", "state", "iss"}))
        refused = self.call("POST", "/api/connect/deny", self.ask(client), Cookie=f"sid={self.vio}")[1]["url"]
        self.assertTrue(refused.startswith(self.CLAUDE + "?error=access_denied&state=s%261"))

        # برنامهٔ لوکال هر بار پورت دیگری دارد، ولی مسیرش همان است
        local = self.register("http://localhost:4100/callback")[1]["client_id"]
        self.assertIn("code", self.allow(local, "http://localhost:51999/callback"))
        self.assertEqual(self.call("POST", "/api/connect/look", self.ask(local, "http://localhost:4100/other"), Cookie=f"sid={self.ed}")[0], 400)

    def test_codes_and_tokens(self):
        made = self.register(self.CLAUDE)[1]
        client = made["client_id"]
        trade = lambda code, who=client, **more: self.token(who, **{"grant_type": "authorization_code", "code": code, "redirect_uri": self.CLAUDE, "code_verifier": self.VERIFIER, **more})  # noqa: E731
        other = self.register(self.CLAUDE, client_name="Other")[1]["client_id"]
        for more in ({"code_verifier": "x" * 50}, {"code_verifier": ""}, {"redirect_uri": "https://claude.com/api/mcp/auth_callback"}, {"who": other}):
            self.assertEqual(trade(self.allow(client)["code"], **more)[1]["error"], "invalid_grant", more)
        code = self.allow(client)["code"]
        self.assertEqual(trade(code, client_secret="wrong"), (401, {"error": "invalid_client", "error_description": "Unknown client. Register again."}))
        status, first = trade(code, client_secret=made["client_secret"])
        self.assertEqual((status, first["token_type"], first["expires_in"]), (200, "Bearer", users.ACCESS_SECONDS))
        self.assertEqual(trade(code)[1]["error"], "invalid_grant")  # کد یک‌بارمصرف است
        late = self.allow(client)["code"]
        connector._codes[users.digest(late)]["until"] = 0
        self.assertEqual(trade(late)[1]["error"], "invalid_grant")
        self.assertEqual(self.token(client, grant_type="password")[1]["error"], "unsupported_grant_type")
        self.assertEqual(self.call("POST", "/oauth/token", {"grant_type": "refresh_token"})[0], 403)  # JSON پذیرفته نمی‌شود
        saved = (TMP / ".users.json").read_text("utf-8")
        for secret in (first["access_token"], first["refresh_token"]):
            self.assertNotIn(secret, saved)

        self.assertEqual(self.rpc(first["access_token"])[0], 200)
        self.assertEqual(self.rpc(first["refresh_token"])[0], 401)
        self.assertEqual(self.call("GET", "/api/state", Authorization=f"Bearer {first['access_token']}")[0], 401)
        self.assertEqual(self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, Authorization=f"Bearer {first['access_token']}", Origin="https://claude.ai")[0], 200)

        def shift(**change):
            """گذشت زمان: زمان‌های ذخیره‌شده را عقب می‌برد."""
            data = json.loads((TMP / ".users.json").read_text("utf-8"))
            for entry in data["keys"].values():
                for field, seconds in change.items():
                    entry[field] = {k: v - seconds for k, v in entry[field].items()}
            (TMP / ".users.json").write_text(json.dumps(data), "utf-8")
        renew = lambda pair, who=client: self.token(who, grant_type="refresh_token", refresh_token=pair["refresh_token"])  # noqa: E731
        shift(access=users.ACCESS_SECONDS + 1)
        self.assertEqual(self.rpc(first["access_token"])[0], 401)
        self.assertEqual(renew(first, other)[1]["error"], "invalid_grant")
        basic = base64.b64encode(f"{client}:{made['client_secret']}".encode()).decode()
        status, second, _ = self.call("POST", "/oauth/token", form={"grant_type": "refresh_token", "refresh_token": first["refresh_token"]}, Authorization=f"Basic {basic}")
        self.assertEqual((status, self.rpc(second["access_token"])[0]), (200, 200))
        self.assertEqual(renew(first)[0], 200)  # پاسخ قبلی شاید به برنامه نرسیده باشد
        shift(spent=users.GRACE + 1)
        self.assertEqual(renew(first)[1]["error"], "invalid_grant")  # توکن لو رفته؛ کل اتصال بسته می‌شود
        self.assertEqual((self.rpc(second["access_token"])[0], renew(second)[0]), (401, 400))

    def test_connections_follow_the_user(self):
        listed = lambda cookie: self.call("GET", "/api/keys", Cookie=f"sid={cookie}")[1]["keys"]  # noqa: E731
        client, pair = self.connect()
        gemini = self.connect(self.GEMINI[0])[1]
        self.assertEqual(sorted(k["app"] for k in listed(self.ed)), ["Claude", "Gemini"])
        self.assertEqual(self.call("GET", "/api/state", Cookie=f"sid={self.ed}")[1]["apps"], ["Claude", "Gemini"])
        self.assertEqual([p["project"] for p in json.loads(self.tool(pair["access_token"], "list_projects")[1])], ["fresh"])
        self.assertTrue(self.tool(pair["access_token"], "get_task", project="other", task="site-structure")[0])
        users.set_access("edi", "viewer", ["fresh"])
        self.assertEqual(self.rpc(pair["access_token"])[0], 403)
        users.set_access("edi", "editor", ["fresh"])
        users.change("edi", {"username": "edit", "current": "my-own-password-8"})
        self.assertEqual(self.rpc(pair["access_token"])[0], 200)
        entry = next(k for k in listed(self.ed) if k["app"] == "Gemini")
        self.call("POST", "/api/keys/drop", {"id": entry["id"]}, Cookie=f"sid={self.ed}")
        self.assertEqual((self.rpc(gemini["access_token"])[0], self.rpc(pair["access_token"])[0]), (401, 200))
        self.assertEqual(self.call("POST", "/oauth/revoke", form={"client_id": client, "token": pair["refresh_token"]})[0], 200)
        self.assertEqual(self.rpc(pair["access_token"])[0], 401)
        key = users.add_key("edit")
        for _ in range(users.MAX_KEYS + 2):
            last = users.grant("edit", "Claude", client)
        self.assertEqual(len(users.keys("edit")), users.MAX_KEYS + 1)  # کلید ثابت در سقف کانکتورها حساب نمی‌شود
        self.assertEqual([self.rpc(t)[0] for t in (key, last[0])], [200, 200])
        users.use_link(users.reset("edit"), {"password": "a-new-password-5"})
        self.assertEqual([self.rpc(t)[0] for t in (key, last[0])], [401, 401])
        last = users.grant("edit", "Claude", client)
        users.remove("edit")
        self.assertEqual((self.rpc(last[0])[0], users.renew(last[1], client)), (401, None))

    def test_an_app_never_undoes_an_approval(self):
        access = self.connect("https://chatgpt.com/connector/oauth/abc-1")[1]["access_token"]
        status = json.loads(self.tool(access, "project_status", project="fresh")[1])
        self.assertEqual(status["next"]["title"], next(s["title"] for s in status["steps"] if not s["done"]))
        self.assertIn("earlier steps of this project are still open", self.tool(access, "get_task", project="fresh", task="site-structure")[1])
        save = lambda text, task="site-structure", **more: self.tool(access, "save_answer", project="fresh", task=task, text=text, **more)  # noqa: E731
        self.assertIn("Imported table", save(Models.TABLE)[1])
        news = lambda: self.call("GET", "/api/projects/fresh/news", Cookie=f"sid={self.ed}")[1]["last"]  # noqa: E731
        self.assertEqual((news()["by"], news()["playbook"], "held" in news(), "text" in news()), ("ChatGPT", "site-structure", False, False))
        self.assertEqual(self.call("GET", "/api/projects/other/news", Cookie=f"sid={self.ed}")[0], 403)

        structure.approve("fresh")
        before = structure.load("fresh")
        failed, text = save(Models.TABLE.replace("/tent/", "/new-tent/"))
        self.assertFalse(failed)
        self.assertIn("NOT imported", text)
        self.assertEqual(structure.load("fresh"), before)
        self.assertTrue(news()["held"])
        self.assertIn("/new-tent/", answers.load("fresh")[0]["text"])

        # همین برای کیورد مپ: تا خوشه‌ای تأیید نشده جدول وارد می‌شود، بعد از آن نه
        table = "| keyword | cluster | page_type |\n|---|---|---|\n| چادر کوه | چادر | دسته |\n| کیسه خواب | چادر | دسته |"
        names = lambda: sorted(c["name"] for c in kw.view(slug)["clusters"])  # noqa: E731
        users.set_access("edi", "editor", ["fresh", "other"])
        slug = "other"
        kw.import_text(slug, "keyword,volume\nچادر کوه,900\nکیسه خواب,700")
        self.assertEqual(len(names()), 2)
        merge = lambda: self.tool(access, "save_answer", project=slug, task="map-review", text=table)[1]  # noqa: E731
        kw.approve(slug, [kw.view(slug)["clusters"][0]["id"]])
        self.assertIn("NOT imported", merge())
        self.assertEqual(len(names()), 2)
        shutil.rmtree(TMP / "projects/other")
        ws.create_project({"slug": slug, "name": slug, "site_url": "https://other.example/", "language": "fa", "mode": "new", "gsc": "no"})
        kw.import_text(slug, "keyword,volume\nچادر کوه,900\nکیسه خواب,700")
        self.assertIn("Imported table", merge())
        self.assertEqual(names(), ["چادر"])

        # جوابی که خود کاربر می‌چسباند خبر تازه حساب نمی‌شود
        last = news()["id"]
        tasks.keep("fresh", "site-structure", "", "متن دستی")
        self.assertEqual(news()["id"], last)


class FakeWordpress(BaseHTTPRequestHandler):
    """وردپرس ساختگی با ووکامرس و افزونهٔ کمکی. هر درخواست ثبت می‌شود."""
    USER, PASSWORD = "mina", "abcd efgh ijkl mnop"
    TERM = ("product_cat", "categories")

    @classmethod
    def reset(cls):
        cls.items, cls.log, cls.caps, cls.helper, cls.wall, cls.last = {}, [], ["publish_pages", "publish_posts", "publish_products", "edit_product_terms", "upload_files"], True, 0, 100
        cls.attributes, cls.values = [], {}
        cls.add("product_cat", name="دسته‌بندی نشده", slug="uncategorized")

    @classmethod
    def add(cls, kind, **given):
        cls.last += 1
        row = {"id": cls.last, "kind": kind, "slug": "", "parent": 0, "name": "", "title": "", "content": "", "description": "", "status": "publish", "seo": {}, "excerpt": "", "rendered": "", **given}
        cls.items[row["id"]] = row
        return row

    @property
    def base(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def path_of(self, row):
        up = self.items.get(row["parent"])
        return (self.path_of(up) if up else "/product-category/" if row["kind"] == "product_cat" else "/") + row["slug"] + "/"

    def show(self, row):
        out = {"id": row["id"], "slug": row["slug"], "parent": row["parent"], "count": 0, "seo_workspace": {"title": "", "description": "", "keyword": "", **row["seo"]} if self.helper else None}
        live = self.base + urllib.parse.quote(self.path_of(row))
        if row["kind"] in self.TERM:
            return {**out, "name": row["name"], "description": row["description"], "link": live}
        return {**out, "title": {"raw": row["title"], "rendered": row["title"]}, "content": {"raw": row["content"], "rendered": row["rendered"] or row["content"]}, "status": row["status"], "date": row.get("date", "2026-01-01T00:00:00"), "generated_slug": "from-title",
                "link": live if row["status"] == "publish" else f"{self.base}/?page_id={row['id']}", "permalink_template": self.base + urllib.parse.quote(self.path_of({**row, "slug": ""}).replace("//", "/")) + "%pagename%/"}

    def out(self, status, data, mime="application/json", **headers):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        for name, value in {"Content-Type": mime, "Content-Length": str(len(body)), **headers}.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body)

    def handle_any(self):
        parts = urllib.parse.urlsplit(self.path)
        query, raw = dict(urllib.parse.parse_qsl(parts.query)), self.rfile.read(int(self.headers.get("Content-Length") or 0))
        given = json.loads(raw) if raw and "json" in self.headers["Content-Type"] else {}
        path = parts.path.removeprefix("/wp-json/")
        self.log.append((self.command, path, given, self.headers.get("Authorization")))
        if self.wall:
            return self.out(self.wall, b"<h1>blocked</h1>", "text/html")
        if parts.path == "/":
            return self.out(200, b"<html></html>", "text/html", Link=f'<{self.base}/wp-json/>; rel="https://api.w.org/"')
        if path == "":
            return self.out(200, {"name": "فروشگاه", "namespaces": ["wp/v2", "wc/v3", *(["seo-workspace/v1"] if self.helper else [])], "authentication": {"application-passwords": {"endpoints": {"authorization": f"{self.base}/wp-admin/authorize-application.php"}}}})
        key = "Basic " + base64.b64encode(f"{self.USER}:{self.PASSWORD}".encode()).decode()
        if self.headers.get("Authorization") != key:
            return self.out(401, {"code": "incorrect_password", "message": "no"})
        if path == "wp/v2/users/me":
            return self.out(200, {"name": "مینا", "roles": ["shop_manager"], "capabilities": {c: True for c in self.caps}})
        if path == "seo-workspace/v1/status":
            return self.out(200, {"version": "1.0.0", "seo": "rankmath", "hidden": False, "permalinks": "/%postname%/"})
        if path == "wp/v2/media":
            row = self.add("media", slug=self.headers["Content-Disposition"])
            return self.out(201, {"id": row["id"], "source_url": f"{self.base}/up/{row['id']}.png", "media_details": {"width": 10, "height": 5}})
        if path.startswith(("wp/v2/media/", "wc/v3/products/categories/")):
            return self.out(200, {"id": int(path.rsplit("/", 1)[1])})
        found = re.fullmatch(r"wc/v3/products/attributes(?:/(\d+)/terms)?", path)
        if found:
            rows = self.values.setdefault(int(found[1]), []) if found[1] else self.attributes
            if self.command == "GET":
                return self.out(200, rows)
            rows.append({"id": len(rows) + 1, "slug": "", **given})
            return self.out(201, rows[-1])
        kinds = {v.split("/")[-1]: k for k, v in wordpress.PATHS.items()}
        kind, _, ident = path.replace("wc/v3/products", "wp/v2/product").removeprefix("wp/v2/").partition("/")
        kind = kinds[kind]
        if self.command == "GET":
            if ident:
                row = self.items.get(int(ident))
                return self.out(200, self.show(row)) if row else self.out(404, {"code": "rest_post_invalid_id", "message": "x"})
            rows = [r for r in self.items.values() if r["kind"] == kind and ("slug" not in query or r["slug"] == query["slug"]) and ("parent" not in query or str(r["parent"]) == query["parent"])]
            return self.out(200, [self.show(r) for r in rows] if query.get("page", "1") == "1" else [])
        row = self.items[int(ident)] if ident else self.add(kind, status="draft" if kind != "product_cat" else "publish")
        row.update({k: v for k, v in given.items() if k in ("slug", "parent", "name", "title", "content", "description", "status", "excerpt", "date")})
        if path.startswith("wc/v3"):
            row.update(title=given["name"], content=given["description"], description="")
        row["seo"] = {**row["seo"], **given.get("seo_workspace", {})}
        self.out(200 if ident else 201, self.show(row))
    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = handle_any

    def log_message(self, *_):
        pass


class CustomSite(BaseHTTPRequestHandler):
    """سایت اختصاصی که برنامه‌نویس ساخته است؛ soft یعنی آدرس ناموجود هم صفحه نشان می‌دهد."""
    pages, soft, wall, robots, seen = {}, False, False, "User-agent: *\nDisallow: /private/", []

    @classmethod
    def reset(cls):
        words = "چادر سبک برای کوه " * 30
        page = lambda title, extra="", h1="<h1>چادر</h1>": f"<html><head><title>{title}</title>{extra}</head><body>{h1}<p>{words}</p></body></html>"
        cls.pages = {"/": page("خانه"), "/tent/": page("خرید چادر"), "/tent/two/": page("چادر دو نفره", '<meta name="robots" content="noindex">', ""), "/about/": ("301", "/company/about/"), "/company/about/": page("درباره ما"),
                     "/shop/کیسه-خواب/": page("کیسه خواب"), "/rent/": ("302", "/")}
        cls.soft, cls.wall, cls.seen = False, False, []

    def do_GET(self):
        path, base = urllib.parse.unquote(self.path), f"http://127.0.0.1:{self.server.server_address[1]}"
        self.seen.append((self.command, path))
        kind, found = "text/html; charset=utf-8", self.pages.get(path)
        if self.wall:
            status, found = 403, "no"
        elif path == "/robots.txt":
            status, kind, found = 200, "text/plain", self.robots
        elif path == "/sitemap.xml":
            status, kind, found = 200, "application/xml", "<urlset>" + "".join(f"<url><loc>{base}{urllib.parse.quote(p)}</loc></url>" for p in self.pages) + "</urlset>"
        elif isinstance(found, tuple):
            self.send_response(int(found[0]))
            self.send_header("Location", base + found[1])
            return self.end_headers()
        else:
            status = 200 if found or self.soft else 404
            found = found or "<html><title>پیدا نشد</title><h1>اوه</h1></html>"
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(found.encode())

    def log_message(self, *_):
        pass


class Site(unittest.TestCase):
    """از ساختار تأییدشده تا محتوای منتشرشده."""
    TREE = """| keyword | page_title | section | target_url | parent_url | wave |
|---|---|---|---|---|---|
| چادر کوه | چادر | دسته | /tent/ | / | 1 |
| چادر دو نفره | چادر دو نفره | دسته | /tent/two/ | /tent/ | 1 |
| کیسه خواب | کیسه خواب | دسته | /sleeping-bag/ | / | 1 |
| چادر آلپ | چادر آلپ | محصول | /alp/ | /tent/ | 2 |
| اجاره چادر | اجاره | خدمت | /rent/ | / | 2 |
| راهنمای خرید چادر | راهنمای خرید چادر | بلاگ | /tent-guide/ | / | 3 |
| | درباره ما | سایر | /about/ | / | 1 |"""

    def setUp(self):
        shutil.rmtree(TMP / "projects/site", ignore_errors=True)
        ws.create_project({"slug": "site", "name": "سایت", "site_url": "https://site.example/", "language": "fa", "mode": "new", "gsc": "no"})
        FakeWordpress.reset()
        self.fake, self.url = serve(FakeWordpress)
        path = ws.project_dir("site") / "project.json"
        ws.write_text(path, json.dumps({**json.loads(path.read_text("utf-8")), "site_url": self.url + "/"}))
        rows = [("چادر کوه", "چادر", "دسته", 900), ("چادر دو نفره", "چادر دو نفره", "دسته", 300), ("کیسه خواب", "کیسه خواب", "دسته", 500), ("چادر آلپ", "چادر آلپ", "محصول", 40), ("اجاره چادر", "اجاره چادر", "خدمت", 60), ("راهنمای خرید چادر", "راهنمای خرید چادر", "بلاگ", 80)]
        kw.import_text("site", "| keyword | cluster | section | volume |\n|---|---|---|---|\n" + "\n".join(f"| {a} | {b} | {c} | {v} |" for a, b, c, v in rows))
        structure.import_answer("site", self.TREE)
        self.ids = {c["name"]: c["id"] for c in kw.view("site")["clusters"]}

        def clean():
            self.fake.shutdown()
            self.fake.server_close()
            (TMP / ".sites.json").unlink(missing_ok=True)
            shutil.rmtree(TMP / "projects/site", ignore_errors=True)
        self.addCleanup(clean)

    def link(self):
        return wordpress.connect("site", self.url, FakeWordpress.USER, FakeWordpress.PASSWORD)

    def built(self):
        self.link()
        structure.approve("site")
        for row in rollout.plan("site")["rows"]:
            if row["action"] == "create":
                rollout.build("site", row["key"])

    def text(self, title="خرید چادر کوه", body=""):
        return f"""Title: {title}
Meta Description: راهنمای خرید چادر کوه.
H1: چادر کوه
Slug: tent

=== متن ===

چادر کوه برای باد و سرما ساخته می‌شود و وزن کمی دارد. پیش از خرید، تعداد نفر و فصل استفاده را مشخص کنید و وزن آن را بسنجید.
{body}
<!--more-->

## کدام چادر؟

مدل [دو نفره](/tent/two/) سبک است. [راهنما](/tent-guide/) و <script>alert(1)</script> و [بد](javascript:alert(1)) و [گم](/nowhere/).

=== تصویرها ===

| file | alt | prompt |
|---|---|---|
| tent-photo | چادر کوه نارنجی | عکس واقعی |
"""

    def refuse(self, words, work, *given, **more):
        with self.assertRaisesRegex(ws.WorkspaceError, words):
            work(*given, **more)

    def test_connection(self):
        connect = lambda url=self.url, user=FakeWordpress.USER, password=FakeWordpress.PASSWORD: wordpress.connect("site", url, user, password)
        self.refuse("رمز برنامه درست نیست", connect, password="wrong")
        self.refuse("دامنهٔ همین پروژه", connect, "https://other.example/")
        self.refuse("دامنهٔ همین پروژه", connect, "http://169.254.169.254/")
        FakeWordpress.caps = ["publish_posts"]
        self.refuse("فقط نویسنده است", connect)
        FakeWordpress.reset()
        FakeWordpress.wall = 418
        self.refuse(r"کد 418.*فایروال", connect)
        FakeWordpress.wall = 0
        self.assertIsNone(wordpress.info("site"))
        info = connect()
        self.assertEqual((info["shop"], info["seo"], info["helper"], info["base"], info["user"]), (True, "rankmath", "1.0.0", "/product-category/", "mina"))
        self.assertNotIn(FakeWordpress.PASSWORD, json.dumps([info, rollout.view("site"), content.queue("site"), agent_text()], ensure_ascii=False))
        self.assertEqual((TMP / ".sites.json").stat().st_mode & 0o777, 0o600)
        for method in ("DELETE", "PUT", "PATCH"):
            self.refuse("حذف نمی‌کند", wordpress.client("site").call, method, "wp/v2/pages/1")
        wordpress.forget("site")
        self.assertIsNone(wordpress.info("site"))
        # ورود از صفحهٔ خود وردپرس: فقط یک بار و فقط برای همان کاربر
        go = urllib.parse.urlsplit(wordpress.begin("site", self.url, "boss", "https://tool.example/site-login"))
        back = dict(urllib.parse.parse_qsl(go.query))
        self.assertEqual((go.path, back["app_name"]), ("/wp-admin/authorize-application.php", "SEO Workspace"))
        state = {"state": back["success_url"].split("state=")[1], "user_login": "mina", "password": FakeWordpress.PASSWORD}
        self.assertTrue(wordpress.finish(state, "boss")["ok"])
        self.assertEqual(wordpress.info("site")["user"], "mina")
        self.refuse("معتبر نیست", wordpress.finish, state, "boss")
        other = wordpress.begin("site", self.url, "boss", "https://tool.example/site-login").split("state%3D")[1].split("&")[0]
        self.refuse("معتبر نیست", wordpress.finish, {**state, "state": other}, "someone")

    def test_feedback_revises_the_same_text(self):
        cid, user = self.ids["چادر"], {"username": "boss", "role": "admin", "projects": "*", "app": "Claude"}
        options = {"playbook": "page-content", "cluster": cid}
        call = lambda name, **more: agent.CALLS[name](user, {"project": "site", "task": "page-content", "cluster": cid, **more})
        pages = lambda: {p["cluster"]: p for p in json.loads(agent.CALLS["project_status"](user, {"project": "site"}))["pages"]}
        self.refuse("هنوز جوابی نیست", tasks.feedback, "site", "کوتاه‌تر شود", cluster=cid)
        self.assertIn("waits for the user's approval", call("save_answer", text=self.text()))
        self.assertNotIn("جواب قبلی", call("get_task"))
        first = tasks.kept("site", "page-content")[0]
        self.assertEqual((first["latest"], first["place"], first["waiting"]), (True, "review", False))
        # ویرایش دستی کاربر یک نسخه می‌شود و همان به مدل می‌رسد
        content.save("site", cid, {"title": "خرید چادر سبک"})
        content.approve("site", [cid])
        self.assertTrue(content.approved("site", cid))
        tasks.feedback("site", "کوتاه‌تر شود\n- قیمت حذف شود", cluster=cid, keep_rule=True)
        self.assertFalse(content.approved("site", cid))
        rows = tasks.kept("site", "page-content")
        self.assertEqual([(r["by"], r["latest"], r["waiting"]) for r in rows], [(tasks.EDITED, True, True), ("Claude", False, False)])
        self.assertIn("- کوتاه‌تر شود\n- قیمت حذف شود", ws.read_doc("site", "rules.md"))
        ws.add_rules("site", "کوتاه‌تر شود\nلحن رسمی")
        self.assertEqual(ws.read_doc("site", "rules.md").count("کوتاه‌تر شود"), 1)
        self.assertEqual(ws.read_doc("site", "rules.md").count("## نکته‌های بازخورد"), 1)
        for pack in (call("get_task"), pc.build_pack("site", options)["markdown"]):
            self.assertIn("> کوتاه‌تر شود", pack)
            self.assertLess(pack.index("### بازخورد من روی جواب قبلی"), pack.index("## جواب قبلی"))
            self.assertIn("Title: خرید چادر سبک", pack.split("## جواب قبلی")[1])
        self.assertEqual(pages()[cid]["feedback"], ["page-content"])
        self.assertNotIn("feedback", pages()[self.ids["کیسه خواب"]])
        self.assertNotIn("جواب قبلی", pc.build_pack("site", {"playbook": "page-content", "cluster": self.ids["کیسه خواب"]})["markdown"])
        # نسخهٔ تازه بازخورد را می‌بندد و نسخه‌های قبلی می‌مانند
        call("save_answer", text=self.text("چادر کوتاه"))
        rows = tasks.kept("site", "page-content")
        self.assertEqual([r["by"] for r in rows], ["Claude", tasks.EDITED, "Claude"])
        self.assertEqual((rows[0]["waiting"], rows[1]["waiting"], rows[1]["feedback"]["text"][:10]), (False, False, "کوتاه‌تر ش"))
        self.assertNotIn("جواب قبلی", call("get_task"))
        self.assertNotIn("feedback", pages()[cid])
        self.refuse("نسخهٔ تازه‌تری", tasks.feedback, "site", "چیزی", answer_id=rows[1]["id"])
        tasks.use("site", rows[1]["id"])
        self.assertEqual((content.load("site")[cid]["title"], content.approved("site", cid)), ("خرید چادر سبک", False))
        self.assertEqual(len(tasks.kept("site", "page-content")), 3)
        # تأیید خود کاربر بازخورد باز را می‌بندد؛ متن خالی هم آن را برمی‌دارد
        tasks.feedback("site", "باز هم کوتاه‌تر", cluster=cid)
        content.approve("site", [cid])
        self.assertIsNone(tasks.pending("site", options))
        self.assertIn("NOT replaced", call("save_answer", text=self.text("متن رسیده بعد از تأیید")))
        self.assertEqual(tasks.kept("site", "page-content")[0]["place"], "held")
        self.assertEqual(content.load("site")[cid]["title"], "خرید چادر سبک")
        tasks.feedback("site", "لحن ساده‌تر", cluster=cid)
        self.assertTrue(tasks.pending("site", options))
        tasks.feedback("site", "", cluster=cid)
        self.assertIsNone(tasks.pending("site", options))
        # فرمی که پیش از رسیدن نسخهٔ تازه باز شده روی آن ذخیره نمی‌شود
        self.refuse("نسخهٔ تازه‌ای", content.save, "site", cid, {"title": "x", "seen": "2020-01-01T00:00:00+00:00"})
        # بقیهٔ تسک‌ها با موضوعشان شناخته می‌شوند
        tasks.keep("site", "site-structure", "", "جواب ساختار ~~~~ با بلوک")
        tasks.feedback("site", "دسته‌ها کمتر شوند", answer_id=answers.latest("site", "site-structure")["id"])
        pack = pc.build_pack("site", {"playbook": "site-structure"})
        self.assertEqual(pack["earlier"]["feedback"], "دسته‌ها کمتر شوند")
        self.assertIn("\n~~~~~\nجواب ساختار ~~~~ با بلوک\n~~~~~", pack["markdown"])

    def test_answer_in_a_code_block_reads_as_text(self):
        show = lambda text: render_html.to_html(render_html.unwrap(text))
        page = show(f"متن آماده است:\n\n```\n{self.text()}```\n\nپایان")
        self.assertNotIn("<pre", page)
        self.assertIn("<strong>Title:</strong> خرید چادر کوه", page)
        self.assertRegex(page, r"<h2[^>]*>متن</h2>")
        self.assertIn("دو نفره <code>/tent/two/</code>", page)
        for bad in ("<script", "href=", "=== "):
            self.assertNotIn(bad, page)
        self.assertIn('<pre dir="ltr">{&quot;a&quot;: 1}</pre>', show('```json\n{"a": 1}\n```'))
        self.assertIn("&lt;b&gt;", show("```markdown\n<b>x</b>\n```"))
        self.assertNotIn("<pre", show("~~~~markdown\nمتن\n```\nکد\n```\n~~~~").replace("<pre dir=\"rtl\">کد</pre>", ""))

    def test_structure_is_built_once_and_nothing_is_overwritten(self):
        about = FakeWordpress.add("page", slug="about", title="دربارهٔ شرکت", content="<p>متن خودشان</p>")
        self.link()
        self.refuse("اول ساختار سایت را تأیید", rollout.build, "site", "/tent/")
        structure.approve("site")
        FakeWordpress.log.clear()
        plan = rollout.plan("site")
        self.assertEqual({r["title"]: (r["type"], r["action"]) for r in plan["rows"]}, {"صفحهٔ اصلی": ("", "skip"), "چادر": ("دستهٔ محصول", "create"), "چادر دو نفره": ("دستهٔ محصول", "create"), "چادر آلپ": ("محصول", "later"), "کیسه خواب": ("دستهٔ محصول", "create"),
                                                                                       "اجاره": ("برگه", "create"), "راهنمای خرید چادر": ("نوشته", "later"), "درباره ما": ("برگه", "exists")})
        self.assertEqual({m for m, *_ in FakeWordpress.log}, {"GET"})  # پیش‌نمایش چیزی نمی‌نویسد
        self.assertEqual(next(r["url"] for r in plan["rows"] if r["title"] == "چادر دو نفره"), "/product-category/tent/two/")
        two = next(r["key"] for r in plan["rows"] if r["title"] == "چادر دو نفره")
        self.refuse("اول «چادر» باید ساخته شود", rollout.build, "site", two)
        made = [rollout.build("site", r["key"]) for r in plan["rows"] if r["action"] == "create"]
        self.assertTrue(all(m["created"] for m in made))
        self.assertFalse(rollout.build("site", "/tent/")["created"])  # کلیک دوم با آدرس قبلی
        cats = {r["name"]: r for r in FakeWordpress.items.values() if r["kind"] == "product_cat"}
        self.assertEqual(cats["چادر دو نفره"]["parent"], cats["چادر"]["id"])
        self.assertEqual([r["status"] for r in FakeWordpress.items.values() if r["title"] == "اجاره"], ["draft"])
        self.assertEqual((about["title"], about["content"], about["status"]), ("دربارهٔ شرکت", "<p>متن خودشان</p>", "publish"))
        count = len(FakeWordpress.items)
        again = rollout.plan("site")
        self.assertEqual((again["create"], again["exists"], len(FakeWordpress.items)), (0, 5, count))
        self.assertTrue(rollout.progress("site")["done"])
        self.assertEqual({m for m, *_ in FakeWordpress.log}, {"GET", "POST"})
        # آدرس واقعی سایت در کیورد مپ نشسته و صفحهٔ ساخته‌شده دیگر با جدول مدل جابه‌جا نمی‌شود
        self.assertTrue(next(c for c in kw.view("site")["clusters"] if c["name"] == "چادر")["target_url"].endswith("/product-category/tent/"))
        self.assertEqual(rollout.import_slugs("site", "| target_url | new_url |\n|---|---|\n| /product-category/tent/ | /x/ |\n| /tent-guide/ | /buy-guide/ |"), {"moved": 1, "kept": 1})
        # ویژگی‌ها
        self.assertEqual(rollout.import_attributes("site", "| attribute | slug | values | categories |\n|---|---|---|---|\n| جنس | material | نایلون، پلی‌استر | چادر |")["count"], 1)
        self.assertEqual(rollout.build_attribute("site", "جنس"), {"created": True, "added": 2})
        self.assertEqual(rollout.build_attribute("site", "جنس"), {"created": False, "added": 0})
        self.assertFalse(FakeWordpress.attributes[0]["has_archives"])

    def test_child_waits_for_its_parent_and_first_wave_is_enough(self):
        self.link()
        structure.approve("site")
        cid, rows = self.ids["چادر دو نفره"], {r["title"]: r for r in rollout.plan("site")["rows"]}
        content.take("site", cid, self.text(title="چادر دو نفره سبک"))
        content.approve("site", [cid])
        self.refuse("زیر «چادر» است", content.publish, "site", cid)  # وگرنه زیردسته در ریشهٔ سایت می‌نشست
        self.assertFalse(any(r["kind"] == "product_cat" and r["name"] == "چادر دو نفره" for r in FakeWordpress.items.values()))
        self.assertFalse(rollout.progress("site")["done"])
        for name in ("چادر", "چادر دو نفره", "کیسه خواب", "درباره ما"):
            rollout.build("site", rows[name]["key"])
        state = rollout.progress("site")
        self.assertEqual((state["done"], state["made"], state["total"], state["next_wave"]), (True, 4, 5, 2))
        self.assertIn("1 صفحه برای موج‌های بعد", next(s["state"] for s in intake.workflow("site")["steps"] if s["id"] == "site"))
        content.publish("site", cid)

    def custom(self):
        CustomSite.reset()
        server, url = serve(CustomSite)
        path = ws.project_dir("site") / "project.json"
        ws.write_text(path, json.dumps({**json.loads(path.read_text("utf-8")), "site_url": url + "/"}))
        self.addCleanup(lambda: (server.shutdown(), server.server_close()))
        public = mock.patch.object(kw, "_check_public", lambda project, target: None if kw._own_url(project, target) else self.fail(target))
        public.start()
        self.addCleanup(public.stop)
        structure.approve("site")
        return url

    def test_site_built_by_a_developer_is_checked_from_outside(self):
        url = self.custom()
        self.refuse("از ابتدا", rollout.check, "site", ["/tent/"])
        keys = rollout.survey("site")["keys"]
        seen = {}
        for n in range(0, len(keys), rollout.BATCH):
            seen.update(rollout.check("site", keys[n:n + rollout.BATCH])["seen"])
        self.assertEqual(seen, {"/": "ok", "/tent/": "ok", "/tent/two/": "ok", "/alp/": "missing", "/sleeping-bag/": "missing", "/rent/": "missing", "/tent-guide/": "missing", "/about/": "moved"})
        self.assertEqual({m for m, _ in CustomSite.seen}, {"GET"})
        data = rollout.view("site")
        pages = {r["title"]: r for r in data["pages"]}
        self.assertEqual(pages["چادر دو نفره"]["seen"]["notes"], ["noindex دارد و در گوگل نمی‌آید", "H1 ندارد"])
        self.assertEqual((pages["چادر"]["there"], pages["چادر"]["seen"]["notes"]), (True, []))
        self.assertIn("صفحهٔ اصلی", pages["اجاره"]["seen"]["notes"][0])
        self.assertTrue(pages["درباره ما"]["seen"]["to"].endswith("/company/about/"))
        # همان صفحه با آدرس دیگر در نقشهٔ سایت هست؛ پیشنهاد می‌شود و خودکار چیزی عوض نمی‌شود
        self.assertEqual((pages["کیسه خواب"]["like"], pages["چادر آلپ"]["like"]), (url + "/shop/کیسه-خواب/", ""))
        self.assertEqual((data["probe"]["always"], data["probe"]["closed"], data["probe"]["more"]), (None, False, 0))
        self.assertNotIn("robots", data["probe"])
        self.assertEqual((data["progress"]["made"], data["progress"]["done"]), (2, False))
        self.refuse("از همین سایت", rollout.same, "site", "/sleeping-bag/", "https://other.example/x/")
        self.refuse("صفحهٔ دیگری", rollout.same, "site", "/sleeping-bag/", "/tent/")
        rollout.same("site", "/sleeping-bag/", pages["کیسه خواب"]["like"])
        rollout.same("site", "/about/", pages["درباره ما"]["seen"]["to"])
        self.assertTrue(rollout.progress("site")["done"])  # موج ۱ کامل است
        self.assertIn("/shop/", urllib.parse.unquote(next(c for c in kw.view("site")["clusters"] if c["name"] == "کیسه خواب")["target_url"]))
        # صفحه‌ای که از سایت برداشته شود دیگر «هست» نیست
        del CustomSite.pages["/tent/"]
        rollout.check("site", ["/tent/"])
        self.assertFalse(rollout.progress("site")["done"])

    def test_site_that_answers_everything_or_refuses(self):
        self.custom()
        CustomSite.soft = True
        rollout.survey("site")
        self.assertEqual(rollout.check("site", ["/alp/", "/tent/"])["seen"], {"/alp/": "missing", "/tent/": "ok"})
        self.assertTrue(rollout.view("site")["probe"]["always"])
        CustomSite.wall = True
        self.refuse("فایروال", rollout.survey, "site")

    def test_platform_from_opening_answers_and_developer_file(self):
        self.assertEqual(rollout.platform("site"), "")
        intake.answer("site", {"platform": "اختصاصی با لاراول", "site_state": "تازه راه افتاده"})
        data = rollout.view("site")
        self.assertEqual((data["platform"], data["said"], data["answers"]["slugs"]), ("custom", True, "latin"))
        rollout.answer("site", {"platform": "wordpress"})
        self.assertEqual((rollout.view("site")["platform"], rollout.view("site")["said"]), ("wordpress", False))
        pages, *_, rules = rollout.sheets("site")
        self.assertEqual([r[2] for r in pages["rows"]][:3], ["صفحهٔ اصلی", "چادر", "چادر دو نفره"])
        two = next(r for r in pages["rows"] if r[2] == "چادر دو نفره")
        self.assertEqual((two[4], two[5]), ("چادر", "صفحهٔ اصلی ‹ چادر ‹ چادر دو نفره"))
        self.assertTrue(two[3].startswith("http"))
        self.assertGreater(len(rules["rows"]), 8)
        with zipfile.ZipFile(io.BytesIO(content.handover("site"))) as pack:  # پیش از نوشتن متن هم فهرست کار آماده است
            self.assertIn("site-pages.xlsx", pack.namelist())

    def test_answer_is_read_cleaned_and_held_until_approved(self):
        item = content.parse("بفرمایید:\n\n```markdown\n" + self.text(body="\nگارانتی [تکمیل شود: مدت] است.") + "```\nموفق باشید")
        self.assertEqual((item["title"], item["h1"], item["slug"], [i["name"] for i in item["images"]]), ("خرید چادر کوه", "چادر کوه", "tent", ["tent-photo"]))
        self.assertNotIn("موفق", item["body"])
        self.refuse("متن صفحه در جواب پیدا نشد", content.parse, "Title: x\n\nکوتاه")
        cid = self.ids["چادر"]
        self.assertEqual(content.counts("site")["review"], 0)
        kept = tasks.keep("site", "page-content", "چادر", self.text(body="\nگارانتی [تکمیل شود: مدت] است."), cid)
        self.assertEqual(kept["content"], "taken")
        self.assertEqual(tasks.keep("site", "page-content", "چادر", "جواب بی‌قالب", cid)["content"], "unread")
        found = content.detail("site", cid)
        for bad in ("<script", "javascript:"):
            self.assertNotIn(bad, found["html"] + found["plain"])
        self.assertIn("&lt;script&gt;", found["plain"])
        texts = " ".join(c["text"] for c in found["checks"])
        for words in ("جای خالی", "نه در سایت دیده شده", "هنوز منتشر نشده", "آدرس لینک درست نیست", "بارگذاری نشده"):
            self.assertIn(words, texts)
        self.assertEqual(content.approve("site", [cid])["held"][0]["name"], "چادر")
        content.save("site", cid, {"body": found["item"]["body"].replace("[تکمیل شود: مدت]", "دو سال")})
        self.assertEqual(content.approve("site", [cid]), {"approved": 1, "held": []})
        self.assertFalse(content.save("site", cid, {})["changed"])
        self.assertEqual(content.detail("site", cid)["state"], "ready")
        # جواب بعدی یک برنامه، متن تأییدشده را عوض نمی‌کند
        self.assertEqual(tasks.keep("site", "page-content", "چادر", self.text(title="دیگر"), cid, app="x", by="Claude")["content"], "held")
        self.assertEqual(content.detail("site", cid)["item"]["title"], "خرید چادر کوه")
        png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 50).decode()
        self.refuse("فقط تصویر", content.add_image, "site", cid, "x", base64.b64encode(b"<svg onload=1>").decode())
        content.add_image("site", cid, "../../Tent Photo.PNG", png)
        file = next(i["file"] for i in content.detail("site", cid)["item"]["images"] if i.get("file"))
        self.assertRegex(file, r"^tent-photo-[0-9a-f]{8}\.png$")
        content.add_image("site", cid, "second", png, "دوم")
        self.assertIn("در متن جایی ندارند", " ".join(c["text"] for c in content.detail("site", cid)["checks"]))
        content.drop_image("site", cid, "second")
        content.save("site", cid, {"body": content.detail("site", cid)["item"]["body"] + "\n\n![چادر](tent-photo.png)"})
        self.assertEqual(content.detail("site", cid)["state"], "review")  # تغییر متن تأیید را برمی‌دارد
        content.approve("site", [cid])
        self.refuse("تصویر پیدا نشد", content.media, "site", "../project.json")
        with zipfile.ZipFile(io.BytesIO(content.handover("site"))) as pack:
            self.assertEqual(sorted(n.split("/")[0] for n in pack.namelist()), ["images", "pages", "pages.csv", "site-pages.xlsx"])
            page = pack.read(next(n for n in pack.namelist() if n.startswith("pages/"))).decode()
        self.assertIn(f'<img src="../images/{file}" alt="چادر کوه نارنجی">', page)
        self.assertNotIn("javascript:", page)

    def test_publish_asks_before_replacing_and_can_go_back(self):
        self.built()
        cid = self.ids["چادر"]
        self.refuse("هنوز تأیید نشده", content.publish, "site", cid)
        content.take("site", cid, self.text())
        content.approve("site", [cid])
        content.add_image("site", cid, "tent-photo", base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 50).decode())
        term = next(r for r in FakeWordpress.items.values() if r["name"] == "چادر")
        term.update(description="<h2>متن قدیمی</h2><p>کارفرما نوشته است.</p>", seo={"title": "عنوان قدیمی"})
        FakeWordpress.log.clear()
        asked = content.publish("site", cid)
        self.assertEqual((asked["needs"], asked["words"], asked["live"]), ("replace", 5, True))
        self.assertEqual({m for m, *_ in FakeWordpress.log}, {"GET"})
        done = content.publish("site", cid, replace=True)
        self.assertEqual((done["status"], done["seo"], done["lost"], done["pending"]), ("publish", "written", False, 1))
        self.assertIn('<a href="' + self.url + '/product-category/tent/two/">دو نفره</a>', urllib.parse.unquote(term["description"]))
        self.assertIn("مدل", term["description"])
        for bad in ("<script", "javascript:", "/nowhere/", "/tent-guide/"):
            self.assertNotIn(bad, term["description"])
        self.assertEqual((term["seo"]["title"], term["description"].count("<!--more-->"), term["description"].count("wp-image-")), ("خرید چادر کوه", 1, 0))
        self.assertEqual(content.detail("site", cid)["state"], "live")
        self.assertNotIn("needs", content.publish("site", cid))  # متن خودمان دوباره پرسیده نمی‌شود
        content.restore("site", cid)
        self.assertEqual((term["description"], term["seo"]["title"]), ("<h2>متن قدیمی</h2><p>کارفرما نوشته است.</p>", "عنوان قدیمی"))
        self.refuse("نسخهٔ قبلی", content.restore, "site", cid)

    def test_each_kind_goes_to_its_place(self):
        self.built()
        for name in ("راهنمای خرید چادر", "اجاره چادر", "چادر آلپ", "کیسه خواب"):
            content.take("site", self.ids[name], self.text(title=name))
        content.approve("site", list(self.ids.values()))
        saved = lambda title: next(r for r in FakeWordpress.items.values() if title in (r["title"], r["name"]) and r["kind"] != "product_cat")
        # محصول حتی با «منتشر شود» پیش‌نویس می‌ماند و زیر دستهٔ خودش می‌رود
        self.assertEqual(content.publish("site", self.ids["چادر آلپ"], "publish")["status"], "draft")
        product = next(g for m, p, g, _ in FakeWordpress.log if (m, p) == ("POST", "wc/v3/products"))
        self.assertEqual((product["status"], product["categories"][0]["id"]), ("draft", next(r["id"] for r in FakeWordpress.items.values() if r["name"] == "چادر")))
        # تاریخ آینده در تقویم یعنی زمان‌بندی در خود وردپرس
        day = (date.today() + timedelta(days=9)).isoformat()
        schedule.change("site", {"id": self.ids["راهنمای خرید چادر"], "date": day})
        self.assertEqual(content.publish("site", self.ids["راهنمای خرید چادر"], "schedule")["status"], "future")
        self.assertEqual(next(r for r in FakeWordpress.items.values() if r["kind"] == "post")["date"], day + "T09:00:00")
        self.assertEqual(content.publish("site", self.ids["اجاره چادر"], "publish")["status"], "publish")
        self.assertEqual({k: v for k, v in content.counts("site").items() if v}, {"brief": 2, "ready": 1, "draft": 1, "scheduled": 1, "live": 1})
        self.assertNotIn("<!--more-->", saved("چادر کوه")["content"])
        # صفحهٔ چیده‌شده با صفحه‌ساز و دستهٔ بدون افزونهٔ کمکی دست نمی‌خورند
        page = next(r for r in FakeWordpress.items.values() if r["kind"] == "page" and r["slug"] == "rent")
        page["rendered"] = '<div data-elementor-type="wp-page">x</div>'
        self.refuse("صفحه‌ساز", content.publish, "site", self.ids["اجاره چادر"], "publish", True)
        FakeWordpress.helper = False
        wordpress.refresh("site")
        self.refuse("افزونهٔ کمکی", content.publish, "site", self.ids["کیسه خواب"], "publish", True)
        self.assertEqual({m for m, *_ in FakeWordpress.log}, {"GET", "POST"})

    def test_calendar_and_excel(self):
        self.assertEqual([schedule.jalali(d) for d in ("2024-03-19", "2024-03-20", "2025-03-20", "2025-03-21", "2026-03-21", "2026-12-26")], ["1402/12/29", "1403/01/01", "1403/12/30", "1404/01/01", "1405/01/01", "1405/10/05"])
        schedule.change("site", {"start": "2027-01-02", "pages": "۲", "blog": 1})  # شنبه
        plan = schedule.view("site")
        self.assertEqual([[r["date"] for r in plan["tracks"][t]] for t in ("pages", "blog")], [["2027-01-02", "2027-01-04", "2027-01-09", "2027-01-11", "2027-01-16"], ["2027-01-02"]])
        self.assertEqual([r["section"] for r in plan["tracks"]["blog"]], ["بلاگ"])
        self.assertEqual(plan["tracks"]["blog"][0]["supports"]["name"], "چادر")
        self.refuse("تاریخ معتبر نیست", schedule.change, "site", {"start": "2027-13-01"})
        found = tasks.import_table("site", "blog-ideas", "| keyword | cluster | section | supports |\n|---|---|---|---|\n| شستن چادر | شستن چادر | بلاگ | چادر |\n| چادر کوه | چادر | بلاگ | چادر |", chosen=True)
        self.assertEqual(found["topics"], 1)
        self.assertEqual({c["name"]: c["section"] for c in kw.view("site")["clusters"]}["چادر"], "دسته")
        self.assertEqual(len(schedule.view("site")["tracks"]["blog"]), 2)
        book = schedule.workbook([{"title": "آزمون & ۱", "head": ["تاریخ", "متن"], "rows": [["2027-01-02", '=HYPERLINK("http://x")'], [None, "<b>\x07"]]}], True)
        with zipfile.ZipFile(io.BytesIO(book)) as pack:
            for name in pack.namelist():
                ElementTree.fromstring(pack.read(name))
            sheet = pack.read("xl/worksheets/sheet1.xml").decode()
        self.assertIn("<v>46389</v>", sheet)
        self.assertNotIn("<f>", sheet)
        self.assertIn('rightToLeft="1"', sheet)

    def test_plan_holds_only_what_the_team_can_do(self):
        names = lambda plan, where, track="pages": [r["name"] for r in plan[where][track]]  # noqa: E731
        schedule.change("site", {"start": "2027-01-02", "pages": 1, "blog": 1, "weeks": 4})
        plan = schedule.view("site")
        self.assertEqual((len(names(plan, "tracks")), len(names(plan, "waiting")), plan["end"]), (4, 1, "2027-01-29"))
        with zipfile.ZipFile(io.BytesIO(schedule.excel("site"))) as book:
            self.assertIn("فهرست انتظار", book.read("xl/workbook.xml").decode())
        out, last = names(plan, "waiting")[0], names(plan, "tracks")[-1]
        self.assertEqual(content.counts("site")["brief"], 5)                     # فهرست انتظار کار این مرحله نیست
        # آوردن یک صفحه جای آخرین صفحه را می‌گیرد و ابزار نامش را می‌گوید
        self.assertEqual(schedule.change("site", {"planned": True, "id": self.ids[out]}), {"ok": True, "left": [last]})
        self.assertEqual(names(schedule.view("site"), "waiting"), [last])
        # کنار گذاشتن یکی دیگر جا را برای همان صفحه باز می‌کند
        schedule.change("site", {"planned": False, "ids": [self.ids["چادر"]]})
        self.assertEqual(names(schedule.view("site"), "waiting"), ["چادر"])
        # صفحه‌ای که بریفش آماده است با پر شدن ظرفیت هم بیرون نمی‌رود
        tasks.keep("site", "category-brief", "چادر دو نفره", "بریف " * 40, self.ids["چادر دو نفره"])
        schedule.change("site", {"pages": 0, "blog": 0})
        self.assertIn("چادر دو نفره", names(schedule.view("site"), "tracks"))
        schedule.change("site", {"weeks": 9})
        self.assertEqual(focus.load("site")["weeks"], 4)

    LINKS = '<h2>خرید چادر کوهستان</h2><p>پیش از <a href="/x/">خرید چادر کوهستان</a> وزن را بسنجید. بعد از خريد‌ چادر كوهستان، کف‌پوش بخرید.</p>'

    def linked(self):
        """چادر نزدیک صفحهٔ اول است و نوشتهٔ «tent-care» هم برای همان عبارت دیده می‌شود."""
        self.link()
        term = FakeWordpress.add("product_cat", slug="tent", name="چادر")
        post = FakeWordpress.add("post", slug="tent-care", title="نگهداری چادر", content=self.LINKS)
        page, care = f"{self.url}/product-category/tent/", f"{self.url}/tent-care/"
        row = lambda q, p, i, pos: {"query": q, "page": p, "clicks": 3, "impressions": i, "position": pos}  # noqa: E731
        kw.load_gsc("site", [row("خرید چادر کوهستان", page, 900, 8), row("خرید چادر کوهستان", care, 120, 30)], ["2026-01-01", "2026-03-31"])
        path = ws.project_dir("site") / "project.json"
        ws.write_text(path, json.dumps({**json.loads(path.read_text("utf-8")), "gsc": True}))
        found = links.view("site")
        target = next(t for t in found["targets"] if t["url"] == page)
        return term, post, target, target["links"][0]

    def test_internal_link_is_suggested_and_placed_once(self):
        _, post, target, row = self.linked()
        self.assertEqual((row["label"], row["anchor"], row["state"]), (f"{self.url}/tent-care/", "خرید چادر کوهستان", "unknown"))
        # فایروال جلوی خواندن صفحه را گرفته؛ متن از خود وردپرس خوانده می‌شود
        with mock.patch.object(onpage, "read", side_effect=ws.WorkspaceError("فایروال سایت اجازه نداد.")):
            self.assertEqual(links.check("site")["blocked"], "")
        row = next(r for t in links.view("site")["targets"] if t["key"] == target["key"] for r in t["links"])
        self.assertEqual((row["state"], nz.query_key(row["says"])), ("missing", nz.query_key("خرید چادر کوهستان")))
        FakeWordpress.log.clear()
        look = links.insert("site", row["id"])
        self.assertEqual((look["kind"], look["live"], {m for m, *_ in FakeWordpress.log}), ("نوشته", True, {"GET"}))
        self.assertTrue(look["before"].endswith("بعد از ") and look["after"].startswith("، کف"))
        links.insert("site", row["id"], True)
        tag = f'<a href="{self.url}/product-category/tent/">خريد‌ چادر كوهستان</a>'
        self.assertEqual(post["content"], self.LINKS.replace("خريد‌ چادر كوهستان", tag))
        self.assertEqual(actions.load("site")[actions._key(target["url"])]["note"], "1 لینک داخلی اضافه شد")
        self.assertEqual(links.insert("site", row["id"]), {"there": True})
        self.refuse("برداشتن لینک", links.mark, "site", [row["id"]], "")
        # متن بعد از آن ویرایش شده؛ فقط همان لینک برداشته می‌شود
        post["content"] += "<p>تازه</p>"
        self.assertEqual(links.undo("site", row["id"]), {"ok": True, "gone": False})
        self.assertEqual(post["content"], self.LINKS + "<p>تازه</p>")
        self.refuse("ابزار نگذاشته", links.undo, "site", row["id"])

    def test_internal_link_stays_out_of_builders_and_firewalls(self):
        _, post, target, row = self.linked()
        post["content"] = '<div data-elementor-type="wp-post">خرید چادر کوهستان</div>'
        self.refuse("صفحه‌ساز", links.insert, "site", row["id"], True)
        post["content"] = "<h2>خرید چادر کوهستان</h2><p>متن دیگر</p>"
        self.assertTrue(links.insert("site", row["id"], True)["missing"])
        self.assertNotIn("<a", post["content"])
        links.mark("site", [row["id"]], "done")
        links.mark("site", [row["id"]], "")
        self.assertEqual(links.load("site")["pairs"], {})
        self.refuse("شناخته نشد", links.mark, "site", [row["id"]], "live")
        self.refuse("پیدا نشد", links.mark, "site", ["0" * 12], "done")
        wordpress.forget("site")
        with mock.patch.object(onpage, "read", side_effect=ws.WorkspaceError("فایروال سایت اجازه نداد.")):
            found = links.check("site")
        self.assertEqual((found["left"], found["blocked"], links.load("site")["read"]), (0, "فایروال سایت اجازه نداد.", {}))
        self.assertIsNone(links.spot("<p>خرید چادر کوهستانی</p>", ["خرید چادر کوهستان"]))   # وسط واژهٔ دیگر لینک نمی‌شود

    def test_schema_follows_the_tree_and_the_text(self):
        structure.approve("site")
        cid = self.ids["چادر دو نفره"]
        faq = "\n## پرسش‌های پرتکرار\n\n### چند نفر جا می‌شوند؟\n\nدو نفر با [کوله](/bag/) </script>.\n\n### گارانتی دارد؟\n\n[تکمیل شود: مدت]\n\n### ضدآب است؟\n\nبله، تا **سه هزار** میلی‌متر.\n\n## جمع‌بندی\n\nپایان."
        content.take("site", cid, self.text(body=faq))
        found = content.detail("site", cid)["schema"]
        self.assertEqual((found["types"], found["questions"], found["plugin"]), (["BreadcrumbList", "FAQPage"], 2, ""))
        blocks = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', found["code"], re.S)]
        steps = blocks[0]["itemListElement"]
        self.assertEqual([(s["position"], s["name"], s["item"].removeprefix(self.url)) for s in steps], [(1, "خانه", "/"), (2, "چادر", "/tent/"), (3, "چادر کوه", "/tent/two/")])
        self.assertEqual([(q["name"], q["acceptedAnswer"]["text"]) for q in blocks[1]["mainEntity"]], [("چند نفر جا می‌شوند؟", "دو نفر با کوله </script>."), ("ضدآب است؟", "بله، تا سه هزار میلی‌متر.")])
        post = self.ids["راهنمای خرید چادر"]
        content.take("site", post, self.text())
        content.approve("site", [post])
        article = content.detail("site", post)["schema"]
        self.assertEqual(article["types"], ["BreadcrumbList", "Article"])
        self.assertNotIn("datePublished", article["code"])                       # هنوز منتشر نشده است
        with zipfile.ZipFile(io.BytesIO(content.handover("site"))) as pack:
            self.assertTrue(any('"@type": "Article"' in pack.read(n).decode() for n in pack.namelist() if n.endswith(".html")))
        self.link()
        self.assertEqual(content.detail("site", cid)["schema"]["plugin"], "Rank Math")

    def test_wording_is_checked_against_rules_and_the_cluster(self):
        kw.import_text("site", "| keyword | cluster | section | volume |\n|---|---|---|---|\n| چادر برزنتی | چادر | دسته | 90 |")
        cid = self.ids["چادر"]
        content.take("site", cid, self.text(body="ارزان ترین مدل‌ها اینجاست. " + "چادر کوه سبک است. " * 9))
        texts = " ".join(c["text"] for c in content.detail("site", cid)["checks"])
        for words in ("«ارزان‌ترین» در متن هست", "«چادر کوه» در متن 1", "چادر برزنتی", "متن فقط"):
            self.assertIn(words, texts)
        self.assertNotIn("بهترین", texts)
        self.assertEqual([c for c in content.detail("site", cid)["checks"] if c["level"] == "stop"], [])  # هیچ‌کدام جلوی انتشار را نمی‌گیرد

    def test_live_site_changes_need_an_admin(self):
        self.addCleanup(lambda: [(TMP / n).unlink(missing_ok=True) for n in (".users.json", ".sessions.json")])
        for n in (".users.json", ".sessions.json"):
            (TMP / n).unlink(missing_ok=True)
        users.ensure_first("server-password-1")
        users.change("admin", {"username": "boss", "password": "my-own-password-9"})
        sid = {"editor": users.use_link(users.invite("editor", ["site"]), {"username": "edi", "password": "my-own-password-8"}), "admin": users.login("boss", "my-own-password-9")}
        httpd, url = serve(server.Handler)
        httpd.login = True
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

        def ask(who, path, body=None):
            request = urllib.request.Request(url + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json", "Cookie": f"sid={sid[who]}"})
            try:
                with oauth.OPENER.open(request) as response:
                    return response.status, response.read(), response.headers
            except urllib.error.HTTPError as exc:
                with exc:
                    return exc.code, exc.read(), exc.headers
        self.link()
        structure.approve("site")
        cid = self.ids["کیسه خواب"]
        content.take("site", cid, self.text())
        FakeWordpress.log.clear()
        self.assertEqual(ask("editor", "/api/projects/site/content/approve", {"ids": [cid]})[0], 200)  # همکار متن را تأیید می‌کند
        for path in ("site/connect", "site/begin", "site/refresh", "site/forget", "site/plan", "site/build", "site/attribute", "content/publish", "content/restore"):
            self.assertEqual(ask("editor", f"/api/projects/site/{path}", {"id": cid, "key": "/tent/"})[0], 403, path)
        self.assertEqual(ask("editor", "/site-login?state=x&password=y")[2]["Location"], "/")
        self.assertEqual(FakeWordpress.log, [])
        self.assertEqual(ask("admin", "/api/projects/site/site/build", {"key": "/sleeping-bag/"})[0], 200)
        self.assertEqual(json.loads(ask("admin", "/api/projects/site/content/publish", {"id": cid})[1])["status"], "publish")
        # برگشت از وردپرس: رمز در نشانی بعدی نیست و نتیجه یک بار دیده می‌شود
        go = json.loads(ask("admin", "/api/projects/site/site/begin", {"url": self.url})[1])["go"]
        back = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(go).query))["success_url"].removeprefix(url)
        status, _, headers = ask("admin", f"{back}&user_login=mina&password={urllib.parse.quote(FakeWordpress.PASSWORD)}")
        self.assertEqual((status, headers["Location"]), (303, "/#/site/site"))
        self.assertEqual([bool((json.loads(ask("admin", "/api/projects/site/site")[1])["login"] or {}).get("ok")) for _ in range(2)], [True, False])
        for path, name in (("/api/helper.zip", b"PK"), ("/api/projects/site/calendar.xlsx", b"PK"), ("/api/projects/site/pages.xlsx", b"PK"), ("/api/projects/site/handover.zip", b"PK")):
            status, data, headers = ask("editor", path)
            self.assertEqual((status, data[:2]), (200, name))
            self.assertIn("attachment", headers["Content-Disposition"])


def agent_text():
    """همهٔ چیزی که یک برنامهٔ بیرونی از وضعیت پروژه می‌بیند."""
    return [t for t in (ws.load_project("site"), intake.workflow("site"))]


class OnPage(unittest.TestCase):
    HTML = """<!doctype html><html lang="fa"><head><title> خرید کفش  کوه | فروشگاه </title><meta name="Description" content="کوتاه"><link rel=canonical href="/other/">
    <script type="application/ld+json">{"@graph":[{"@type":"Product","offers":{"@type":"Offer"}}]}</script><style>.x{}</style></head>
    <body><header><nav><a href="/menu/">منو</a></nav></header><main><h1>خرید کفش کوه</h1><p>متن <b>درباره</b> کفش<br>ضدآب<img src=a.jpg><svg><title>آیکن</title></svg><a href="/size/?a=1#x">راهنمای سایز</a> <a href="https://x.com/">بیرون</a>
    <script>var secret="نباید بیاید"</script><h2>انتخاب سایز</h2><p>جدول</main><footer><h3>تماس</h3><a href="/about/">درباره</a></footer></body></html>"""

    def test_parse_and_findings(self):
        page = onpage.from_text("https://test.com/shoes/", self.HTML)
        self.assertEqual((page["title"], page["canonical"], page["schema"], page["links"], page["images"], page["no_alt"]), ("خرید کفش کوه | فروشگاه", "https://test.com/other/", ["Offer", "Product"], 1, 1, 1))
        self.assertEqual([(h["level"], h["text"]) for h in page["heads"]], [(1, "خرید کفش کوه"), (2, "انتخاب سایز")])
        for hidden in ("نباید", "منو", "تماس", "آیکن"):
            self.assertNotIn(hidden, page["text"])
        row = lambda q, i: {"label": q, "impr_cur": i, "impr_prev": 0, "clicks_cur": 0, "pos_cur": 8}  # noqa: E731
        cover = onpage.coverage(page, [row("كفش‌های کوه", 90), row("کفش طبیعت گردی", 50), row("سایز", 30), row("کم", 3)])
        self.assertEqual([(c["title"], c["h1"], c["heads"], c["body"]) for c in cover], [(True, True, False, True), (False, False, False, False), (False, False, True, True)])
        titles = [f["title"] for f in onpage.check(page, "https://test.com/shoes/", [row("کفش طبیعت گردی", 50)])]
        self.assertEqual(titles[0], "canonical به صفحهٔ دیگری اشاره می‌کند")
        self.assertIn("1 عبارت پرنمایش در متن صفحه نیست", titles)
        with self.assertRaises(ws.WorkspaceError):
            onpage.from_text("https://test.com/", "فقط متن")
        with self.assertRaises(ws.WorkspaceError):
            onpage.from_text("https://test.com/", '<html><link rel="canonical" href="https://other.com/"></html>')

    def test_content_reaches_the_pack(self):
        shutil.rmtree(TMP / "projects/test", ignore_errors=True)
        ws.create_project({"slug": "test", "name": "تست", "site_url": SITE, "language": "fa"})
        self.addCleanup(shutil.rmtree, TMP / "projects/test", True)
        url = "https://test.com/shoes/"
        review.add("test", url)
        with self.assertRaises(ws.WorkspaceError):
            review.read_content("test", "https://test.com/no/", self.HTML)
        review.read_content("test", url, self.HTML)
        text = pc.build_pack("test", {"playbook": "page-review", "url": url})["markdown"]
        for part in ("## محتوای فعلی صفحه", "- H1: خرید کفش کوه", "> متن درباره کفش", "canonical به صفحهٔ دیگری"):
            self.assertIn(part, text)
        self.assertIn("technical", next(i for i in actions.suggest("test") if i["url"] == url)["kinds"])


if __name__ == "__main__":
    unittest.main()


class Report(unittest.TestCase):
    """گزارش کارفرما از دادهٔ پروژهٔ نمونه."""

    def setUp(self):
        self.addCleanup(lambda: [(TMP / "projects/sample-site" / n).unlink(missing_ok=True) for n in ("report.json", "actions.json")])

    def test_three_languages_read_naturally(self):
        self.assertEqual([client_report.number(12345.6, lang, 1) for lang in ("fa", "de", "en")], ["۱۲٬۳۴۵٫۶", "12.345,6", "12,345.6"])
        self.assertEqual([client_report.day("2026-12-24", lang, True) for lang in ("fa", "de", "en")], ["۳ دی ۱۴۰۵", "24. Dezember 2026", "24 December 2026"])
        for lang, words in (("fa", 'dir="rtl"'), ("de", "Zusammenfassung"), ("en", "Work completed")):
            page, name = client_report.download("sample-site", "", lang)
            text = page.decode()
            self.assertIn(words if lang != "en" else "Average position", text)
            self.assertTrue(name.endswith(f"-{lang}.html"))
            self.assertIsNone(re.search(r"\{[a-z]+\}|None|undefined", text.split("</style>", 1)[1]))
            self.assertIsNone(re.search(r"(?:src|href)=[\"']?(?:https?:)?//", text))     # بدون اینترنت هم کامل باز می‌شود
        with self.assertRaises(ws.WorkspaceError):
            client_report.render("sample-site", "", "fr")

    def test_only_rewritten_text_is_kept(self):
        first = client_report.view("sample-site", "", "de")
        given = {"view": first["view"]["id"], "lang": "de", "summary": first["ready"]["summary"], "work": "Titel <b>überarbeitet</b>", "next": first["ready"]["next"], "by": "Agentur", "hide": ["losers", "x"]}
        client_report.save("sample-site", given)
        self.assertEqual(client_report.load("sample-site"), {"by": "Agentur", "hide": ["losers"], "texts": {f"{first['view']['id']}|de": {"work": "Titel <b>überarbeitet</b>"}}})
        page = client_report.view("sample-site", "", "de")["html"]
        self.assertIn("Titel &lt;b&gt;überarbeitet&lt;/b&gt;", page)
        self.assertNotIn(client_report.WORDS["de"]["losers"], page)
        self.assertNotIn("überarbeitet", client_report.view("sample-site", "", "en")["html"])
        client_report.save("sample-site", {**given, "work": first["ready"]["work"]})
        self.assertEqual(client_report.load("sample-site")["texts"], {})

    def test_finished_work_is_listed_with_its_date(self):
        data = nz.build_dashboard("sample-site")
        start, site = data["view"]["current"][0], data["project"]["site_url"].removeprefix("sc-domain:")
        base = site if site.startswith("http") else f"https://{site}"
        ws.write_text(ws.project_dir("sample-site") / "actions.json", json.dumps({"a": {"id": "a", "url": base.rstrip("/") + "/shoes/", "status": "done", "done_at": start, "note": "3 لینک داخلی اضافه شد", "kinds": []}}))
        media = {"items": [{"media": [{"host": "news.example", "published": "https://news.example/a", "published_at": start}, {"host": "old.example", "published": "https://old.example/", "published_at": "2020-01-01"}]}]}
        with mock.patch.object(reportage, "load", return_value=media):
            work = client_report.drafts("sample-site", data, "en")["work"]
        self.assertIn("/shoes/", work)
        self.assertIn("news.example", work)
        self.assertNotIn("old.example", work)
        self.assertNotIn("لینک", work)

    def test_viewer_reads_and_only_editor_writes(self):
        roles = {(method, handler.__name__): role for method, _, handler, role, _ in server.ROUTES}
        self.assertEqual({role for (method, name), role in roles.items() if "report" in name and method == "GET" and "reportage" not in name}, {"viewer"})
        self.assertEqual({role for (method, name), role in roles.items() if name.startswith("backup")}, {"admin"})


class FollowUp(unittest.TestCase):
    """پیگیری بعد از انتشار با سرچ کنسول و سایت ساختگی."""

    COVERAGE = {"/new/": "URL is unknown to Google", "/read/": "Crawled - currently not indexed", "/double/": "Duplicate, Google chose different canonical than user"}

    def setUp(self):
        shutil.rmtree(TMP / "projects/pub", ignore_errors=True)
        ws.create_project({"slug": "pub", "name": "Pub", "site_url": SITE, "language": "fa", "mode": "optimize", "gsc": "yes"})
        self.addCleanup(shutil.rmtree, TMP / "projects/pub", True)
        self.calls, self.opened, self.rows, self.pages = [], [], [], {}
        followup._maps.clear()
        for target, name, fake in ((mcp_client, "call", self.call), (rollout, "_open", self.open), (rollout, "_robots", lambda project: "User-agent: *\nDisallow: /closed/"), (kw, "sitemap_urls", lambda project, url="": (["https://test.com/listed/"], 0))):
            patch = mock.patch.object(target, name, fake)
            patch.start()
            self.addCleanup(patch.stop)

    def ago(self, days):
        return (date.today() - timedelta(days=days)).isoformat()

    def open(self, project, url):
        self.opened.append(url)
        return {"state": "ok", "code": 200, "final": url, "title": "عنوان", "h1": ["x"], "words": 400, "robots": "", "canonical": "", **self.pages.get(urllib.parse.urlsplit(url).path, {})}

    def call(self, tool, args, server="marketmetrik"):
        self.calls.append((tool, args))
        if tool == "gsc_inspect_url":
            said = self.COVERAGE.get(urllib.parse.urlsplit(args["url"]).path, "Submitted and indexed")
            return {"site_url": args["site_url"], "verdict": "NEUTRAL", "coverage_state": said, "last_crawl_time": self.ago(6) + "T09:00:00Z", "google_canonical": "https://test.com/", "inspection_link": "https://search.google.com/i"}
        test, by = re.compile(args.get("page_regex") or args["query_regex"]), args["dimensions"]
        rows = []
        for page, query, start, clicks, views, position in self.rows:
            if test.search(page if "page_regex" in args else query):
                base = {"page": page, "clicks": clicks, "impressions": views, "ctr": 0, "position": position}
                rows += [{**base, "date": self.ago(n)} for n in range(start, 1, -1) if self.ago(n) >= args["start_date"]] if "date" in by else [{**base, "query": query}]
        return {"site_url": args["site_url"], "range": [args["start_date"], args["end_date"]], "top_rows": rows, "row_count": len(rows)}

    def key(self, path):
        return actions._key(f"https://test.com{path}")

    def step(self, path):
        return next(r for r in followup.view("pub")["rows"] if r["key"] == self.key(path))["step"]

    def test_next_step_rules(self):
        today = date.today()

        def facts(age, state="", **more):
            since = today - timedelta(days=age)
            return {"gsc": True, "site": SITE, "today": today, "since": since, "version": since, "age": age, "updated": False, "index": {"state": state, "coverage": state, "crawled": "", "canonical": "", "fresh": True} if state else None, "live": {"state": "ok", "fault": ""},
                    "indexed": state == "indexed", "indexed_age": age if state == "indexed" else None, "undated": False, "asked_age": None, "acted": None, "numbers": {"clicks": 0, "impressions": 0}, "trend": None, "main": None, "position": None, "primary": "کفش", "volume": 90, "effect": "",
                    "rival": None, "missing": 0, "in_map": None, **more}

        def ranked(age, position, views=300, clicks=30, **more):
            main = {"keyword": "کفش", "kind": "primary", "clicks": clicks, "impressions": views, "ctr": clicks / views * 100, "position": position}
            return facts(age, "indexed", **{"numbers": {"clicks": clicks, "impressions": views}, "main": main, "position": position, **more})
        done = {"date": today.isoformat(), "age": 3, "note": "۲ لینک داخلی اضافه شد"}
        for given, level, code in (
            (facts(5, live={"state": "missing", "fault": "missing"}), "bad", "missing"), (facts(5, "indexed", live={"state": "ok", "fault": "noindex"}), "bad", "noindex"),
            (facts(9, "missing"), "todo", "fixed"), (facts(9, "duplicate"), "bad", "duplicate"),
            (facts(1, "unknown"), "wait", "early"), (facts(6, "discovered"), "todo", "introduce"), (facts(6, "discovered", asked_age=2), "wait", "asked"), (facts(20, "unknown"), "bad", "late"),
            (facts(0, "unknown", undated=True), "todo", "undated"), (facts(0, "unknown", undated=True, asked_age=1), "wait", "asked"), (facts(20, "unknown", undated=True), "bad", "late"), (facts(0, "indexed", undated=True), "wait", "quiet"),
            (facts(3, "crawled"), "wait", "crawled"), (facts(12, "crawled"), "todo", "crawled"), (facts(12, "crawled", acted=done), "wait", "acted"),
            (facts(10, "indexed"), "wait", "quiet"), (facts(45, "indexed"), "todo", "unseen"),
            (ranked(10, 34), "wait", "settling"), (ranked(40, 34), "todo", "far"), (ranked(20, 14), "todo", "second"), (ranked(20, 14, acted=done), "wait", "acted"), (ranked(40, 6, clicks=1), "todo", "ctr"), (ranked(40, 6), "good", "first"), (ranked(40, 2), "good", "top"),
            (ranked(40, 24, rival={"url": "https://test.com/", "position": 9, "impressions": 90}), "todo", "rival"), (ranked(100, 34, clicks=0), "todo", "decide"), (ranked(90, 5, trend={"before": 60, "now": 20}), "todo", "falling"),
            (facts(5, gsc=False), "wait", "no_gsc"), (facts(5, live=None, numbers=None), "wait", "unchecked"),
        ):
            step = nextstep.decide(given)
            self.assertEqual((step["level"], step["code"]), (level, code), step["title"])
            self.assertNotRegex(step["title"] + step["why"] + nextstep.wish(code, given, ["کفش زنانه"]), "None|nan")
            self.assertTrue(step["do"] if level in ("bad", "todo") else True, code)

    def test_tracked_pages_come_from_publishing_and_from_the_user(self):
        kw.import_text("pub", "keyword,volume\nکفش کوه,900\nکیف چرم,300")
        first, second = [c["id"] for c in kw.view("pub")["clusters"]][:2]
        content.save("pub", first, {"title": "t", "h1": "h", "body": "## الف\nمتن"})
        self.assertEqual(followup.tracked("pub"), {})                                        # پیش‌نویس هنوز منتشر نشده
        content.mark("pub", first, "https://test.com/shoes/")
        content.mark("pub", second, "https://test.com/bags/")                                 # متنش در ابزار نیست
        found = {r["label"]: r for r in followup.view("pub")["rows"]}
        self.assertEqual({k: (r["from"], r["cluster"], r["primary"], r["text"], r["since"]) for k, r in found.items()}, {"/shoes/": ("tool", first, "کفش کوه", True, self.ago(0)), "/bags/": ("hand", second, "کیف چرم", False, self.ago(0))})
        reply = followup.add("pub", {"text": "/about | درباره ما\nhttps://evil.example/x\n/about/\n/shoes/", "since": self.ago(9)})
        self.assertEqual((len(reply["added"]), reply["skipped"]), (1, ["این آدرس از سایت همین پروژه نیست: https://evil.example/x"]))
        self.assertEqual(followup.tracked("pub")[self.key("/about")]["primary"], "درباره ما")
        for path in ("/shoes/", "/about"):
            followup.remove("pub", self.key(path))
        self.assertEqual(len(followup.tracked("pub")), 1)
        content.mark("pub", first, "https://test.com/shoes/")                                 # انتشار دوباره آن را برمی‌گرداند
        self.assertIn(self.key("/shoes/"), followup.tracked("pub"))
        for bad in ({"since": "2999-01-01"}, {"since": "دیروز"}):
            with self.assertRaises(ws.WorkspaceError):
                followup.change("pub", self.key("/shoes/"), bad)
        followup.change("pub", self.key("/shoes/"), {"since": self.ago(30), "keyword": "کفش طبیعت‌گردی"})
        page = followup.tracked("pub")[self.key("/shoes/")]
        self.assertEqual((page["since"], page["primary"]), (self.ago(30), "کفش طبیعت‌گردی"))
        steps = {s["id"]: s for s in intake.workflow("pub")["steps"]}
        self.assertEqual((steps["follow"]["started"], steps["follow"]["state"]), (True, "2 صفحه زیر نظر"))

    def test_numbers_merge_variants_and_refuse_partial_data(self):
        self.rows = [("https://www.test.com/Shoes", "كفش كوهنوردي", 40, 1, 20, 14), ("https://test.com/shoes/#size", "کفش کوهنوردی", 40, 0, 15, 14), ("https://test.com/shoes-red/", "کفش قرمز", 40, 9, 90, 2), ("https://test.com/", "کفش کوهنوردی", 40, 2, 40, 8)]
        followup.add("pub", {"text": "/shoes/ | کفش کوهنوردی\n/later/"})
        followup.numbers("pub")
        page = followup.tracked("pub")[self.key("/shoes/")]
        self.assertEqual((page["since"], page["about"]), (self.ago(40), "seen"))               # تاریخ از اولین نمایش
        self.assertEqual({tuple(d[1:]) for d in page["perf"]["days"]}, {(1, 20, 14)})          # # دوباره شمرده نشد و /shoes-red/ وارد نشد
        self.assertEqual((page["perf"]["rival"]["url"], page["perf"]["rival"]["position"]), ("https://test.com/", 8))
        self.assertEqual(self.step("/shoes/")["code"], "rival")
        self.assertEqual(followup.tracked("pub")[self.key("/later/")]["since"], self.ago(0))
        with mock.patch.object(mcp_client, "call", lambda tool, args, server="": {**self.call(tool, args), "row_count": 900, "csv": "https://test.invalid/x.csv"}), mock.patch.object(mcp_client, "download", side_effect=ws.WorkspaceError("نشد")):
            with self.assertRaisesRegex(ws.WorkspaceError, "کامل گرفته نشد"):
                followup.numbers("pub")
        with mock.patch.object(mcp_client, "call", lambda tool, args, server="": {**self.call(tool, args), "site_url": "sc-domain:other.com"}):
            with self.assertRaisesRegex(ws.WorkspaceError, "Property"):
                followup.numbers("pub")
        self.assertEqual(followup.tracked("pub")[self.key("/shoes/")]["perf"], page["perf"])   # دادهٔ قبلی دست نخورد

    def test_many_pages_are_asked_in_small_groups(self):
        followup.add("pub", {"items": [{"url": f"/a-rather-long-address-for-page-number-{n}/", "since": self.ago(5)} for n in range(45)]})
        followup.numbers("pub")
        asked = [args["page_regex"] for tool, args in self.calls if "page_regex" in args]
        self.assertEqual(len(asked), 6)
        self.assertLess(max(map(len, asked)), 4096)
        self.assertEqual(sum(r.count("number") for r in asked[::2]), 45)

    def test_index_and_live_page(self):
        followup.add("pub", {"text": "/new/\n/read/\n/double/\n/good/\n/closed/\n/moved/\n/copy/\n/gone/", "since": self.ago(20)})
        self.pages = {"/moved/": {"final": "https://test.com/target/"}, "/copy/": {"canonical": "https://dev.test.com/copy/"}, "/gone/": {"state": "missing", "code": 404}}
        keys = list(followup.tracked("pub"))
        reply = followup.inspect("pub", keys)
        self.assertEqual((reply["checked"], reply["errors"], reply["blocked"]), (8, [], False))
        self.assertEqual({p: self.step(p)["code"] for p in ("/new/", "/read/", "/double/", "/good/", "/closed/", "/moved/", "/copy/", "/gone/")},
                         {"/new/": "late", "/read/": "crawled", "/double/": "duplicate", "/good/": "unchecked", "/closed/": "robots", "/moved/": "redirect", "/copy/": "canonical", "/gone/": "missing"})
        self.assertIn("نقشهٔ سایت", self.step("/new/")["why"])
        self.assertIn("https://dev.test.com/copy/", self.step("/copy/")["why"])
        followup.change("pub", self.key("/new/"), {"asked": True})
        self.assertEqual(self.step("/new/")["code"], "asked")
        wanted = {actions._key(p["url"]) for p in followup.unfinished("pub")}                  # تا مشکل فنی هست، لینک پیشنهاد نمی‌شود
        self.assertEqual(wanted, {self.key(p) for p in ("/new/", "/read/", "/double/", "/good/")})
        rows = {r["label"]: r for r in followup.view("pub")["rows"]}
        self.assertEqual([rows[p]["there"] for p in ("/gone/", "/closed/")], [False, True])
        self.assertNotIn("منتشر شد", next(r["state"] for r in followup.brief("pub") if r["url"].endswith("/gone/")))
        self.assertEqual({a["text"][:2] for a in followup.alerts("pub")}, {"5 "})
        found = followup.detail("pub", self.key("/new/"))
        self.assertEqual((found["index"]["state"], found["gsc_link"], found["log"][-1]["text"]), ("unknown", "https://search.google.com/i", "درخواست ایندکس دادید"))

    def test_schedule_is_economical_and_a_closed_site_is_left_alone(self):
        followup.add("pub", {"items": [{"url": f"/p{n}/", "since": self.ago(5)} for n in range(30)]})
        self.assertEqual(followup.refresh("pub"), {"errors": []})
        inspected = lambda: sum(tool == "gsc_inspect_url" for tool, _ in self.calls)
        self.assertEqual(inspected(), followup.PER_RUN)
        followup.refresh("pub")
        self.assertEqual(inspected(), 30)
        followup.refresh("pub")                                                                # همه ایندکس‌اند و تا ۲۸ روز دیگر پرسیده نمی‌شوند
        self.assertEqual(inspected(), 30)
        followup.add("pub", {"items": [{"url": f"/new/{n}/", "since": self.ago(5)} for n in range(3)]})
        self.opened, self.pages = [], {f"/new/{n}/": {"state": "blocked", "code": 403} for n in range(3)}
        followup.refresh("pub")
        self.assertEqual((len(self.opened), inspected()), (1, 33))                             # بعد از اولین رد، بقیه باز نمی‌شوند
        self.assertEqual(followup.view("pub")["blocked"], self.ago(0))
        self.assertEqual([mcp_client._tool_error(t) for t in ("Quota exceeded", "سهمیه تمام شد", "")], ["سرویس داده این خطا را داد: Quota exceeded", "سهمیه تمام شد", "ابزار MCP خطا داد."])
        with mock.patch.object(followup, "_index", side_effect=mcp_client.McpError("سهمیه تمام شد")):
            before = followup.tracked("pub")[self.key("/p1/")]["index"]
            self.assertEqual(followup.inspect("pub", [self.key("/p1/")])["errors"], ["سهمیه تمام شد"])
        self.assertEqual(followup.tracked("pub")[self.key("/p1/")]["index"], {**before, "error": "سهمیه تمام شد"})

    def test_unknown_publish_date_is_said_and_asked_for(self):
        followup.add("pub", {"text": "/new/\n/seen/"})
        self.rows = [("https://test.com/seen/", "کفش", 25, 1, 20, 30)]
        self.pages = {"/new/": {"title": "Pub | کرم ضد آب چرم | فروشگاه"}, "/seen/": {"title": "کفش کوه - Pub"}}
        followup.refresh("pub")
        rows = {r["label"]: r for r in followup.view("pub")["rows"]}
        self.assertEqual({p: (r["about"], r["name"]) for p, r in rows.items()}, {"/new/": ("unknown", "کرم ضد آب چرم"), "/seen/": ("seen", "کفش کوه")})
        self.assertEqual((rows["/new/"]["step"]["code"], rows["/new/"]["step"]["do"][0]), ("undated", "date"))
        self.assertEqual((followup.brief("pub")[0]["published"], followup.detail("pub", self.key("/new/"))["log"][0]["text"]), ("", "از این روز زیر نظر است"))
        followup.change("pub", self.key("/new/"), {"since": self.ago(20)})
        self.assertEqual((followup.view("pub")["rows"][0]["about"], self.step("/new/")["code"]), ("", "late"))
        self.rows.append(("https://test.com/years/", "کیف", 400, 1, 20, 30))                    # قدیمی‌تر از بازهٔ داده
        followup.add("pub", {"text": "/years/"})
        for later in (0, 9):                                                                   # بازه جلو می‌رود ولی حدس عوض نمی‌شود
            followup.numbers("pub", today=date.today() + timedelta(days=later))
            self.assertEqual({r["label"]: r["about"] for r in followup.view("pub")["rows"]}, {"/new/": "", "/seen/": "seen", "/years/": "old"})

    def test_updated_page_is_compared_with_its_own_past(self):
        followup.add("pub", {"text": "/shoes/ | کفش", "since": self.ago(4)})
        self.rows = [("https://test.com/shoes/", "کفش", 90, 2, 30, 12)]
        followup.refresh("pub")
        page = followup.detail("pub", self.key("/shoes/"))
        self.assertTrue(page["existed"])
        self.assertEqual((page["step"]["code"], page["log"][-1]["text"]), ("stale", "به‌روزرسانی صفحه"))   # آخرین خزش پیش از به‌روزرسانی است

    def test_suggestions_links_report_and_viewer(self):
        dashboard = {"pages": {"new": [{"url": u, "label": u, "impr_cur": 90} for u in ("https://test.com/fresh/", "https://test.com/shop/page/2/", "https://test.com/fresh/#a", "https://test.com/product-tag/x/", "https://test.com/")]}}
        with mock.patch.object(nz, "build_dashboard", return_value=dashboard):
            self.assertEqual([r["url"] for r in followup.suggestions("pub", {}, followup.load("pub"))], ["https://test.com/fresh/"])
        kw.import_text("pub", "keyword\nکفش کوه\nکفش کوه زنانه")
        store = kw.load("pub")
        store["pages"] = ["https://test.com/blog/کفش-کوه-چیست/", "https://test.com/other/"]
        kw._save("pub", store)
        followup.add("pub", {"text": "/new/ | کفش کوه", "since": self.ago(30)})
        target = links.view("pub")["targets"][0]
        self.assertEqual((target["label"], target["followed"], len(target["links"])), ("https://test.com/new/", True, 1))   # بدون جایگاه هم لینک می‌خواهد
        self.assertIn("صفحه‌های منتشرشده و نتیجهٔ آن‌ها", pc.build_pack("pub", {"playbook": "monthly-report"})["markdown"])
        found = followup.view("sample-site")
        self.assertIn(urllib.parse.urlsplit(found["rows"][-1]["url"]).path, client_report.render("sample-site")[0])
        found["rows"][-1]["there"] = False                                                     # صفحه‌ای که باز نمی‌شود برای کارفرما «منتشر شد» نیست
        with mock.patch.object(followup, "view", return_value=found):
            self.assertEqual(len(client_report._published("sample-site", {"view": {"id": 1}, "views": [{"id": 1}], "project": ws.load_project("sample-site")}, "fa")), len([r for r in found["rows"] if r["there"]]))
        roles = {handler.__name__: role for _, _, handler, role, _ in server.ROUTES}
        self.assertEqual((roles["follow_list"], roles["follow_page"], roles["follow_action"]), ("viewer", "viewer", "editor"))
        with self.assertRaises(ws.WorkspaceError):
            followup.numbers("sample-site")


class Ranks(unittest.TestCase):
    """رتبهٔ کلمه‌های هدف با پایش سئو سیگنال و سرچ کنسول ساختگی."""

    def setUp(self):
        shutil.rmtree(TMP / "projects/rk", ignore_errors=True)
        ws.create_project({"slug": "rk", "name": "Rk", "site_url": SITE, "language": "fa", "mode": "optimize", "gsc": "yes", "min_impressions": 1})
        self.addCleanup(shutil.rmtree, TMP / "projects/rk", True)
        self.asked, self.shown, self.lists, self.signal, self.today = [], {}, {}, True, date.today()
        tracker._cache.clear()
        self.addCleanup(tracker._cache.clear)
        for name, fake in (("call", self.call), ("configured", lambda server="marketmetrik": self.signal if server == "seosignal" else True)):
            patch = mock.patch.object(mcp_client, name, fake)
            patch.start()
            self.addCleanup(patch.stop)

    def ago(self, days):
        return (self.today - timedelta(days=days)).isoformat()

    def show(self, query, *parts):
        """هر بخش: از چند روز پیش، تا چند روز پیش، نمایش و کلیک روزانه، جایگاه، صفحه (چند صفحه یعنی هم‌زمان)."""
        self.shown.setdefault(query, []).extend(parts)

    def call(self, tool, args, server="marketmetrik"):
        self.asked.append((tool, args))
        if server == "seosignal":
            if self.signal == "down":
                raise mcp_client.McpError("سرویس جواب نداد")
            if tool == "ranktracker_projects":
                return {"ok": True, "data": [{"id": int(k), "name": f"پایش {k}", "site_url": "https://www.test.com/", "keywords": len(v), "targets": [{"country": "irn"}]} for k, v in self.lists.items()]}
            return {"ok": True, "data": {"keywords": [dict(zip(("keyword", "target_page"), w.split("|"))) for w in self.lists[args["project_id"]]]}}
        self.assertEqual((tool, args["dimensions"][0], args["search_type"] if "search_type" in args else "web"), ("gsc_query", "query", "web"))
        self.assertLess(len(args["query_regex"]), 4096)
        test, by, found = re.compile(args["query_regex"]), args["dimensions"][1], {}
        for query, parts in self.shown.items():
            for start, end, views, clicks, position, *pages in parts if test.search(query) else ():
                for n in range(start, end - 1, -1):
                    if args["start_date"] <= self.ago(n) <= args["end_date"]:
                        for at in [self.ago(n)] if by == "date" else [f"https://test.com{p}" for p in pages or ("/",)]:
                            slot = found.setdefault((query, at), [0, 0, 0])
                            slot[0], slot[1], slot[2] = slot[0] + clicks, slot[1] + views, slot[2] + views * position
        rows = [{"query": q, by: at, "clicks": c, "impressions": i, "ctr": 0, "position": t / i} for (q, at), (c, i, t) in found.items()]
        return {"site_url": args["site_url"], "range": [args["start_date"], args["end_date"]], "top_rows": rows, "row_count": len(rows)}

    def refresh(self, **more):
        reply = ranks.refresh("rk", today=self.today, **more)
        self.assertEqual(reply["errors"], [])
        return reply

    def rows(self, baseline=""):
        return {r["keyword"]: r for r in ranks.view("rk", baseline)["rows"]}

    def words(self):
        return {w["keyword"]: w for w in ranks.load("rk")["words"].values()}

    def test_words_follow_seo_signal_and_the_user(self):
        self.lists = {"1": ["کفش کوه", "چادر|/tents/", "كوله پشتي|https://evil.example/x"], "2": ["کفش کوه", "هدلامپ"]}
        self.refresh()
        self.assertEqual({k: (w["from"], w["aim"]) for k, w in self.words().items()}, {"کفش کوه": (["1", "2"], ""), "چادر": (["1"], "https://test.com/tents/"), "کوله پشتی": (["1"], ""), "هدلامپ": (["2"], "")})
        self.assertEqual(ranks.add("rk", {"text": "كفش‌كوه\nکیسه خواب | /bags/\n\nکیسه‌خواب"}), {"added": 1})
        self.assertEqual((self.words()["کفش کوه"]["hand"], self.words()["کیسه خواب"]["page"]), (True, "https://test.com/bags/"))
        ranks.follow("rk", "2", False)                                                         # هدلامپ فقط آنجا بود
        self.assertEqual(set(self.words()), {"کفش کوه", "چادر", "کوله پشتی", "کیسه خواب"})
        ranks.follow("rk", "2", True)
        self.assertIn("هدلامپ", self.words())
        self.assertEqual(ranks.remove("rk", [nz.query_key("چادر"), nz.query_key("کیسه خواب"), "x"]), {"removed": 2})
        self.refresh(force=True)
        self.assertNotIn("چادر", self.words())                                                 # هم‌زمانی بعدی برش نمی‌گرداند
        self.assertEqual(ranks.view("rk")["off"], 1)
        ranks.restore("rk")
        self.lists["1"] = ["کفش کوه", "چادر"]                                                   # کوله پشتی در سئو سیگنال پاک شد
        self.refresh(force=True)
        self.assertEqual(set(self.words()), {"کفش کوه", "چادر", "هدلامپ"})
        self.signal = "down"
        reply = ranks.refresh("rk", True, self.today)
        self.assertEqual((reply["words"], len(reply["errors"])), (3, 1))
        self.assertIn("سئو سیگنال", ranks.view("rk")["error"])
        self.signal, self.lists = True, {}                                                     # خود پایش پاک شد؛ کلمه‌ها و تاریخچه می‌مانند
        self.refresh(force=True)
        self.assertEqual({w["hand"] for w in self.words().values()}, {True})
        for bad in (lambda: ranks.add("rk", {"text": "کلاه | https://evil.example/x"}), lambda: ranks.change("rk", {"id": "x"}), lambda: ranks.add("sample-site", {"text": "کلاه"}), lambda: ranks.refresh("sample-site")):
            with self.assertRaises(ws.WorkspaceError):
                bad()
        with mock.patch.object(ranks, "MAX_WORDS", 3), self.assertRaisesRegex(ws.WorkspaceError, "سقف"):
            ranks.add("rk", {"items": [{"keyword": "کلاه"}]})
        self.assertEqual(len(self.words()), 3)

    def test_only_recent_days_are_asked_again(self):
        ranks.add("rk", {"text": "کفش کوه\nچادر"})
        self.show("کفش کوه", (400, 2, 10, 1, 6, "/shoes/"))
        self.show("كفش‌كوه", (400, 2, 5, 0, 12, "/shoes/#size"))
        self.refresh()
        asked = lambda: [(a["start_date"], a["end_date"]) for t, a in self.asked if t == "gsc_query" and "date" in a["dimensions"]]
        self.assertEqual(asked(), [(self.ago(2 + ranks.HISTORY - 1), self.ago(2))])
        row = self.rows()["کفش کوه"]
        self.assertEqual((row["now"]["impressions"], row["now"]["clicks"], row["now"]["position"]), (28 * 15, 28, 8))      # هر دو املا با وزن نمایش
        self.assertEqual((row["page"]["url"], row["pages"]), ("https://test.com/shoes/", 1))
        old = ranks._data("rk")
        self.assertEqual((len(old["days"][nz.query_key("کفش کوه")]), old["days"][nz.query_key("چادر")]), (399, []))
        self.asked, self.today = [], self.today + timedelta(days=1)
        self.shown["کفش کوه"] = [(401, 10, 10, 1, 6, "/shoes/"), (9, 2, 20, 2, 6, "/shoes/")]    # عدد روزهای اخیر اصلاح شده است
        self.refresh()
        self.assertEqual(asked(), [(self.ago(2 + 1 + ranks.OVERLAP), self.ago(2))])              # چادر هم کلمهٔ قدیمی است و تاریخچه دوباره پرسیده نمی‌شود
        days = ranks._data("rk")["days"][nz.query_key("کفش کوه")]
        self.assertEqual([len({d[0] for d in days}) == len(days), [d[0] for d in days] == sorted(d[0] for d in days), days[-1][2], days[0][2]], [True, True, 25, 15])
        ranks.add("rk", {"text": "هدلامپ"})
        self.asked = []
        self.refresh()
        self.assertEqual(sorted(a["start_date"] for t, a in self.asked if "date" in a.get("dimensions", ())), [self.ago(2 + ranks.HISTORY - 1), self.ago(2 + ranks.OVERLAP)])
        ws.update_project("rk", {"country": "deu"})                                             # کشور دیگر یعنی عددهای دیگر؛ همه از نو
        self.asked = []
        self.refresh()
        self.assertEqual((len(asked()), asked()[0][0], {a["country"] for t, a in self.asked if t == "gsc_query"}), (1, self.ago(2 + ranks.HISTORY - 1), {"deu"}))
        kept = ranks._data("rk")
        for broken in ({"row_count": 900, "csv": "https://test.invalid/x.csv"}, {"site_url": "sc-domain:other.com"}):
            with mock.patch.object(mcp_client, "call", lambda tool, args, server="marketmetrik": self.call(tool, args, server) | (broken if tool == "gsc_query" else {})), mock.patch.object(mcp_client, "download", side_effect=ws.WorkspaceError("نشد")):
                self.assertEqual(len(ranks.refresh("rk", today=self.today)["errors"]), 1)
        self.assertEqual([ranks._data("rk")[k] for k in ("days", "pages", "span")], [kept[k] for k in ("days", "pages", "span")])     # دادهٔ ناقص، دادهٔ قبلی را عوض نمی‌کند
        self.assertTrue(ranks.view("rk")["error"])

    def test_many_words_are_asked_in_small_groups(self):
        ranks.add("rk", {"items": [{"keyword": f"خرید یک محصول با اسم نسبتاً طولانی و یکی مدل {n} برای فروشگاه"} for n in range(120)]})
        self.refresh()                                                                         # طول regex در call سنجیده می‌شود
        sizes = [a["query_regex"].count("|") + 1 for t, a in self.asked if t == "gsc_query" and "date" in a["dimensions"]]
        self.assertEqual((sum(sizes), max(sizes) <= ranks.PER_ASK), (120, True))

    def test_move_is_a_fair_comparison(self):
        say = lambda now, before: ranks._move(*({"impressions": i, "position": p, "clicks": c} for i, p, c in (now, before)))
        for now, before, expected in (
            ((100, 5, 9), (100, 9, 3), ("up", 4)), ((100, 9, 3), (100, 5, 9), ("down", -4)), ((100, 5.6, 9), (100, 5, 9), ("same", -.6)), ((100, 30, 0), (100, 28, 0), ("same", -2)),
            ((40, 3, 3), (100, 9, 3), ("less", 6)),                                            # میانگین بهتر شده، فقط چون کمتر نشان داده شده
            ((40, 12, 1), (100, 6, 3), ("down", -6)), ((300, 12, 9), (100, 6, 3), ("more", -6)), ((300, 12, 1), (100, 6, 3), ("down", -6)),
            ((0, None, 0), (100, 6, 3), ("lost", None)), ((100, 6, 3), (0, None, 0), ("new", None)), ((5, 6, 0), (8, 9, 0), ("few", None)), ((5, 6, 0), (20, 9, 0), ("few", None))):
            self.assertEqual(say(now, before), expected, (now, before))
        self.assertEqual([ranks.band(p) for p in (1, 3.5, 3.6, 10.5, 10.6, 20.5, 21, None)], [0, 0, 1, 1, 2, 2, 3, 4])

    def test_silence_everywhere_is_not_a_drop(self):
        ranks.add("rk", {"text": "کفش کوه\nچادر"})
        for word in ("کفش کوه", "چادر"):
            self.show(word, (300, 60, 20, 1, 5, "/a/"), (29, 2, 20, 1, 5, "/a/"))              # یک ماه قطعی
        self.refresh()
        found = ranks.view("rk")
        self.assertEqual((found["quiet"], found["before"], found["moves"]["few"], ranks.alerts("rk")), ("before", None, 2, []))
        self.assertTrue(any(w["blank"] for w in found["weeks"]))
        self.assertEqual(found["turns"], [])                                                   # افت و برگشت قطعی، نقطهٔ چرخش نیست
        self.assertEqual(self.rows("quarter")["چادر"]["move"], "same")
        for word in self.shown:
            self.shown[word] = [(300, 30, 20, 1, 5, "/a/")]
        self.refresh(force=True)
        ws.write_text(ws.project_dir("rk") / "ranks-data.json", "{}")
        self.refresh()
        self.assertEqual((ranks.view("rk")["quiet"], {r["step"]["code"] for r in self.rows().values()}, len(ranks.alerts("rk"))), ("now", {"blackout"}, 1))
        self.assertIsNone(client_report.targets("rk", {"view": {"current": [self.ago(29), self.ago(2)], "previous": [self.ago(57), self.ago(30)]}}))

    def test_lasting_change_is_dated(self):
        names = [f"کلمه {c}" for c in "ابپتثجچح"]
        ranks.add("rk", {"text": "\n".join(names)})
        for i, name in enumerate(names):
            self.show(name, (300, 100, 20, 1, 5, "/a/"), (99, 2, 20, 0, 15 if i < 6 else 5, "/a/"))
        self.refresh()
        found = ranks.view("rk", "half")
        turn, = found["turns"]
        self.assertEqual({k: turn[k] for k in ("before", "after", "day", "clicks", "along", "reading", "same")}, {"before": 8, "after": 2, "day": self.ago(99), "clicks": [56, 0], "along": True, "reading": "check", "same": []})
        self.assertLessEqual(abs(date.fromisoformat(turn["date"]) - self.today + timedelta(days=99)), timedelta(days=7))
        self.assertEqual((found["now"], found["before"], found["moves"]["down"]), ([0, 2, 6, 0, 0], [0, 8, 0, 0, 0], 6))
        self.assertEqual(set(found["baselines"]), {"previous", "quarter", "half", "year"})     # همان ۱۶ ماهی که پرسیده شده
        self.assertEqual([t["day"] for t in ranks.turning("rk")], [self.ago(99)])
        self.assertIsNone(ranks._turn([{"date": "x", "counts": [0, 5, 0, 0], "clicks": 1, "thin": False}] * 30))
        self.assertIsNone(ranks._turn([]))

    def slide(self, *steps, clicks=lambda i, position: 1, words="ابپتثجچح"):
        """هشت کلمه که از ۳۰۰ روز پیش با هم جابه‌جا می‌شوند: هر گام «تا چند روز پیش، جایگاه»."""
        names = [f"کلمه {c}" for c in words]
        ranks.add("rk", {"text": "\n".join(names)})
        for i, name in enumerate(names):
            start = 300
            for until, position in steps:
                self.show(name, (start, until, 20, clicks(i, position), position, "/a/"))
                start = until - 1
        self.refresh()
        return names

    def test_change_of_counting_is_not_read_as_a_drop(self):
        """همهٔ کلمه‌ها در یک روز پایین و بعد بالا می‌روند ولی کلیک ثابت است؛ همان روز در سایت دیگری هم همین رخ داده."""
        names = self.slide((151, 5), (36, 15), (2, 5))
        found = ranks.view("rk")
        self.assertEqual([(t["day"], t["before"], t["after"], t["along"], t["reading"]) for t in found["turns"]], [(self.ago(150), 8, 0, False, "count"), (self.ago(35), 0, 8, False, "count")])
        self.assertEqual((ranks.first_page(found["before"]), ranks.first_page(found["now"]), found["flat"]), (0, 8, "up"))
        self.assertEqual({w["clicks"] for w in found["weeks"][-20:]}, {56})
        month = pc.build_pack("rk", {"playbook": "monthly-report"})["markdown"]
        self.assertNotIn("شاید فقط شمارش گوگل", month)                                          # بدون دورهٔ داشبورد، این بخش در بسته نیست
        word = pc.build_pack("rk", {"playbook": "query-drop", "query": names[0]})["markdown"]
        self.assertIn(f"در `{self.ago(150)}` کلمه‌های زیادی از این سایت یک‌باره با هم پایین رفتند، ولی کلیکشان به این اندازه عوض نشد", word)
        self.assertEqual([t["day"] for t in ranks.detail("rk", nz.query_key(names[0]))["turns"]], [self.ago(150), self.ago(35)])
        self.assertEqual([(c["from"], c["sudden"], c["clicks_moved_too"]) for c in ranks.brief("rk")["lasting_changes"]], [(self.ago(150), True, False), (self.ago(35), True, False)])

        self.addCleanup(shutil.rmtree, TMP / "projects/rk2", True)
        shutil.copytree(TMP / "projects/rk", TMP / "projects/rk2", dirs_exist_ok=True)
        path = TMP / "projects/rk2/project.json"
        reading = lambda site, user="*": (path.write_text(json.dumps({**json.loads(path.read_text("utf-8")), "slug": "rk2", "site_url": site}), "utf-8"),
                                          [(t["reading"], t["same"]) for t in server.rank_list({}, "rk")["turns"]])[1]
        server.REQUEST.user = {**users.LOCAL}
        self.assertEqual(reading("https://www.other.com/"), [("google", ["other.com"])] * 2)
        self.assertEqual(reading("https://test.com/"), [("count", [])] * 2)                    # دو پروژه برای یک سایت، شاهد جدا نیست
        path.write_text(json.dumps({**json.loads(path.read_text("utf-8")), "site_url": "https://other.com/"}), "utf-8")
        server.REQUEST.user = {**users.LOCAL, "role": "viewer", "projects": ["rk"]}
        self.assertEqual([t["same"] for t in server.rank_list({}, "rk")["turns"]], [[], []])    # کارفرما از سایت‌های دیگر خبردار نمی‌شود
        server.REQUEST.user = {**users.LOCAL}
        data = json.loads((TMP / "projects/rk2/ranks-data.json").read_text("utf-8"))
        data["days"] = {k: [[n + 4, *rest] for n, *rest in days] for k, days in data["days"].items()}  # چهار روز دیرتر، اتفاق دیگری است
        ws.write_text(TMP / "projects/rk2/ranks-data.json", json.dumps(data))
        self.assertEqual([t["same"] for t in server.rank_list({}, "rk")["turns"]], [[], []])

    def test_slow_change_and_thin_weeks_have_no_day(self):
        self.slide(*((160 - 7 * i, 5 + i) for i in range(12)), (2, 17))                        # هر هفته یک پله پایین‌تر
        turn, = ranks.view("rk")["turns"]
        self.assertEqual((turn["day"], turn["before"], turn["after"]), ("", 8, 0))
        week = lambda first, thin=False: {"date": "x", "counts": [0, first, 0, 0], "clicks": 70, "thin": thin}
        self.assertIsNone(ranks._turn([*[week(9)] * 8, *[week(3, True)] * 3, *[week(9)] * 8]))  # سه هفتهٔ کم‌داده
        self.assertEqual(ranks._turn([*[week(9)] * 8, *[week(3)] * 8])["change"], -6)
        down = ranks._turn([*[week(20)] * 8, *[week(8)] * 8, *[week(12)] * 8])
        self.assertIsNone(ranks._turn([*[week(20)] * 8, *[week(8)] * 8, *[week(12)] * 8], down))  # یک‌سوم برگشت، «برگشت» نیست
        self.assertEqual(ranks._turn([*[week(20)] * 8, *[week(8)] * 8, *[week(15)] * 8], down)["change"], 7)

    def test_fewer_views_are_explained_by_clicks(self):
        row = lambda views, clicks: {"move": "less", "before": {"impressions": 100, "clicks": 20}, "now": {"impressions": views, "clicks": clicks}}
        self.assertEqual(ranks._fewer([row(50, 8)] * 3), {"words": 3, "clicks": [60, 24], "demand": True})
        self.assertEqual(ranks._fewer([row(50, 18)] * 3)["demand"], False)                     # نمایش نصف شده ولی کلیک نه
        self.assertIsNone(ranks._fewer([{**row(50, 0), "before": {"impressions": 100, "clicks": 1}}] * 3)["demand"])
        self.assertIsNone(ranks._fewer([row(50, 8)] * 2))

    def test_every_word_gets_one_next_step(self):
        today = date.today()
        page = lambda url, share, views=100, position=8: {"url": f"https://test.com{url}", "share": share, "impressions": views, "position": position, "clicks": 1}
        measure = lambda views, position, clicks=0: {"impressions": views, "position": position, "clicks": clicks, "ctr": nz.ctr(clicks, views)}

        def step(now, before=None, move="same", pages=(), **more):
            facts = {"key": "کفش", "keyword": "کفش", "now": measure(*now), "before": measure(*(before or now)), "move": move, "site": SITE, "target": "", "pages": list(pages), "earlier": "", "cluster": None, "dropped": False, "volume": None, "followed": None,
                     "usual": lambda spot: .3 / spot, "today": today, "acted": None, "indexed": True, **more}
            facts["gain"] = ranks._gain(facts)
            return ranks._step(facts)
        fresh = {"id": "c1", "name": "کفش", "primary": "کفش", "url_status": "پیشنهادی"}
        ready = {**fresh, "url_status": "موجود"}
        none, home = (0, None), [page("/", 100)]
        asked = [
            (step(none, (200, 6), "lost", earlier="https://test.com/a/"), "bad", "lost"), (step(none, cluster=fresh), "todo", "unbuilt"), (step(none, target="https://test.com/a/", cluster=ready), "todo", "unseen"),
            (step(none, target="https://test.com/a/", cluster={**ready, "primary": "چکمه"}), "todo", "unseen"), (step(none, dropped=True), "todo", "dropped"), (step(none), "todo", "unmapped"),
            (step(none, target="https://test.com/a/", followed={"level": "bad", "code": "noindex", "title": "noindex دارد", "why": "بردارید.", "do": ["open"], "until": ""}), "todo", "page"),
            (step((300, 8, 9), pages=[page("/b/", 80), page("/a/", 20)], target="https://test.com/a/"), "todo", "wrong"), (step((300, 14, 1), (300, 6, 9), "down", [page("/a/", 100)]), "bad", "down"), (step((300, 34), (300, 24), "down", [page("/a/", 100)]), "todo", "down"),
            (step((300, 8, 9), pages=[page("/a/", 60, 180), page("/b/", 40, 120)]), "todo", "split"), (step((300, 34), pages=home), "todo", "alone"), (step((300, 34), pages=home, cluster=fresh), "todo", "alone"), (step((300, 34), pages=home, dropped=True), "todo", "far"),
            (step((300, 34), pages=[page("/a/", 100)]), "todo", "far"), (step((300, 14), pages=[page("/a/", 100)]), "todo", "near"), (step((300, 5, 1), pages=[page("/a/", 100)]), "todo", "ctr"), (step((90, 5, 6), (300, 5, 15), "less", [page("/a/", 100)]), "wait", "demand"),
            (step((300, 2, 50), pages=[page("/a/", 100)]), "good", "top"), (step((40, 6, 3), pages=[page("/a/", 100)]), "good", "first"), (step((900, 6, 50), pages=[page("/a/", 100)]), "todo", "climb"), (step((900, 6, 50), (300, 12, 9), "up", [page("/a/", 100)]), "todo", "climb"),
            (step((900, 14, 9), (300, 8, 9), "more", [page("/a/", 100)]), "todo", "near"),
        ]
        buttons = (REPO / "app/static/js/ranks.js").read_text("utf-8")
        for got, level, code in asked:
            self.assertEqual((got["level"], got["code"]), (level, code), got["title"])
            self.assertNotRegex(got["title"] + got["why"], "None|nan")
            self.assertTrue(got["do"] if level in ("bad", "todo") else True, code)
            for name in got["do"]:                                                             # هر کار پیشنهادی در صفحه دکمه دارد
                self.assertRegex(buttons, rf"\b{name}: ", (code, name))
        self.assertIn("به صفحهٔ اول رسید", asked[-2][0]["title"])
        self.assertIn("نشانهٔ افت نیست", asked[-1][0]["why"])
        both = step((300, 8, 9), pages=[page("/a/", 50, 300), page("/b/", 50, 300)])             # هر دو صفحه هم‌زمان در نتیجه‌ها هستند؛ رقابت نیست
        self.assertNotEqual(both["code"], "split")

    def test_target_page_comes_from_the_strongest_source(self):
        self.lists = {"1": ["کفش کوه", "چادر|/tents/", "کوله|/packs/"]}
        kw.import_text("rk", "keyword,volume\nکفش کوه,900\nکیسه خواب,300")
        kw.add_pages("rk", ["https://test.com/کفش-کوه/"])
        ranks.add("rk", {"text": "کوله | /my-packs/\nکیسه خواب"})
        self.show("کفش کوه", (100, 2, 10, 0, 8, "/other/"))
        self.refresh()
        target = lambda: {k: urllib.parse.unquote(r["target"]) for k, r in self.rows().items()}
        self.assertEqual(target(), {"کفش کوه": "", "چادر": "https://test.com/tents/", "کوله": "https://test.com/my-packs/", "کیسه خواب": ""})
        cluster = next(c for c in kw.view("rk")["clusters"] if c["primary"] == "کفش کوه")
        kw.edit_cluster("rk", cluster["id"], {"status": "تأییدشده"})
        self.assertEqual(target()["کفش کوه"], "https://test.com/کفش-کوه/")                      # حالا که تأیید شده معیار است
        self.assertEqual(self.rows()["کفش کوه"]["step"]["code"], "wrong")
        self.assertEqual(self.rows()["کیسه خواب"]["step"]["code"], "unbuilt")
        bag = next(c for c in kw.view("rk")["clusters"] if c["primary"] == "کیسه خواب")
        content.mark("rk", bag["id"], "https://test.com/sleeping/")
        row = self.rows()["کیسه خواب"]
        self.assertEqual((row["target"], row["step"]["code"], row["step"]["do"]), ("https://test.com/sleeping/", "page", ["follow"]))   # کار بعدی صفحهٔ تازه از «پیگیری» می‌آید
        self.assertIn(row["step"]["page"], followup.tracked("rk"))
        ranks.change("rk", {"id": nz.query_key("کفش کوه"), "page": "/other/"})
        self.assertNotEqual(self.rows()["کفش کوه"]["step"]["code"], "wrong")
        ranks.change("rk", {"id": nz.query_key("کوله"), "page": ""})
        self.assertEqual(target()["کوله"], "https://test.com/packs/")
        self.assertEqual(self.rows()["کوله"]["step"]["code"], "unseen")
        ranks.add("rk", {"text": "پتو"})
        self.refresh()
        self.assertEqual(self.rows()["پتو"]["step"]["code"], "unmapped")
        kw.import_text("rk", "keyword,volume\nپتو,90")
        self.assertEqual(self.rows()["پتو"]["step"]["do"], ["brief"])
        kw.move("rk", [nz.query_key("پتو")], clusters.JUNK)                                    # کنارگذاشته نه بریف می‌خواهد و نه دوباره افزودن
        self.assertEqual((self.rows()["پتو"]["step"]["code"], self.rows()["پتو"]["cluster"]), ("dropped", None))

    def test_one_word_in_detail(self):
        ranks.add("rk", {"text": "کفش کوه | /shoes/"})
        self.show("کفش کوه", (120, 31, 20, 2, 5, "/shoes/"), (30, 2, 20, 0, 14, "/blog/"))
        ws.update_project("rk", {"work_started": self.ago(90)})
        self.refresh()
        actions.change("rk", {"url": "https://test.com/shoes/", "status": "done", "done_at": self.ago(40), "note": "متن کامل شد"})
        found = ranks.detail("rk", nz.query_key("کفش کوه"))
        self.assertEqual([m["date"] for m in found["marks"]], [self.ago(90), self.ago(40)])
        self.assertIn("متن کامل شد", found["marks"][1]["text"])
        self.assertEqual([(p["label"], p["share"], (p["before"] or {}).get("share")) for p in found["found"]], [("https://test.com/blog/", 100, 4), ("https://test.com/shoes/", 0, 96)])
        self.assertEqual((found["best"]["position"], found["own"], found["weeks"][-1]["position"]), (5, "https://test.com/shoes/", 14))
        with self.assertRaises(ws.WorkspaceError):
            ranks.detail("rk", "x")
        self.assertIn("start", ranks.view("rk")["baselines"])
        self.assertEqual(self.rows("start")["کفش کوه"]["before"]["position"], 5)
        self.assertEqual(ranks.view("rk", "nonsense")["baseline"], "previous")

    def test_other_parts_read_the_same_numbers(self):
        self.assertEqual((ranks.headline("rk"), ranks.brief("rk"), ranks.alerts("rk"), ranks.digest("rk")), (None, None, [], {"words": 0, "ready": 0}))
        ranks.add("rk", {"text": "کفش کوه | /shoes/\nچادر\nکوله"})
        self.show("کفش کوه", (300, 30, 20, 2, 5, "/shoes/"), (29, 2, 20, 0, 14, "/shoes/"))
        self.show("چادر", (300, 30, 10, 0, 12, "/tents/"), (29, 2, 10, 1, 4, "/tents/"))
        self.refresh()
        now, before = [self.ago(29), self.ago(2)], [self.ago(57), self.ago(30)]
        found = ranks.digest("rk", now, before)
        self.assertEqual((found["words"], found["ready"], found["now"], found["before"], [r["keyword"] for r in found["up"]], [r["keyword"] for r in found["down"]]), (3, 3, [0, 1, 1, 0, 1], [0, 1, 1, 0, 1], ["چادر"], ["کفش کوه"]))
        self.assertEqual(ranks.digest("rk", ["2020-01-01", "2020-01-28"], ["2019-12-01", "2019-12-28"])["ready"], 0)
        self.assertEqual([a["text"] for a in ranks.alerts("rk")], ["1 کلمهٔ هدف از صفحهٔ اول بیرون رفت: «کفش کوه» (5 به 14)"])
        self.assertEqual(ranks.headline("rk"), {"words": 3, "first": 1, "before": 1})
        told = json.loads(agent._status({"role": "admin", "projects": ["*"]}, {"project": "rk"}))["target_words"]
        self.assertEqual((told["total"], told["on_first_page"], told["needing_work"][0]["keyword"], told["needing_work"][0]["next"]), (3, 1, "کفش کوه", "از صفحهٔ اول خارج شد"))
        self.assertNotRegex(json.dumps(told, ensure_ascii=False), "[{}]\\d{4}|\u2066")

    def test_client_report_in_three_languages(self):
        data = nz.build_dashboard("sample-site")
        for lang, said in (("fa", "۸ از ۱۱ کلمهٔ هدف در صفحهٔ اول گوگل است (دورهٔ قبل ۷)."), ("de", "Auf Seite 1 von Google: 8 von 11 Ziel-Suchbegriffen (zuvor 7)."), ("en", "On page one of Google: 8 of 11 target keywords (previously 7).")):
            page = client_report.render("sample-site", "", lang)[0]
            self.assertEqual(page.count(said), 2, lang)                                        # در خلاصه و در بخش خودش
            self.assertIn(client_report.WORDS[lang]["ranks"], page)
            clicks = client_report.targets("sample-site", data)["clicks"]
            self.assertIn(client_report.WORDS[lang]["r_clicks"].split("{")[0] + client_report.number(clicks["now"], lang), page)
            self.assertIn(client_report._was(clicks["before"], lang), page)
            self.assertIn(client_report.WORDS[lang]["r_none"].format(n=client_report.number(2, lang)), page)
        found = client_report.targets("sample-site", data)
        with mock.patch.object(client_report, "targets", return_value={**found, "before": None}):  # بدون دورهٔ مقایسه حرفی از «قبلاً» نیست
            self.assertIn("On page one of Google: 8 of 11 target keywords.", client_report.render("sample-site", "", "en")[0])
        with mock.patch.object(client_report, "targets", return_value=None):
            self.assertNotIn("target keyword", client_report.render("sample-site", "", "en")[0].lower())
        self.addCleanup((TMP / "projects/sample-site/report.json").unlink, True)
        client_report.save("sample-site", {"view": data["view"]["id"], "lang": "en", "hide": ["ranks"], **client_report.drafts("sample-site", data, "en")})
        self.assertEqual(client_report.render("sample-site", "", "en")[0].count("On page one of Google"), 1)

    def test_a_jump_without_more_clicks_is_flagged(self):
        names = [f"کفش مدل {n}" for n in "الف ب پ ت".split()]
        for name in names:
            self.show(name, (400, 33, 20, 1, 14), (32, 3, 20, 1, 6))
        ranks.add("rk", {"items": [{"keyword": n} for n in names]})
        self.refresh()
        view = ranks.view("rk")
        self.assertEqual((ranks.first_page(view["before"]), ranks.first_page(view["now"]), view["flat"]), (0, 4, "up"))
        self.assertEqual(view["clicks"]["now"], sum(r["now"]["clicks"] for r in view["rows"]))
        self.assertEqual((ranks.brief("rk")["clicks"], ranks.digest("rk", *view["spans"].values())["clicks"]), (view["clicks"]["now"], view["clicks"]))
        table = ranks.compare("rk", *view["spans"].values())
        self.assertFalse(ranks._flat({**table, "clicks": {"now": 200, "before": 100}}))            # کلیک هم بالا رفته است
        self.assertFalse(ranks._flat({**table, "clicks": {"now": 5, "before": 6}}))                # کلیک کم‌تر از آن است که حرفی داشته باشد
        self.assertFalse(ranks._flat({**table, "before": None, "clicks": {"now": 5, "before": None}}))
        fall = {**table, "before": [2, 8, 0, 0, 0], "now": [0, 5, 5, 0, 0]}
        self.assertEqual([ranks._flat({**fall, "clicks": {"before": 100, "now": n}}) for n in (95, 60)], ["down", ""])  # کلیک هم که کم شود، افت واقعی است
        lost = [{**r, "move": "down", "was": 1, "band": 2, "before": {"impressions": 90, "position": 6, "clicks": 9}, "now": {"impressions": 90, "position": 14, "clicks": 9}} for r in table["rows"]]
        for clicks, doubt in ((95, True), (60, False)):
            with mock.patch.object(ranks, "_recent", return_value={**fall, "rows": lost, "quiet": "", "clicks": {"before": 100, "now": clicks}}):
                self.assertEqual("شاید فقط شمارش گوگل عوض شده باشد" in ranks.alerts("rk")[0]["text"], doubt)
        data = nz.build_dashboard("sample-site")
        self.assertIsNone(client_report.view("sample-site")["doubt"])
        with mock.patch.object(client_report, "targets", return_value={**client_report.targets("sample-site", data), "before": [0, 2, 9, 0, 0], "now": [0, 8, 3, 0, 0], "clicks": {"before": 100, "now": 90}}):
            page = client_report.view("sample-site")
        self.assertEqual(page["doubt"], {"way": "up", "first": [2, 8], "clicks": [100, 90]})
        self.assertNotIn("شمارش گوگل", page["html"])                                           # هشدار برای شماست، نه کارفرما
        with mock.patch.object(ranks, "compare", return_value={**ranks.compare("sample-site", data["view"]["current"], data["view"]["previous"]), "before": [0, 2, 9, 0, 0], "now": [0, 8, 3, 0, 0], "clicks": {"before": 100, "now": 90}}):
            self.assertIn("آن را دستاورد ننویس", pc.build_pack("sample-site", {"playbook": "monthly-report"})["markdown"])

    def test_country_that_only_ranks_are_limited_to_is_said(self):
        """پایش سئو سیگنال فقط ایران است و داشبورد همهٔ کشورها؛ بدون توضیح، یک عبارت دو عدد متفاوت دارد."""
        said = lambda: ("فقط جست‌وجوهای ایران را می‌شمارد" in pc.build_pack("sample-site", {"playbook": "monthly-report"})["markdown"], ranks.digest("sample-site", *ranks.view("sample-site")["spans"].values())["only"], ranks.view("sample-site")["only"],
                        *(client_report.WORDS[lang]["r_only"].format(land=ranks.LANDS["irn"][i]) in client_report.render("sample-site", "", lang)[0] for i, lang in enumerate(("fa", "de", "en"))))
        self.assertEqual(said(), (True, "ایران", True, True, True, True))
        path = TMP / "projects/sample-site/project.json"
        old = path.read_text("utf-8")
        self.addCleanup(path.write_text, old, "utf-8")
        path.write_text(json.dumps({**json.loads(old), "country": "irn"}), "utf-8")               # وقتی کل پروژه همین فیلتر را دارد، حرفی از آن نیست
        self.assertEqual(said(), (False, "", False, False, False, False))
        self.assertEqual((ranks.lands("aut,deu", "de"), ranks.lands("deu,xyz"), ranks.lands("")), ("Österreich und Deutschland", "آلمان و XYZ", ""))

    def test_packs_show_ranks_only_where_they_help(self):
        title = "## رتبهٔ کلمه‌های هدف"
        month = pc.build_pack("sample-site", {"playbook": "monthly-report"})["markdown"]
        self.assertRegex(month, r"8 از 11 کلمهٔ هدف در صفحهٔ اول است \(دورهٔ قبل 7\)\. همهٔ کلمه‌ها با هم \d+ کلیک گرفته‌اند \(دورهٔ قبل \d+\)\.")
        self.assertIn("| خرید کفش کوهنوردی | 7.2 | 9.7 | بدتر |", month)
        word = pc.build_pack("sample-site", {"playbook": "query-drop", "query": "راهنمای خرید كفش كوهنوردی"})
        self.assertIn("### مسیر هفتگی", word["markdown"])
        self.assertNotIn("رتبهٔ کلمه‌های هدف", word["missing"])
        self.assertNotIn(title, pc.build_pack("sample-site", {"playbook": "query-drop", "query": "عبارت دیگر"})["markdown"])
        self.assertNotIn(title, pc.build_pack("rk", {"playbook": "monthly-report"})["markdown"])     # هنوز کلمه‌ای ندارد

    def test_daily_round_and_roles(self):
        self.lists = {"1": ["کفش کوه"]}
        project = ws.load_project("rk")
        self.assertTrue(ranks.waiting(project))
        auto._note("rk", [])                                                                   # داده‌های امروز گرفته شده، ولی رتبه‌ها هنوز نه
        with mock.patch.object(ws, "list_projects", return_value=[project]):
            auto.round_all()
            self.assertEqual((ranks._data("rk")["at"][:4], ranks.waiting(project)), (str(datetime.now(timezone.utc).year), False))
            self.asked = []
            auto.round_all()
            self.assertEqual(self.asked, [])
            ws.write_text(ws.project_dir("rk") / "ranks-data.json", "{}")
            auto._note("rk", ["خطا"])                                                           # بعد از خطا تا دور بعد صبر می‌کند
            auto.round_all()
            self.assertEqual(self.asked, [])
        self.assertFalse(ranks.waiting(ws.load_project("sample-site")))
        tracker._cache.clear()
        with mock.patch.object(fetch, "fetch"), mock.patch.object(actions, "measure", return_value={"errors": []}), mock.patch.object(followup, "refresh", return_value={"errors": []}):
            self.assertEqual((auto.run("rk")["ok"], len(ranks.view("rk")["rows"])), (True, 1))
        spent = {t for t, _ in self.asked}
        self.assertEqual(spent, {"ranktracker_projects", "ranktracker_project", "gsc_query"})    # هیچ‌کدام سهمیه ندارند
        roles = {handler.__name__: role for _, _, handler, role, _ in server.ROUTES}
        self.assertEqual((roles["rank_list"], roles["rank_word"], roles["rank_action"]), ("viewer", "viewer", "editor"))
        ws.update_project("rk", {"gsc": "no"})
        with self.assertRaisesRegex(ws.WorkspaceError, "سرچ کنسول"):
            ranks.refresh("rk")


class Backup(unittest.TestCase):
    def setUp(self):
        for slug in ("one", "two"):
            shutil.rmtree(TMP / "projects" / slug, ignore_errors=True)
            ws.create_project({"slug": slug, "name": slug.title(), "site_url": f"https://{slug}.example/", "language": "de", "mode": "new", "gsc": "no"})
            self.addCleanup(shutil.rmtree, TMP / "projects" / slug, True)
        kw.import_text("one", "zelt kaufen\nwanderschuhe")
        (TMP / ".sites.json").write_text('{"one": {"password": "very-secret"}}')
        (ws.project_dir("one") / ".hidden.json").write_text("very-secret")
        self.addCleanup((TMP / ".sites.json").unlink, True)

    def zipped(self, files):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as pack:
            for name, text in files.items():
                pack.writestr(name, text)
        return out.getvalue()

    def test_round_trip_without_secrets(self):
        data = backup.make(["one", "two"])
        with zipfile.ZipFile(io.BytesIO(data)) as pack:
            names = pack.namelist()
            self.assertNotIn(b"very-secret", b"".join(pack.read(n) for n in names))
        self.assertIn("projects/one/keywords.json", names)
        kept = (ws.project_dir("two") / "context.md").read_text("utf-8")
        before = (ws.project_dir("one") / "keywords.json").read_bytes()
        shutil.rmtree(ws.project_dir("one"))
        ws.write_doc("two", "context.md", kept + "\nبعد از پشتیبان")
        self.assertEqual(backup.restore(data), {"added": ["One"], "kept": ["Two"], "broken": []})
        self.assertEqual((ws.project_dir("one") / "keywords.json").read_bytes(), before)
        self.assertIn("بعد از پشتیبان", ws.read_doc("two", "context.md"))        # پروژهٔ موجود بازنویسی نشد
        self.assertEqual([p.name for p in ws.PROJECTS.iterdir() if p.name.startswith(".")], [])

    def test_strange_files_are_refused(self):
        good = json.dumps({"slug": "new-one", "name": "New", "site_url": "https://n.example/", "language": "de"})
        for bad in ("projects/new-one/../../.users.json", "projects/new-one/.secret.json", "projects/new-one/run.py", "projects/New One/a.json"):
            with self.assertRaisesRegex(ws.WorkspaceError, "مجاز نیست"):
                backup.restore(self.zipped({"projects/new-one/project.json": good, bad: "x"}))
        for data in (b"not a zip", self.zipped({"other.txt": "x"})):
            with self.assertRaises(ws.WorkspaceError):
                backup.restore(data)
        self.assertEqual(backup.restore(self.zipped({"projects/new-one/project.json": good.replace('"de"', '"xx"')})), {"added": [], "kept": [], "broken": ["new-one"]})
        self.assertFalse((TMP / "projects/new-one").exists())
        with mock.patch.object(backup, "MAX_SIZE", 10), self.assertRaisesRegex(ws.WorkspaceError, "بزرگ‌تر"):
            backup.restore(self.zipped({"projects/new-one/project.json": good}))
