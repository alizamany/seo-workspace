"""فرایند رپورتاژ: کلمه و صفحه، موضوع رسانه، انکر، عنوان، تأیید بریف، قوانین و کنترل متن."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
if "SEO_WORKSPACE_ROOT" not in os.environ:
    root = Path(tempfile.mkdtemp())
    for name in ("projects/sample-site", "playbooks", "templates"):
        shutil.copytree(REPO / name, root / name)
    shutil.copy(REPO / "AGENTS.md", root)
    os.environ["SEO_WORKSPACE_ROOT"] = str(root)
sys.path[:0] = [str(REPO / "scripts"), str(REPO / "app")]

import agent  # noqa: E402
import answers  # noqa: E402
import linkplan  # noqa: E402
import mcp_client  # noqa: E402
import pack_context as pc  # noqa: E402
import reportage  # noqa: E402
import tasks  # noqa: E402
import workspace as ws  # noqa: E402

SHOES, TENTS = "https://example.com/product-category/hiking-shoes/", "https://example.com/product-category/tents/"
SLUG = "sample-site"
ALL = list(linkplan.TYPES)


def refused(case, text, work, *args):
    with case.assertRaisesRegex(ws.WorkspaceError, text):
        work(*args)


class Plan(unittest.TestCase):
    def test_words_are_split_like_people_write_them(self):
        self.assertEqual(linkplan.split_words("پروفیل - پروفیل آهن - لوله داربست و ..."), ["پروفیل", "پروفیل آهن", "لوله داربست"])
        self.assertEqual(linkplan.split_words("پروفیل، نیم-ساخته\nپروفيل\n\nورق"), ["پروفیل", "نیم-ساخته", "ورق"])
        self.assertEqual(linkplan.split_words(" - ... "), [])

    def test_words_find_their_pages(self):
        found = reportage.match(SLUG, "کفش کوهنوردی - چادر - بی‌ربط")["words"]
        self.assertEqual([w["pages"][0]["url"] if w["pages"] else "" for w in found], [SHOES, TENTS, ""])
        refused(self, "کلمه‌ها را بنویسید", reportage.match, SLUG, "...")

    def test_themes_follow_meaning_not_spelling(self):
        known = [{"id": i, "title": t} for i, t in enumerate(("پزشکی", "عمران و ساختمان", "صنایع", "خودرو"))]
        self.assertEqual([k["title"] for k in linkplan.themes(["پروفیل", "لوله داربست"], known)], ["عمران و ساختمان", "صنایع"])
        self.assertEqual(linkplan.themes(["چیز ناشناخته"], known), [])

    def test_check_reads_the_article_like_the_media_editor(self):
        medium = {"max_word": 12, "follow": 1, "nofollow": 0, "anchors": [{"type": "exact", "text": "کفش کوه", "url": SHOES}, {"type": "brand", "text": "کوه‌سرا", "url": ""}]}
        good = f"توضیح\n\n## متن رپورتاژ\n\nیک [کفش كوه]({SHOES.rstrip('/')}) خوب از کوه سرا.\n\n## پیوست\n\n[بیرون](https://x.com) " + "کلمه " * 50
        self.assertEqual(linkplan.check(medium, good), [])
        bad = f"## متن رپورتاژ\n\n[کوه‌سرا](https://example.com/) و [دیگر](https://x.com)\n{'کلمه ' * 20}\n## پیوست\n"
        said = " / ".join(linkplan.check(medium, bad))
        for part in ("سقف رسانه 12", "2 لینک دارد", "انکر «کفش کوه»", "بدون لینک در متن نیست", "لینک «دیگر»"):
            self.assertIn(part, said)
        self.assertEqual(len(linkplan.check(medium, "متن بی‌قالب")), 1)


class Flow(unittest.TestCase):
    def make(self, *media, **more):
        made = reportage.create(SLUG, targets=[{"url": SHOES, "words": ["کفش کوهنوردی"]}, {"url": TENTS, "words": ["چادر کوهنوردی"]}, {"url": "", "words": ["کمپینگ"]}], brand="کوه‌سرا", **{"types": ALL, **more})["id"]
        self.addCleanup(reportage.remove, SLUG, made)
        for host, follow in media:
            reportage.choose(SLUG, made, {"host": host, "follow": follow, "max_word": 900})
        return made

    def shown(self, made):
        return next(i for i in reportage.view(SLUG)["items"] if i["id"] == made)

    def medium(self, made, host):
        return next(m for m in self.shown(made)["media"] if m["host"] == host)

    def test_two_pages_in_one_reportage(self):
        entry = reportage.item(SLUG, self.make())
        self.assertEqual([t["url"] for t in entry["targets"]], [SHOES, TENTS])
        self.assertIn("کمپینگ", entry["related"])  # کلمهٔ بی‌صفحه فقط در پیدا کردن رسانه به کار می‌آید
        self.assertEqual(reportage._words(entry)[:2], ["کفش کوهنوردی", "چادر کوهنوردی"])
        refused(self, "دست‌کم برای یک کلمه", reportage.create, SLUG, "", "", [{"url": "", "words": ["کفش"]}])
        refused(self, "از سایت همین پروژه نیست", reportage.create, SLUG, "", "", [{"url": "https://other.com/", "words": ["کفش"]}])
        refused(self, "نوع لینک", reportage.create, SLUG, "", "", [{"url": SHOES, "words": ["کفش"]}], [])

    def test_anchors_fit_types_and_link_room(self):
        made = self.make(("a.com", 3), ("b.com", 2), ("none.com", 0))
        reportage.suggest_anchors(SLUG, made)
        a, b, none = ([(x["type"], x["url"]) for x in self.medium(made, h)["anchors"]] for h in ("a.com", "b.com", "none.com"))
        self.assertEqual([u for _, u in a], [SHOES, TENTS, "https://example.com/", ""])  # دو صفحه، لینک منشن، برند منشن
        self.assertEqual(len([u for _, u in b if u]), 2)
        self.assertEqual(none, [("brand", "")])
        self.assertEqual([m["warnings"] for m in self.shown(made)["media"]], [[], [], []])
        exact = [x["text"] for m in self.shown(made)["media"] for x in m["anchors"] if x["type"] == "exact"]
        self.assertEqual(len(exact), len(set(exact)))
        same = [{"type": "exact", "text": "کفش", "url": SHOES}] * 3
        reportage.set_anchors(SLUG, made, "a.com", [*same, *same][:4])
        self.assertEqual(len(self.medium(made, "a.com")["warnings"]), 3)
        reportage.suggest_anchors(SLUG, made)
        self.assertEqual(len(self.medium(made, "a.com")["anchors"]), 4)  # انتخاب کاربر دست نمی‌خورد
        refused(self, "از سایت همین پروژه نیست", reportage.set_anchors, SLUG, made, "a.com", [{"type": "exact", "text": "x", "url": "https://other.com/"}])

    def test_only_brand_mention_needs_no_link(self):
        made = self.make(("a.com", 3), types=["brand"])
        reportage.suggest_anchors(SLUG, made)
        self.assertEqual(self.medium(made, "a.com")["anchors"], [{"type": "brand", "text": "کوه‌سرا", "url": ""}])

    def test_every_step_waits_for_the_one_before(self):
        made = self.make(("a.com", 3), ("b.com", 2))
        pack = lambda book, host="": pc.build_pack(SLUG, {"playbook": book, "reportage": made, "medium": host})["markdown"]
        refused(self, "اول انکرتکست", pack, "reportage-topics")
        reportage.suggest_anchors(SLUG, made)
        self.assertIn("| `b.com` |", pack("reportage-topics"))
        refused(self, "انکرتکست و عنوان", pack, "reportage-brief", "a.com")
        refused(self, "کدام رسانه", pack, "reportage-brief")
        ideas = "| domain | title | angle |\n|---|---|---|\n| `a.com` | عنوان یک | زاویهٔ یک |\n| [b.com](https://b.com) | عنوان دو | x |\n| z.com | بیگانه | x |"
        self.assertEqual(reportage.import_ideas(SLUG, made, ideas)["added"], 2)
        self.assertEqual(self.medium(made, "a.com")["step"], "title")  # پیشنهاد مدل خودش انتخاب نمی‌شود
        reportage.set_title(SLUG, made, "a.com", "عنوان یک")
        self.assertIn("زاویهٔ یک", pack("reportage-brief", "a.com"))
        refused(self, "بعد از تأیید بریف", pack, "reportage-article", "a.com")
        name = tasks.subject(SLUG, {"playbook": "reportage-brief", "reportage": made, "medium": "a.com"})
        first = answers.add(SLUG, "reportage-brief", name, "بریف قدیمی")["id"]
        self.addCleanup(lambda: [answers.remove(SLUG, a["id"]) for a in answers.load(SLUG)])
        second = answers.add(SLUG, "reportage-brief", name, "بریف نهایی")["id"]
        refused(self, "نسخهٔ تازه‌تری", reportage.approve, SLUG, made, "a.com", first)
        self.assertEqual(self.medium(made, "a.com")["step"], "approve")
        self.assertEqual(self.medium(made, "b.com")["brief"], "")
        reportage.approve(SLUG, made, "a.com", second)
        self.assertEqual(self.medium(made, "a.com")["step"], "text")
        self.assertIn("بریف نهایی", pack("reportage-article", "a.com"))
        reportage.set_title(SLUG, made, "a.com", "عنوان دیگر")  # تأیید مال همان عنوان و انکرها بود
        refused(self, "بعد از تأیید بریف", pack, "reportage-article", "a.com")
        reportage.approve(SLUG, made, "a.com", second)
        answers.add(SLUG, "reportage-article", tasks.subject(SLUG, {"playbook": "reportage-article", "reportage": made, "medium": "a.com"}), "## متن رپورتاژ\nمتن\n## پیوست")
        done = self.medium(made, "a.com")
        self.assertEqual((done["step"], done["written"]), ("publish", True))
        self.assertTrue(done["problems"])
        reportage.setup(SLUG, made, [{"url": TENTS, "words": ["چادر"]}], ["naked"], "", "")
        self.assertTrue(self.medium(made, "a.com")["written"])  # ویرایش کلمه‌ها جواب‌ها را گم نمی‌کند

    def test_media_rules_reach_the_writer(self):
        made = self.make()
        plan = {"plan_id": 7, "url": "https://www.a.com", "text_rules": "<p>حداقل ۵۰۰ کلمه</p>", "link_rules": "فقط یک لینک &amp; نوفالو", "thematic_categories": ["صنایع"]}
        with mock.patch.object(mcp_client, "configured", return_value=True), mock.patch.object(mcp_client, "call", return_value={"items": [plan]}):
            reportage.choose(SLUG, made, {"host": "a.com", "plan_id": 7})
        with mock.patch.object(mcp_client, "configured", return_value=True), mock.patch.object(mcp_client, "call", side_effect=mcp_client.McpError("x")):
            reportage.choose(SLUG, made, {"host": "b.com", "plan_id": 8})
        self.assertEqual(self.medium(made, "a.com")["topics"], ["صنایع"])
        reportage.set_rules(SLUG, "a.com", "نام رقیب نیاید")
        self.addCleanup(reportage.set_rules, SLUG, "a.com", "")
        reportage.set_policy(SLUG, "فقط رسانهٔ صنعتی")
        self.addCleanup(reportage.set_policy, SLUG, linkplan.POLICY)
        reportage.suggest_anchors(SLUG, made)
        reportage.set_title(SLUG, made, "a.com", "عنوان")
        text = pc.build_pack(SLUG, {"playbook": "reportage-brief", "reportage": made, "medium": "a.com"})["markdown"]
        for part in ("حداقل ۵۰۰ کلمه", "فقط یک لینک & نوفالو", "نام رقیب نیاید", "فقط رسانهٔ صنعتی"):
            self.assertIn(part, text)
        self.assertNotIn("<p>", text)
        self.assertNotIn("b.com", text)
        self.assertEqual(mcp_client.parse_result({"structuredContent": {"result": [plan]}})["items"], [plan])

    def test_search_by_topic_tells_which_topics_match(self):
        made = self.make()
        media, asked = {1: ["a.com", "b.com"], 2: ["b.com"]}, []

        def fake(tool, args, server):
            asked.append(args)
            hosts = media.get(args.get("thematic_category_ids", [0])[0], []) if "min_follow_back_link" not in args else []
            return {"total_matches": len(hosts), "plans": [{"plan_id": 1, "website": h, "url": f"https://{h}", "price": 5, "organic_traffic": 5000} for h in hosts]}
        topics = [{"id": 1, "title": "صنایع"}, {"id": 2, "title": "ساختمان"}]
        with mock.patch.object(mcp_client, "call", fake):
            rows = reportage.search(SLUG, made, {"topics": topics})["rows"]
            empty = reportage.search(SLUG, made, {"topics": topics[:1], "min_follow": 2})
        self.assertEqual([(r["host"], r["topics"]) for r in rows], [("b.com", ["صنایع", "ساختمان"]), ("a.com", ["صنایع"])])
        self.assertEqual([x["key"] for x in empty["loosen"]], ["min_follow"])
        self.assertEqual(reportage.item(SLUG, made)["topics"], topics[:1])

    def test_old_reportages_keep_their_answers(self):
        path = ws.project_dir(SLUG) / "reportage.json"
        old = {"id": "0ld", "url": SHOES, "keyword": "کفش", "related": [], "budget": None, "created": "2026-01-01", "media": [{"host": "a.com", "name": "a", "plan_id": None, "plan": "", "reason": "", "categories": [], "sources": [], "ranks": [], "flags": [], "published": "", **dict.fromkeys(reportage.NUMBERS)}]}
        path.write_text(json.dumps({"items": [old], "signal": {"کفش": {"at": "2099-01-01T00:00:00+00:00", "words": ["کفش"], "hidden": 0, "remaining": 1, "rows": [{**old["media"][0], "sources": ["seosignal"]}]}}}), "utf-8")
        self.addCleanup(path.unlink)
        kept = [answers.add(SLUG, "reportage-brief", f"{SHOES} | کفش", "بریف همه")["id"], answers.add(SLUG, "reportage-article", f"{SHOES} | کفش | a.com", "متن")["id"]]
        self.addCleanup(lambda: [answers.remove(SLUG, i) for i in kept])
        m = self.shown("0ld")["media"][0]
        self.assertEqual((m["step"], m["brief"], m["topics"]), ("publish", kept[0], []))
        self.assertEqual([r["host"] for r in reportage.topical(SLUG, "0ld")["rows"]], ["a.com"])
        self.assertIn("بریف همه", pc.build_pack(SLUG, {"playbook": "reportage-article", "reportage": "0ld"})["markdown"])

    def test_connector_offers_only_the_open_step(self):
        made, user = self.make(("a.com", 3), ("b.com", 2)), {"role": "admin", "projects": [], "app": "Claude"}
        with mock.patch.object(agent.users, "can", return_value=True):
            reportage.suggest_anchors(SLUG, made)
            status = next(r for r in json.loads(agent._status(user, {"project": SLUG}))["reportages"] if r["reportage"] == made)
            self.assertEqual(status["media"][0], {"medium": "a.com", "next": "reportage-topics"})
            args = {"project": SLUG, "task": "reportage-topics", "reportage": made, "text": "| domain | title | angle |\n|---|---|---|\n| a.com | ت | ز |"}
            self.assertIn("1 titles", agent._save(user, args))
            self.assertEqual(answers.news(SLUG)["reportage"], made)
            answers.remove(SLUG, answers.load(SLUG)[0]["id"])
            refused(self, "بعد از تأیید بریف|تأیید", agent._task, user, {"project": SLUG, "task": "reportage-article", "reportage": made, "medium": "a.com"})


if __name__ == "__main__":
    unittest.main()
