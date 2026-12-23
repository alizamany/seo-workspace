"""پرسش‌های شروع پروژه و مرحله‌های هر مسیر. جواب‌ها در context.md نوشته می‌شوند تا در همهٔ بسته‌ها بیایند."""
from __future__ import annotations

import re

import clusters
import keywords as kw
import review
import workspace as ws

EMPTY = "[خالی]"
ESSENTIAL = {"business_model", "market", "products", "goal"}   # بدون این‌ها بریف حدسی می‌شود
NOTES = "یادداشت کارفرما"
START = "شروع پروژه"
# کلید: (پرسش، برچسب خط در context.md، مسیرها، نوع ورودی، راهنما)
QUESTIONS = {
    "business_model": ("مدل کسب‌وکار چیست؟", "مدل کسب‌وکار", "new optimize", "text", "فروشگاه آنلاین، خدمات محلی، تولیدکننده B2B، SaaS، رسانه"),
    "market": ("بازار هدف کجاست؟", "بازار و زبان", "new optimize", "text", "کشور و شهرها؛ مثلاً ایران، ارسال به همهٔ شهرها"),
    "products": ("محصولات یا خدمات اصلی به ترتیب اولویت فروش؟", "محصولات یا خدمات اصلی به ترتیب اولویت", "new optimize", "area", "هر سطر یک مورد"),
    "work_started": ("کار سئو از چه تاریخی شروع شد؟", "تاریخ شروع کار سئو", "optimize", "date", "برای مقایسهٔ امروز با پیش از شروع کار"),
    "work_done": ("تا امروز چه کارهایی انجام شده؟", "کارهای انجام‌شده تا امروز", "optimize", "area", "با تاریخ حدودی: تغییر عنوان، محتوای تازه، لینک‌سازی، تغییر قالب"),
    "problem_pages": ("کدام صفحه‌ها مشکل دارند؟", None, "optimize", "area", "هر سطر یک آدرس. توضیح مشکل را بعد از | بنویسید:  /shop/x/ | افت کلیک از مهر"),
    "money_pages": ("صفحه‌های پولساز کدام‌اند؟", "صفحات پولساز", "optimize", "area", "هر سطر یک آدرس"),
    "seeds": ("مشتری‌ها محصول شما را با چه نام‌هایی جست‌وجو می‌کنند؟", "عبارت‌های بذر", "new", "area", "هر سطر یک عبارت؛ همان واژه‌هایی که مشتری پشت تلفن می‌گوید"),
    "competitors": ("رقبای اصلی کدام‌اند؟", "رقبا", "new optimize", "area", "هر سطر یک دامنه؛ مثلاً example.com"),
    "goal": ("هدف سئو چیست و با چه عددی سنجیده می‌شود؟", "هدف سئو و KPI", "new optimize", "text", "فروش، سرنخ، تماس، بازدید"),
    "audience": ("مخاطب کیست و چه کسی تصمیم خرید می‌گیرد؟", "مخاطب و تصمیم‌گیر", "new optimize", "text", ""),
    "advantages": ("مزیت‌هایی که می‌شود ثابت کرد؟", "مزیت‌های تأییدشده", "new optimize", "text", "گارانتی، مجوز، سابقه، قیمت عمده"),
    "platform": ("سایت با چه سیستمی ساخته شده یا می‌شود؟", "پلتفرم و افزونهٔ سئو", "new optimize", "text", "وردپرس و ووکامرس، شاپیفای، اختصاصی"),
    "site_state": ("سایت الان در چه وضعیتی است؟", "وضعیت سایت", "new", "text", "هنوز ساخته نشده، در حال طراحی، تازه راه افتاده"),
    "off_limits": ("چه چیزی نباید هدف گرفته یا تغییر داده شود؟", "خارج از محدوده", "new optimize", "text", "محصول حذف‌شده، شهر بدون خدمت، صفحهٔ کمپین"),
    "client_notes": ("هر اطلاعاتی که کارفرما داده را اینجا بگذارید", NOTES, "new", "long", "متن معرفی، فهرست محصول و قیمت، کاتالوگ، یادداشت جلسه"),
}


def questions() -> list[dict]:
    return [{"key": k, "title": q[0], "modes": q[2].split(), "type": q[3], "help": q[4]} for k, q in QUESTIONS.items()]


def _line(label: str) -> re.Pattern:
    return re.compile(rf"^- {re.escape(label)}:.*$", re.M)


def open_questions(slug: str) -> list[str]:
    """پرسش‌هایی که جوابشان هنوز در context.md نیست."""
    text, out = ws.read_doc(slug, "context.md"), []
    for key, (_, label, *_rest) in QUESTIONS.items():
        if key == "problem_pages":
            answered = bool(review.load(slug)["pages"])
        elif key == "work_started" and ws.load_project(slug)["work_started"]:
            answered = True
        elif key == "client_notes":
            answered = f"## {NOTES}" in text
        else:
            found = _line(label).search(text)
            answered = bool(found) and EMPTY not in found[0]
        if not answered:
            out.append(key)
    return out


def answer(slug: str, answers: dict) -> dict:
    """جواب‌ها را فقط جای خط‌های خالی می‌نویسد؛ چیزی که قبلاً نوشته شده عوض نمی‌شود."""
    text, still_open, extra = ws.read_doc(slug, "context.md"), open_questions(slug), []
    given = {k: str(v).strip()[:20000] for k, v in answers.items() if k in still_open and str(v or "").strip()}
    settings = {}
    if "work_started" in given:
        settings["work_started"] = given["work_started"]
    for key in ("seeds", "competitors"):
        if key in given:
            settings[key] = _items(given[key])
    if settings:
        ws.update_project(slug, settings)
    for key, value in given.items():
        label = QUESTIONS[key][1]
        if key in ("problem_pages", "client_notes"):
            continue
        flat = "، ".join(_items(value)) if QUESTIONS[key][3] == "area" else re.sub(r"\s+", " ", value)
        found = _line(label).search(text)
        if found:
            text = text[:found.start()] + found[0].replace(EMPTY, flat, 1) + text[found.end():]
        else:
            extra.append(f"- {label}: {flat}")
    if extra:
        heading = f"## {START}\n"
        if heading in text:
            text = text.replace(heading, heading + "\n" + "\n".join(extra), 1)
        else:
            text = text.rstrip() + f"\n\n{heading}\n" + "\n".join(extra) + "\n"
    if "client_notes" in given:
        notes = re.sub(r"^(#+) ", r"##\1 ", given["client_notes"], flags=re.M)
        text = text.rstrip() + f"\n\n## {NOTES}\n\n{notes}\n"
    ws.write_doc(slug, "context.md", text)
    result = review.add(slug, given["problem_pages"]) if "problem_pages" in given else {"added": 0, "skipped": []}
    return {"answered": len(given), "skipped_pages": result["skipped"]}


def _items(text: str) -> list[str]:
    return [i for i in (re.sub(r"^\s*([-*•]|\d+[.)])\s+", "", line).strip() for line in text.splitlines()) if i][:100]


# ---------- مرحله‌ها ----------

def workflow(slug: str) -> dict:
    """مرحله‌های مسیر پروژه، از روی چیزی که واقعاً ذخیره شده است."""
    store, project = kw.load(slug), ws.load_project(slug)
    items = [c for c in clusters.build(project, store)["clusters"] if c["bucket"] != "brand"]
    pending = [k for k in open_questions(slug) if (project["mode"] or "optimize") in QUESTIONS[k][2]]
    snaps, total = ws.list_snapshots(slug), len(store["keywords"])
    volumes = sum(k["volume"] is not None for k in store["keywords"].values())
    approved = sum(c["status"] != clusters.STATUSES[0] for c in items)
    briefs = sum(bool(c["brief_at"]) for c in items)
    pages = review.load(slug)["pages"]
    reviewed = sum(bool(p.get("data")) for p in pages)

    def step(sid, title, why, tab, done, state, playbook=""):
        return {"id": sid, "title": title, "why": why, "tab": tab, "done": bool(done), "state": state, "playbook": playbook}

    def packed(book):
        return any(ws.EXPORTS.glob(f"{slug}-{book}-[0-9]*.md"))
    context = step("context", "پرسش‌های شروع", "جواب‌ها در همهٔ بریف‌ها و گزارش‌ها استفاده می‌شوند", "intake", not ESSENTIAL & set(pending), f"{len(pending)} پرسش بی‌جواب" if pending else "کامل")
    keyword_map = step("map", "خوشه‌بندی و کیورد مپ", "هر نیت فقط یک صفحهٔ هدف", "map", items and approved == len(items),
                       f"{approved} از {len(items)} خوشه تأیید شده" if items else "پس از افزودن کلمات ساخته می‌شود")
    brief = step("brief", "بریف صفحه‌ها", "بریف دسته‌بندی یا بلاگ از روی هر خوشه", "map", items and briefs == len(items),
                 f"{briefs} از {len(items)} بریف ساخته شده" if items else "پس از کیورد مپ")
    counted = f"{total} عبارت، {volumes} با حجم" if total else "بانک کلمات خالی است"
    if project["mode"] == "new":
        rivals = sum(h["kind"] == "competitor" for h in kw.history(slug))
        steps = [
            context,
            step("seeds", "پیدا کردن عبارت‌های بذر", "Claude یا Gemini از روی اطلاعات کارفرما فهرست اولیه می‌دهد", "pack", packed("seed-ideas") or total, "انجام شده" if packed("seed-ideas") or total else "بستهٔ آماده بسازید", "seed-ideas"),
            step("keywords", "تحقیق کلمات کلیدی", "حجم، عبارت‌های مرتبط و پرسش‌ها برای هر بذر", "keywords", total, counted),
            step("rivals", "کلمات رقبا", "رقبا برای چه عبارت‌هایی دیده می‌شوند", "keywords", rivals, f"{rivals} رقیب بررسی شده" if rivals else "هنوز رقیبی بررسی نشده"),
            keyword_map,
            step("structure", "ساختار سایت", "دسته‌ها، آدرس‌ها، منو و ترتیب ساخت صفحه‌ها", "pack", packed("site-structure"), "بسته ساخته شده" if packed("site-structure") else "پس از کیورد مپ", "site-structure"),
            brief,
            step("gsc", "اتصال سرچ کنسول", "بعد از راه‌اندازی سایت؛ در تنظیمات پروژه روشن کنید", "docs", project["gsc"], "وصل است" if project["gsc"] else "بعد از راه‌اندازی"),
        ]
    else:
        steps = [
            context,
            step("gsc", "وضعیت کل سایت در سرچ کنسول", "مقایسهٔ دوره‌ای، افت‌ها و فرصت‌ها", "data" if project["gsc"] else "docs", snaps, f"{len(snaps)} اسنپ‌شات" if snaps else "هنوز داده‌ای نیست"),
            step("review", "بررسی صفحه‌های مشکل‌دار", "روند، عبارت‌ها و وضعیت ایندکس هر صفحه", "review", pages and reviewed == len(pages),
                 f"{reviewed} از {len(pages)} صفحه بررسی شده" if pages else "صفحه‌ای انتخاب نشده"),
            step("pages", "فهرست صفحه‌های سایت", "تا برای صفحه‌ای که هست، صفحهٔ تکراری پیشنهاد نشود", "map", store["pages"], f"{len(store['pages'])} صفحه" if store["pages"] else "هنوز خوانده نشده"),
            step("keywords", "کلمات کلیدی", "کوئری‌های خود سایت، عبارت‌های مرتبط و کلمات رقیب", "keywords", total, counted),
            keyword_map, brief,
        ]
    return {"mode": project["mode"], "steps": steps, "plan": "site-structure" if project["mode"] == "new" else "content-plan"}
