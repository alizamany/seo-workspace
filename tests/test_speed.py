"""سرعت: کلید، کاربران واقعی و آزمایش صفحه با یک گوگل ساختگی، علت‌ها، تأیید اصلاح، دسترسی‌ها و اتصال به بقیهٔ بخش‌ها."""
import json
import shutil
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import test_workspace as base  # noqa: I001 - پوشهٔ موقت و مسیر اسکریپت‌ها را آماده می‌کند

import agent
import auto
import backup
import client_report
import pack_context as pc
import pagespeed
import server
import speed
import workspace as ws

ws_error = ws.WorkspaceError
KEY = "AIza" + "k" * 35
HOME = "https://shop.example/"
CLICKS = {HOME: 400, f"{HOME}product-category/boots/": 900, f"{HOME}product-category/tents/": 300, f"{HOME}blog/boot-guide/": 700, f"{HOME}blog/winter/": 90}
DAY = {"year": 2026, "month": 12, "day": 1}
GOOD = {"largest_contentful_paint": 2100, "interaction_to_next_paint": 150, "cumulative_layout_shift": "0.05", "experimental_time_to_first_byte": 700}
SLOW = {"largest_contentful_paint": 3900, "interaction_to_next_paint": 150, "cumulative_layout_shift": "0.05", "experimental_time_to_first_byte": 1900}


def lighthouse(heavy=True, lcp=5200, score=0.41):
    """بخش‌هایی از پاسخ واقعی Lighthouse که ابزار می‌خواند."""
    node = {"type": "node", "selector": "body > img.hero", "snippet": '<img class="hero" loading="lazy">'}
    number = lambda v: {"numericValue": v}
    audits = {"largest-contentful-paint": number(lcp), "cumulative-layout-shift": number(0.24), "total-blocking-time": number(120), "first-contentful-paint": number(2000), "speed-index": number(4000), "server-response-time": number(300), "total-byte-weight": number(3_000_000),
              "lcp-discovery-insight": {"details": {"type": "list", "items": [{"type": "checklist", "items": {"priorityHinted": {"value": False}, "requestDiscoverable": {"value": True}, "eagerlyLoaded": {"value": False}}}, node]}},
              "lcp-breakdown-insight": {"details": {"type": "list", "items": [{"type": "table", "items": [{"subpart": "timeToFirstByte", "duration": 300}, {"subpart": "resourceLoadDelay", "duration": 900}, {"subpart": "resourceLoadDuration", "duration": 700}, {"subpart": "elementRenderDelay", "duration": 60}]}, node]}},
              "layout-shifts": {"details": {"type": "table", "items": [{"node": {"type": "node", "snippet": "<h1>"}, "score": 0.24, "subItems": {"items": [{"cause": "Web font loaded"}]}}]}},
              "document-latency-insight": {"details": {"type": "checklist", "items": {"serverResponseIsFast": {"value": True}, "usesCompression": {"value": True}}}}}
    if heavy:
        audits["image-delivery-insight"] = {"metricSavings": {"LCP": 2400}, "details": {"type": "table", "items": [{"url": f"{HOME}hero.png", "totalBytes": 2_000_000, "wastedBytes": 1_800_000}, {"url": f"{HOME}dot.png", "totalBytes": 9000, "wastedBytes": 8000}]}}
    return {"categories": {"performance": {"score": score}}, "audits": audits, "finalDisplayedUrl": HOME}


class Google(BaseHTTPRequestHandler):
    """هر دو سرویس با شکل خطا و پاسخ واقعی."""
    how, field, heavy, asked, blocked = "ok", {}, True, [], ""

    def log_message(self, *_):
        pass

    def out(self, status, data):
        raw = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def bad(self, status, message, reason=""):
        self.out(status, {"error": {"code": status, "message": message, "details": [{"reason": reason}]}})

    def gate(self):
        Google.asked.append((self.command, self.path, self.headers["X-goog-api-key"]))
        if self.how == "badkey":
            self.bad(400, "API key not valid. Please pass a valid API key.", "API_KEY_INVALID")
        elif self.how == "nofield" and self.path.startswith("/field"):
            self.bad(403, "Chrome UX Report API has not been used in project 1 before or it is disabled.", "SERVICE_DISABLED")
        elif self.how == "quota":
            self.bad(429, "Quota exceeded for quota metric 'Queries'", "RATE_LIMIT_EXCEEDED")
        return self.how in ("badkey", "quota") or (self.how == "nofield" and self.path.startswith("/field"))

    def do_GET(self):
        url = parse_qs(urlsplit(self.path).query)["url"][0]
        if self.gate():
            return
        if "localhost" in url:
            return self.bad(400, "Lighthouse returned error: INVALID_URL")
        if Google.blocked and Google.blocked in url:
            return self.bad(500, "Lighthouse returned error: ERRORED_DOCUMENT_REQUEST. Lighthouse was unable to reliably load the page you requested. (Status code: 403)")
        self.out(200, {"lighthouseResult": lighthouse(self.heavy) if self.heavy else lighthouse(False, 2900, 0.72)})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.gate():
            return
        target = body.get("origin") or body["url"]
        real = Google.field.get(target)
        if not real:
            return self.bad(404, "chrome ux report data not found")
        if "queryHistoryRecord" in self.path:
            weeks = [date(2026, 12, 1) - timedelta(days=7 * k) for k in range(14, -1, -1)]
            line = lambda v: [None if k == 3 else v if isinstance(v, str) else round(v * (0.6 if k < 11 else 1)) for k in range(15)]
            return self.out(200, {"record": {"collectionPeriods": [{"firstDate": DAY, "lastDate": {"year": w.year, "month": w.month, "day": w.day}} for w in weeks], "metrics": {k: {"percentilesTimeseries": {"p75s": line(v)}} for k, v in real.items()}}})
        self.out(200, {"record": {"collectionPeriod": {"firstDate": DAY, "lastDate": DAY}, "metrics": {k: {"histogram": [{"density": 0.6}, {"density": 0.3}, {"density": 0.1}], "percentiles": {"p75": v}} for k, v in real.items()}}})


class Speed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd, url = base.serve(Google)
        known = lambda slug: {speed.actions._key(u): {"url": u, "clicks": c, "worth": 0} for u, c in CLICKS.items()} if slug == "hill" else {}
        cls.patches = [mock.patch.object(pagespeed, "GOOGLE", {"lab": url + "/lab", "field": url + "/field"}), mock.patch.object(speed, "_known", known)]
        for p in cls.patches:
            p.start()

    @classmethod
    def tearDownClass(cls):
        for p in cls.patches:
            p.stop()
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        Google.how, Google.heavy, Google.asked, Google.blocked, Google.field = "ok", True, [], "", {"https://shop.example": SLOW, HOME: SLOW}
        pagespeed.disconnect()
        ws.create_project({"slug": "hill", "name": "فروشگاه", "site_url": "sc-domain:shop.example", "mode": "optimize", "gsc": True})
        self.addCleanup(lambda: (shutil.rmtree(ws.project_dir("hill"), ignore_errors=True), pagespeed.disconnect()))

    def run_test(self, ids=None, devices=("phone",)):
        speed.test("hill", ids, list(devices))
        for _ in range(200):
            if not speed.progress("hill")["run"]:
                return
            time.sleep(0.05)
        self.fail("آزمایش تمام نشد")

    def ready(self):
        pagespeed.connect(KEY)
        speed.refresh("hill")
        self.run_test()

    def work(self, name):
        return next((w for w in speed.view("hill")["works"] if w["id"] == name), None)

    # ---------- کلید ----------

    def test_key_is_checked_and_kept_secret(self):
        for text, said in (("abc", "شبیه کلید"), ('{"type": "service_account"}', "سرویس‌اکانت"), ("AIza with space in it 123456", "شبیه کلید")):
            with self.assertRaisesRegex(ws_error, said):
                pagespeed.connect(text)
        for how, said in (("badkey", "نپذیرفت"), ("nofield", "Chrome UX Report API"), ("quota", "سقف")):
            Google.how = how
            with self.assertRaisesRegex(ws_error, said):
                pagespeed.connect(KEY)
            self.assertFalse(pagespeed.configured())
        Google.how = "ok"
        self.assertNotIn(KEY, json.dumps(pagespeed.connect(f"  {KEY}\n")))
        self.assertTrue(pagespeed.configured())
        self.assertFalse([path for _, path, _ in Google.asked if KEY in path], "کلید نباید در آدرس باشد")
        self.assertEqual((ws.ROOT / ".pagespeed.json").stat().st_mode & 0o777, 0o600)
        self.assertNotIn(KEY.encode(), b"".join(p.read_bytes() for p, _ in backup._files("hill")))
        pagespeed.disconnect()
        self.assertFalse((ws.ROOT / ".pagespeed.json").exists())

    def test_nothing_runs_without_a_key(self):
        for call in (lambda: speed.refresh("hill"), lambda: speed.test("hill", None, ["phone"])):
            with self.assertRaisesRegex(ws_error, "کلید"):
                call()
        self.assertFalse(speed.view("hill")["connected"])

    # ---------- کاربران واقعی ----------

    def test_real_users(self):
        pagespeed.connect(KEY)
        self.assertEqual(speed.refresh("hill"), {"ok": True, "found": True, "pages": 1})
        shown = speed.view("hill")
        self.assertEqual((shown["site"]["state"], shown["site"]["failing"]), ("fail", ["lcp"]))
        self.assertEqual(shown["site"]["now"]["metrics"]["lcp"], {"p75": 3900, "share": [60, 30, 10]})
        self.assertEqual(shown["site"]["now"]["metrics"]["cls"]["p75"], 0.05)
        self.assertIsNone(shown["site"]["weeks"][3]["lcp"], "هفتهٔ بی‌داده صفر نیست")
        self.assertEqual([p["label"] for p in shown["pages"] if p["field"]], ["صفحهٔ اصلی"])
        self.assertTrue(any("بدتر شده" in a["text"] for a in speed.alerts("hill")))
        Google.field = {"https://shop.example": GOOD}
        speed.refresh("hill")
        self.assertEqual((speed.view("hill")["site"]["state"], speed.alerts("hill")), ("pass", []))

    def test_too_little_traffic_is_not_an_error(self):
        Google.field = {}
        pagespeed.connect(KEY)
        self.assertFalse(speed.refresh("hill")["found"])
        shown = speed.view("hill")
        self.assertEqual((shown["site"], shown["error"], bool(shown["at"])), (None, "", True))
        self.run_test()
        self.assertTrue(speed.view("hill")["works"], "بدون کاربر واقعی هم علت پیدا می‌شود")
        self.assertEqual(speed.alerts("hill"), [])
        self.assertIsNone(speed.summary("hill", "2026-12-01", "2026-11-01"))

    def test_www_twin(self):
        Google.field = {"https://www.shop.example": SLOW}
        pagespeed.connect(KEY)
        self.assertTrue(speed.refresh("hill")["found"])
        self.assertEqual(speed.view("hill")["origin"], "https://www.shop.example")

    # ---------- آزمایش و علت ----------

    def test_one_job_per_cause(self):
        self.ready()
        images = self.work("images")
        self.assertEqual((images["level"], len(images["pages"]), images["everywhere"]), ("high", 5, True))
        self.assertEqual([(r["url"], len(r["on"])) for r in images["rows"]], [(f"{HOME}hero.png", 5)], "فایل کوچک در فهرست نیست و تکراری یک ردیف است")
        self.assertIn("hero.png", images["ticket"])
        self.assertEqual(self.work("hero_lazy")["rows"][0]["spot"], '<img class="hero" loading="lazy">')
        self.assertIsNone(self.work("hero_priority"), "سه نشانهٔ یک تصویر، یک کار است")
        self.assertEqual(self.work("shift")["rows"][0]["why"], "font")
        self.assertEqual(self.work("shift")["level"], "low", "پرش در آزمایش وقتی برای کاربران خوب است فوری نیست")
        self.assertIsNone(self.work("server"))

    def test_fix_is_confirmed_or_returned(self):
        self.ready()
        speed.mark("hill", "images", "done", "phone", "ali")
        self.assertEqual(self.work("images")["state"], "done")
        self.run_test()
        self.assertTrue(self.work("images")["back"], "هنوز هست، پس برمی‌گردد")
        speed.mark("hill", "images", "done", "phone", "ali")
        Google.heavy = False
        self.run_test([speed.view("hill")["pages"][0]["id"]])
        self.assertEqual(speed.load("hill")["marks"]["images"]["state"], "done", "یک صفحه برای تأیید همه کافی نیست")
        self.run_test()
        shown = speed.view("hill")
        self.assertEqual([m["title"] for m in shown["marks"]], ["تصویرها سنگین‌تر از نیازند"])
        self.assertTrue(speed.fixed("hill", "2026-01-01"))
        speed.mark("hill", "hero_lazy", "waived", "phone", "ali")
        self.assertEqual(self.work("hero_lazy")["state"], "waived")
        speed.mark("hill", "hero_lazy", "", "phone", "ali")
        self.assertEqual(self.work("hero_lazy")["state"], "")

    def test_before_and_after(self):
        self.ready()
        Google.heavy = False
        self.run_test()
        page = speed.view("hill")["pages"][0]
        self.assertEqual((page["old"]["score"], page["lab"]["score"]), (41, 72))
        self.assertGreater(page["moved"], 0)
        self.run_test()
        self.assertFalse(speed.view("hill")["pages"][0]["moved"], "دو آزمایش یکسان تغییر نیست")

    def test_one_closed_page_does_not_stop_the_rest(self):
        Google.blocked = "tents"
        self.ready()
        rows = {p["url"]: p for p in speed.view("hill")["pages"]}
        self.assertIn("403", rows[f"{HOME}product-category/tents/"]["failed"]["text"])
        self.assertEqual(sum(bool(p["lab"]) for p in rows.values()), 4)

    def test_quota_stops_and_says_so(self):
        pagespeed.connect(KEY)
        Google.how, Google.asked = "quota", []
        self.run_test()
        self.assertIn("سقف", speed.view("hill")["message"])
        self.assertLessEqual(len([a for a in Google.asked if a[0] == "GET"]), speed.WORKERS, "بعد از پر شدن سقف ادامه نمی‌دهد")

    def test_error_result(self):
        for result in ({"runtimeError": {"code": "NO_FCP", "message": "no paint"}}, {}, {"categories": {"performance": {"score": None}}, "audits": {}}):
            with self.assertRaises(pagespeed.Unreachable):
                pagespeed.reduce(result, HOME)

    # ---------- فهرست صفحه‌ها ----------

    def test_pages_can_be_changed(self):
        self.assertEqual(speed.pages("hill")[0]["label"], "صفحهٔ اصلی")
        with self.assertRaisesRegex(ws_error, "مال سایت این پروژه نیست"):
            speed.choose("hill", add="https://elsewhere.example/x")
        speed.choose("hill", add="/contact/")
        mine = {p["url"]: p for p in speed.pages("hill")}
        self.assertTrue(mine[f"{HOME}contact/"]["mine"])
        for url in (f"{HOME}contact/", f"{HOME}blog/winter/"):
            speed.choose("hill", remove=mine[url]["id"])
        self.assertEqual(len(speed.pages("hill")), 4)
        speed.choose("hill", add="/blog/winter/")
        self.assertEqual(len(speed.pages("hill")), 5)

    # ---------- دسترسی و بقیهٔ بخش‌ها ----------

    def test_viewer_sees_numbers_only(self):
        self.ready()
        shown = speed.view("hill", staff=False)
        self.assertTrue(shown["site"])
        self.assertFalse({"works", "marks", "message", "error"} & set(shown))
        self.assertFalse([p for p in shown["pages"] if p.get("lab") or p.get("next") or p.get("causes")])
        roles = {(m, p.pattern): role for m, p, _, role, _ in server.ROUTES}
        self.assertEqual({role for (_, p), role in roles.items() if "/api/pagespeed" in p}, {"admin"})
        self.assertEqual({role for (m, p), role in roles.items() if "/speed/" in p}, {"editor"})

    def test_weekly_round(self):
        project = ws.load_project("hill")
        self.assertFalse(speed.due(project), "بدون کلید")
        pagespeed.connect(KEY)
        self.assertTrue(speed.due(project))
        speed.refresh("hill")
        now = datetime.now(timezone.utc)
        self.assertEqual([speed.due(project, now + timedelta(days=d)) for d in (0, 6, 8)], [False, False, True])
        self.assertFalse([a for a in Google.asked if a[0] == "GET" and "localhost" not in a[1]], "آزمایش صفحه خودکار نیست")
        Google.how = "quota"
        with self.assertRaises(ws_error):
            speed.refresh("hill")
        self.assertEqual([speed.due(project, now + timedelta(days=d, minutes=5)) for d in (0, 1)], [False, True], "بعد از خطا فردا")

    def test_reaches_pack_report_and_connector(self):
        self.ready()
        text = pc.build_pack("hill", {"playbook": "speed-fix"})["markdown"]
        self.assertIn("تصویرها سنگین‌تر از نیازند", text)
        self.assertNotIn("{{", text)
        told = json.loads(agent._status({"role": "admin", "username": "a", "projects": ["*"], "app": "Claude"}, {"project": "hill"}))
        self.assertTrue(told["page_speed"])
        self.assertTrue(speed.summary("hill", "2026-12-01", "2026-10-01"))
        for lang, word in (("fa", "کاربران واقعی"), ("de", "Chrome"), ("en", "Chrome")):
            page, _ = client_report.render("sample-site", "", lang)
            self.assertIn(word, page)
        with self.assertRaises(ws_error):
            ws.create_project({"slug": "fresh2", "name": "خالی", "site_url": "https://fresh.example/", "mode": "new"})
            self.addCleanup(lambda: shutil.rmtree(ws.project_dir("fresh2"), ignore_errors=True))
            pc.build_pack("fresh2", {"playbook": "speed-fix"})

    def test_alerts_are_for_staff(self):
        self.ready()
        seen = {role: json.dumps(auto.overview([ws.load_project("hill")], staff=role), ensure_ascii=False) for role in (True, False)}
        self.assertIn("سرعت برای کاربران موبایل", seen[True])
        self.assertNotIn("سرعت برای کاربران موبایل", seen[False])


if __name__ == "__main__":
    unittest.main()
