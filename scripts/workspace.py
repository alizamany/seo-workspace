"""فضای کار روی دیسک: مسیرها، تنظیمات، پروژه‌ها و اسنپ‌شات‌ها."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

CODE = Path(__file__).resolve().parent.parent
ROOT = Path(os.environ.get("SEO_WORKSPACE_ROOT") or CODE)
PROJECTS = ROOT / "projects"
EXPORTS = ROOT / "exports"
PLAYBOOKS = ROOT / "playbooks"
TEMPLATES = ROOT / "templates"

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")
SITE_RE = re.compile(r"^(sc-domain:[^\s/]+|https?://\S+/)$")
EDITABLE = ("context.md", "rules.md")
MODES = {"new": "شروع از صفر", "optimize": "بهینه‌سازی سایت موجود"}
LANGUAGES = {"fa": "فارسی", "de": "آلمانی", "en": "انگلیسی"}


class WorkspaceError(Exception):
    """خطای قابل نمایش به کاربر."""


def env(name: str, default: str = "") -> str:
    """مقدار از متغیر محیطی یا فایل .env (هر بار تازه خوانده می‌شود)."""
    if os.environ.get(name):
        return os.environ[name].strip()
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text("utf-8-sig").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() == name:
                return value.strip().strip("\"'") or default
    return default


_connections_lock = threading.Lock()


def connections() -> dict:
    """اتصال‌هایی که از داشبورد ذخیره شده‌اند. مقدارها محرمانه‌اند و به مرورگر برنمی‌گردند."""
    path = ROOT / ".connections.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else {}


def save_connection(server: str, url: str, header: str, grant: dict | None = None, replaces: dict | None = None) -> None:
    """grant توکن ورود مرورگری است. با replaces فقط وقتی ذخیره می‌شود که در این فاصله اتصال عوض نشده باشد."""
    with _connections_lock:
        data = connections()
        if replaces is not None and data.get(server, {}).get("grant") != replaces:
            return
        data[server] = {"url": url, "header": header, **({"grant": grant} if grant else {})}
        write_secret(ROOT / ".connections.json", data)


def write_secret(path: Path, data: dict) -> None:
    """نوشتن اتمیک فایلی که فقط صاحب برنامه اجازهٔ خواندنش را دارد."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.unlink(missing_ok=True)
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
    tmp.replace(path)


def write_text(path: Path, text: str) -> None:
    """نوشتن اتمیک تا قطع شدن برنامه فایل نیمه‌کاره نسازد."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    tmp.replace(path)


def seed() -> None:
    """روی سرور، داده جدا از کد است: فایل‌های پایه کپی و با نسخهٔ تازه به‌روز می‌شوند.

    فایلی که کاربر تغییر داده دست نمی‌خورد. در اولین اجرا که سابقه‌ای نیست، از نسخهٔ متفاوت یک .bak می‌ماند.
    """
    if ROOT.resolve() == CODE:
        return
    record = ROOT / ".seeded.json"
    known = json.loads(record.read_text("utf-8")) if record.exists() else {}
    first = not known
    for source in [CODE / "AGENTS.md", *(p for d in ("playbooks", "templates", "projects/sample-site") for p in sorted((CODE / d).rglob("*")))]:
        if not source.is_file():
            continue
        name = source.relative_to(CODE).as_posix()
        target, fresh = ROOT / name, hashlib.sha256(source.read_bytes()).hexdigest()
        if target.exists():
            current = hashlib.sha256(target.read_bytes()).hexdigest()
            if current != fresh and first and not name.startswith("projects/"):
                shutil.copyfile(target, target.with_name(target.name + ".bak"))
            elif current != fresh and known.get(name) != current:
                continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        known[name] = fresh
    write_text(record, json.dumps(known, indent=1))


# ---------- پروژه‌ها ----------

def project_dir(slug: str) -> Path:
    if not SLUG_RE.match(slug or ""):
        raise WorkspaceError("شناسهٔ پروژه فقط می‌تواند حروف کوچک انگلیسی، عدد و خط تیره داشته باشد.")
    path = PROJECTS / slug
    if not (path / "project.json").exists():
        raise WorkspaceError(f"پروژه‌ای با شناسهٔ «{slug}» پیدا نشد.")
    return path


def load_project(slug: str) -> dict:
    data = json.loads((project_dir(slug) / "project.json").read_text("utf-8"))
    return {"country": "", "brand_terms": [], "language": "fa", "min_impressions": 30, "mode": "", "gsc": True,
            "work_started": "", "seeds": [], "competitors": [], "auto_fetch": True, **data, "slug": slug}


def list_projects() -> list[dict]:
    if not PROJECTS.exists():
        return []
    found = [load_project(p.parent.name) for p in PROJECTS.glob("*/project.json") if SLUG_RE.match(p.parent.name)]
    return sorted(found, key=lambda p: (p.get("sample", False), p["name"]))


NO_DOMAIN = "هنوز دامنه ندارد"


def placeholder(data: dict) -> str:
    return f"sc-domain:{data['slug']}.example"


def address(project: dict) -> str:
    """آدرس سایت برای خواندن آدم و مدل."""
    return NO_DOMAIN if project.get("no_domain") else project["site_url"]


def need_domain(project: dict) -> None:
    if project.get("no_domain"):
        raise WorkspaceError("این پروژه هنوز دامنه ندارد. بعد از گرفتن دامنه، آن را در «زمینه و قوانین» بنویسید.")


def _clean_settings(data: dict) -> dict:
    name = str(data.get("name", "")).strip()
    site = str(data.get("site_url", "")).strip()
    gsc = data.get("gsc", True) not in (False, "", "no")
    # پروژه‌ای که هنوز دامنه ندارد یک نشانی موقت می‌گیرد؛ با نوشتن دامنه کنار می‌رود
    pending = bool(data.get("no_domain")) and site in ("", placeholder(data))
    if pending:
        site, gsc = placeholder(data), False
    if not gsc and not site.startswith("sc-domain:"):
        # بدون سرچ کنسول، دامنهٔ ساده کافی است
        host = re.sub(r"^https?://", "", site.lower()).split("/")[0].removeprefix("www.")
        site = f"sc-domain:{host}" if re.fullmatch(r"[^\s.:]+(\.[^\s.:]+)+", host) else ""
        if not site:
            raise WorkspaceError("دامنهٔ سایت را بنویسید، مثل example.com. اگر هنوز نهایی نیست، نام احتمالی کافی است و بعداً عوض می‌شود.")
    mode = data.get("mode") or ""
    if mode and mode not in MODES:
        raise WorkspaceError("مسیر پروژه شناخته نشد.")
    started = str(data.get("work_started") or "").strip()
    try:
        started = date.fromisoformat(started).isoformat() if started else ""
    except ValueError:
        raise WorkspaceError("تاریخ شروع کار معتبر نیست.") from None
    country = re.sub(r"\s", "", str(data.get("country", ""))).lower()
    language = data.get("language", "fa")
    if not name:
        raise WorkspaceError("نام پروژه را بنویسید.")
    if not SITE_RE.match(site):
        raise WorkspaceError("آدرس Property باید دقیقاً مثل سرچ کنسول باشد: sc-domain:example.com یا https://example.com/")
    if country and not re.match(r"^[a-z]{3}(,[a-z]{3})*$", country):
        raise WorkspaceError("کشور را با کد سه‌حرفی بنویسید، مثل irn یا deu,aut,che.")
    if language not in LANGUAGES:
        raise WorkspaceError("زبان خروجی باید fa، de یا en باشد.")
    terms = data.get("brand_terms") or []
    if isinstance(terms, str):
        terms = re.split(r"[,،\n]", terms)
    try:
        minimum = max(0, int(data.get("min_impressions") or 30))
    except (TypeError, ValueError):
        raise WorkspaceError("حداقل نمایش باید عدد باشد.") from None
    return {"name": name, "site_url": site, "language": language, "country": country,
            "brand_terms": [t.strip() for t in terms if t.strip()], "min_impressions": minimum,
            "mode": mode, "gsc": gsc, **({"no_domain": True} if pending else {}), "work_started": started, "auto_fetch": data.get("auto_fetch", True) not in (False, "", "no"), **{k: [str(v) for v in data.get(k) or []] for k in ("seeds", "competitors")}}


RESERVED = ("new", "connections", "home", "account", "users", "join")  # صفحه‌های خود برنامه


def _free_slug(site: str) -> str:
    """نام پوشه از روی دامنه، وقتی کاربر چیزی ننوشته است."""
    host = re.sub(r"^(sc-domain:|https?://)", "", site.strip().lower()).split("/")[0].removeprefix("www.")
    base = re.sub(r"[^a-z0-9]+", "-", host.rpartition(".")[0]).strip("-")[:40] or "project"
    names = (base, *(f"{base}-{n}" for n in range(2, 1000)))
    return next(n for n in names if n not in RESERVED and not (PROJECTS / n).exists())


def check_new(data: dict) -> tuple[str, dict]:
    """همهٔ بررسی‌های پیش از ساخت، بدون نوشتن چیزی."""
    slug = str(data.get("slug", "")).strip() or _free_slug(str(data.get("site_url") or ""))
    data = {**data, "slug": slug}
    if not SLUG_RE.match(slug):
        raise WorkspaceError("شناسهٔ پوشه فقط حروف کوچک انگلیسی، عدد و خط تیره می‌پذیرد؛ مثل my-client.")
    if slug in RESERVED:
        raise WorkspaceError("این نام برای خود برنامه رزرو شده است.")
    settings = _clean_settings(data)
    if (PROJECTS / slug).exists():
        raise WorkspaceError(f"پوشهٔ «{slug}» از قبل وجود دارد.")
    return slug, settings


def create_project(data: dict) -> dict:
    slug, settings = check_new(data)
    path = PROJECTS / slug
    (path / "snapshots").mkdir(parents=True)
    for name in EDITABLE:
        text = (TEMPLATES / name).read_text("utf-8")
        text = (text.replace("{{name}}", settings["name"]).replace("{{site_url}}", address(settings))
                .replace("{{language}}", LANGUAGES[settings["language"]])
                .replace("{{date}}", datetime.now().strftime("%Y-%m-%d")))
        write_text(path / name, text)
    write_text(path / "project.json", json.dumps(settings, ensure_ascii=False, indent=2) + "\n")
    return load_project(slug)


def update_project(slug: str, data: dict) -> dict:
    current = load_project(slug)
    settings = _clean_settings({**current, **data})
    if settings["site_url"] != current["site_url"] and list_snapshots(slug):
        raise WorkspaceError("این پروژه دادهٔ ذخیره‌شده دارد؛ برای Property دیگر یک پروژهٔ تازه بسازید تا داده‌ها قاطی نشوند.")
    if current.get("sample"):
        settings["sample"] = True
    write_text(project_dir(slug) / "project.json", json.dumps(settings, ensure_ascii=False, indent=2) + "\n")
    if address(settings) != address(current):
        text = read_doc(slug, "context.md")
        write_doc(slug, "context.md", text.replace(f"`{address(current)}`", f"`{address(settings)}`"))
    return load_project(slug)


def read_doc(slug: str, name: str) -> str:
    if name not in EDITABLE:
        raise WorkspaceError("این فایل قابل خواندن از داشبورد نیست.")
    path = project_dir(slug) / name
    return path.read_text("utf-8-sig") if path.exists() else ""


def write_doc(slug: str, name: str, text: str) -> None:
    if name not in EDITABLE:
        raise WorkspaceError("این فایل قابل ویرایش از داشبورد نیست.")
    write_text(project_dir(slug) / name, text.replace("\r\n", "\n"))


def add_rules(slug: str, text: str) -> None:
    """نکته‌هایی که کاربر در بازخورد نوشته و می‌خواهد در کارهای بعدی پروژه هم رعایت شوند."""
    head, doc = "## نکته‌های بازخورد", read_doc(slug, "rules.md").rstrip()
    fresh = [f"- {line}" for raw in text.splitlines() if (line := raw.strip(" -*•\t").strip()) and f"- {line}" not in doc.splitlines()]
    if not fresh:
        return
    lines = "\n".join(fresh)
    write_doc(slug, "rules.md", (doc.replace(head, f"{head}\n\n{lines}", 1).replace(f"{lines}\n\n- ", f"{lines}\n- ", 1) if head in doc else f"{doc}\n\n{head}\n\n{lines}").strip() + "\n")


def agents_md() -> str:
    path = ROOT / "AGENTS.md"
    return path.read_text("utf-8-sig") if path.exists() else ""


# ---------- اسنپ‌شات‌ها (کش محلی) ----------

def args_key(tool: str, args: dict) -> str:
    raw = json.dumps([tool, args], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:12]


def save_snapshot(slug: str, kind: str, tool: str, args: dict, data: dict, source: str, **extra) -> dict:
    now = datetime.now(timezone.utc)
    # کلید محتوا برای واردشده‌ها، تا دو خروجی متفاوت روی هم نیفتند
    key = args_key(tool, args if source == "mcp" else {"imported": data})
    meta = {"kind": kind, "tool": tool, "args": args, "key": key, "source": source,
            "fetched_at": now.isoformat(timespec="seconds"), **extra}
    path = project_dir(slug) / "snapshots" / now.strftime("%Y-%m-%d") / f"{now.strftime('%H%M%S')}_{kind}_{key}.json"
    write_text(path, json.dumps({"meta": meta, "data": data}, ensure_ascii=False, indent=1))
    return {"meta": meta, "data": data, "file": path.name}


def detect_kind(data: dict) -> tuple[str, str]:
    if "striking_distance" in data:
        return "opportunities", "gsc_opportunities"
    if "totals_current" in data:
        rows = [r for key in ("losers", "winners", "lost", "new") for r in data.get(key, [])]
        if not rows:
            raise WorkspaceError("خروجی مقایسه هیچ ردیفی ندارد.")
        return ("compare_page" if "page" in rows[0] else "compare_query"), "gsc_compare_periods"
    rows = data.get("top_rows") or []
    if rows and "date" in rows[0]:
        return "daily", "gsc_query"
    if rows and "query" in rows[0] and "page" in rows[0]:
        return "query_page", "gsc_query"
    if rows and "page" in rows[0] and set(rows[0]) <= {"page", "clicks", "impressions", "ctr", "position"} and not data.get("filters"):
        return "pages", "gsc_query"
    raise WorkspaceError("نوع خروجی شناخته نشد. فقط خروجی خام compare_periods، opportunities و query (با date، page یا query+page) پذیرفته می‌شود.")


def list_snapshots(slug: str) -> list[dict]:
    """همهٔ اسنپ‌شات‌ها، تازه‌ترین اول. JSON خام MCP که دستی در پوشه گذاشته شده هم خوانده می‌شود."""
    out = []
    base = project_dir(slug) / "snapshots"
    for path in base.rglob("*.json"):
        try:
            snap = json.loads(path.read_text("utf-8-sig"))
            if "meta" not in snap:
                kind, tool = detect_kind(snap)
                saved = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")
                snap = {"meta": {"kind": kind, "tool": tool, "args": {}, "source": "file", "fetched_at": saved}, "data": snap}
            data, kind = snap["data"], snap["meta"]["kind"]
            snap["meta"]["fetched_at"], data["site_url"]
            (data["current"], data["previous"]) if kind.startswith("compare") else data["range"]
        except (ValueError, KeyError, TypeError, WorkspaceError):
            continue
        snap["file"] = path.relative_to(base).as_posix()
        out.append(snap)
    return sorted(out, key=lambda s: s["meta"]["fetched_at"], reverse=True)


def cached(slug: str, tool: str, args: dict) -> dict | None:
    try:
        ttl = float(env("CACHE_TTL_HOURS", "24"))
    except ValueError:
        ttl = 24.0
    key, oldest = args_key(tool, args), datetime.now(timezone.utc) - timedelta(hours=ttl)
    for snap in list_snapshots(slug):
        if snap["meta"].get("key") == key and datetime.fromisoformat(snap["meta"]["fetched_at"]) >= oldest:
            return snap
    return None
