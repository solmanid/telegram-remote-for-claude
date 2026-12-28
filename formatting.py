"""Markdown -> Telegram HTML, with right-to-left handling for Persian text."""
import html
import re

import i18n

RTL_CHARS = re.compile(r"[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")
RLM = "\u200f"  # forces a line's base direction to right-to-left
FSI, PDI = "\u2068", "\u2069"  # keep inline code from reordering Persian around it
LIMIT = 3900  # Telegram allows 4096 characters after parsing


def rtl(line: str) -> str:
    # In the English interface each line keeps the direction of its own first letter.
    return RLM + line if i18n.lang == "fa" and RTL_CHARS.search(line) else line


def inline(text: str) -> str:
    persian = bool(RTL_CHARS.search(text))
    out = []
    for i, part in enumerate(re.split(r"`([^`\n]+)`", text)):
        if i % 2:
            code = f"<code>{html.escape(part, quote=False)}</code>"
            out.append(f"{FSI}{code}{PDI}" if persian else code)
            continue
        part = html.escape(part, quote=False)
        part = re.sub(
            r"\[([^\]]+)\]\((https?://[^\s)]+)\)",
            lambda m: '<a href="{}">{}</a>'.format(m[2].replace('"', "%22"), m[1]),
            part,
        )
        part = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", part)
        part = re.sub(r"~~([^~]+)~~", r"<s>\1</s>", part)
        out.append(part)
    return "".join(out)


def render_line(line: str) -> str:
    indent = "  " * min((len(line) - len(line.lstrip())) // 2, 4)
    body = line.strip()
    if not body:
        return ""
    if re.fullmatch(r"([-*_])\1{2,}", body):
        return "──────────"
    if m := re.match(r"#{1,6}\s+(.*)", body):
        return rtl(f"<b>{inline(m[1].replace('**', ''))}</b>")
    if m := re.match(r"[-*+]\s+(.*)", body):
        item = m[1].replace("[ ] ", "☐ ", 1).replace("[x] ", "☑ ", 1)
        return rtl(f"{indent}• {inline(item)}")
    if m := re.match(r">\s?(.*)", body):
        return rtl(f"▎ {inline(m[1])}")
    return rtl(indent + inline(body))


def render_table(rows: list[str]) -> list[str]:
    """Telegram has no tables, so each row becomes a small labelled card."""
    cells = [[c.strip() for c in re.split(r"(?<!\\)\|", r.strip().strip("|"))] for r in rows]
    header, out = cells[0], []
    for row in cells[2:]:
        out.append(rtl(f"▪️ <b>{inline(row[0].replace('**', ''))}</b>"))
        for name, value in zip(header[1:], row[1:]):
            if value:
                out.append(rtl(f"   {inline(name)}: {inline(value)}"))
    return out


def visible_len(markup: str) -> int:
    text = html.unescape(re.sub(r"<[^>]+>", "", markup))
    return len(text.encode("utf-16-le")) // 2


def pieces(text: str, size: int = 1500) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)] or [""]


def code_blocks(code: str, lang: str = "") -> list[str]:
    """Return self-contained <pre> blocks that each fit in a message."""
    blocks, current, used = [], [], 0
    for line in (p for raw in code.split("\n") for p in pieces(raw)):
        size = len(line.encode("utf-16-le")) // 2 + 1
        if current and used + size > LIMIT:
            blocks.append("\n".join(current))
            current, used = [], 0
        current.append(line)
        used += size
    if current:
        blocks.append("\n".join(current))
    lang = re.sub(r"[^\w+#-]", "", lang)
    start, end = (
        (f'<pre><code class="language-{lang}">', "</code></pre>") if lang else ("<pre>", "</pre>")
    )
    return [start + html.escape(b, quote=False) + end for b in blocks]


def to_html_units(text: str) -> list[str]:
    units, lines, i = [], text.split("\n"), 0
    while i < len(lines):
        line = lines[i]
        if m := re.match(r"\s*(`{3,}|~{3,})\s*([^\s`]*)", line):
            fence, body = m[1], []
            i += 1
            while i < len(lines) and not re.fullmatch(
                re.escape(fence[0]) + "{%d,}" % len(fence), lines[i].strip()
            ):
                body.append(lines[i])
                i += 1
            units += code_blocks("\n".join(body), m[2])
        elif (
            "|" in line
            and i + 1 < len(lines)
            and "-" in lines[i + 1]
            and "|" in lines[i + 1]
            and re.fullmatch(r"[\s|:-]+", lines[i + 1])
        ):
            rows = []
            while i < len(lines) and "|" in lines[i]:
                rows.append(lines[i])
                i += 1
            units += render_table(rows)
            continue
        else:
            units += [render_line(p) for p in pieces(line)]
        i += 1
    return units


def to_messages(text: str) -> list[str]:
    """Convert Markdown to a list of valid, size-limited Telegram HTML messages."""
    messages, current, used = [], [], 0
    for unit in to_html_units(text):
        size = visible_len(unit) + 1
        if current and used + size > LIMIT:
            messages.append("\n".join(current))
            current, used = [], 0
        current.append(unit)
        used += size
    if current:
        messages.append("\n".join(current))
    return [m.strip("\n") for m in messages if visible_len(m.strip())]


def to_document(title: str, entries: list[tuple[str, str]]) -> bytes:
    """Full right-to-left HTML page for long outputs and chat exports."""
    body = []
    for who, text in entries:
        units = [
            u if u.startswith("<pre") else f'<div dir="auto">{u or "&nbsp;"}</div>'
            for u in to_html_units(text)
        ]
        body.append(f"<section><h2>{html.escape(who)}</h2>{''.join(units)}</section>")
    return f"""<!doctype html><html lang="{i18n.lang}" dir="{'rtl' if i18n.lang == 'fa' else 'ltr'}"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title><style>
:root{{color-scheme:light dark}}
body{{font:16px/1.9 Vazirmatn,Tahoma,system-ui,sans-serif;max-width:800px;margin:auto;padding:16px}}
section{{border-bottom:1px solid #8885;padding:12px 0}}h2{{font-size:15px;opacity:.7}}
pre{{direction:ltr;text-align:left;overflow-x:auto;background:#8882;padding:12px;border-radius:8px}}
code{{direction:ltr;unicode-bidi:isolate}}</style>
<h1>{html.escape(title)}</h1>{''.join(body)}</html>""".encode()
