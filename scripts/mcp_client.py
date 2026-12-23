"""کلاینت کوچک MCP (Streamable HTTP) فقط با کتابخانهٔ استاندارد.

فقط ابزارهای فهرست READ_ONLY قابل فراخوانی‌اند؛ هیچ مسیری برای نوشتن روی سایت یا سرچ کنسول وجود ندارد.
"""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

from workspace import WorkspaceError, env

READ_ONLY = frozenset({"gsc_list_sites", "gsc_query", "gsc_compare_periods", "gsc_opportunities"})
PROTOCOL = "2025-06-18"
TIMEOUT = 120


class McpError(WorkspaceError):
    pass


def configured() -> bool:
    return bool(env("MARKETMETRIK_MCP_URL"))


class McpClient:
    def __init__(self, url: str, header: str = ""):
        local = url.startswith(("http://127.0.0.1", "http://localhost"))
        if not (url.startswith("https://") or local):
            raise McpError("آدرس MCP باید با https:// شروع شود.")
        self.url = url
        self.extra: dict[str, str] = {}
        name, sep, value = header.partition(":")
        if sep:
            self.extra[name.strip()] = value.strip()
        self.session = ""
        self.ready = False
        self.counter = 0

    def call(self, tool: str, args: dict) -> dict:
        if tool not in READ_ONLY:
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
            hint = {401: "احراز هویت پذیرفته نشد؛ MARKETMETRIK_MCP_HEADER را بررسی کنید.",
                    403: "دسترسی رد شد؛ آدرس یا هدر را بررسی کنید.",
                    404: "آدرس MCP پیدا نشد؛ MARKETMETRIK_MCP_URL را بررسی کنید."}.get(exc.code, "")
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


def parse_result(result: dict) -> dict:
    text = "\n".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")
    if result.get("isError"):
        raise McpError(text or "ابزار MCP خطا داد.")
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
_client: tuple[tuple[str, str], McpClient] | None = None


def call(tool: str, args: dict) -> dict:
    """فراخوانی با یک نشست مشترک در کل برنامه."""
    global _client
    url, header = env("MARKETMETRIK_MCP_URL"), env("MARKETMETRIK_MCP_HEADER")
    if not url:
        raise McpError("اتصال مستقیم تنظیم نشده است. MARKETMETRIK_MCP_URL را در فایل .env بنویسید یا داده را دستی وارد کنید.")
    with _lock:
        if _client is None or _client[0] != (url, header):
            _client = ((url, header), McpClient(url, header))
        return _client[1].call(tool, args)
