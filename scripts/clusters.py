"""خوشه‌بندی کلمات و ساخت کیورد مپ. همهٔ تصمیم‌ها پیشنهاد است و کاربر می‌تواند هرکدام را عوض کند.

شواهد به ترتیب قوت: صفحهٔ مشترک در سرچ کنسول، نتایج مشترک گوگل یا صفحهٔ مشترک رقبا (از تحقیق‌های ذخیره‌شده)، سپس واژه‌های مشترک.
SERP زنده بررسی نمی‌شود.
نیت‌های متفاوت هرگز خودکار یکی نمی‌شوند. مقدارها با ستون‌های اسکیل kw-url-mapping یکی است.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from functools import lru_cache
from itertools import combinations
from urllib.parse import unquote, urlsplit

import normalize as nz

INTENTS = ("اطلاعاتی", "تجاری", "تراکنشی", "محلی", "ناوبری")
SECTIONS = ("دسته", "بلاگ", "محصول", "خدمت", "لندینگ", "محلی", "صفحه اصلی", "سایر")
WORK_TYPES = ("بدون اقدام", "بهینه‌سازی سریع", "به‌روزرسانی", "بازنویسی", "جدید", "ادغام (پیشنهاد)")
STATUSES = ("پیشنهادی", "تأییدشده", "بریف آماده", "منتشرشده")
SECOND_PAGE_SHARE = 20   # درصد نمایش صفحهٔ دوم که کاندید هم‌خوری است
MERGE_POSITION = 20      # صفحه‌ای پایین‌تر از این، شاهد ادغام نیست
KEYWORD_FIELDS = ("key", "keyword", "variants", "volume", "competition", "clicks", "impressions", "position", "sources", "joined", "topic")
SAME_RESULTS = 4         # از ۱۰ نتیجهٔ گوگل؛ از این تعداد به بالا یک صفحه معمولاً جواب هر دو عبارت است
RIVAL_RANK = 10          # صفحهٔ رقیب پایین‌تر از این، شاهد نیست
JUNK = "حذف شود"          # خوشه‌ای که بازبینی مدل، عبارت‌های بی‌ربط را در آن می‌گذارد
MERGE_PAGE_SHARE = 50    # صفحه‌ای که دست‌کم این سهم از هر دو گروه را دارد، شاهد یکی بودن آن‌هاست
HOME_POSITION = 10       # صفحهٔ اصلی تا این جایگاه برای یک عبارت کافی است و صفحهٔ تازه لازم نیست
SHOP_URLS = 10           # از این تعداد صفحهٔ دسته و محصول به بالا، سایت فروشگاهی است
SMALL = 5                # خوشه‌ای با کمتر از این چند برابرِ «حداقل نمایش» (۹۰ روز) به‌تنهایی صفحهٔ تازه نمی‌خواهد
SMALL_VOLUME = 50
ROOT_POSTS = 10          # و از این تعداد صفحهٔ ریشه به بالا، پیوند یکتای مقاله‌ها در ریشه است


def tokenize(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text).translate(nz.CHARS).lower().replace("\u200c", " ")
    text = "".join(c for c in text if not unicodedata.combining(c) or c == "\u0308")
    out = []
    for token in re.findall(r"\w+", text.replace("_", " ")):
        # جمع فارسی: «کفشهای» و «کفش‌ها» به «کفش»
        token = re.sub(r"(?<=\w{3})(های|ها)$", "", token) if token not in ("ها", "های") else ""
        if token:
            out.append(token)
    return out


def words(text: str) -> frozenset:
    return frozenset(t for chunk in text.split() for t in tokenize(chunk))


STOP = words("و در از به با برای را که این آن یک ای ی است شده the a an of for to in on and der die das ein eine einen im am für mit und von zu den dem auf")
MODIFIERS = (  # ترتیب مهم است: اولین گروهی که دیده شود نیت را تعیین می‌کند
    ("how", words("چیست چیه چگونه چطور چطوری چرا نحوه روش طرز آموزش راهنما راهنمای علت آیا تفاوت فرق معنی معنای مزایا معایب کاربرد فواید مضرات "
                  "was ist wie warum wozu anleitung unterschied vorteile nachteile bedeutung ratgeber tipps "
                  "what how why guide tutorial tips meaning difference benefits")),
    ("local", words("تهران مشهد اصفهان شیراز تبریز کرج قم اهواز کرمانشاه ارومیه رشت زاهدان همدان کرمان یزد اردبیل بندرعباس قزوین زنجان گرگان ساری کیش "
                    "berlin hamburg münchen köln frankfurt stuttgart düsseldorf leipzig dresden hannover nürnberg bremen "
                    "wien graz linz salzburg innsbruck klagenfurt zürich basel bern genf nähe near nearby")),
    ("best", words("بهترین برترین مقایسه بررسی نقد test tests vergleich beste bester bestes besten best top review reviews compare comparison vs")),
    ("price", words("قیمت هزینه تعرفه لیست نرخ ارزان ارزانترین preis preise kosten günstig günstige billig price prices cost cheap")),
    ("buy", words("خرید فروش سفارش فروشگاه اینترنتی آنلاین عمده نمایندگی kaufen bestellen shop onlineshop online buy order store sale")),
    ("type", words("انواع مدل")),
)
# «قیمت روز X» و «قیمت هر تن X» همان «قیمت X» است؛ این واژه‌ها فقط کنار قیمت بی‌اثرند
PRICE_TIME = words("روز امروز لحظه لحظه‌ای هر تن کیلو کیلویی کیلوگرم جدید aktuell aktuelle aktueller heute pro tonne kg today current per ton")
# «کیف دانشگاهی» و «کیف دانشگاه»، یا «تولیدکنندهٔ X» و «تولیدی X» یک صفحه می‌خواهند
STEMS = {"تولیدی": "تولید", "تولیدکننده": "تولید", "تولیدکنندگان": "تولید", "کننده": "", "کنندگان": "", "بزرگترین": "", "معتبرترین": "", "بارونی": "بارانی", "فورم": "فرم"}
KEEP_YE = words("مشکی نارنجی صورتی طوسی خاکی طلایی زرشکی یاسی سربی ماهی گوشی بازی")
# جست‌وجوی درسی و سرگرمی؛ فقط وقتی در بانک کمیاب باشد نشانهٔ بی‌ربط بودن است
OFF_TOPIC = words("کلاس دهم یازدهم دوازدهم انشا کاردستی پاورپوینت تعبیر معما دانلود pdf")
LANDING = words("خرید فروش قیمت سفارش سفارشی تولیدی تولید چاپ طراحی دوخت اجاره نمایندگی خدمات kaufen leistung service")
STATIC = words("درباره تماس قوانین حریم سبد حساب پرداخت علاقه impressum datenschutz agb kontakt about contact cart checkout account privacy terms")
FILE = re.compile(r"\.(jpe?g|png|webp|gif|svg|avif|ico|pdf|docx?|xlsx?|zip|rar|mp[34]|webm|css|js|xml|txt)$", re.I)
CITY = MODIFIERS[1][1] - words("nähe near nearby")
BUCKET = {"how": "info", "local": "local", "best": "best", "price": "deal", "buy": "deal", "type": "deal", "": "deal"}
INTENT = {"how": "اطلاعاتی", "local": "محلی", "best": "تجاری", "price": "تراکنشی", "buy": "تراکنشی", "type": "تجاری", "": "تجاری", "brand": "ناوبری"}
FUNNEL = {"اطلاعاتی": "آگاهی", "تجاری": "بررسی", "تراکنشی": "تصمیم", "محلی": "تصمیم", "ناوبری": "تصمیم"}
DEFAULT_SECTION = {"info": "بلاگ", "best": "بلاگ", "deal": "دسته", "local": "محلی", "brand": "صفحه اصلی"}


def analyse(keyword: str, brand_keys: list[str] = ()) -> dict:
    key = nz.query_key(keyword)
    if any(b and b in key for b in brand_keys):
        return {"modifier": "brand", "bucket": "brand", "intent": INTENT["brand"], "core": frozenset()}
    tokens = tokenize(keyword)
    modifier = next((name for name, vocabulary in MODIFIERS if vocabulary & set(tokens)), "")
    drop = STOP.union(*(v for _, v in MODIFIERS)) - CITY
    if modifier == "price":
        drop |= PRICE_TIME | {t for t in tokens if re.fullmatch(r"1[34]\d\d|20\d\d", t)}
    core = frozenset(t for t in tokens if t not in drop) or frozenset(tokens)
    return {"modifier": modifier, "bucket": BUCKET[modifier], "intent": INTENT[modifier], "core": core}


@lru_cache(maxsize=20000)
def page_section(url: str) -> str:
    path = unquote(urlsplit(url).path).lower()
    if path.strip("/") in ("", "de", "en", "fa", "index.html", "index.php"):
        return "صفحه اصلی"
    for pattern, section in ((r"/(product-category|product-tag|category|categories|collections?|kategorie|cat|tag|shop/c|دسته|برچسب)", "دسته"),
                             (r"/(blogs?|mag|magazine|magazin|articles?|news|ratgeber|wiki|tutorials?|learn|مقالات|مجله|وبلاگ|بلاگ)(/|-|$)", "بلاگ"),
                             (r"/(products?|produkte?|p|محصول)(/|$)", "محصول"), (r"/(services?|leistungen|خدمات)(/|$)", "خدمت")):
        if re.search(pattern, path):
            return section
    return "سایر"


def kinds_of(known: list[str]):
    """نوع هر صفحه با شناخت همین سایت: در فروشگاهی که پوشهٔ بلاگ ندارد، صفحه‌های ریشه معمولاً مقاله‌اند (پیوند یکتای وردپرس)."""
    typed = {u: page_section(u) for u in known}
    deep = lambda u: "/" in urlsplit(u).path.strip("/")
    root = {u for u, section in typed.items() if section == "سایر" and not deep(u)}
    shop = sum(section in ("دسته", "محصول") for section in typed.values()) >= SHOP_URLS
    # خود صفحهٔ «/blog/» پوشه حساب نمی‌شود؛ مقاله‌های داخلش حساب می‌شوند
    folder = any(section == "بلاگ" and deep(u) for u, section in typed.items())
    posts = root if shop and not folder and len(root) >= ROOT_POSTS else set()

    def kind(url: str) -> str:
        if url not in posts:
            return page_section(url)
        name = set(tokenize(re.sub(r"[-+.]", " ", unquote(urlsplit(url).path))))
        return "سایر" if name & STATIC else "بلاگ" if name & MODIFIERS[0][1] or not name & LANDING else "لندینگ"
    return kind


def _pages(members: list[dict]) -> list[dict]:
    merged: dict[str, dict] = {}
    for member in members:
        for row in member.get("pages", []):
            page = nz.listing(row["page"])
            item = merged.setdefault(page, {"page": page, "impressions": 0, "clicks": 0, "_pos": 0.0})
            item["impressions"] += row["impressions"]
            item["clicks"] += row["clicks"]
            item["_pos"] += (row["position"] or 0) * row["impressions"]
    total = sum(p["impressions"] for p in merged.values()) or 1
    for item in merged.values():
        item["position"] = round(item.pop("_pos") / item["impressions"], 1) if item["impressions"] else None
        item["share"] = round(item["impressions"] / total * 100)
        item["label"] = nz.display_url(item["page"])
    return sorted(merged.values(), key=lambda p: (-p["impressions"], p["page"]))


def _value(keyword: dict) -> tuple:
    return (keyword.get("volume") or 0, keyword.get("impressions") or 0, -len(keyword["keyword"]))


def _cid(row: dict, bucket: str = "") -> str:
    return f"m:{row['cluster']}" if row.get("cluster") else f"{bucket or row['bucket']}:{' '.join(sorted(row['core']))}"


def _follow_page(row: dict, kind=page_section) -> dict:
    """عبارتی که نشانهٔ خرید ندارد («تلگرام ویندوز») و گوگل برایش مقالهٔ بلاگ نشان می‌دهد، اطلاعاتی است."""
    top = _pages([row])[:1]
    if top:
        article = top[0]["share"] >= MERGE_PAGE_SHARE and kind(top[0]["page"]) == "بلاگ"
    else:
        shown = [page_section(page) for _, page in row.get("rival", {}).values()]
        article = shown.count("بلاگ") > len(shown) / 2
    if row["modifier"] in ("", "type") and article:
        return {**row, "bucket": "info", "intent": INTENT["how"], "first_cid": _cid(row)}
    return {**row, "first_cid": _cid(row)}


def _settled(store: dict, cid: str, members: list[dict]) -> bool:
    """خوشه‌ای که کاربر تأیید کرده یا برایش صفحه یا بریف دارد، با شاهد تازه در خوشهٔ دیگری گم نمی‌شود."""
    records = [store["clusters"].get(c, {}) for c in {cid, *(m["first_cid"] for m in members)}]
    return any(r.get("status", STATUSES[0]) != STATUSES[0] or r.get("target_url") or r.get("brief_at") or r.get("skip") for r in records)


def _rival_pages(members: list[dict]) -> dict[str, tuple]:
    """بهترین صفحهٔ هر رقیب برای این گروه: {دامنه: (رتبه، صفحه)}"""
    best: dict[str, tuple] = {}
    for member in members:
        for host, found in member.get("rival", {}).items():
            best[host] = min(best.get(host, found), found)
    return best


def _join(groups: dict[str, list[dict]], store: dict, results: dict) -> list[tuple]:
    """ادغام گروه‌های هم‌نیت با شاهد بیرونی. هر گروه فقط با عضوهای اولیهٔ مقصد سنجیده می‌شود تا ادغام زنجیره‌ای نشود.
    خروجی: گروه‌هایی با نیت متفاوت که گوگل برایشان همان صفحه‌ها را نشان می‌دهد؛ این‌ها فقط گزارش می‌شوند."""
    pages, keys = {c: _rival_pages(m) for c, m in groups.items()}, {c: [m["key"] for m in members] for c, members in groups.items()}
    fixed = {c for c in groups if c.startswith("m:") or _settled(store, c, groups[c])}
    owner, roots, holders, twins = {k: c for c, ks in keys.items() for k in ks}, set(), {}, []
    # دو گروهی که خود سایت همین حالا با دو صفحهٔ متفاوت برایشان رتبه دارد، دو صفحه می‌مانند
    own = {c: next((p["page"] for p in _pages(m) if (p["position"] or 99) <= MERGE_POSITION), None) for c, m in groups.items()}
    size = {c: (sum(m.get("volume") or 0 for m in members), sum(m.get("impressions") or 0 for m in members)) for c, members in groups.items()}
    for cid in sorted(groups, key=lambda c: (c not in fixed, -size[c][0], -size[c][1], c)):
        members = groups[cid]
        if members[0]["bucket"] == "brand":
            continue
        common: dict[str, int] = {}
        for key in keys[cid]:
            for other, count in results.get(key, {}).items():
                if count >= SAME_RESULTS and owner.get(other) in roots:
                    common[owner[other]] = max(common.get(owner[other], 0), count)
        found = [(2, count, root, f"{count} نتیجهٔ مشترک از ۱۰ نتیجهٔ گوگل") for root, count in common.items()]
        for root in {r for host, (_, page) in pages[cid].items() for r in holders.get((host, page), ())} - set(common):
            shared = [host for host in pages[cid] if host in pages[root] and pages[cid][host][1] == pages[root][host][1]]
            apart = sum(host in pages[root] for host in pages[cid]) - len(shared)
            first = max(pages[c][shared[0]][0] for c in (cid, root))
            # یک رقیب به‌تنهایی فقط وقتی شاهد است که برای هر دو بالای نتایج باشد و عبارت‌ها واژهٔ مشترک داشته باشند
            if len(shared) > apart and (len(shared) > 1 or (first <= RIVAL_RANK // 2 and members[0]["core"] & groups[root][0]["core"])):
                found.append((1, len(shared), root, f"صفحهٔ مشترک در {'، '.join(sorted(shared)[:3])}"))
        same = [f for f in found if groups[f[2]][0]["bucket"] == members[0]["bucket"] and (f[0] == 2 or members[0]["bucket"] != "local")
                and not (own[cid] and own[f[2]] and own[cid] != own[f[2]]) and not (f[2] in fixed and size[cid] > size[f[2]])]
        if same and cid not in fixed:
            _, _, root, why = max(same, key=lambda f: (f[0], f[1], f[2]))
            groups[root] += [{**row, "joined": why} for row in groups.pop(cid)]
            continue
        # نیت متفاوت، یا خوشهٔ تأییدشده‌ای که عبارت بزرگ‌تری نامش را عوض می‌کرد: تصمیم با کاربر است. خوشهٔ دستی خودش تصمیم اوست
        twins += [(cid, root, why) for _, _, root, why in found if not (cid.startswith("m:") or root.startswith("m:"))
                  and (groups[root][0]["bucket"] != members[0]["bucket"] or (root in fixed and size[cid] > size[root]))]
        roots.add(cid)
        for host, (_, page) in pages[cid].items():
            holders.setdefault((host, page), []).append(cid)
    return twins


def _stems(rows: list[dict]):
    """ریشهٔ ساده: «ی» نسبت و جمع «ان» فقط وقتی برداشته می‌شود که خود ریشه هم در بانک باشد."""
    seen = {t for r in rows for t in r["core"]}

    def stem(token: str) -> str:
        if token in STEMS:
            return STEMS[token]
        for tail, shortest in (("ی", 4), ("ان", 6)):
            if token.endswith(tail) and len(token) >= shortest and token[:-len(tail)] in seen and token not in KEEP_YE:
                return token[:-len(tail)]
        return token
    return lambda core: frozenset(filter(None, map(stem, core))) or core


def _group(rows: list[dict], store: dict, kind) -> dict[str, list[dict]]:
    """گروه‌ها: دستی، یا نیت + واژه‌های اصلی؛ سپس ادغام صورت‌های مختلف یک واژه و گروه‌های هم‌نیتی که سرچ کنسول برایشان یک صفحه نشان می‌دهد."""
    groups: dict[str, list[dict]] = {}
    for row in rows:
        row = _follow_page(row, kind)
        groups.setdefault(_cid(row), []).append(row)
    # خوشه‌ای که کاربر رویش کار کرده شناسه‌اش را نگه می‌دارد و بقیه به آن می‌پیوندند
    size = lambda c: (not _settled(store, c, groups[c]), -sum(m.get("impressions") or 0 for m in groups[c]), -sum(m.get("volume") or 0 for m in groups[c]), c)
    root_of, alike = _stems(rows), {}
    for cid, members in groups.items():
        if members[0]["bucket"] != "brand" and not cid.startswith("m:"):
            alike.setdefault((members[0]["bucket"], root_of(members[0]["core"])), []).append(cid)
    for cids in alike.values():
        root, *others = sorted(cids, key=size)
        for cid in others:
            if not _settled(store, cid, groups[cid]):
                groups[root] += groups.pop(cid)
    owners: dict[tuple, list[str]] = {}
    for cid, members in groups.items():
        top = next(iter(_pages(members)), None)
        if (top and top["share"] >= MERGE_PAGE_SHARE and top["position"] <= MERGE_POSITION and members[0]["bucket"] != "brand"
                and not cid.startswith("m:") and page_section(top["page"]) != "صفحه اصلی"):
            owners.setdefault((top["page"], members[0]["bucket"]), []).append(cid)
    for cids in owners.values():
        root, *others = sorted(cids, key=size)
        for cid in others:
            groups[root] += [{**row, "merged_by_page": True} for row in groups.pop(cid)]
    return groups


def _edits(store: dict, cid: str, members: list[dict], taken) -> tuple[str, dict]:
    """ویرایش کاربر حتی وقتی می‌ماند که با دادهٔ تازه شناسهٔ خوشه عوض شده باشد."""
    for old in [cid, *(c for m in members for c in (m["first_cid"], _cid(m)))]:
        if old in store["clusters"] and (old == cid or old not in taken):
            return old, store["clusters"][old]
    return cid, {}


def _folders(known: list[str]) -> dict[str, str]:
    """پوشهٔ پرتکرار هر نوع صفحه، مثل product-category برای دسته."""
    count: dict[str, dict[str, int]] = {}
    for url in known:
        parts = [p for p in urlsplit(url).path.split("/") if p]
        if len(parts) > 1:
            used = count.setdefault(page_section(url), {})
            used[parts[0]] = used.get(parts[0], 0) + 1
    # صفحهٔ تازه در پوشهٔ برچسب‌ها ساخته نمی‌شود، مگر سایت پوشهٔ دیگری نداشته باشد
    return {section: max(used, key=lambda f: ("tag" not in f and unquote(f) != "برچسب", used[f])) for section, used in count.items()}


def _slug(primary: str, folder: str) -> str:
    text = re.sub(r"[\s\u200c]+", "-", primary.strip(" \u200c").lower())
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(a, b)
    text = re.sub(r"[^\w-]", "", text)
    return "/" + (unquote(folder) + "/" if folder else "") + text + "/"


def build(project: dict, store: dict, evidence: dict | None = None) -> dict:
    """کیورد مپ کامل: هر ردیف یک خوشه = یک صفحهٔ هدف.

    evidence: rival = {عبارت: {دامنه: (رتبه، صفحه)}} و results = {عبارت: {عبارت دیگر: تعداد نتیجهٔ مشترک گوگل}}
    """
    evidence = evidence or {}
    brands = [nz.query_key(b) for b in project["brand_terms"]]
    rows = [{**k, "key": key, "rival": evidence.get("rival", {}).get(key, {}), **analyse(k["keyword"], brands)} for key, k in store["keywords"].items()]
    junk = [{k: r.get(k) for k in KEYWORD_FIELDS} for r in rows if r.get("cluster") == JUNK]
    rows = [r for r in rows if r.get("cluster") != JUNK]
    known = sorted({u for u in ({nz.listing(u) for u in store["pages"]} | {nz.listing(p["page"]) for r in rows for p in r.get("pages", [])}) if not FILE.search(urlsplit(u).path)})
    kind = kinds_of(known)
    page_words = {u: frozenset(tokenize(re.sub(r"[-/+.]", " ", unquote(urlsplit(u).path)))) for u in known}
    clusters = []
    groups = _group(rows, store, kind)
    twins = _join(groups, store, evidence.get("results", {}))
    for cid, members in groups.items():
        members.sort(key=_value, reverse=True)
        (record, edits), bucket, pages = _edits(store, cid, members, groups), members[0]["bucket"], _pages(members)
        intents = [m["intent"] for m in members]
        clusters.append({
            "id": cid, "record": record, "name": edits.get("name") or (cid[2:] if cid.startswith("m:") else "برند" if bucket == "brand" else members[0]["keyword"].strip("\u200c ")),
            "primary": members[0]["keyword"].strip("\u200c "), "bucket": bucket, "core": members[0]["core"], "modifier": members[0]["modifier"],
            "intent": "تراکنشی" if bucket == "deal" and "تراکنشی" in intents else members[0]["intent"],
            "keywords": [{k: m.get(k) for k in KEYWORD_FIELDS} for m in members],
            "volume": sum(m.get("volume") or 0 for m in members) if any(m.get("volume") is not None for m in members) else None,
            "clicks": sum(m.get("clicks") or 0 for m in members), "impressions": sum(m.get("impressions") or 0 for m in members),
            "pages": pages[:5], "merged": any(m.get("merged_by_page") for m in members), "joined": any(m.get("joined") for m in members), "edits": edits,
            "priority": edits.get("priority", 2), "status": edits.get("status", STATUSES[0]), "brief_at": edits.get("brief_at"),
            "skip": bool(edits.get("skip")), "plan": {k: edits[k] for k in ("title", "parent", "wave", "placed") if k in edits}})
    clusters.sort(key=lambda c: (-c["priority"], -c["impressions"], -(c["volume"] or 0), c["name"]))
    _topics(clusters)
    issues = _targets(project, clusters, known, page_words, kind)
    _suspects(project, rows, clusters, issues)
    named = {c["id"]: c for c in clusters}
    for cid, root, why in twins:
        issues.append({"type": "same_results", "cluster": cid, "keywords": named[cid]["primary"], "urls": [], "evidence": f"با خوشهٔ «{named[root]['name']}»: {why}",
                       "recommendation": "پیش از ساخت دو صفحه نتایج گوگل را ببینید؛ شاید یک صفحه جواب هر دو را بدهد."})
        named[cid]["issues"].append("same_results")
    for index, item in enumerate(clusters, 1):
        item["map_id"] = f"M-{index:03d}"
        item["funnel"] = FUNNEL[item["intent"]]
        said = Counter(k["topic"] for k in item["keywords"] if k["topic"])
        # دسته: انتخاب کاربر، بعد چیزی که مدل برای بیشتر عبارت‌ها گفته، بعد موضوعی که از واژه‌ها پیدا شده
        item["group"] = item["topic"] if item["bucket"] == "brand" else item["edits"].get("group") or (said.most_common(1)[0][0] if said else item["topic"])
        del item["core"], item["edits"], item["page_words"]
    return {"clusters": clusters, "issues": issues, "junk": junk}


def _topics(clusters: list[dict]) -> None:
    """موضوع: کوچک‌ترین مجموعهٔ واژه‌ای که خودش خوشه دارد. «کفش کوهنوردی مردانه» زیر «کفش کوهنوردی» می‌رود."""
    heads: dict[frozenset, str] = {}
    for item in sorted(clusters, key=lambda c: c["bucket"] != "deal"):
        if item["bucket"] != "brand":
            heads.setdefault(item["core"], " ".join(t for t in item["primary"].split() if set(tokenize(t)) & item["core"]) or item["primary"])
    for item in clusters:
        core = sorted(item["core"])
        found = next((heads[frozenset(c)] for size in range(1, len(core)) for c in combinations(core, size) if frozenset(c) in heads), None) if len(core) <= 8 else None
        item["topic"] = "برند" if item["bucket"] == "brand" else found or heads[item["core"]]


def _suspects(project: dict, rows: list[dict], clusters: list[dict], issues: list[dict]) -> None:
    """عبارت‌هایی که به احتمال زیاد به کسب‌وکار ربط ندارند. فقط علامت می‌خورند؛ حذف با کاربر است."""
    rare = {w for w in OFF_TOPIC if sum(w in tokenize(r["keyword"]) for r in rows) <= max(3, len(rows) * 0.03)}
    for item in clusters:
        if item["bucket"] == "brand" or item["edits"].get("status") or item["brief_at"]:
            continue
        texts = [k["keyword"] for k in item["keywords"]]
        foreign = project["language"] == "fa" and all(t.isascii() for t in texts) and not any(set(tokenize(t)) & page for t in texts for page in (item["page_words"],))
        school = next((w for t in texts for w in tokenize(t) if w in rare), "")
        if foreign or (school and len(texts) <= 2):
            issues.append({"type": "off_topic", "cluster": item["id"], "keywords": item["primary"], "urls": [], "evidence": "به زبان دیگری جست‌وجو شده است" if foreign else f"واژهٔ «{school}» در آن هست و در بقیهٔ عبارت‌ها کم است",
                           "recommendation": "اگر به کسب‌وکار ربط ندارد، از بانک حذف کنید."})
            item["issues"].append("off_topic")


def _targets(project: dict, clusters: list[dict], known: list[str], page_words: dict, page_section) -> list[dict]:
    issues: list[dict] = []
    used: dict[str, dict] = {}
    folders = _folders(known)

    def issue(kind, item, evidence, advice, urls=()):
        issues.append({"type": kind, "cluster": item["id"], "keywords": item["primary"], "urls": [nz.display_url(u) for u in urls],
                       "evidence": evidence, "recommendation": advice})
        item.setdefault("issues", []).append(kind)

    # اول انتخاب‌های دستی و بعد صفحهٔ خوشه‌های تأییدشده، تا پیشنهاد خودکار صفحهٔ آن‌ها را نگیرد
    for item in sorted(clusters, key=lambda c: 0 if c["edits"].get("target_url") else 1 if c["edits"].get("held") else 2):
        edits, bucket, pages = item["edits"], item["bucket"], item["pages"]
        fixed = edits.get("target_url") or edits.get("held", "")
        top = pages[0] if pages else None
        target, notes, confidence, work, under = fixed, [], 2, "", None
        small = bool(top) and item["impressions"] < SMALL * max(project["min_impressions"], 20) and (item["volume"] or 0) < SMALL_VOLUME
        selling = bucket in ("deal", "local") and item["intent"] in ("تراکنشی", "محلی")
        named = next((p for p in pages if p["share"] >= 10 and p["page"] not in used and item["core"] and item["core"] <= page_words.get(p["page"], frozenset())
                      and not (selling and page_section(p["page"]) == "بلاگ")), None)
        if target:
            confidence = 5
        elif bucket == "brand":
            target = next((u for u in known if page_section(u) == "صفحه اصلی"), "")
            work, confidence = "بدون اقدام", 4
        elif top:
            section, seen = page_section(top["page"]), (top["position"] or 99) <= MERGE_POSITION
            shared = next((p for p in pages if p["share"] >= 20 and p["page"] in used), None)
            if named:
                target, confidence = named["page"], 4
            elif section == "صفحه اصلی" and (small and not shared or top["share"] >= MERGE_PAGE_SHARE and (small or (top["position"] or 99) <= HOME_POSITION)):
                target, confidence, under = top["page"], 3, {"id": "", "name": "صفحهٔ اصلی"}
            elif small and shared:
                target, confidence, under = shared["page"], 3, used[shared["page"]]
            elif section == "صفحه اصلی":
                issue("homepage_targeting", item, f"صفحهٔ اصلی {top['share']}٪ نمایش این خوشه را دارد", "برای این عبارت صفحهٔ مستقل بسازید یا تأیید کنید که صفحهٔ اصلی هدف درستی است.", [top["page"]])
            elif section == "بلاگ" and selling and (top["position"] or 99) > 3:
                issue("intent_mismatch", item, f"مقالهٔ بلاگ با جایگاه {top['position']} برای عبارت خرید دیده می‌شود", "صفحهٔ دسته یا خدمت هدف شود و مقاله به آن لینک بدهد.", [top["page"]])
            elif top["page"] in used:
                # همان صفحه برای این خوشه هم دیده می‌شود؛ تقویتش بهتر از صفحهٔ تازه‌ای است که با آن رقابت کند
                if seen:
                    target, confidence, under = top["page"], 3, used[top["page"]]
            else:
                target, confidence = top["page"], 4 if item["merged"] else 3
        if not target and bucket != "brand":
            # صفحه‌ای از نوع درست که خودش هم برای این خوشه دیده می‌شود، بهتر از صفحهٔ تازه است
            better = next((p for p in pages[1:] if p["share"] >= 10 and p["page"] not in used and page_section(p["page"]) == DEFAULT_SECTION[bucket]), None)
            if better:
                target, confidence = better["page"], 3
        if not target:
            taken = {top["page"]} if top else set()
            wanted = DEFAULT_SECTION[bucket]
            match = [u for u in known if u not in used and u not in taken and item["core"] and item["core"] <= page_words[u] and page_section(u) in (wanted, "سایر")]
            if match:
                target = min(match, key=lambda u: (page_section(u) != wanted, len(page_words[u]), len(u)))
                notes.append("صفحه از روی شباهت آدرس پیدا شده؛ محتوایش را بررسی کنید")
        exists = bool(target) and target.startswith("http")
        if exists and not under:
            if target in used and fixed:
                issue("shared_url", item, f"همین صفحه هدف خوشهٔ «{used[target]['name']}» است", "هر صفحه فقط یک نیت اصلی داشته باشد.", [target])
            used.setdefault(target, {"id": item["id"], "name": item["name"]})
        found = page_section(target) if exists else "سایر"
        section = edits.get("section") or (found if found != "سایر" else DEFAULT_SECTION[bucket])
        if not target:
            target = _slug(item["primary"], folders.get(section, ""))
            if project["language"] == "fa" and known and sum(u.isascii() and "%" not in u for u in known) > len(known) * 0.7:
                notes.append("اسلاگ‌های سایت لاتین‌اند و صفحهٔ موجود از روی آدرس شناخته نمی‌شود؛ اول بررسی کنید چنین صفحه‌ای هست یا نه، بعد اسلاگ را به الگوی سایت بنویسید")
        rank = next((p["position"] for p in pages if p["page"] == target), None)
        if under:
            work = "بدون اقدام"
            notes.append(f"گوگل همین حالا صفحهٔ «{under['name']}» را برای این عبارت‌ها نشان می‌دهد؛ در همان صفحه پوشش داده شوند" if under["id"] else "گوگل همین حالا صفحهٔ اصلی را برای این عبارت‌ها نشان می‌دهد")
        if not work:
            work = "جدید" if not exists else "به‌روزرسانی" if rank is None or rank > 20 else "بدون اقدام" if rank <= 4 else "بهینه‌سازی سریع"
        rivals = [p for p in pages if p["share"] >= SECOND_PAGE_SHARE]
        if len(rivals) > 1 and bucket != "brand" and not small:
            issue("cannibalization", item, "، ".join(f"{p['share']}٪ در جایگاه {p['position']}" for p in rivals), "یک صفحه را هدف کنید و بقیه را ادغام یا متمایز کنید.", [p["page"] for p in rivals])
        if item["joined"]:
            notes.append("بعضی عبارت‌ها چون در نتایج گوگل صفحهٔ مشترک دارند یکی شده‌اند؛ دلیل هرکدام در جدول آمده است")
            confidence = max(confidence, 3)
        elif len(item["keywords"]) > 1 and not item["merged"] and not top and not item["id"].startswith("m:"):
            notes.append("گروه‌بندی فقط با واژه‌ها (فرض)؛ با SERP بررسی شود")
        if item["volume"] is None and not item["impressions"]:
            issue("no_data", item, "نه حجم جست‌وجو دارد و نه نمایش", "پیش از تولید محتوا حجم را بگیرید.")
        item.update(under=under, page_words=page_words.get(target, frozenset()), target_url=target, target_label=nz.display_url(target), url_status="موجود" if exists else "پیشنهادی", section=section, fresh=_slug(item["primary"], folders.get(DEFAULT_SECTION[bucket], "")),
                    work_type=edits.get("work_type") or work, position=rank, confidence=confidence, notes="؛ ".join(notes),
                    current_ranking_url=top["label"] if top else "")
        item.setdefault("issues", [])
    blind = [c for c in clusters if "no_data" in c["issues"]]
    if len(blind) * 2 > len(clusters):  # حجم بیشتر بانک گرفته نشده؛ این پرسش تک‌تک خوشه‌ها نیست و کیورد مپ یک بار می‌گوید
        for item in blind:
            item["issues"].remove("no_data")
        issues = [i for i in issues if i["type"] != "no_data"]
    return issues
