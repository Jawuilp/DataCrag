"""Build the minihtml for the Record View popup (one row shown vertically). No Sublime imports."""
import html
import json
import textwrap

NAME_MAX = 24
WRAP = 70

_CSS = """
body {{ font-family: {font}; margin: 0; padding: 0.6rem 0.9rem; }}
.title {{ font-weight: bold; }}
.sub {{ color: color(var(--foreground) alpha(0.5)); }}
.nav {{ margin-top: 0.35rem; margin-bottom: 0.5rem; padding-bottom: 0.4rem;
        border-bottom: 1px solid color(var(--foreground) alpha(0.12)); }}
.nav a, .nav span {{ text-decoration: none; padding: 0 0.4rem; border-radius: 3px;
        background-color: color(var(--foreground) alpha(0.08)); color: var(--foreground); }}
.nav span {{ color: color(var(--foreground) alpha(0.3)); }}
.field {{ padding: 0.1rem 0; }}
.name {{ color: color(var(--foreground) alpha(0.55)); }}
.sep {{ color: color(var(--foreground) alpha(0.3)); }}
.null {{ color: color(var(--foreground) alpha(0.4)); font-style: italic; }}
.number {{ color: var(--bluish); }}
.json {{ color: var(--greenish); }}
.blob {{ color: var(--purplish); }}
.copy {{ text-decoration: none; color: color(var(--foreground) alpha(0.35)); font-size: 0.85rem; }}
"""


def format_value(value):
    """Return (text, kind) with kind in: null, number, json, blob, text."""
    if value is None:
        return "NULL", "null"
    if isinstance(value, bytes):
        return "<blob {} bytes>".format(len(value)), "blob"
    if isinstance(value, bool):
        return ("true" if value else "false"), "number"
    if isinstance(value, (int, float)):
        return str(value), "number"
    text = str(value)
    stripped = text.strip()
    if len(stripped) > 1 and stripped[0] in "{[" and stripped[-1] in "}]":
        try:
            return json.dumps(json.loads(stripped), indent=2, ensure_ascii=False), "json"
        except ValueError:
            pass
    return text, "text"


def _nb(text):
    return html.escape(text, quote=False).replace(" ", "&nbsp;")


def _value_lines(text, kind):
    out = []
    for raw in text.replace("\r", "").replace("\t", "    ").split("\n"):
        if kind == "json" or len(raw) <= WRAP:
            out.append(raw)
        else:
            out.extend(textwrap.wrap(raw, WRAP, drop_whitespace=False, replace_whitespace=False) or [""])
    return out or [""]


def build_html(columns, values, index, total, subtitle, font_face):
    names = [c if len(c) <= NAME_MAX else c[:NAME_MAX - 1] + "…" for c in columns]
    width = max([len(n) for n in names] or [0])
    indent = "&nbsp;" * (width + 3)

    fields = []
    for i, name in enumerate(names):
        value = values[i] if i < len(values) else None
        text, kind = format_value(value)
        body = ("<br>" + indent).join(_nb(line) for line in _value_lines(text, kind))
        fields.append(
            '<div class="field"><span class="name">{name}</span>{pad}'
            '<span class="sep">&nbsp;:&nbsp;</span><span class="{kind}">{body}</span>'
            '&nbsp;&nbsp;<a class="copy" href="copy:{i}">copy</a></div>'.format(
                name=_nb(name), pad="&nbsp;" * (width - len(name)), kind=kind, body=body, i=i
            )
        )

    prev_btn = '<a href="prev">◀ Prev</a>' if index > 0 else "<span>◀ Prev</span>"
    next_btn = '<a href="next">Next ▶</a>' if index < total - 1 else "<span>Next ▶</span>"
    title = '<div><span class="title">Record {:,} / {:,}</span> <span class="sub">· {}</span></div>'.format(
        index + 1, total, html.escape(subtitle)
    )
    nav = '<div class="nav">{} {} <a href="copy_json">Copy row as JSON</a> <a href="close">✕ Esc</a></div>'.format(
        prev_btn, next_btn
    )
    css = _CSS.format(font='"{}"'.format(font_face.replace('"', "")))
    return '<body id="datacrag-record"><style>{}</style>{}{}{}</body>'.format(css, title, nav, "".join(fields))
