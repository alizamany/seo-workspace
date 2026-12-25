"""پیشنهاد کلمه از توضیح کسب‌وکار، دسته‌های کیورد مپ، Excel آن و پروژهٔ بدون دامنه."""
import io
import shutil
import unittest
import zipfile

import test_workspace as base
import agent
import answers
import atlas
import audit
import ideas
import intake
import keywords as kw
import pack_context as pc
import server
import workspace as ws

ABOUT = "در شیراز لوازم کوهنوردی می‌فروشیم و کفش کوه تعمیر می‌کنیم."
TABLE = """کسب‌وکار را فهمیدم.

| keyword | topic | intent |
|---|---|---|
| خرید کفش کوه | کفش | تراکنشی |
| **کفش کوه مردانه** | کفش | تجاری |
| خرید کفش كوه | کفش | تراکنشی |
| کوله کوهنوردی | کوله | تجاری |
| کوله را چطور ببندیم | کوله | اطلاعاتی |
"""


class Case(unittest.TestCase):
    settings = {"slug": "shop", "name": "فروشگاه", "site_url": "https://shop.example/", "language": "fa", "mode": "new", "gsc": "no"}

    def setUp(self):
        shutil.rmtree(base.TMP / "projects/shop", ignore_errors=True)
        ws.create_project(self.settings)
        self.addCleanup(shutil.rmtree, base.TMP / "projects/shop", True)


class Ideas(Case):
    def test_description_is_kept_and_reaches_the_model(self):
        with self.assertRaises(ws.WorkspaceError):
            ideas.describe("shop", "کفش", "")
        ideas.describe("shop", ABOUT, "کفش کوه\nکولهٔ کوه")
        found = ideas.view("shop", {})
        self.assertEqual((found["about"], found["products"]), (ABOUT, ["کفش کوه", "کولهٔ کوه"]))
        ideas.describe("shop", "", "کفش کوه")  # متن خالی توضیح قبلی را پاک نمی‌کند
        self.assertEqual((ideas.view("shop", {})["about"], ideas.view("shop", {})["products"]), (ABOUT, ["کفش کوه"]))
        text = pc.build_pack("shop", {"playbook": "seed-ideas"})["markdown"]
        self.assertIn(ABOUT, text)
        self.assertIn("keyword | topic | intent", text)
        self.assertNotIn("{{", text)

    def test_user_picks_and_nothing_enters_alone(self):
        answers.add("shop", "seed-ideas", "", TABLE)
        rows = ideas.view("shop", {})["rows"]
        self.assertEqual([r["keyword"] for r in rows], ["خرید کفش کوه", "کفش کوه مردانه", "کوله کوهنوردی", "کوله را چطور ببندیم"])
        self.assertEqual(kw.view("shop")["count"], 0)
        self.assertFalse(next(s for s in intake.workflow("shop")["steps"] if s["id"] == "seeds")["done"])
        ideas.add("shop", [r for r in rows if r["topic"] == "کفش"])
        data = kw.view("shop")
        self.assertEqual({k["keyword"] for c in data["clusters"] for k in c["keywords"]}, {"خرید کفش کوه", "کفش کوه مردانه"})
        self.assertEqual({c["group"] for c in data["clusters"]}, {"کفش"})
        have = {k["key"] for c in data["clusters"] for k in c["keywords"]}
        self.assertEqual([r["added"] for r in ideas.view("shop", have)["rows"]], [True, True, False, False])
        self.assertTrue(next(s for s in intake.workflow("shop")["steps"] if s["id"] == "seeds")["done"])

    def test_latest_answer_with_a_table_counts(self):
        answers.add("shop", "seed-ideas", "", TABLE)
        answers.add("shop", "seed-ideas", "", "یک پرسش دارم: به کدام شهرها می‌فرستید؟")
        self.assertEqual(len(ideas.view("shop", {})["rows"]), 4)
        self.assertEqual(ideas.rows("متن بدون جدول"), [])

    def test_connector_leaves_the_choice_to_the_user(self):
        user = {"username": "ali", "role": "admin", "projects": ["*"], "app": "Claude"}
        said = agent.CALLS["save_answer"](user, {"project": "shop", "task": "seed-ideas", "text": TABLE})
        self.assertIn("4 keywords", str(said))
        self.assertEqual(kw.view("shop")["count"], 0)


class Atlas(Case):
    def setUp(self):
        super().setUp()
        ideas.add("shop", ideas.rows(TABLE))

    def by_name(self):
        data = kw.view("shop")
        return data, {g["name"]: g for g in atlas.view("shop", data)["groups"]}

    def test_state_follows_the_work(self):
        data, groups = self.by_name()
        self.assertEqual({n: g["state"] for n, g in groups.items()}, {"کفش": "idle", "کوله": "idle"})
        self.assertEqual(sum(len(g["clusters"]) for g in groups.values()), len(data["clusters"]))
        shoe = groups["کفش"]["clusters"][0]
        kw.edit_cluster("shop", shoe, {"status": base.clusters.STATUSES[1]})
        groups = self.by_name()[1]
        self.assertEqual((groups["کفش"]["state"], groups["کفش"]["stages"]["approved"], groups["کوله"]["state"]), ("working", 1, "idle"))
        for cid in groups["کفش"]["clusters"]:
            kw.edit_cluster("shop", cid, {"status": base.clusters.STATUSES[3]})
        self.assertEqual(self.by_name()[1]["کفش"]["state"], "done")

    def test_user_category_wins_and_can_be_undone(self):
        cid = self.by_name()[1]["کوله"]["clusters"][0]
        self.assertEqual(kw.categorise("shop", [cid, "بی‌ربط"], " سفر "), {"moved": 1})
        self.assertIn(cid, self.by_name()[1]["سفر"]["clusters"])
        kw.categorise("shop", [cid], "")
        self.assertNotIn("سفر", self.by_name()[1])

    def test_model_review_sorts_clusters_into_categories(self):
        names = [c["name"] for c in kw.view("shop")["clusters"]]
        table = "| cluster | topic |\n|---|---|\n" + "\n".join(f"| {n} | تجهیزات |" for n in names) + "\n| خوشهٔ ناشناس | چیز دیگر |"
        done = kw.import_text("shop", table)
        self.assertEqual((done["sorted"], done["added"]), (len(names), 0))
        self.assertEqual(list(self.by_name()[1]), ["تجهیزات"])

    def test_excel_opens_with_every_page_and_word(self):
        data = kw.view("shop")
        with zipfile.ZipFile(io.BytesIO(atlas.excel("shop"))) as book:
            names = book.read("xl/workbook.xml").decode()
            rows = [book.read(f"xl/worksheets/sheet{n}.xml").decode().count("<row ") - 1 for n in (1, 2, 3)]
        for title in ("دسته‌ها", "کیورد مپ", "کلمات"):
            self.assertIn(title, names)
        self.assertEqual(rows, [2, len(data["clusters"]), data["count"]])
        head = atlas.sheets("shop")[1]["head"]
        self.assertNotIn("نمایش ۹۰ روز", head)  # بدون سرچ کنسول ستون خالی نمی‌آید
        self.assertTrue(all(len(r) == len(s["head"]) for s in atlas.sheets("shop") for r in s["rows"]))

    def test_empty_map_says_what_to_do(self):
        shutil.rmtree(base.TMP / "projects/shop")
        ws.create_project(self.settings)
        with self.assertRaises(ws.WorkspaceError):
            atlas.excel("shop")

    def test_client_role_cannot_open_the_map(self):
        roles = {handler.__name__: role for _, _, handler, role, _ in server.ROUTES}
        self.assertEqual(roles["map_excel"], "editor")


class NoDomain(unittest.TestCase):
    def make(self, **data):
        project = ws.create_project({"name": "کافه", "language": "fa", "mode": "new", "gsc": "no", **data})
        self.addCleanup(shutil.rmtree, base.TMP / "projects" / project["slug"], True)
        return project

    def test_project_starts_without_a_domain(self):
        project = self.make(no_domain=True)
        slug = project["slug"]
        self.assertTrue(ws.load_project(slug)["no_domain"])
        text = pc.build_pack(slug, {"playbook": "seed-ideas"})["markdown"]
        self.assertIn(ws.NO_DOMAIN, text)
        self.assertNotIn(".example", text)
        with self.assertRaisesRegex(ws.WorkspaceError, "دامنه ندارد"):
            audit.start(slug, 500)
        ws.update_project(slug, {**ws.load_project(slug), "site_url": "https://cafe.example/", "no_domain": False})
        self.assertFalse(ws.load_project(slug).get("no_domain"))
        self.assertIn("cafe.example", ws.read_doc(slug, "context.md"))
        self.assertNotIn(ws.NO_DOMAIN, ws.read_doc(slug, "context.md"))

    def test_missing_domain_is_still_an_error(self):
        with self.assertRaises(ws.WorkspaceError):
            self.make(site_url="")

    def test_folder_name_is_made_and_never_shared(self):
        one, two = self.make(site_url="https://www.my-cafe.example/"), self.make(site_url="https://my-cafe.example/")
        self.assertEqual((one["slug"], two["slug"]), ("my-cafe", "my-cafe-2"))


if __name__ == "__main__":
    unittest.main()
