"""Turns the digest's plain-text body into a styled HTML email (the text stays as the fallback part).

The body has a simple shape: a title line, then blocks. A block is a heading line (ALL CAPS such as "HOT" or "TODAY: 3 of 5
players have a game", or a plain line followed by indented lines such as "Your goalies") and its indented rows. A "-- label --"
line names one league's section. Anything else is a paragraph. No emojis, inline styles only (mail clients drop <style>).
"""
import html
import re

INK, MUTED, LINE, ACCENT, PAGE = "#1f2933", "#6b7785", "#e4e8ec", "#1d4ed8", "#f3f5f7"
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
CAPS_HEAD = re.compile(r"^[A-Z][A-Z' ]*[A-Z](?=$|:| \()")
LEAGUE = re.compile(r"^-- (.+) --$")
URL = re.compile(r"(https?://[^\s<]+)")
LABELLED = re.compile(r"^([^:,()]{1,28}): (.+)$")


# Phone layout. Mail clients that honor <style> (Apple Mail, Gmail, Outlook mobile) get a full-width card with larger, easier-
# to-read text; the inline styles above stay the base for clients that drop it.
PHONE_CSS = (
    "body{-webkit-text-size-adjust:100%}.row,.note,.head,.card{overflow-wrap:anywhere}"
    "@media (max-width:520px){"
    ".outer{padding:0!important}"
    ".card{border:0!important;border-radius:0!important;padding:18px 16px 4px!important}"
    ".title{font-size:19px!important;margin-bottom:16px!important}"
    ".row{font-size:15px!important;line-height:1.5!important;padding:9px 0!important}"
    ".row.deep{padding-left:16px!important}"
    ".note{font-size:15px!important}"
    ".head div:first-child{font-size:12px!important}"
    ".blk{margin-bottom:24px!important}"
    ".league{border-radius:4px!important}}")


def _esc(text):
    return html.escape(text, quote=False)


def _link(text):
    return URL.sub(lambda m: f'<a href="{m.group(1)}" style="color:{ACCENT}">{m.group(1)}</a>', _esc(text))


def _split_head(line):
    """(name, note) of a heading: 'SELL HIGH (why)' -> ('Sell high', 'why'); 'TODAY: 3 of 5' -> ('Today', '3 of 5')."""
    if ": " in line and CAPS_HEAD.match(line):
        name, _, note = line.partition(": ")
        return name.capitalize(), note
    if " (" in line and line.endswith(")"):
        name, _, note = line.partition(" (")
        return (name.capitalize() if name.isupper() else name), note[:-1]
    return (line.capitalize() if line.isupper() else line), ""


def _row(raw):
    deep = raw.startswith("      ")
    text = raw.strip()
    m = None if deep else LABELLED.match(text)
    body = f'<strong style="color:{INK}">{_esc(m.group(1))}</strong> {_link(m.group(2))}' if m else _link(text)
    pad = "28px" if deep else "0"
    color = MUTED if deep else INK
    return (f'<div class="row{" deep" if deep else ""}" style="padding:6px 0 6px {pad};border-top:1px solid {LINE};font-size:14px;line-height:1.45;color:{color}">'
            f"{body}</div>")


def _block(head, rows):
    name, note = _split_head(head)
    note_html = f'<div style="font-size:12px;color:{MUTED};margin-top:2px;line-height:1.4">{_link(note)}</div>' if note else ""
    return (f'<div class="blk" style="margin:0 0 22px">'
            f'<div class="head" style="border-left:3px solid {ACCENT};padding-left:10px;margin-bottom:6px">'
            f'<div style="font-size:13px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:{INK}">{_esc(name)}</div>'
            f"{note_html}</div>{''.join(_row(r) for r in rows)}</div>")


def _paragraph(text):
    return f'<p class="note" style="margin:0 0 18px;font-size:14px;line-height:1.5;color:{MUTED}">{_link(text)}</p>'


def to_html(body):
    """The HTML document for a digest's plain-text body."""
    lines = body.split("\n")
    title = lines[0].strip() if lines else ""
    out, i = [], 1
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        league = LEAGUE.match(line.strip())
        if league:
            out.append(f'<div class="league" style="margin:6px 0 16px;padding:8px 12px;background:{INK};color:#fff;border-radius:6px;'
                       f'font-size:13px;font-weight:700;letter-spacing:.04em">{_esc(league.group(1))}</div>')
            i += 1
            continue
        j = i + 1
        rows = []
        while j < len(lines) and lines[j].startswith("  "):
            rows.append(lines[j])
            j += 1
        if line.startswith(" "):   # rows that follow a paragraph rather than a heading
            rows = [line] + rows
            out.append(f'<div style="margin:0 0 18px">{"".join(_row(r) for r in rows)}</div>')
            i = j
        elif rows:
            out.append(_block(line.strip(), rows))
            i = j
        elif CAPS_HEAD.match(line):
            out.append(_block(line.strip(), []))
            i += 1
        else:
            out.append(_paragraph(line.strip()))
            i += 1
    return (f'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<style>{PHONE_CSS}</style></head><body style="margin:0;padding:0;background:{PAGE}">'
            f'<div class="outer" style="max-width:620px;margin:0 auto;padding:20px 12px;font-family:{FONT}">'
            f'<div class="card" style="background:#fff;border:1px solid {LINE};border-radius:10px;padding:22px 22px 8px">'
            f'<h1 class="title" style="margin:0 0 20px;font-size:20px;line-height:1.3;color:{INK}">{_esc(title)}</h1>'
            f'{"".join(out)}</div></div></body></html>')
