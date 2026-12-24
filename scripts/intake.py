"""پرسش‌های شروع پروژه و مرحله‌های هر مسیر. جواب‌ها در context.md نوشته می‌شوند تا در همهٔ بسته‌ها بیایند."""
from __future__ import annotations

import json
import re

import answers
import clusters
import keywords as kw
import review
import structure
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

def passed(slug: str) -> list[str]:
    """مرحله‌هایی که کاربر خودش از آن‌ها گذشته است، چه کامل و چه نیمه‌کاره."""
    path = ws.project_dir(slug) / "flow.json"
    return json.loads(path.read_text("utf-8"))["passed"] if path.exists() else []


def pass_step(slug: str, step: str) -> dict:
    flow = workflow(slug)
    if step not in [s["id"] for s in flow["steps"]]:
        raise ws.WorkspaceError("این مرحله در مسیر پروژه نیست.")
    ws.write_text(ws.project_dir(slug) / "flow.json", json.dumps({"passed": sorted({*passed(slug), step})}) + "\n")
    return workflow(slug)


def briefs(slug: str) -> list[dict]:
    """خوشه‌هایی که بریف می‌خواهند، به ترتیب کار: تأییدشده‌ها، موج ساخت، بعد بیشترین کلیک در دسترس. صفحه‌ای که اقدامی لازم ندارد نمی‌آید.

    planned: در برنامهٔ همین دوره هست؛ بقیه در فهرست انتظارند.
    """
    import focus
    project = ws.load_project(slug)
    found = kw.build(project, kw.load(slug))["clusters"]
    items = _pages(found)
    waves = structure.status(slug, project, items)["waves"]
    out = [{**{k: c[k] for k in ("id", "name", "section", "work_type", "target_url", "target_label", "url_status", "volume", "priority", "status", "brief_at")},
            "ready": bool(c["brief_at"]) or c["status"] in clusters.STATUSES[2:], "wave": waves.get(c["id"])} for c in items]
    return focus.mark(slug, project, [b for b in out if b["ready"] or b["work_type"] != "بدون اقدام"], found)


def _pages(found: list[dict]) -> list[dict]:
    """خوشه‌هایی که صفحه می‌گیرند."""
    return [c for c in found if c["bucket"] != "brand" and not c["skip"]]


_WP = "سایت را وصل کنید، پیش‌نمایش را ببینید و صفحه‌ها را انتخاب کنید؛ با تأیید شما دسته‌ها و برگه‌ها ساخته می‌شوند."
SITE_HOW = {"woocommerce": _WP, "wordpress": _WP, "custom": "فهرست صفحه‌ها را به برنامه‌نویس یا مدل بدهید؛ بعد ابزار آدرس‌ها را در سایت باز می‌کند و می‌گوید کدام درست ساخته شده است.",
            "none": "فهرست صفحه‌ها را همین حالا به طراح بدهید و بقیهٔ کار را جلو ببرید؛ سایت که بالا آمد اینجا بررسی یا وصلش کنید."}


def _site_state(built: dict) -> str:
    left = built["total"] - built["made"]
    if built["done"]:
        return f"موج‌های اول در سایت هست؛ {left} صفحه برای موج‌های بعد مانده" if left and built["made"] else "ساختار در سایت اجرا شده"
    if built["made"] or built["connected"] or built["checked"]:
        return f"{built['made']} از {built['total']} صفحه در سایت هست"
    return {"": "هنوز معلوم نیست سایت با چه ساخته می‌شود", "none": "سایت هنوز بالا نیامده است", "custom": "سایت هنوز بررسی نشده است"}.get(built["platform"], "سایت هنوز وصل نیست")


def workflow(slug: str) -> dict:
    """مرحله‌های مسیر پروژه، از روی چیزی که واقعاً ذخیره شده است."""
    import audit
    import content  # content خودش از briefs همین فایل استفاده می‌کند
    import followup
    import rollout
    store, project = kw.load(slug), ws.load_project(slug)
    items = _pages(kw.build(project, store)["clusters"])
    site = structure.status(slug, project, items)
    pending = [k for k in open_questions(slug) if (project["mode"] or "optimize") in QUESTIONS[k][2]]
    snaps, total = ws.list_snapshots(slug), len(store["keywords"])
    volumes = sum(k["volume"] is not None for k in store["keywords"].values())
    # خوشه‌ای که صفحهٔ دیگری پوششش می‌دهد تصمیم جدا نمی‌خواهد
    decide = [c for c in items if not c["under"] or c["status"] != clusters.STATUSES[0]]
    approved = sum(c["status"] != clusters.STATUSES[0] for c in decide)
    rows = briefs(slug)
    wanted = [b for b in rows if b["planned"]]
    ready, waiting = sum(b["ready"] for b in wanted), len(rows) - len(wanted)
    pages = review.load(slug)["pages"]
    reviewed = sum(bool(p.get("data")) for p in pages)
    looked = kw.history(slug)
    rivals = sum(h["kind"] == "competitor" for h in looked)
    searches = len(looked) - rivals
    left = passed(slug)
    answered = {a["playbook"] for a in answers.load(slug)}

    def step(sid, short, title, how, tab, done, started, state, playbook="", needs=""):
        """how: کاری که در همین مرحله باید کرد. needs: مرحله‌ای که بدون آن این یکی خالی است."""
        return {"id": sid, "short": short, "title": title, "how": how, "tab": tab, "playbook": playbook, "needs": needs,
                "done": bool(done), "started": bool(started), "passed": sid in left and not done, "state": state}

    def made(book):
        return book in answered or any(ws.EXPORTS.glob(f"{slug}-{book}-[0-9]*.md"))
    words = "" if items else "keywords"
    counted = f"{total} عبارت در بانک، {volumes} با حجم" if total else "بانک کلمات خالی است"
    context = step("context", "پرسش‌ها", "پرسش‌های شروع", "به پرسش‌های بی‌جواب پاسخ دهید؛ جواب‌ها در همهٔ بریف‌ها و گزارش‌ها استفاده می‌شوند.", "intake",
                   not ESSENTIAL & set(pending), len(pending) < len(QUESTIONS), f"{len(pending)} پرسش بی‌جواب" if pending else "همهٔ پرسش‌ها جواب دارند")
    keyword_map = step("map", "کیورد مپ", "خوشه‌بندی و کیورد مپ", "هر خوشه یک صفحه می‌شود. عبارت‌هایی را که یک صفحه جوابشان را می‌دهد یکی کنید، بی‌ربط‌ها را حذف کنید و بعد تأیید کنید.", "map",
                       items and approved == len(decide), approved, f"{approved} از {len(decide)} خوشه تأیید شده" if items else "بانک کلمات هنوز خالی است", needs=words)
    brief = step("brief", "تقویم و بریف", "تقویم محتوا و بریف‌ها", "صفحه‌های فروش و بلاگ دو تقویم جدا دارند. تاریخ‌ها را تنظیم کنید و بریف‌ها را به همان ترتیب بسازید.", "briefs",
                 wanted and ready == len(wanted), ready, f"{ready} از {len(wanted)} بریف ساخته شده" + (f"، {waiting} صفحه در فهرست انتظار" if waiting else "") if items else "بانک کلمات هنوز خالی است", needs=words)
    have = content.counts(slug)
    pages_total, live = sum(have.values()), have["live"]
    written = have["review"] + have["ready"] + have["draft"] + have["scheduled"]
    said = "، ".join(f"{have[k]} {t}" for k, t in (("review", "منتظر تأیید"), ("ready", "آمادهٔ سایت"), ("draft", "پیش‌نویس"), ("scheduled", "زمان‌بندی‌شده"), ("live", "منتشرشده")) if have[k])
    produce = step("content", "محتوا و انتشار", "تولید محتوا و انتشار", "برای هر بریف متن و تصویر بسازید، بخوانید و تأیید کنید؛ بعد با هم در سایت بگذارید.", "content",
                   pages_total and live == pages_total, written or live, "بانک کلمات هنوز خالی است" if not items else f"{pages_total} صفحه: {said}" if said else f"{have['text']} بریف آمادهٔ نوشتن است" if have["text"] else "هنوز متنی نوشته نشده", needs=words)
    watch, checked = followup.summary(slug), audit.headline(slug)
    follow = step("follow", "پیگیری", "پیگیری بعد از انتشار", "هر صفحهٔ منتشرشده تا رسیدن به نتیجه زیر نظر می‌ماند: ایندکس، نمایش و جایگاه. کار بعدی هر صفحه را انجام دهید.", "follow",
                  watch["pages"] and not watch["act"], watch["pages"], watch["text"])
    if project["mode"] == "new":
        built = rollout.progress(slug)
        steps = [
            context,
            step("seeds", "عبارت‌های بذر", "پیدا کردن عبارت‌های بذر", "مدل زبانی از روی اطلاعات کارفرما فهرست اولیهٔ کلمات را می‌سازد؛ جدولش را همین‌جا وارد کنید.", "pack",
                 total or made("seed-ideas"), total, f"{total} عبارت در بانک کلمات" if total else "جواب مدل ذخیره شده" if made("seed-ideas") else "هنوز عبارتی وارد نشده", "seed-ideas"),
            step("keywords", "تحقیق کلمه", "تحقیق کلمات کلیدی", "برای عبارت‌های بذر جست‌وجو کنید و عبارت‌های مناسب را به بانک اضافه کنید؛ برای بقیه حجم بگیرید.", "keywords",
                 total and (searches or volumes), total, counted + (f"، {searches} جست‌وجو" if searches else "")),
            step("rivals", "رقبا", "کلمات رقبا", "کلمات چند رقیب را ببینید و عبارت‌های مرتبطی را که در بانک ندارید اضافه کنید.", "keywords", rivals, rivals,
                 f"{rivals} رقیب بررسی شده" if rivals else "هنوز رقیبی بررسی نشده"),
            keyword_map,
            step("structure", "ساختار سایت", "ساختار سایت", "هر صفحه کجای سایت می‌نشیند، چه آدرسی دارد و در کدام موج ساخته می‌شود. درخت را مرتب و بعد تأیید کنید.", "structure",
                 items and site["done"], site["started"], "بانک کلمات هنوز خالی است" if not items else f"{site['missing']} خوشهٔ تازه هنوز در ساختار نیست" if site["approved"] and site["missing"]
                 else f"{site['pages']} صفحه، {site['first']} صفحه در موج اول" if site["done"] else f"{site['pages']} صفحه، هنوز تأیید نشده" if site["started"] else "هنوز ساخته نشده", needs=words),
            step("site", "ساخت در سایت", "پیاده‌سازی ساختار در سایت", SITE_HOW.get(built["platform"], "بگویید سایت با چه ساخته می‌شود؛ ادامهٔ کار با همان چیده می‌شود."), "site", built["done"], built["made"] or built["checked"],
                 "بانک کلمات هنوز خالی است" if not items else _site_state(built), needs=words),
            brief, produce,
            step("gsc", "سرچ کنسول", "راه‌اندازی و سرچ کنسول", "وقتی سایت بالا آمد، سرچ کنسول را وصل کنید تا داشبورد و پیگیری نتیجه‌ها فعال شود.", "launch", project["gsc"], False,
                 "وصل است" if project["gsc"] else "بعد از راه‌اندازی سایت"),
            follow,
        ]
    else:
        steps = [
            context,
            step("gsc", "سرچ کنسول", "وضعیت کل سایت در سرچ کنسول", "دادهٔ سرچ کنسول را بگیرید تا افت‌ها و فرصت‌های سایت معلوم شود.", "data" if project["gsc"] else "launch", snaps, False,
                 f"{len(snaps)} اسنپ‌شات" if snaps else "هنوز داده‌ای نیست"),
            step("audit", "ممیزی فنی", "ممیزی فنی سایت", "سایت مثل گوگل خوانده می‌شود تا مشکل‌هایی که جلوی ایندکس و رتبه را می‌گیرند پیدا شوند. اول بحرانی‌ها را رفع کنید.", "audit", checked["done"], checked["started"], checked["text"]),
            step("review", "صفحه‌ها", "بررسی صفحه‌های مشکل‌دار", "صفحه‌های مشکل‌دار را اضافه و بررسی کنید: روند، عبارت‌ها و وضعیت ایندکس.", "review", pages and reviewed == len(pages), reviewed,
                 f"{reviewed} از {len(pages)} صفحه بررسی شده" if pages else "صفحه‌ای انتخاب نشده"),
            step("pages", "فهرست صفحه‌ها", "فهرست صفحه‌های سایت", "آدرس صفحه‌های موجود را بگیرید تا برای صفحه‌ای که هست، صفحهٔ تکراری پیشنهاد نشود.", "map", store["pages"], False,
                 f"{len(store['pages'])} صفحه" if store["pages"] else "هنوز خوانده نشده"),
            step("keywords", "کلمات", "کلمات کلیدی", "کوئری‌های خود سایت را وارد کنید و عبارت‌های مرتبط و کلمات رقیب را اضافه کنید.", "keywords", total, total, counted),
            keyword_map, brief, produce, follow,
        ]
    return {"mode": project["mode"], "steps": steps, "plan": "site-structure" if project["mode"] == "new" else "content-plan",
            "next_briefs": [{k: b[k] for k in ("id", "name", "section")} for b in wanted if not b["ready"]][:2]}
