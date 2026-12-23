"""اجرای بستهٔ زمینه با API مدل، در پس‌زمینه. جواب کامل مثل جواب چسبانده‌شده در پروژه ذخیره می‌شود.

اجراها فقط در حافظه‌اند؛ با راه‌اندازی دوبارهٔ سرور اجرای نیمه‌کاره از بین می‌رود، ولی جواب‌های ذخیره‌شده می‌مانند.
"""
from __future__ import annotations

import secrets
import sys
import threading
import time

import models
import tasks
import workspace as ws

TOGETHER = 3  # چند اجرا هم‌زمان؛ سرور کوچک است و هر اجرا هزینه دارد
LONGEST = 1800
KEEP = 40
_runs: dict[str, dict] = {}
_lock = threading.RLock()


def _public(run: dict) -> dict:
    out = {k: run[k] for k in ("id", "playbook", "subject", "provider", "model", "status", "chars", "usage", "message", "answer", "imported")}
    return {**out, "title": models.PROVIDERS[run["provider"]]["title"], "seconds": int((run["ended"] or time.time()) - run["at"]), "text": run["text"] if run["status"] == "cut" else ""}


def view(slug: str, playbook: str) -> list[dict]:
    with _lock:
        return [_public(r) for r in reversed(_runs.values()) if r["slug"] == slug and r["playbook"] == playbook]


def start(slug: str, provider: str, prompt: str, playbook: str, subject: str, cluster: str = "") -> dict:
    if provider not in models.PROVIDERS:
        raise ws.WorkspaceError("این مدل شناخته نشد.")
    info = models.connected().get(provider)
    if not info:
        raise ws.WorkspaceError(f"کلید API برای {models.PROVIDERS[provider]['title']} ثبت نشده است.")
    with _lock:
        active = [r for r in _runs.values() if r["status"] == "running"]
        same = next((r for r in active if (r["slug"], r["playbook"], r["subject"]) == (slug, playbook, subject)), None)
        if same:  # کلیک دوم یا تب دوم نباید دوباره هزینه بسازد
            return _public(same)
        if len(active) >= TOGETHER:
            raise ws.WorkspaceError(f"الان {len(active)} جواب در حال ساخته شدن است. یکی که تمام شد دوباره بزنید.")
        for old in [i for i, r in _runs.items() if r["status"] != "running"][:max(0, len(_runs) - KEEP + 1)]:
            del _runs[old]
        run = {"id": secrets.token_hex(6), "slug": slug, "provider": provider, "model": info["name"], "playbook": playbook[:60], "subject": subject.strip()[:500], "cluster": cluster,
               "status": "running", "at": time.time(), "ended": 0, "chars": 0, "text": "", "usage": None, "message": "", "answer": "", "imported": False, "stop": False}
        _runs[run["id"]] = run
    threading.Thread(target=_work, args=(run, prompt), daemon=True).start()
    return _public(run)


def _work(run: dict, prompt: str) -> None:
    parts, status, message, answer = [], "", "", ""
    try:
        for kind, *value in models.ask(run["provider"], prompt):
            if run["stop"]:
                status = "stopped"
                break
            if kind == "text":
                parts.append(value[0])
                run["chars"] += len(value[0])
            elif kind == "usage":
                run["usage"] = value
            elif kind == "end":
                status = value[0]
            if time.time() - run["at"] > LONGEST:
                status, message = "cut", "ساخت جواب بیش از ۳۰ دقیقه طول کشید و متوقف شد."
                break
        text = "".join(parts).strip()
        if status == "ok" and text:
            kept = tasks.keep(run["slug"], run["playbook"], run["subject"], text, run["cluster"], by=models.PROVIDERS[run["provider"]]["title"])
            answer, status = kept["id"], "done"
            message = f"متن صفحه از جواب خوانده نشد: {kept['problem']}" if kept.get("content") == "unread" else ""
        elif status == "refused":
            status, message = "failed", "مدل به این درخواست جواب نداد. مدل دیگری را امتحان کنید."
        elif status == "cut":
            message = message or "جواب به سقف طول مدل رسید و ناقص ماند."
        elif status == "ok":
            status, message = "failed", "مدل متنی برنگرداند. دوباره امتحان کنید."
        elif status != "stopped":
            status, message = "cut", "ارتباط پیش از تمام شدن جواب قطع شد."
    except ws.WorkspaceError as exc:
        status, message = "cut", str(exc)
    except Exception as exc:  # noqa: BLE001 - هر خطایی باید اجرا را ببندد، وگرنه برای همیشه «در حال ساختن» می‌ماند
        sys.stderr.write(f"run {run['provider']}: {type(exc).__name__}\n")
        status, message = "cut", "ارتباط پیش از تمام شدن جواب قطع شد."
    text = "".join(parts).strip()
    with _lock:
        # متن نیمه‌کاره هم نشان داده می‌شود، چون کاربر هزینه‌اش را داده است
        run.update(status="failed" if status == "cut" and not text else status, message=message, answer=answer, text=text if status == "cut" else "", ended=time.time())


def change(slug: str, action: str, run_id: str) -> dict:
    """stop اجرا را متوقف می‌کند، drop نتیجه را از صفحه برمی‌دارد، imported یعنی جدولش وارد شد."""
    with _lock:
        run = _runs.get(run_id)
        if not run or run["slug"] != slug:
            raise ws.WorkspaceError("این اجرا دیگر در حافظهٔ سرور نیست.")
        if action == "stop":
            run["stop"] = True
        elif action == "imported":
            run["imported"] = True
        elif run["status"] != "running":
            del _runs[run_id]
        return {"ok": True}
