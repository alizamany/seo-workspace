"""نسخهٔ پشتیبان پروژه‌ها در یک ZIP و برگرداندن آن. رمزها، کلیدها، کاربران و اتصال سایت‌ها هیچ‌وقت در ZIP نیستند.

برگرداندن فقط پروژه‌ای را اضافه می‌کند که در ابزار نیست؛ پروژهٔ موجود بازنویسی یا حذف نمی‌شود.
"""
from __future__ import annotations

import io
import json
import secrets
import shutil
import zipfile
from pathlib import PurePosixPath

import workspace as ws

SUFFIXES = {".json", ".md", ".html", ".csv", ".txt", ".xml", ".png", ".jpg", ".jpeg", ".webp", ".gif"}
MAX_FILES, MAX_SIZE = 20_000, 150 * 1024 * 1024
NOTE = """نسخهٔ پشتیبان SEO Workspace

پوشهٔ projects همهٔ پروژه‌ها را دارد: زمینه و قوانین، دادهٔ سرچ کنسول، بانک کلمات، ساختار، متن‌ها و تصویرها.
رمزها، کلیدهای API، کاربران و اتصال وردپرس در این فایل نیستند و بعد از برگرداندن باید دوباره وارد شوند.
برای برگرداندن: در ابزار، نسخهٔ پشتیبان ← برگرداندن.
"""


def _files(slug: str) -> list:
    """فایل‌های یک پروژه بدون فایل پنهان و پیوند؛ راز پروژه‌ها بیرون از پوشهٔ خودشان است، ولی چیزی که با نقطه شروع شود هم برداشته نمی‌شود."""
    base = ws.project_dir(slug)
    found = [p for p in sorted(base.rglob("*")) if p.is_file() and not p.is_symlink()]
    return [(p, p.relative_to(base)) for p in found if not any(part.startswith(".") for part in p.relative_to(base).parts) and p.suffix.lower() in SUFFIXES]


def make(slugs: list[str]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as pack:
        pack.writestr("README.txt", NOTE)
        for slug in slugs:
            for path, name in _files(slug):
                pack.write(path, f"projects/{slug}/{name.as_posix()}")
    return out.getvalue()


def _entries(pack: zipfile.ZipFile) -> dict[str, list]:
    """فایل‌های هر پروژه در ZIP؛ مسیر مشکوک کل کار را رد می‌کند، چون یعنی فایل دست‌کاری شده است."""
    infos = [i for i in pack.infolist() if not i.is_dir()]
    if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_SIZE:
        raise ws.WorkspaceError("این فایل بزرگ‌تر از حد مجاز است.")
    out: dict[str, list] = {}
    for info in infos:
        parts = PurePosixPath(info.filename).parts
        if parts[:1] != ("projects",) or len(parts) < 3:
            continue
        if ".." in parts or "\\" in info.filename or any(p.startswith(".") for p in parts) or not ws.SLUG_RE.match(parts[1]) or PurePosixPath(info.filename).suffix.lower() not in SUFFIXES:
            raise ws.WorkspaceError(f"مسیر «{info.filename[:120]}» در این فایل مجاز نیست.")
        out.setdefault(parts[1], []).append((info, parts[2:]))
    return out


def _project(pack: zipfile.ZipFile, slug: str, files: list) -> dict | None:
    info = next((i for i, rest in files if rest == ("project.json",)), None)
    try:
        project = json.loads(pack.read(info)) if info else None
    except ValueError:
        project = None
    good = isinstance(project, dict) and all(isinstance(project.get(k), str) for k in ("name", "site_url", "language"))
    return project if good and project["language"] in ws.LANGUAGES else None


def restore(data: bytes) -> dict:
    try:
        pack = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ws.WorkspaceError("این فایل ZIP سالمی نیست.") from None
    added, kept, broken = [], [], []
    with pack:
        projects = _entries(pack)
        if not projects:
            raise ws.WorkspaceError("پروژه‌ای در این فایل پیدا نشد. همان ZIP دانلودشده از «نسخهٔ پشتیبان» را بدهید.")
        for slug, files in projects.items():
            target = ws.PROJECTS / slug
            project = _project(pack, slug, files)
            if target.exists():
                kept.append((project or {}).get("name") or slug)
                continue
            if not project:
                broken.append(slug)
                continue
            # اول در پوشهٔ موقت باز می‌شود تا قطع شدن وسط کار، پروژهٔ نیمه‌کاره به جا نگذارد
            room = ws.PROJECTS / f".restore-{secrets.token_hex(4)}"
            try:
                for info, rest in files:
                    path = room.joinpath(*rest)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(pack.read(info))
                room.rename(target)
            finally:
                shutil.rmtree(room, ignore_errors=True)
            added.append(project["name"])
    return {"added": added, "kept": kept, "broken": broken}
