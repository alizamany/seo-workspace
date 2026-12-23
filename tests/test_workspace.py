"""python -m unittest discover tests"""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp())
for name in ("projects/sample-site", "playbooks", "templates"):
    shutil.copytree(REPO / name, TMP / name)
shutil.copy(REPO / "AGENTS.md", TMP)
os.environ["SEO_WORKSPACE_ROOT"] = str(TMP)
sys.path[:0] = [str(REPO / "scripts"), str(REPO / "app")]

import fetch  # noqa: E402
import mcp_client  # noqa: E402
import normalize as nz  # noqa: E402
import pack_context as pc  # noqa: E402
import render_html  # noqa: E402
import server  # noqa: E402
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
        for book in pc.load_playbooks():
            for options in ({"query": "خرید کفش کوهنوردی"}, {}):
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


class Storage(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(TMP / "projects/test", ignore_errors=True)
        ws.create_project({"slug": "test", "name": "تست", "site_url": SITE, "language": "de"})

    def test_new_project_pack_has_no_blanks(self):
        result = pc.build_pack("test", {"playbook": "monthly-report"})
        self.assertNotIn("[خالی]", result["markdown"])
        self.assertIn("مدل کسب‌وکار", result["unknown"])
        self.assertIn("آلمانی", result["markdown"])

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
            self.assertEqual([status("/healthz"), status("/"), status("/api/state"), status("/exports/x.md")], [200, 401, 401, 401])
            self.assertEqual([status("/api/state", "wrong"), status("/api/state", "a-long-password")], [401, 200])
            self.assertEqual(status("/api/state", "a-long-password", Origin="https://evil.com"), 403)
        finally:
            del os.environ["ALLOWED_HOSTS"]
            httpd.shutdown()


if __name__ == "__main__":
    unittest.main()
