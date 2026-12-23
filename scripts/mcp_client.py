"""کلاینت کوچک MCP (Streamable HTTP) فقط با کتابخانهٔ استاندارد.

فقط ابزارهای فهرست SERVERS قابل فراخوانی‌اند؛ هیچ مسیری برای نوشتن روی سایت یا سرچ کنسول وجود ندارد.
"""
from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from workspace import WorkspaceError, connections, env, save_connection

SERVERS = {
    "marketmetrik": {"title": "MarketMetrik", "env": "MARKETMETRIK_MCP", "probe": "gsc_list_sites",
                     "tools": frozenset({"gsc_list_sites", "gsc_query", "gsc_compare_periods", "gsc_opportunities", "gsc_inspect_url"})},
    "seosignal": {"title": "سئو سیگنال", "env": "SEOSIGNAL_MCP", "probe": "gsc_sites",
                  "tools": frozenset({"gsc_sites", "keyword_research", "keyword_research_bulk", "site_analyzer",
                                      "ranktracker_projects", "ranktracker_project", "ranktracker_latest", "reportage_suggest"})},
    # ساخت کمپین و سفارش (create_cart و update_cart) عمداً اینجا نیست
    "triboon": {"title": "تریبون", "env": "TRIBOON_MCP", "probe": "list_taxonomy", "probe_args": {"kind": "website_categories"},
                "tools": frozenset({"search_plans", "list_taxonomy"})},
}
PROTOCOL = "2025-06-18"
TIMEOUT = 120


class McpError(WorkspaceError):
    pass


def settings(server: str) -> tuple[str, str]:
    """اتصال ذخیره‌شده در داشبورد بر متغیر محیطی و .env مقدم است."""
    saved = connections().get(server)
    if saved:
        return saved["url"], saved["header"]
    prefix = SERVERS[server]["env"]
    return env(f"{prefix}_URL"), env(f"{prefix}_HEADER")


def configured(server: str = "marketmetrik") -> bool:
    return bool(settings(server)[0])


def _check_url(url: str) -> None:
    local = url.startswith(("http://127.0.0.1:", "http://localhost:"))
    if not (url.startswith("https://") or local) or re.search(r"\s", url):
        raise McpError("آدرس MCP باید با https:// شروع شود.")


def connect(server: str, url: str, header: str) -> int:
    """اتصال را اول آزمایش و فقط در صورت موفقیت ذخیره می‌کند. تعداد سایت‌های حساب را برمی‌گرداند."""
    if server not in SERVERS:
        raise McpError("این اتصال شناخته نشد.")
    url, header = url.strip(), header.strip()
    if server == "seosignal" and header and not header.lower().startswith("x-api-key:"):
        header = f"X-Api-Key: {header}"
    if header and not re.fullmatch(r"[A-Za-z0-9-]+:\s*[\x20-\x7e]+", header):
        raise McpError("هدر باید به شکل «نام: مقدار» باشد.")
    _check_url(url)
    reply = McpClient(url, header, server).call(SERVERS[server]["probe"], SERVERS[server].get("probe_args", {}))
    save_connection(server, url, header)
    found = reply.get("sites", reply.get("data"))
    return len(found) if isinstance(found, list) else 0


def download(url: str, limit: int) -> bytes:
    """فایل CSV کامل MarketMetrik؛ فقط از همان میزبانی که MCP روی آن است."""
    base = urlsplit(settings("marketmetrik")[0])
    if (urlsplit(url).scheme, urlsplit(url).netloc) != (base.scheme, base.netloc):
        raise McpError("آدرس فایل با آدرس MCP یکی نیست.")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "seo-workspace/1.0"}), timeout=TIMEOUT) as response:
            body = response.read(limit + 1)
    except (urllib.error.URLError, OSError):
        raise McpError("فایل CSV گرفته نشد.") from None
    if len(body) > limit:
        raise McpError("فایل CSV بیش از حد بزرگ است.")
    return body


class McpClient:
    def __init__(self, url: str, header: str = "", server: str = "marketmetrik"):
        _check_url(url)
        self.server = server
        self.url = url
        self.extra: dict[str, str] = {}
        name, sep, value = header.partition(":")
        if sep:
            self.extra[name.strip()] = value.strip()
        self.session = ""
        self.ready = False
        self.counter = 0

    def call(self, tool: str, args: dict) -> dict:
        if tool not in SERVERS[self.server]["tools"]:
            raise McpError(f"ابزار {tool} در فهرست ابزارهای فقط‌خواندنی نیست و اجرا نشد.")
        if not self.ready:
            self._handshake()
        return parse_result(self._rpc("tools/call", {"name": tool, "arguments": args}))

    def _handshake(self) -> None:
        self._rpc("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                 "clientInfo": {"name": "seo-workspace", "version": "1.0"}})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, None)
        self.ready = True

    def _rpc(self, method: str, params: dict) -> dict:
        self.counter += 1
        reply = self._post({"jsonrpc": "2.0", "id": self.counter, "method": method, "params": params}, self.counter)
        if reply is None:
            raise McpError("سرور MCP پاسخی برنگرداند.")
        if "error" in reply:
            raise McpError(f"خطای MCP: {reply['error'].get('message', 'نامشخص')}")
        return reply.get("result", {})

    def _post(self, payload: dict, expect_id: int | None) -> dict | None:
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "User-Agent": "seo-workspace/1.0", "MCP-Protocol-Version": PROTOCOL, **self.extra}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        request = urllib.request.Request(self.url, json.dumps(payload).encode(), headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                self.session = response.headers.get("Mcp-Session-Id") or self.session
                if expect_id is None:
                    return None
                if "text/event-stream" in response.headers.get("Content-Type", ""):
                    return _read_sse(response, expect_id)
                return json.loads(response.read() or b"null")
        except urllib.error.HTTPError as exc:
            self.ready, self.session = False, ""
            # آدرس عمداً در پیام نمی‌آید چون ممکن است خودش محرمانه باشد
            hint = {401: "احراز هویت پذیرفته نشد؛ کلید را در بخش اتصال‌ها بررسی کنید.",
                    403: "دسترسی رد شد؛ آدرس یا کلید را در بخش اتصال‌ها بررسی کنید.",
                    404: "آدرس MCP پیدا نشد؛ آن را در بخش اتصال‌ها بررسی کنید."}.get(exc.code, "")
            if exc.code == 401 and "resource_metadata" in (exc.headers.get("WWW-Authenticate") or ""):
                hint = "این سرور با ورود مرورگری (OAuth) کار می‌کند و با آدرس تنها وصل نمی‌شود."
            raise McpError(f"سرور MCP با کد {exc.code} پاسخ داد. {hint}".strip()) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            self.ready, self.session = False, ""
            raise McpError(f"اتصال به MCP برقرار نشد ({type(exc).__name__}). اینترنت و آدرس را بررسی کنید.") from None
        except ValueError:
            raise McpError("پاسخ سرور MCP قابل خواندن نبود؛ شاید آدرس اشتباه باشد.") from None


def _read_sse(stream, expect_id: int) -> dict | None:
    data: list[str] = []
    for raw in stream:
        line = raw.decode("utf-8").rstrip("\r\n")
        if line.startswith("data:"):
            data.append(line[5:].lstrip())
        elif not line and data:
            message = json.loads("\n".join(data))
            data = []
            if message.get("id") == expect_id:
                return message
    if data:
        message = json.loads("\n".join(data))
        if message.get("id") == expect_id:
            return message
    return None


def _tool_error(text: str) -> str:
    """سئو سیگنال پیام مناسب کاربر را در error.hint.tell_user می‌فرستد."""
    try:
        error = json.loads(text)["error"]
        return error["hint"]["tell_user"] if isinstance(error.get("hint"), dict) else error["message"]
    except (ValueError, KeyError, TypeError, AttributeError):
        return text[:500] or "ابزار MCP خطا داد."


def parse_result(result: dict) -> dict:
    text = "\n".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")
    if result.get("isError"):
        raise McpError(_tool_error(text))
    data = result.get("structuredContent")
    if isinstance(data, dict) and set(data) == {"result"}:
        data = data["result"]
    if data is None:
        data = text
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            raise McpError(f"پاسخ ابزار JSON نبود: {data[:300]}") from None
    if not isinstance(data, dict):
        raise McpError("ساختار پاسخ ابزار ناشناخته است.")
    return data


_lock = threading.Lock()
_clients: dict[str, tuple[tuple[str, str], McpClient, threading.Lock]] = {}


def call(tool: str, args: dict, server: str = "marketmetrik") -> dict:
    """فراخوانی با یک نشست مشترک برای هر سرور."""
    current = settings(server)
    if not current[0]:
        raise McpError(f"اتصال {SERVERS[server]['title']} تنظیم نشده است. آن را در بخش «اتصال‌ها» وارد کنید.")
    with _lock:
        if server not in _clients or _clients[server][0] != current:
            _clients[server] = (current, McpClient(*current, server), threading.Lock())
        _, client, turn = _clients[server]
    with turn:
        return client.call(tool, args)
