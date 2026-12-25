"""فروش و لید: اتصال GA4 با یک گوگل ساختگی، سنجش صفحه‌ها، ورود CSV، دسترسی‌ها و اتصال به بقیهٔ بخش‌ها."""
import base64
import json
import shutil
import subprocess
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import test_workspace as base  # noqa: I001 - پوشهٔ موقت و مسیر اسکریپت‌ها را آماده می‌کند

import actions
import agent
import auto
import backup
import client_report
import ga4
import mcp_client
import pack_context as pc
import sales
import server
import workspace as ws

ws_error = ws.WorkspaceError
END = date.today() - timedelta(days=2)
# مسیر: بازدید، سفارش، مبلغ، لید؛ فعلی و قبل
PAGES = {
    "/shop/boots/": ((820, 14, 588, 6), (1500, 38, 1596, 9)), "/shop/tent/": ((500, 3, 165, 1), (480, 21, 1155, 2)), "/shop/backpack/": ((640, 30, 930, 4), (600, 24, 744, 3)),
    "/shop/rope/": ((400, 1, 9, 0), (390, 1, 9, 1)), "/blog/boot-guide/": ((1900, 1, 20, 0), (1700, 1, 20, 1)), "/": ((1200, 22, 836, 14), (1150, 20, 760, 12)), "/contact/": ((90, 0, 0, 11), (85, 0, 0, 8)),
}


class Google(BaseHTTPRequestHandler):
    """توکن، فهرست Property و گزارش‌ها با شکل پاسخ واقعی."""
    how, asked, tokens = "ok", [], []

    def log_message(self, *_):
        pass

    def out(self, status, data):
        raw = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.how == "disabled":
            return self.out(403, {"error": {"code": 403, "message": "Google Analytics Admin API has not been used in project 1", "details": [{"reason": "SERVICE_DISABLED", "metadata": {"service": "analyticsadmin.googleapis.com"}}]}})
        if "dataStreams" in self.path:
            return self.out(200, {"dataStreams": [{"webStreamData": {"defaultUri": "https://www.shop.example" if "/111111111/" in self.path else "https://elsewhere.example"}}, {}]})
        if "pageToken=next" in self.path:
            return self.out(200, {"accountSummaries": [{"displayName": "B", "propertySummaries": [{"property": "properties/222222222", "displayName": "دوم"}]}]})
        self.out(200, {"accountSummaries": [{"displayName": "A", "propertySummaries": [{"property": "properties/111111111", "displayName": "shop.example"}]}], "nextPageToken": "next"})

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/token":
            Google.tokens.append(parse_qs(body.decode()))
            return self.out(*((400, {"error": "invalid_grant", "error_description": "Invalid JWT Signature."}) if self.how == "badkey" else (200, {"access_token": "t0ken", "expires_in": 3600})))
        Google.asked.append((self.path, json.loads(body), self.headers["Authorization"]))
        if self.how == "denied":
            return self.out(403, {"error": {"code": 403, "status": "PERMISSION_DENIED", "message": "User does not have sufficient permissions"}})
        if self.how == "quota":
            return self.out(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}})
        if self.how == "incompatible" and "ecommercePurchases" in json.dumps(Google.asked[-1][1]):
            return self.out(400, {"error": {"code": 400, "message": "Please remove ecommercePurchases to make the request compatible."}})
        self.out(200, {"reports": [self.report(r) for r in json.loads(body)["requests"]]})

    def report(self, r):
        dims, metrics = [d["name"] for d in r["dimensions"]], [m["name"] for m in r["metrics"]]
        i, where = int(r["dateRanges"][0]["endDate"] != END.isoformat()), json.dumps(r.get("dimensionFilter", {}))
        lead, rows = "generate_lead" in where, []
        total = lambda k: sum(v[i][k] for v in PAGES.values())
        empty = self.how == "empty"
        if dims == ["landingPage"]:
            # اسلش پایانی و بدون آن، دو ردیف یک صفحه‌اند
            rows = [([p], [v[i][0], 1, 0 if empty else v[i][1], 0 if empty else v[i][2]]) for p, v in PAGES.items()] + [(["/shop/tent"], [10, 1, 0, 0]), (["(not set)"], [500, 0, 0, 0])]
        elif dims == ["landingPage", "eventName"] and lead:
            rows = [([p, "generate_lead"], [2 * v[i][3], v[i][3]]) for p, v in PAGES.items() if v[i][3]]
        elif dims == ["eventName"]:
            rows = [(["page_view"], [9000, 0]), (["click_phone"], [40, 0])] + ([] if empty else [(["purchase"], [71, 71]), (["generate_lead"], [72, 36]), (["add_to_cart"], [300, 300])])
        elif dims == ["sessionSource"]:
            rows = [(["shaparak.ir"], [6, 200]), (["partner.example"], [2, 80])] if self.how == "gate" else [(["partner.example"], [2, 80])]
        elif dims == ["sessionDefaultChannelGroup"]:
            rows = [(["Organic Search"], [total(0) + 510, 0, 0 if empty else total(1), 0 if empty else total(2)]), (["Direct"], [2000, 0, 30, 1000])]
        elif dims == ["sessionDefaultChannelGroup", "eventName"]:
            rows = [(["Organic Search", "generate_lead"], [2 * total(3), total(3)])]
        elif dims[0] == "date":
            start = date.fromisoformat(r["dateRanges"][0]["startDate"])
            for k in range(182):
                day = (start + timedelta(days=k)).strftime("%Y%m%d")
                quiet = self.how == "stopped" and k >= 175
                rows.append(([day], [200, 0, 0 if quiet else 2, 0 if quiet else 60]) if len(dims) == 1 else ([day, "generate_lead"], [0 if quiet else 1] * 2))
        return {"dimensionHeaders": [{"name": d} for d in dims], "metricHeaders": [{"name": m} for m in metrics], "rowCount": len(rows), "metadata": {"currencyCode": "EUR"},
                "rows": [{"dimensionValues": [{"value": x} for x in a], "metricValues": [{"value": str(x)} for x in b]} for a, b in rows]}


def search(tool, args, server="marketmetrik"):
    """سرچ کنسول ساختگی برای همان دو دوره."""
    if tool != "gsc_query":
        raise ws_error("در این تست لازم نیست")
    old = args["end_date"] != END.isoformat()
    place = {"/shop/boots/": (8.4, 5.1), "/shop/backpack/": (6.2, 6.4)}
    rows = [{"page": f"https://shop.example{p}", "clicks": v[old][0], "impressions": 5000, "position": place.get(p, (4, 4))[old]} for p, v in PAGES.items()] + [{"page": "https://shop.example/shop/stove/", "clicks": 900, "impressions": 9000, "position": 9}]
    return {"site_url": args["site_url"], "range": [args["start_date"], args["end_date"]], "top_rows": rows, "row_count": len(rows)}


class Sales(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd, url = base.serve(Google)
        cls.patches = [mock.patch.object(ga4, "GOOGLE", {"token": url + "/token", "data": url, "admin": url}), mock.patch.object(mcp_client, "call", search), mock.patch.object(mcp_client, "configured", lambda *_: True)]
        for p in cls.patches:
            p.start()
        cls.box = Path(tempfile.mkdtemp())
        subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(cls.box / "k.pem")], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", str(cls.box / "k.pem"), "-pubout", "-out", str(cls.box / "p.pem")], check=True, capture_output=True)
        cls.key = {"type": "service_account", "project_id": "demo-1", "private_key_id": "abc", "private_key": (cls.box / "k.pem").read_text(), "client_email": "tool@demo-1.iam.gserviceaccount.com", "token_uri": "http://127.0.0.1:9/elsewhere"}

    @classmethod
    def tearDownClass(cls):
        for p in cls.patches:
            p.stop()
        cls.httpd.shutdown()
        cls.httpd.server_close()
        shutil.rmtree(cls.box)

    def setUp(self):
        Google.how, Google.asked, Google.tokens = "ok", [], []
        ga4.disconnect()
        ws.create_project({"slug": "hill", "name": "فروشگاه", "site_url": "sc-domain:shop.example", "mode": "optimize", "gsc": True})
        self.addCleanup(lambda: (shutil.rmtree(ws.project_dir("hill")), ga4.disconnect()))

    def ready(self, how="ok"):
        ga4.connect(json.dumps(self.key))
        sales.setup("hill", {"property": "111111111"})
        Google.how = how
        sales.refresh("hill")
        Google.how = "ok"
        return sales.view("hill")

    def row(self, view, path):
        return next(r for r in view["rows"] if r["path"] == path)

    # ---------- اتصال ----------

    def test_key_is_signed_correctly_and_never_shown(self):
        shown = ga4.connect(json.dumps(self.key))
        self.assertEqual((shown["connected"], shown["email"], shown["properties"]), (True, self.key["client_email"], 2))
        self.assertNotIn("PRIVATE", json.dumps([shown, ga4.status(), sales.view("hill")]))
        head, claims, mark = Google.tokens[0]["assertion"][0].split(".")
        (self.box / "m").write_bytes(f"{head}.{claims}".encode())
        (self.box / "s").write_bytes(base64.urlsafe_b64decode(mark + "=="))
        done = subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(self.box / "p.pem"), "-signature", str(self.box / "s"), str(self.box / "m")], capture_output=True, text=True)
        self.assertIn("Verified OK", done.stdout)
        said = json.loads(base64.urlsafe_b64decode(claims + "=="))
        self.assertEqual((said["scope"], said["aud"]), ("https://www.googleapis.com/auth/analytics.readonly", "https://oauth2.googleapis.com/token"))  # نشانی داخل فایل نادیده گرفته می‌شود
        path = ws.ROOT / ".analytics.json"
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.ready()
        self.assertNotIn(b"PRIVATE KEY", b"".join(p.read_bytes() for p, _ in backup._files("hill")))
        self.assertFalse(ga4.disconnect()["connected"])
        self.assertFalse(path.exists())

    def test_wrong_keys_say_what_is_wrong_and_are_not_saved(self):
        for text, said in (("abc", "JSON"), ('{"installed": {}}', "OAuth client"), ('{"type": "authorized_user"}', "service_account"), (json.dumps({**self.key, "client_email": "x@gmail.com"}), "ایمیل"),
                           (json.dumps({**self.key, "private_key": self.key["private_key"][:300]}), "private_key")):
            with self.assertRaisesRegex(ws_error, said):
                ga4.connect(text)
        for how, said in (("badkey", "نپذیرفت"), ("disabled", "Admin API.*Enable")):
            Google.how = how
            with self.assertRaisesRegex(ws_error, said):
                ga4.connect(json.dumps(self.key))
        self.assertFalse(ga4.configured())

    def test_errors_explain_the_next_move_and_keep_old_numbers(self):
        self.ready()
        for how, said in (("denied", "tool@demo-1.*Viewer"), ("quota", "سقف")):
            Google.how = how
            with self.assertRaisesRegex(ws_error, said):
                sales.refresh("hill")
            self.assertRegex(sales.view("hill")["settings"]["error"], said)
        self.assertFalse(sales.view("hill")["empty"])
        self.assertTrue(any("فروش و لید به‌روز نشد" in a["text"] for a in auto.overview([ws.load_project("hill")])[0]["alerts"]))
        with self.assertRaisesRegex(ws_error, "G-"):
            sales.setup("hill", {"property": "G-ABC123"})

    def test_another_sites_property_is_noticed(self):
        ga4.connect(json.dumps(self.key))
        self.assertTrue(sales.setup("hill", {"property": "222222222"})["strange"])
        sales.refresh("hill")
        self.assertTrue(any("elsewhere.example" in n["text"] for n in sales.view("hill")["notices"]))
        self.assertFalse(sales.setup("hill", {"property": "properties/111111111"})["strange"])
        self.assertTrue(sales.view("hill")["empty"])  # عدد سایت دیگر زیر Property تازه نمی‌ماند

    # ---------- سنجش ----------

    def test_only_search_visits_are_counted_and_pages_are_joined(self):
        view = self.ready()
        self.assertTrue(all("Organic Search" in json.dumps(r) for _, body, _ in Google.asked for r in body["requests"] if "landingPage" in json.dumps(r["dimensions"])))
        self.assertTrue(all(len(body["requests"]) <= 5 and who == "Bearer t0ken" for _, body, who in Google.asked))
        self.assertEqual(len(Google.tokens), 1)
        tent = self.row(view, "/shop/tent")
        self.assertEqual((tent["now"]["sessions"], tent["now"]["orders"], tent["now"]["leads"], tent["now"]["revenue"], tent["now"]["position"]), (510, 3, 1, 165, 4))  # رویداد کلیدی: ۱ نه ۲
        self.assertEqual((view["totals"]["now"]["wins"], view["unit"], view["main"], view["events"]), (71 + 36, "EUR", "value", ["generate_lead"]))  # افزودن به سبد لید نیست
        self.assertEqual(len(view["weeks"]), 26)
        self.assertEqual(view["weeks"][-1]["wins"], 21)

    def test_one_next_step_per_page_with_the_real_cause(self):
        view = self.ready()
        self.assertEqual({p: self.row(view, p)["step"]["kind"] for p in ("/shop/boots", "/shop/tent", "/shop/stove", "/shop/rope", "/blog/boot-guide", "/contact")},
                         {"/shop/boots": "review", "/shop/tent": "offer", "/shop/stove": "tag", "/shop/rope": "offer", "/blog/boot-guide": "", "/contact": ""})
        self.assertIn("جایگاهش از 5.1 به 8.4", self.row(view, "/shop/boots")["step"]["why"])
        self.assertEqual([self.row(view, p)["causes"][0]["kind"] for p in ("/shop/boots", "/shop/tent")], ["visits", "rate"])
        for r in view["rows"]:
            if r["causes"]:
                self.assertAlmostEqual(sum(c["change"] for c in r["causes"]), r["now"]["value"] - r["before"]["value"], delta=0.1)
        self.assertLess([r["path"] for r in view["rows"]].index("/shop/tent"), [r["path"] for r in view["rows"]].index("/shop/backpack"))

    def test_other_metric_names_when_google_refuses_the_mix(self):
        usual = self.ready()["totals"]
        self.assertEqual(self.ready("incompatible")["totals"], usual)
        self.assertTrue(any("transactions" in json.dumps(body) for _, body, _ in Google.asked))

    def test_small_numbers_are_not_called_a_trend(self):
        self.assertFalse(sales._sure(2, 5))
        self.assertFalse(sales._sure(18, 24))
        self.assertTrue(sales._sure(4, 23))
        self.assertEqual(sales._causes({"wins": 0, "sessions": 5, "value": 0}, {"wins": 4, "sessions": 9, "value": 10}, "value"), [])

    def test_guides_outside_the_blog_are_not_judged_as_shop_pages(self):
        s = sales._sheet("sample-site")
        kinds = {"/": "home", "/blog/x": "blog", "/راهنمای-خرید-کفش": "blog", "/wanderschuhe-ratgeber": "blog", "/product/guidebook-holder": "shop", "/kontakt": "plain", "/تماس-با-ما": "plain", "/shop/tent": "shop"}
        self.assertEqual({p: s._type(p) for p in kinds}, kinds)

    def test_measuring_problems_come_before_advice(self):
        view = self.ready("gate")
        self.assertRegex(view["notices"][0]["text"], "6 سفارش به اسم درگاه.*shaparak.ir")
        view = self.ready("empty")
        self.assertFalse(view["any"])
        self.assertIn("هیچ فروش یا لیدی", view["notices"][0]["text"])
        self.assertNotIn("step", view["rows"][0])
        self.assertIsNone(sales.brief("hill"))
        self.assertIn("«فروش صفر» ننویس", sales.markdown("hill", None, None))
        self.ready("stopped")
        self.assertIn("اول تگ GA4", sales.alerts("hill")[0]["text"])

    def test_events_unit_and_lead_value(self):
        self.ready()
        sales.setup("hill", {"events": ["click_phone", "generate_lead"], "unit": "rial", "lead_value": "۲٬۰۰۰"})
        sales.refresh("hill")
        asked = [r for _, body, _ in Google.asked for r in body["requests"] if {"name": "eventName"} in r["dimensions"] and "inListFilter" in json.dumps(r)]
        self.assertIn("click_phone", json.dumps(asked[-1]))
        view = sales.view("hill")
        self.assertEqual((view["unit"], view["totals"]["now"]["revenue"], view["totals"]["now"]["value"]), ("TOMAN", 254.8, 254.8 + 36 * 2000))
        for bad in ({"unit": "x"}, {"events": "a"}, {"lead_value": "-5"}):
            with self.assertRaises(ws_error):
                sales.setup("hill", bad)

    # ---------- CSV ----------

    def test_csv_in_other_languages(self):
        text = "# ----\n# Zielseite\n# Startdatum: 20261101\n# Enddatum: 20261128\n\nZielseite;Sitzungen;Aktive Nutzer;Wichtige Ereignisse;Gesamtumsatz\n;1.200;900;44;5.000,50\n/shop/tent/;1.100;800;40;4.800,50\n(not set);100;90;4;200\n\nTag;Sitzungen\n1;5\n"
        found = ga4.read_csv(text)
        self.assertEqual(found["span"], ["2026-11-01", "2026-11-28"])
        self.assertEqual(found["rows"][0], {"page": "/shop/tent/", "sessions": 1100, "leads": 40, "revenue": 4800.5})
        self.assertEqual(len(found["rows"]), 2)
        self.assertEqual([ga4._amount(t) for t in ("1,234.5", "1.234,5", "۱٬۲۰۰", "12", "")], [1234.5, 1234.5, 1200, 12, 0])
        for bad, said in (("a,b\n1,2", "Sessions"), ("Landing page,Sessions\n/a,5", "Key events"), ("Landing page,Sessions,Key events\n,5,1", "هیچ صفحه‌ای")):
            with self.assertRaisesRegex(ws_error, said):
                ga4.read_csv(bad)

    def test_csv_works_without_any_connection(self):
        now = "Landing page,Sessions,Key events,Total revenue\n/shop/tent/,500,4,165\n/shop/boots/,820,20,588\n"
        with self.assertRaisesRegex(ws_error, "تاریخ شروع"):
            sales.bring("hill", {"now": now})
        with self.assertRaisesRegex(ws_error, "پیش از"):
            sales.bring("hill", {"now": now, "now_from": "2026-11-01", "now_to": "2026-11-28", "before": now, "before_from": "2026-10-20", "before_to": "2026-11-05"})
        sales.bring("hill", {"now": now, "now_from": "2026-11-01", "now_to": "2026-11-28"})
        view = sales.view("hill")
        self.assertEqual((view["source"], view["compared"], view["totals"]["now"]["wins"], view["channels"]), ("csv", False, 24, []))
        self.assertTrue(any("همهٔ کانال‌ها" in n["text"] for n in view["notices"]))
        self.assertIsNone(sales.summary("hill", ["2026-11-01", "2026-11-28"], []))  # عدد همهٔ کانال‌ها به اسم سئو به کارفرما نمی‌رود

    # ---------- بقیهٔ بخش‌ها ----------

    def test_client_report_in_three_languages(self):
        view = {"id": "", "current": ["2026-11-02", "2026-11-29"], "previous": ["2026-10-05", "2026-11-01"]}
        for lang, words in {"fa": ("فروش و لید از جست‌وجوی گوگل", "میلیون تومان"), "de": ("Umsatz und Anfragen", "Mio. Toman"), "en": ("Sales and leads", "million Toman")}.items():
            page, more = client_report.render("sample-site", "", lang)
            for word in words:
                self.assertIn(word, page)
            self.assertIn("35", more["texts"]["summary"].translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")))
        self.assertEqual(client_report.money(1250, "de", "EUR"), "1.250 €")
        self.assertIsNone(sales.summary("sample-site", view["previous"], view["current"]))

    def test_actions_are_ordered_by_money(self):
        found = actions.view("sample-site", lambda items: sales.price("sample-site", items))
        money = [i["money"] for i in found["todo"] if "technical" not in i["kinds"]]
        self.assertEqual(money, sorted(money, reverse=True))
        self.assertGreater(money[0], 0)
        self.assertIsNone(actions.view("sample-site")["money"])

    def test_packs_scope_and_playbook(self):
        with self.assertRaisesRegex(ws_error, "فروش و لید"):
            pc.build_pack("hill", {"playbook": "sales-growth"})
        text = pc.build_pack("sample-site", {"playbook": "sales-growth"})["markdown"]
        self.assertIn("/product-category/backpacks/", text)
        self.assertNotIn("{{", text)
        part = pc.build_pack("sample-site", {"playbook": "page-review", "url": "https://example.com/product-category/tents/"})["markdown"].split("## فروش و لید هر صفحه")[1].split("\n## ")[0]
        self.assertIn("tents", part)
        self.assertNotIn("backpacks", part)

    def test_connector_sees_a_short_brief(self):
        self.ready()
        done = json.loads(agent._status({"role": "admin", "username": "a", "projects": ["*"], "app": "Claude"}, {"project": "hill"}))["sales_and_leads"]
        self.assertEqual(done["source"], "Google organic only")
        self.assertEqual(done["pages_needing_work"][0]["page"], "/shop/tent/" if done["pages_needing_work"][0]["page"].startswith("/shop/t") else "/shop/boots/")

    def test_viewer_sees_numbers_but_no_advice(self):
        self.ready("gate")
        shown = sales.view("hill", staff=False)
        self.assertEqual((shown["notices"], shown["catalog"], shown["marks"]), ([], [], []))
        self.assertFalse([r for r in shown["rows"] if "step" in r or "causes" in r])

    def test_only_admin_picks_the_property(self):
        for role, fine in (("editor", False), ("admin", True)):
            server.REQUEST.user = {"role": role, "username": "x", "projects": ["*"]}
            if fine:
                self.assertEqual(server.own_property({"property": "1"}), {"property": "1"})
            else:
                with self.assertRaisesRegex(ws_error, "مدیر"):
                    server.own_property({"property": "111111111"})
                self.assertEqual(server.own_property({"unit": "toman"}), {"unit": "toman"})
        roles = {(m, p.pattern): role for m, p, _, role, _ in server.ROUTES}
        self.assertEqual({role for (_, p), role in roles.items() if "analytics" in p or "sales/properties" in p}, {"admin"})

    # ---------- دور خودکار ----------

    def test_daily_round_and_pruning(self):
        project = ws.load_project("hill")
        self.assertFalse(sales.due(project))
        ga4.connect(json.dumps(self.key))
        sales.setup("hill", {"property": "111111111"})
        self.assertTrue(sales.due(project))
        sales.refresh("hill", 90, "year", remember=True)
        self.assertFalse(sales.due(project))
        self.assertTrue(sales.due(project, datetime.now(timezone.utc) + timedelta(days=1)))
        self.assertFalse(sales.due(ws.load_project("sample-site")))
        sales.daily("hill")
        self.assertEqual(len(sales.view("hill")["views"]), 2)
        one = json.loads(sales._files("hill")[0].read_text("utf-8"))
        for i in range(12):  # ده روز پشت سر هم؛ فقط تازه‌ترین‌ها و اولین هر ماه می‌مانند
            day = date(2026, 6, 1) + timedelta(days=i)
            sales._write("hill", {**one, "at": f"{day}T06:00:00+00:00", "spans": {"now": [str(day - timedelta(days=27)), str(day)], "before": []}})
        sales._write("hill", {**one, "source": "csv", "at": "2020-01-01T00:00:00+00:00", "spans": {"now": ["2020-01-01", "2020-01-28"], "before": []}})
        kept = [json.loads(p.read_text("utf-8")) for p in sales._files("hill")]
        self.assertIn("csv", {k["source"] for k in kept})
        self.assertIn("2026-06-01", {k["at"][:10] for k in kept})
        self.assertLessEqual(len(kept), sales.KEEP + 3)


if __name__ == "__main__":
    unittest.main()
