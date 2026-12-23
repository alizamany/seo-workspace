"""جواب‌هایی که کاربر از Claude یا Gemini گرفته و در پروژه نگه داشته است."""
from __future__ import annotations

import json
import secrets
import threading
from datetime import datetime, timezone

import render_html
import workspace as ws

MAX_TEXT = 200_000
MAX_KEPT = 200
_lock = threading.RLock()


def load(slug: str) -> list[dict]:
    path = ws.project_dir(slug) / "answers.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else []


def _save(slug: str, items: list[dict]) -> None:
    ws.write_text(ws.project_dir(slug) / "answers.json", json.dumps(items, ensure_ascii=False, indent=1) + "\n")


def add(slug: str, playbook: str, subject: str, text: str) -> dict:
    text = text.strip()
    if not text:
        raise ws.WorkspaceError("اول جواب مدل را بچسبانید.")
    if len(text) > MAX_TEXT:
        raise ws.WorkspaceError("متن بیش از اندازه بلند است.")
    with _lock:
        items = load(slug)
        if len(items) >= MAX_KEPT:
            raise ws.WorkspaceError(f"سقف جواب‌های ذخیره‌شده {MAX_KEPT} مورد است؛ چند جواب قدیمی را حذف کنید.")
        items.insert(0, {"id": secrets.token_hex(6), "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "playbook": playbook[:60], "subject": subject.strip()[:500], "text": text})
        _save(slug, items)
        return {"id": items[0]["id"]}


def remove(slug: str, answer_id: str) -> dict:
    with _lock:
        _save(slug, [a for a in load(slug) if a["id"] != answer_id])
        return {"ok": True}


def view(slug: str, playbook: str) -> list[dict]:
    return [{**a, "html": render_html.to_html(a["text"])} for a in load(slug) if a["playbook"] == playbook]
