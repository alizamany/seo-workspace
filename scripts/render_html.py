"""تبدیل زیرمجموعه‌ای از Markdown به HTML راست‌به‌چپ. همهٔ متن‌ها escape می‌شوند."""
from __future__ import annotations

import html
import re

STYLE = """body{font:16px/1.9 Vazirmatn,Tahoma,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1.25rem;color:#1d1c16}
h1{font-size:1.6rem}h2{font-size:1.2rem;margin-top:2.2rem}h3{font-size:1rem}
.table{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:.88rem}
th,td{border-bottom:1px solid #e3e0d6;padding:.4rem .6rem;text-align:start;vertical-align:top}th{background:#f5f3ed}
code{direction:ltr;unicode-bidi:isolate;font-family:inherit;overflow-wrap:anywhere;color:#5f5b16}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f3ed;padding:.8rem 1rem;border-radius:8px;font:inherit;font-size:.88rem}pre[dir=ltr]{font-family:ui-monospace,Menlo,Consolas,monospace}
@media print{body{margin:0;max-width:none}tr{break-inside:avoid}}"""


def direction(text: str) -> str:
    """dir=auto با اولین حرف تصمیم می‌گیرد و جملهٔ فارسیِ شروع‌شده با URL را برمی‌گرداند؛ وجود حرف فارسی ملاک است."""
    return "" if re.search(r"[\u0600-\u06ff]", text) or not re.search(r"[A-Za-z]", text) else ' dir="ltr"'


def inline(text: str) -> str:
    parts = re.split(r"(`[^`]+`)", text)
    out = []
    for part in parts:
        if len(part) > 2 and part[0] == part[-1] == "`":
            out.append(f"<code>{html.escape(part[1:-1])}</code>")
        else:
            text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(part))
            # لینک فقط نشان داده می‌شود؛ آدرس نسبی آن مال سایت پروژه است، نه این ابزار
            text = re.sub(r"(!?)\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f"{'تصویر: ' if m[1] else ''}{m[2]} <code>{m[3]}</code>", text)
            # علامت عدد در متن راست‌به‌چپ جابه‌جا نشود
            out.append(re.sub(r"(?<![\w.-])([+-]\d[\d,.]*%?)", r'<bdi dir="ltr">\1</bdi>', text))
    return "".join(out)


def _cells(line: str) -> list[str]:
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


FENCE = re.compile(r"^\s*(`{3,}|~{3,})\s*([\w-]*)\s*$")


def _block(lines: list[str], at: int, mark: str) -> tuple[list[str], int]:
    """سطرهای داخل بلوک کد و شمارهٔ سطر بعد از آن. بلوک فقط با همان علامت و دست‌کم همان طول بسته می‌شود."""
    end = next((i for i in range(at + 1, len(lines)) if re.fullmatch(rf"\s*{re.escape(mark[0])}{{{len(mark)},}}\s*", lines[i])), len(lines))
    return lines[at + 1:end], end + 1


def unwrap(markdown: str) -> str:
    """مدل گاهی کل جواب را در یک بلوک کد می‌دهد تا راحت کپی شود. برای خواندن، بلوکی که خودش نوشته است باز می‌شود و کد واقعی می‌ماند."""
    lines, out, i = markdown.replace("\r", "").split("\n"), [], 0
    while i < len(lines):
        fence = FENCE.match(lines[i])
        if not fence:
            out.append(lines[i])
            i += 1
            continue
        block, after = _block(lines, i, fence[1])
        if fence[2].lower() in ("markdown", "md", "text") or (not fence[2] and not direction("\n".join(block))):
            for line in block:
                if part := re.fullmatch(r"\s*={3,}\s*(.+?)\s*={3,}\s*", line):
                    line = f"## {part[1]}"
                elif re.fullmatch(r"\s*<!--\s*more\s*-->\s*", line, re.I):
                    line = "**[محصول‌های دسته اینجا می‌آیند]**"
                else:
                    line = re.sub(r"^(Title|Meta Description|H1|Slug|Excerpt):\s*(?=\S)", r"**\1:** ", line)
                out.append(line)
        else:
            out += lines[i:after]
        i = after
    return "\n".join(out)


def to_html(markdown: str) -> str:
    lines, out, i = markdown.split("\n"), [], 0
    while i < len(lines):
        line = lines[i]
        heading = re.match(r"^(#{1,6})\s+(.*)", line)
        item = re.match(r"^\s*([-*]|\d+[.)])\s+(.*)", line)
        if heading:
            level = len(heading[1])
            out.append(f'<h{level}{direction(heading[2])}>{inline(heading[2])}</h{level}>')
        elif line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|$", lines[i + 1]):
            out.append('<div class="table"><table dir="rtl"><thead><tr>' + "".join(f"<th>{inline(c)}</th>" for c in _cells(line)) + "</tr></thead><tbody>")
            i += 2
            while i < len(lines) and lines[i].startswith("|"):
                out.append("<tr>" + "".join(f'<td><bdi>{inline(c)}</bdi></td>' for c in _cells(lines[i])) + "</tr>")
                i += 1
            out.append("</tbody></table></div>")
            continue
        elif item:
            tag = "ol" if item[1][0].isdigit() else "ul"
            out.append(f"<{tag}>")
            while i < len(lines) and (item := re.match(r"^\s*([-*]|\d+[.)])\s+(.*)", lines[i])) and (item[1][0].isdigit() == (tag == "ol")):
                out.append(f'<li>{inline(item[2])}</li>')
                i += 1
            out.append(f"</{tag}>")
            continue
        elif fence := FENCE.match(line):
            block, i = _block(lines, i, fence[1])
            text = "\n".join(block)
            side = "ltr" if direction(text) else "rtl"
            out.append(f'<pre dir="{side}">{html.escape(text)}</pre>')
            continue
        elif re.match(r"^---+$", line):
            out.append("<hr>")
        elif line.strip() and not line.startswith("<!--"):
            out.append(f'<p{direction(line)}>{inline(line.lstrip("> "))}</p>')
        i += 1
    return "\n".join(out)


def page(title: str, markdown: str) -> str:
    return (f'<!doctype html>\n<html lang="fa" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f"<title>{html.escape(title)}</title><style>{STYLE}</style></head><body>\n{to_html(markdown)}\n</body></html>\n")
