"""تبدیل زیرمجموعه‌ای از Markdown به HTML راست‌به‌چپ. همهٔ متن‌ها escape می‌شوند."""
from __future__ import annotations

import html
import re

STYLE = """body{font:16px/1.9 Vazirmatn,Tahoma,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1.25rem;color:#1d1c16}
h1{font-size:1.6rem}h2{font-size:1.2rem;margin-top:2.2rem}h3{font-size:1rem}
.table{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:.88rem}
th,td{border-bottom:1px solid #e3e0d6;padding:.4rem .6rem;text-align:start;vertical-align:top}th{background:#f5f3ed}
code{direction:ltr;unicode-bidi:isolate;font-family:inherit;overflow-wrap:anywhere;color:#5f5b16}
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
            # علامت عدد در متن راست‌به‌چپ جابه‌جا نشود
            out.append(re.sub(r"(?<![\w.-])([+-]\d[\d,.]*%?)", r'<bdi dir="ltr">\1</bdi>', text))
    return "".join(out)


def _cells(line: str) -> list[str]:
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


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
        elif line.startswith("```"):
            block = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                block.append(lines[i])
                i += 1
            out.append(f'<pre dir="ltr">{html.escape(chr(10).join(block))}</pre>')
        elif re.match(r"^---+$", line):
            out.append("<hr>")
        elif line.strip() and not line.startswith("<!--"):
            out.append(f'<p{direction(line)}>{inline(line.lstrip("> "))}</p>')
        i += 1
    return "\n".join(out)


def page(title: str, markdown: str) -> str:
    return (f'<!doctype html>\n<html lang="fa" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f"<title>{html.escape(title)}</title><style>{STYLE}</style></head><body>\n{to_html(markdown)}\n</body></html>\n")
