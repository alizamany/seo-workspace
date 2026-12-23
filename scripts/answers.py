"""جواب‌های مدل که در پروژه نگه داشته شده‌اند: چسبانده‌شده، ساخته‌شده با API، یا فرستاده‌شده از کانکتور."""
from __future__ import annotations

import json
import secrets
import threading
from datetime import datetime, timezone

import render_html
import workspace as ws

MAX_TEXT = 200_000
MAX_KEPT = 600
MAX_FEEDBACK = 4000
_lock = threading.RLock()


def load(slug: str) -> list[dict]:
    path = ws.project_dir(slug) / "answers.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else []


def _save(slug: str, items: list[dict]) -> None:
    ws.write_text(ws.project_dir(slug) / "answers.json", json.dumps(items, ensure_ascii=False, indent=1) + "\n")


def add(slug: str, playbook: str, subject: str, text: str, **more) -> dict:
    """more: ‏by نام مدل یا برنامه، app اگر از کانکتور آمده، held اگر جدولش وارد نشده، cluster خوشهٔ بریف."""
    text = text.strip()
    if not text:
        raise ws.WorkspaceError("اول جواب مدل را بچسبانید.")
    if len(text) > MAX_TEXT:
        raise ws.WorkspaceError("متن بیش از اندازه بلند است.")
    with _lock:
        items = load(slug)
        if len(items) >= MAX_KEPT:
            raise ws.WorkspaceError(f"سقف جواب‌های ذخیره‌شده {MAX_KEPT} مورد است؛ چند جواب قدیمی را حذف کنید.")
        items.insert(0, {"id": secrets.token_hex(6), "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "playbook": playbook[:60], "subject": subject.strip()[:500], "text": text, **{k: v for k, v in more.items() if v}})
        _save(slug, items)
        return {"id": items[0]["id"]}


def _of(answer: dict, playbook: str, cluster: str, subject: str) -> bool:
    """جواب همین تسک برای همین صفحه؛ صفحه با خوشه‌اش شناخته می‌شود و بقیهٔ تسک‌ها با موضوعشان."""
    if answer["playbook"] != playbook:
        return False
    return answer["cluster"] == cluster if cluster and answer.get("cluster") else answer["subject"] == subject.strip()[:500]


def find(slug: str, answer_id: str) -> dict:
    found = next((a for a in load(slug) if a["id"] == answer_id), None)
    if not found:
        raise ws.WorkspaceError("این جواب در پروژه پیدا نشد؛ صفحه را تازه کنید.")
    return found


def latest(slug: str, playbook: str, cluster: str = "", subject: str = "") -> dict | None:
    return next((a for a in load(slug) if _of(a, playbook, cluster, subject)), None)


def feedback(slug: str, answer_id: str, text: str) -> dict:
    """بازخورد کاربر کنار همان جواب می‌ماند تا نسخهٔ بعدی برسد. متن خالی یعنی برداشتن بازخورد."""
    with _lock:
        items = load(slug)
        found = next((a for a in items if a["id"] == answer_id), None)
        if not found:
            raise ws.WorkspaceError("این جواب در پروژه پیدا نشد؛ صفحه را تازه کنید.")
        found.pop("feedback", None)
        if text.strip():
            found["feedback"] = {"text": text.strip()[:MAX_FEEDBACK], "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        _save(slug, items)
        return found


def waiting(slug: str) -> dict[str, list[str]]:
    """صفحه‌هایی که کاربر روی آخرین جوابشان بازخورد نوشته: شناسهٔ خوشه و تسک‌هایش."""
    seen, out = set(), {}
    for a in load(slug):
        key = (a["playbook"], a.get("cluster"))
        if a.get("cluster") and key not in seen:
            seen.add(key)
            if a.get("feedback"):
                out.setdefault(a["cluster"], []).append(a["playbook"])
    return out


def remove(slug: str, answer_id: str) -> dict:
    with _lock:
        _save(slug, [a for a in load(slug) if a["id"] != answer_id])
        return {"ok": True}


def news(slug: str) -> dict | None:
    """آخرین جوابی که یک برنامه از بیرون فرستاده است، تا داشبورد خبر بدهد."""
    return next(({k: v for k, v in a.items() if k != "text"} for a in load(slug) if a.get("app")), None)


def view(slug: str, playbook: str) -> list[dict]:
    return [{**a, "html": render_html.to_html(render_html.unwrap(a["text"]))} for a in load(slug) if a["playbook"] == playbook]
