"""برنامهٔ لینک رپورتاژ: پیدا کردن صفحهٔ هر کلمه، موضوع رسانه، انکرتکست‌ها و کنترل متن نهایی.

این فایل چیزی ذخیره نمی‌کند و به سرویسی وصل نمی‌شود؛ ذخیره و رسانه‌ها در reportage.py است.
"""
from __future__ import annotations

import re
from collections import Counter
from urllib.parse import unquote, urlsplit

import clusters
import keywords as kw
import normalize as nz
import review
import workspace as ws

TYPES = {
    "exact": {"title": "اگزکت", "about": "لینک روی عین کلمهٔ هدف"},
    "brand_exact": {"title": "برند + اگزکت", "about": "لینک روی کلمهٔ هدف همراه نام برند"},
    "brand": {"title": "برند منشن", "about": "فقط نام برند در متن، بدون لینک"},
    "mention": {"title": "لینک منشن", "about": "نام برند همراه لینک، معمولاً به صفحهٔ اصلی"},
    "naked": {"title": "نیکد لینک", "about": "خود آدرس صفحه به‌عنوان انکر"},
    "longtail": {"title": "لانگ‌تیل", "about": "عبارت بلندی که صفحه در سرچ کنسول دارد"},
}
PAGED = ("exact", "brand_exact", "longtail", "naked")  # این نوع‌ها به صفحهٔ هدف لینک می‌دهند
MAX_WORDS = 12
DEFAULT_LINKS = 2         # وقتی سقف لینک رسانه معلوم نیست
LONGTAIL_WORDS = 3
LONGTAILS = 8
MAX_CANDIDATES = 6
MAX_THEMES = 4
POLICY = """- رسانه به موضوع صفحه‌های هدف نزدیک باشد و ترافیک گوگل واقعی داشته باشد.
- در هر متن، به هر صفحهٔ هدف حداکثر یک لینک بده.
- انکر اگزکت هر کلمه در کل رسانه‌های یک رپورتاژ فقط یک بار بیاید.
- وقتی متن به دو صفحه لینک می‌دهد، موضوعی انتخاب شود که هر دو را طبیعی پوشش بدهد."""

# واژهٔ حوزه به عنوان موضوع‌های تریبون؛ فقط پیشنهاد اول است و کاربر عوضش می‌کند
THEMES = (
    ("آهن فولاد پروفیل قوطی لوله داربست میلگرد تیرآهن نبشی ناودانی ورق استیل گالوانیزه مانیسمان ساندویچ سیمان گچ بتن آجر سقف مصالح stahl rohr eisen beton steel pipe rebar", ("عمران و ساختمان", "اجزای ساختمان", "صنایع", "لوازم و تجهیزات صنعتی")),
    ("فلز فلزات مس آلومینیوم سرب نیکل پلاتینیوم پلاتین طلا نقره گرانبها metall kupfer gold silber metal copper", ("صنایع", "اقتصادی", "بازرگانی", "بورس و بازارسرمایه")),
    ("دستگاه ماشین‌آلات جرثقیل لیفتراک کمپرسور ژنراتور پمپ شیرآلات فلنج جوش ابزار صنعتی maschine pumpe werkzeug machine pump tool", ("صنایع", "ماشین آلات", "لوازم و تجهیزات صنعتی")),
    ("کولر پکیج رادیاتور آسانسور تاسیسات تهویه بویلر موتورخانه heizung aufzug hvac", ("تجهیزات و تاسیسات ساختمان", "عمران و ساختمان")),
    ("کابینت کاشی سرامیک پارکت دکوراسیون مبل پرده کاغذدیواری نما möbel interior furniture", ("معماری و دکوراسیون داخلی", "خانه و آشپزخانه", "عمران و ساختمان")),
    ("آپارتمان ملک خانه‌ویلایی زمین اجاره رهن ویلا immobilien wohnung apartment realestate", ("خرید و اجاره ملک", "عمران و ساختمان", "اقتصادی")),
    ("دوربین مداربسته دزدگیر قفل ضدسرقت sicherheit", ("امنیت ساختمان", "تکنولوژی")),
    ("خودرو ماشین لاستیک باتری روغن‌موتور موتورسیکلت لنت auto reifen car tire", ("خودرو", "نگهداری و تعمیرات خودرو", "خرید و فروش خودرو")),
    ("باربری اتوبار حمل اسباب‌کشی umzug transport moving", ("حمل و نقل و باربری", "خدمات")),
    ("موبایل گوشی تبلت سامسونگ آیفون شیائومی هدفون هندزفری handy smartphone phone", ("کالای دیجیتال", "گوشی مبایل", "لوازم دیجیتال", "تکنولوژی")),
    ("لپ‌تاپ لپتاپ کامپیوتر مانیتور پرینتر کیبورد laptop computer drucker", ("کامپیوتر و لوازم جانبی", "کالای دیجیتال", "تکنولوژی")),
    ("هاست سرور دامنه vps hosting server نرم‌افزار اپلیکیشن software app", ("سرور و هاست", "تکنولوژی", "وبسایت و سئو")),
    ("سئو بازاریابی دیجیتال‌مارکتینگ تبلیغات رپورتاژ بک‌لینک seo marketing", ("مارکتینگ و تبلیغات دیجیتال", "وبسایت و سئو", "بازاریابی و تبلیغات")),
    ("کفش لباس پیراهن مانتو کیف شلوار پوشاک کت schuhe kleid tasche shoes dress bag", ("مد", "پوشاک")),
    ("کوهنوردی چادر کمپینگ کوله دوچرخه باشگاه فیتنس تردمیل ورزشی wandern camping fitness hiking", ("ورزش", "تجهیزات ورزشی", "گردشگری")),
    ("کرم آرایشی شامپو عطر ادکلن ضدآفتاب پوست مو kosmetik parfüm skincare perfume", ("آرایشی و بهداشتی", "مراقبت پوست و مو", "عطر و ادکلن")),
    ("دندان ایمپلنت ارتودنسی لمینت zahn dental", ("دندان پزشکی", "پزشکی")),
    ("کلینیک پزشک جراحی درمان دارو بیماری لیزر بوتاکس arzt klinik doctor clinic", ("پزشکی", "نکات سلامتی", "انواع بیماری ها وراه های درمان")),
    ("تور هتل بلیط پرواز سفر ویزا reise hotel flug travel flight", ("گردشگری", "هتل و اقامتگاه", "خرید بلیط سفر")),
    ("مهاجرت اقامت پاسپورت ویزای visum auswandern migration", ("مهاجرت", "راه های گرفتن اقامت", "روش های مهاجرت")),
    ("وکیل حقوقی دادگاه طلاق قرارداد anwalt lawyer", ("حقوق", "وکالت و وکیل", "دانستنی های حقوقی")),
    ("بورس ارز بیتکوین دلار وام بیمه سرمایه‌گذاری صرافی aktien kredit versicherung bitcoin loan insurance", ("اقتصادی", "بانک و بیمه", "بورس و بازارسرمایه", "ارز دیجیتال")),
    ("آموزشگاه کلاس کنکور دانشگاه زبان دوره kurs schule course", ("آموزش", "یادگیری زبان", "رشته های تحصیلی")),
    ("یخچال لباسشویی جاروبرقی ظرفشویی اجاق فر قابلمه küche kühlschrank kitchen fridge", ("خانه و آشپزخانه", "لوازم آشپزخانه", "لوازم خانه")),
    ("قهوه چای برنج زعفران روغن خشکبار عسل رستوران کیک kaffee tee coffee food", ("مواد غذایی", "دانستنی های مواد غذایی", "آشپزی")),
    ("کود سم بذر گلخانه کشاورزی تراکتور آبیاری dünger landwirtschaft", ("کشاورزی", "صنایع")),
    ("سگ گربه پرنده پت hund katze pet", ("حیوان خانگی", "نگهداری سگ و گربه")),
)
_VOCABULARY = [(clusters.words(words), titles) for words, titles in THEMES]


# ---------- کلمه و صفحه ----------

def split_words(text: str) -> list[str]:
    """«پروفیل - پروفیل آهن - لوله داربست و ...» یا هر کلمه در یک خط. خط تیرهٔ داخل خود کلمه جداکننده نیست."""
    out: dict[str, str] = {}
    for part in re.split(r"[\n\r\t،,;؛|]+|\s+[-–—]+\s+", str(text or "")):
        word = kw.tidy(re.sub(r"(^|\s)و?\s*(\.{2,}|…|غیره)\s*$", "", part).strip(" .-–—"))
        if nz.query_key(word):
            out.setdefault(nz.query_key(word), word)
    return list(out.values())[:MAX_WORDS]


def core(word: str) -> set:
    return set(clusters.analyse(word)["core"]) or set(clusters.tokenize(word))


def match(slug: str, words: list[str]) -> list[dict]:
    """برای هر کلمه، صفحه‌های همین سایت که به آن نزدیک‌اند؛ اولی پیشنهاد است و کاربر عوضش می‌کند."""
    rows, view, store = nz.build_dashboard(slug)["query_page"], kw.view(slug), kw.load(slug)
    named = [(url, set(clusters.tokenize(re.sub(r"[-_/+.]", " ", unquote(urlsplit(url).path))))) for url in store["pages"]]
    out = []
    for word in words:
        key, need, found = nz.query_key(word), core(word), {}

        def add(url, weight, **facts):
            row = found.setdefault(review._same(kw.canonical(url)), {"url": kw.canonical(url), "label": nz.display_url(url), "position": None, "impressions": 0, "weight": 0})
            row["weight"] = max(row["weight"], weight)
            row["impressions"] += facts.get("impressions", 0)
            if facts.get("exact"):
                row["position"] = facts["position"]
        for r in rows:
            exact = nz.query_key(r["query"]) == key
            if exact or need <= set(clusters.tokenize(r["query"])):
                add(r["page"], 3 if exact else 1, exact=exact, position=r["position"], impressions=r["impressions"] or 0)
        for c in view["clusters"]:
            if c["target_url"] and c["url_status"] == "موجود" and any(k["key"] == key for k in c["keywords"]):
                add(c["target_url"], 4)
        for url, tokens in named:
            if need <= tokens:
                add(url, 0)
        pages = sorted(found.values(), key=lambda p: (-p["weight"], -p["impressions"], len(p["url"])))
        out.append({"word": word, "pages": [{k: v for k, v in p.items() if k != "weight"} for p in pages[:MAX_CANDIDATES]]})
    return out


def themes(words: list[str], known: list[dict]) -> list[dict]:
    """موضوع‌های تریبون که مفهوم کلمه‌ها به آن‌ها می‌خورد، نزدیک‌ترین اول."""
    score, tokens = Counter(), [set(clusters.tokenize(w)) for w in words]
    for vocabulary, titles in _VOCABULARY:
        hits = sum(bool(t & vocabulary) for t in tokens)
        for place, title in enumerate(titles if hits else ()):
            score[nz.query_key(title)] += hits * (10 - place)
    for k in known:
        named = core(k["title"])
        score[nz.query_key(k["title"])] += 5 * sum(bool(core(w) & named) for w in words)
    ranked = sorted((k for k in known if score[nz.query_key(k["title"])]), key=lambda k: -score[nz.query_key(k["title"])])
    return ranked[:MAX_THEMES]


# ---------- انکرتکست ----------

def brand_name(project: dict) -> str:
    """نام برند به زبان سایت؛ دامنه به‌عنوان نام برند حدس زده نمی‌شود."""
    names = [n for n in (*project["brand_terms"], project["name"]) if n and not re.search(r"\w\.\w{2,}", n)]
    fits = [n for n in names if bool(re.search("[\u0600-\u06ff]", n)) == (project["language"] == "fa")]
    return (fits or names or [""])[0]


def home(project: dict) -> str:
    return review.resolve(project, [], "/")


def naked(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", nz.display_url(url)).rstrip("/")


def longtails(rows: list[dict], url: str, words: list[str], brands: list[str]) -> list[str]:
    """عبارت‌های بلند همین صفحه در سرچ کنسول که با کلمهٔ هدف هم‌موضوع‌اند."""
    same, targets, needs = review._same(kw.canonical(url)), {nz.query_key(w) for w in words}, [core(w) for w in words]
    brands, out = [nz.query_key(b) for b in brands if b], {}
    for r in sorted(rows, key=lambda r: -(r["impressions"] or 0)):
        key, tokens = nz.query_key(r["query"]), clusters.tokenize(r["query"])
        if review._same(kw.canonical(r["page"])) != same or key in targets or any(b in key for b in brands) or len(tokens) < LONGTAIL_WORDS or not any(n & set(tokens) for n in needs):
            continue
        out.setdefault(key, r["query"])
    return list(out.values())[:LONGTAILS]


def room(medium: dict) -> int | None:
    """چند لینک در این رسانه جا می‌شود؛ None یعنی معلوم نیست."""
    known = [medium[k] for k in ("follow", "nofollow") if medium.get(k) is not None]
    return sum(known) if known else None


def _joined(word: str, brand: str, language: str) -> str:
    return f"{word} {brand}" if language != "de" else f"{word} bei {brand}"


def suggest(project: dict, entry: dict, tails: dict[str, list[str]], hosts: set | None = None) -> dict[str, list[dict]]:
    """انکرهای هر رسانه از نوع‌های انتخاب‌شده. نوع‌ها بین رسانه‌ها می‌چرخند و اگزکت هر کلمه یک بار می‌آید."""
    picked, brand = entry["types"], entry["brand"]
    pool = [t for t in PAGED if t in picked and (t != "brand_exact" or brand)]
    out, used = {}, set()
    for m in entry["media"]:  # انکرهای رسانه‌هایی که دست نمی‌خورند هم مصرف‌شده حساب می‌شوند
        if hosts is not None and m["host"] not in hosts:
            used |= {(a["type"], nz.query_key(a["text"])) for a in m.get("anchors") or []}
    for index, m in enumerate(entry["media"]):
        if hosts is not None and m["host"] not in hosts:
            continue
        space, rows = room(m), []
        space = DEFAULT_LINKS if space is None else space
        for spot, target in enumerate(entry["targets"]):
            if len(rows) >= space or not pool:
                break
            options = []
            for step in range(len(pool)):
                kind = pool[(index + spot + step) % len(pool)]
                texts = {"exact": target["words"], "brand_exact": [_joined(w, brand, project["language"]) for w in target["words"]],
                         "longtail": tails.get(target["url"], []), "naked": [naked(target["url"])]}[kind]
                options += [(kind, t) for t in texts]
            # نیکد لینک تکراری عیب ندارد؛ بقیه اول از انکرهای مصرف‌نشده انتخاب می‌شوند
            choice = next((o for o in options if o[0] == "naked" or (o[0], nz.query_key(o[1])) not in used), None)
            if choice:
                used.add((choice[0], nz.query_key(choice[1])))
                rows.append({"type": choice[0], "text": choice[1], "url": target["url"]})
        if "mention" in picked and brand and len(rows) < space:
            rows.append({"type": "mention", "text": brand, "url": home(project)})
        if "brand" in picked and brand:
            rows.append({"type": "brand", "text": brand, "url": ""})
        out[m["host"]] = rows
    return out


def clean(project: dict, known: list[str], rows) -> list[dict]:
    out = []
    for r in rows if isinstance(rows, list) else []:
        kind = r.get("type") if isinstance(r, dict) else None
        if kind not in TYPES:
            raise ws.WorkspaceError("نوع انکر شناخته نشد.")
        text = re.sub(r"[\s\[\]|]+", " ", str(r.get("text") or "")).strip()[:200]
        if not text:
            raise ws.WorkspaceError(f"متن انکر «{TYPES[kind]['title']}» خالی است.")
        if kind != "brand" and not str(r.get("url") or "").strip():
            raise ws.WorkspaceError(f"مقصد انکر «{text}» را مشخص کنید.")
        out.append({"type": kind, "text": text, "url": "" if kind == "brand" else review.resolve(project, known, str(r["url"]))})
    return out[:12]


def warnings(entry: dict) -> dict[str, list[str]]:
    """ناسازگاری انکرها با سقف رسانه و با هم؛ جلوی کار را نمی‌گیرد."""
    exact = Counter(nz.query_key(a["text"]) for m in entry["media"] for a in m["anchors"] if a["type"] == "exact")
    out = {}
    for m in entry["media"]:
        said, links = [], [a for a in m["anchors"] if a["type"] != "brand"]
        space = room(m)
        if space is not None and len(links) > space:
            said.append(f"{len(links)} لینک دارد ولی سقف این رسانه {space} است")
        if links and m.get("follow") == 0:
            said.append("لینک این رسانه نوفالو است")
        said += [f"به یک صفحه {n} بار لینک داده شده است" for n in Counter(review._same(a["url"]) for a in links).values() if n > 1]
        said += [f"انکر اگزکت «{a['text']}» در این رپورتاژ {exact[nz.query_key(a['text'])]} بار آمده است" for a in links if a["type"] == "exact" and exact[nz.query_key(a["text"])] > 1]
        out[m["host"]] = list(dict.fromkeys(said))
    return out


# ---------- کنترل متن نهایی ----------

LINK = re.compile(r"(?<!!)\[([^\]]+)\]\(<?(\S+?)>?(?:\s+\"[^\"]*\")?\)|<a\s[^>]*?href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.I | re.S)


def check(medium: dict, text: str) -> list[str]:
    """متن رپورتاژ با انکرهای انتخاب‌شده و سقف‌های رسانه سنجیده می‌شود. فهرست خالی یعنی مشکلی پیدا نشد."""
    part = re.search(r"^#+\s*متن رپورتاژ\s*$(.*?)(?=^#+\s*پیوست\b|\Z)", text, re.M | re.S)
    if not part:
        return ["متن از بقیهٔ جواب جدا نشده است، پس طول و لینک‌هایش سنجیده نشد"]
    body, problems = part[1], []
    links = [(re.sub(r"<[^>]+>|[*_`]", "", m[1] or m[4] or ""), m[2] or m[3]) for m in LINK.finditer(body)]
    plain = LINK.sub(lambda m: m[1] or m[4] or "", re.sub(r"!\[[^\]]*\]\([^)]*\)", "", body))
    count = len(re.findall(r"[^\W_][\w\u200c]*", re.sub(r"<[^>]+>", " ", plain)))
    if medium.get("max_word") and count > medium["max_word"]:
        problems.append(f"متن {count} کلمه است و سقف رسانه {medium['max_word']}")
    space = room(medium)
    if space is not None and len(links) > space:
        problems.append(f"متن {len(links)} لینک دارد و سقف رسانه {space} است")
    shape = lambda label, url: (nz.query_key(label), review._same(kw.canonical(url)))
    there, planned = Counter(shape(*link) for link in links), Counter(shape(a["text"], a["url"]) for a in medium["anchors"] if a["type"] != "brand")
    for a in medium["anchors"]:
        if a["type"] == "brand":
            if nz.query_key(a["text"]) not in nz.query_key(LINK.sub(" ، ", body)):
                problems.append(f"نام برند «{a['text']}» بدون لینک در متن نیست")
        elif not there[shape(a["text"], a["url"])]:
            problems.append(f"انکر «{a['text']}» با مقصد {nz.display_url(a['url'])} در متن نیست")
    problems += [f"لینک «{label.strip()}» در برنامهٔ انکرها نبود" for label, url in links if not planned[shape(label, url)]]
    return list(dict.fromkeys(problems))
