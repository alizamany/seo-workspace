"""کاربرها، نشست‌های ورود و لینک‌های دعوت. رمز فقط به شکل scrypt و توکن‌ها فقط به شکل هش ذخیره می‌شوند.

    python scripts/users.py --reset ali      لینک یک‌بارمصرف برای رمز تازه (وقتی مدیر رمزش را گم کرده)
    python scripts/users.py --list
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import re
import secrets
import sys
import threading
import time

import workspace as ws

ROLES = {"admin": "مدیر", "editor": "همکار", "viewer": "فقط دیدن"}
RANK = {"viewer": 0, "editor": 1, "admin": 2}
MIN_PASSWORD = 10
SESSION_DAYS = 30
INVITE_DAYS, RESET_DAYS = 7, 1
KEY_DAYS, MAX_KEYS = 90, 10  # کلید برنامه‌ها بعد از ۹۰ روز بی‌استفاده باطل می‌شود
MAX_FAILS, FAIL_WINDOW = 10, 900
LOCAL = {"username": "", "name": "", "role": "admin", "projects": ["*"], "must_change": False}  # اجرای لوکال بدون ورود
_lock = threading.RLock()
_hashing = threading.BoundedSemaphore(2)  # هر scrypt حدود ۱۶ مگابایت حافظه می‌گیرد
_fails: dict[str, list[float]] = {}


class Denied(ws.WorkspaceError):
    status = 403


class TooMany(ws.WorkspaceError):
    status = 429


def _read(name: str, empty: dict) -> dict:
    path = ws.ROOT / name
    return json.loads(path.read_text("utf-8")) if path.exists() else empty


def _users() -> dict:
    return _read(".users.json", {"users": {}, "links": {}})


def _save(data: dict) -> None:
    ws.write_secret(ws.ROOT / ".users.json", data)


def _sessions() -> dict:
    return _read(".sessions.json", {})


def _save_sessions(data: dict) -> None:
    ws.write_secret(ws.ROOT / ".sessions.json", {k: v for k, v in data.items() if v["until"] > time.time()})


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _scrypt(password: str, salt: str) -> str:
    with _hashing:
        return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1, dklen=32).hex()


def _secret(password: str) -> dict:
    salt = secrets.token_hex(16)
    return {"salt": salt, "hash": _scrypt(password, salt)}


def _username(value) -> str:
    name = str(value or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._@+-]{2,63}", name):
        raise ws.WorkspaceError("نام کاربری حداقل ۳ نویسه و فقط با حروف انگلیسی، عدد و . _ - @ باشد. ایمیل هم می‌شود.")
    return name


def _password(value, username: str) -> str:
    text = str(value or "")
    if len(text) < MIN_PASSWORD or len(text) > 200:
        raise ws.WorkspaceError(f"رمز باید حداقل {MIN_PASSWORD} نویسه باشد.")
    if text.lower() == username or len(set(text)) < 5:
        raise ws.WorkspaceError("این رمز خیلی ساده است؛ یک عبارت چندکلمه‌ای انتخاب کنید.")
    return text


def _access(role, projects) -> dict:
    if role not in ROLES:
        raise ws.WorkspaceError("نقش کاربر شناخته نشد.")
    known = {p["slug"] for p in ws.list_projects()}
    chosen = ["*"] if role == "admin" or projects in ("*", ["*"]) else [p for p in projects or [] if p in known]
    if not chosen:
        raise ws.WorkspaceError("دست‌کم یک پروژه برای این کاربر انتخاب کنید.")
    return {"role": role, "projects": chosen}


def public(username: str, user: dict) -> dict:
    return {"username": username, "name": user.get("name") or username, "role": user["role"], "projects": user["projects"], "must_change": bool(user.get("must_change"))}


def ensure_first(password: str) -> None:
    """اولین مدیر با رمز سرور ساخته می‌شود و در اولین ورود نام کاربری و رمز خودش را می‌گذارد."""
    with _lock:
        data = _users()
        if not data["users"]:
            data["users"]["admin"] = {"name": "", **_secret(password), "role": "admin", "projects": ["*"], "must_change": True, "created": int(time.time())}
            _save(data)


# ---------- ورود ----------

def login(username: str, password: str, address: str = "") -> str:
    now = time.time()
    with _lock:
        recent = [t for t in _fails.get(address, []) if t > now - FAIL_WINDOW]
        _fails[address] = recent
        if len(recent) >= MAX_FAILS:
            raise TooMany("تلاش ناموفق زیاد بود؛ ۱۵ دقیقه بعد دوباره امتحان کنید.")
        for old in [a for a, times in _fails.items() if not times or times[-1] < now - FAIL_WINDOW]:
            del _fails[old]
        user = _users()["users"].get(str(username or "").strip().lower())
    # برای نام کاربری ناموجود هم همان محاسبه انجام می‌شود تا از زمان پاسخ معلوم نشود
    known = user or {"salt": "00" * 16, "hash": ""}
    if not hmac.compare_digest(_scrypt(str(password or "")[:200], known["salt"]), known["hash"]) or not user:
        with _lock:
            _fails.setdefault(address, []).append(now)
        raise Denied("نام کاربری یا رمز درست نیست.")
    with _lock:
        _fails.pop(address, None)
    return _open_session(str(username).strip().lower())


def _open_session(username: str) -> str:
    token = secrets.token_urlsafe(32)
    with _lock:
        data = _sessions()
        data[_digest(token)] = {"user": username, "until": time.time() + SESSION_DAYS * 86400}
        _save_sessions(data)
    return token


def who(token: str) -> dict | None:
    if not token:
        return None
    key = _digest(token)
    session = _sessions().get(key)
    if not session or session["until"] < time.time():
        return None
    user = _users()["users"].get(session["user"])
    if not user:
        return None
    if session["until"] - time.time() < (SESSION_DAYS - 1) * 86400:  # با استفادهٔ روزانه تمدید می‌شود
        with _lock:
            data = _sessions()
            if key in data:
                data[key]["until"] = time.time() + SESSION_DAYS * 86400
                _save_sessions(data)
    return public(session["user"], user)


def logout(token: str) -> None:
    with _lock:
        data = _sessions()
        if data.pop(_digest(token), None):
            _save_sessions(data)


def _close_sessions(username: str, keep: str = "") -> None:
    data = _sessions()
    _save_sessions({k: v for k, v in data.items() if v["user"] != username or (keep and k == _digest(keep))})


def can(user: dict, slug: str) -> bool:
    return "*" in user["projects"] or slug in user["projects"]


# ---------- حساب خود کاربر ----------

def change(username: str, given: dict, token: str = "") -> dict:
    """نام، نام کاربری و رمز. تغییر رمز بقیهٔ دستگاه‌ها را خارج می‌کند."""
    current = _users()["users"].get(username)
    if not current:
        raise Denied("این حساب پیدا نشد.")
    fresh = _username(given.get("username") or username)
    secret = _secret(_password(given["password"], fresh)) if given.get("password") else {}
    if current.get("must_change"):
        if not secret:
            raise ws.WorkspaceError("رمز تازه‌ای برای خودتان بگذارید.")
        if hmac.compare_digest(_scrypt(given["password"], current["salt"]), current["hash"]):
            raise ws.WorkspaceError("رمز تازه باید با رمز قبلی فرق داشته باشد.")
    elif (secret or fresh != username) and not hmac.compare_digest(_scrypt(str(given.get("current") or "")[:200], current["salt"]), current["hash"]):
        raise Denied("رمز فعلی درست نیست.")
    with _lock:
        data = _users()
        if username not in data["users"]:
            raise Denied("این حساب پیدا نشد.")
        if fresh != username and fresh in data["users"]:
            raise ws.WorkspaceError("این نام کاربری گرفته شده است.")
        user = data["users"].pop(username)
        user.update(secret, name=str(given.get("name", user.get("name")) or "").strip()[:80])
        if secret:
            user["must_change"] = False
        data["users"][fresh] = user
        for link in data["links"].values():
            if link.get("user") == username:
                link["user"] = fresh
        for key in data.get("keys", {}).values():
            if key["user"] == username:
                key["user"] = fresh
        _save(data)
        sessions = _sessions()
        for session in sessions.values():
            if session["user"] == username:
                session["user"] = fresh
        _save_sessions(sessions)
        if secret:
            _close_sessions(fresh, keep=token)
        return public(fresh, user)


# ---------- کلید برنامه‌ها (Antigravity) ----------

def _live(data: dict) -> dict:
    return {k: v for k, v in data.get("keys", {}).items() if (v["used"] or v["at"]) > time.time() - KEY_DAYS * 86400}


def keys(username: str) -> list[dict]:
    return [{"id": k[:16], "at": v["at"], "used": v["used"]} for k, v in _live(_users()).items() if v["user"] == username]


def add_key(username: str) -> str:
    """کلید فقط همین یک بار برگردانده می‌شود و فقط هش آن می‌ماند."""
    token = "sw_" + secrets.token_urlsafe(32)
    with _lock:
        data = _users()
        data["keys"] = _live(data)
        if sum(v["user"] == username for v in data["keys"].values()) >= MAX_KEYS:
            raise ws.WorkspaceError("تعداد کلیدها زیاد است؛ یکی از قبلی‌ها را باطل کنید.")
        data["keys"][_digest(token)] = {"user": username, "at": time.time(), "used": 0}
        _save(data)
    return token


def drop_key(username: str, key: str) -> dict:
    with _lock:
        data = _users()
        data["keys"] = {k: v for k, v in data.get("keys", {}).items() if not (v["user"] == username and len(key) == 16 and k.startswith(key))}
        _save(data)
        return {"ok": True}


def who_key(token: str, login: bool) -> dict | None:
    """صاحب کلید با نقش و پروژه‌های همین حالا؛ حذف یا محدود کردن کاربر فوراً روی کلیدش هم اثر دارد."""
    digest, data = _digest(token), _users()
    entry = _live(data).get(digest)
    if not entry:
        return None
    user = data["users"].get(entry["user"]) if login else LOCAL
    if not user or user.get("must_change"):
        return None
    if time.time() - entry["used"] > 3600:
        with _lock:
            data = _users()
            if digest in data.get("keys", {}):
                data["keys"][digest]["used"] = time.time()
                _save(data)
    return public(entry["user"], user)


# ---------- مدیریت کاربران ----------

def listing() -> dict:
    data = _users()
    return {"roles": ROLES, "users": [public(n, u) for n, u in sorted(data["users"].items())],
            "invites": [{"id": k[:16], "role": v["role"], "projects": v["projects"], "note": v.get("note", ""), "until": v["until"]}
                        for k, v in data["links"].items() if v["kind"] == "invite" and v["until"] > time.time()]}


def _link(entry: dict, days: int) -> str:
    token = secrets.token_urlsafe(24)
    data = _users()
    data["links"] = {k: v for k, v in data["links"].items() if v["until"] > time.time()}
    data["links"][_digest(token)] = {**entry, "until": time.time() + days * 86400}
    _save(data)
    return token


def invite(role: str, projects, note: str = "") -> str:
    with _lock:
        return _link({"kind": "invite", **_access(role, projects), "note": str(note or "").strip()[:80]}, INVITE_DAYS)


def cancel_invite(key: str) -> dict:
    with _lock:
        data = _users()
        data["links"] = {k: v for k, v in data["links"].items() if not (len(key) == 16 and k.startswith(key))}
        _save(data)
        return {"ok": True}


def reset(username: str) -> str:
    """لینک رمز تازه. رمز فعلی تا وقتی لینک استفاده نشود کار می‌کند."""
    with _lock:
        if username not in _users()["users"]:
            raise ws.WorkspaceError("این کاربر پیدا نشد.")
        return _link({"kind": "reset", "user": username}, RESET_DAYS)


def _find_link(data: dict, token: str) -> dict:
    link = data["links"].get(_digest(str(token or "")))
    if not link or link["until"] < time.time():
        raise Denied("این لینک منقضی شده یا قبلاً استفاده شده است. از مدیر لینک تازه بگیرید.")
    return link


def link_info(token: str) -> dict:
    link = _find_link(_users(), token)
    return {"kind": link["kind"], "username": link.get("user", ""), "role": ROLES[link["role"]] if link["kind"] == "invite" else ""}


def use_link(token: str, given: dict) -> str:
    """حساب تازه یا رمز تازه، و ورود همان لحظه. لینک یک‌بارمصرف است."""
    link = _find_link(_users(), token)
    username = link["user"] if link["kind"] == "reset" else _username(given.get("username"))
    secret = _secret(_password(given.get("password"), username))
    with _lock:
        data = _users()
        link = _find_link(data, token)
        if link["kind"] == "invite":
            if username in data["users"]:
                raise ws.WorkspaceError("این نام کاربری گرفته شده است.")
            data["users"][username] = {"name": str(given.get("name") or "").strip()[:80], **secret, "role": link["role"], "projects": link["projects"], "created": int(time.time())}
        elif username in data["users"]:
            data["users"][username].update(secret, must_change=False)
            data["keys"] = {k: v for k, v in data.get("keys", {}).items() if v["user"] != username}  # شاید حساب لو رفته باشد
            _close_sessions(username)
        else:
            raise Denied("این حساب دیگر وجود ندارد.")
        del data["links"][_digest(token)]
        _save(data)
        return _open_session(username)


def set_access(username: str, role: str, projects) -> dict:
    with _lock:
        access, data = _access(role, projects), _users()
        if username not in data["users"]:
            raise ws.WorkspaceError("این کاربر پیدا نشد.")
        data["users"][username].update(access)
        _keep_admin(data)
        _save(data)
        return {"ok": True}


def remove(username: str) -> dict:
    with _lock:
        data = _users()
        if data["users"].pop(username, None) is None:
            raise ws.WorkspaceError("این کاربر پیدا نشد.")
        _keep_admin(data)
        data["links"] = {k: v for k, v in data["links"].items() if v.get("user") != username}
        data["keys"] = {k: v for k, v in data.get("keys", {}).items() if v["user"] != username}
        _save(data)
        _close_sessions(username)
        return {"ok": True}


def _keep_admin(data: dict) -> None:
    if not any(u["role"] == "admin" for u in data["users"].values()):
        raise ws.WorkspaceError("دست‌کم یک مدیر باید بماند.")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="مدیریت کاربران از ترمینال سرور")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--reset", metavar="USERNAME")
    options = parser.parse_args()
    if options.reset:
        try:
            token = reset(options.reset.strip().lower())
        except ws.WorkspaceError as exc:
            sys.exit(str(exc))
        host = ws.env("ALLOWED_HOSTS").split(",")[0].strip()
        print(f"{f'https://{host}' if host else 'http://127.0.0.1:' + ws.env('PORT', '8765')}/#/join?t={token}")
    else:
        for user in listing()["users"]:
            print(user["username"], ROLES[user["role"]])


if __name__ == "__main__":
    main()
