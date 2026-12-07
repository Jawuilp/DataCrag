"""Render query results as a clean borderless text grid (no Sublime imports)."""
import unicodedata


def cell_text(value):
    if value is None:
        return "NULL"
    if isinstance(value, bytes):
        return "<blob {} bytes>".format(len(value))
    text = str(value)
    return text.replace("\r\n", "↵").replace("\n", "↵").replace("\r", "↵").replace("\t", " ")


def _char_width(ch):
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def display_width(text):
    return sum(_char_width(ch) for ch in text)


def truncate(text, max_width):
    if display_width(text) <= max_width:
        return text
    out = []
    width = 0
    for ch in text:
        w = _char_width(ch)
        if width + w > max_width - 1:
            break
        out.append(ch)
        width += w
    return "".join(out) + "…"


def _pad(text, width, right=False):
    gap = " " * (width - display_width(text))
    return gap + text if right else text + gap


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def column_widths(columns, rows, max_col_width=40):
    headers = [truncate(cell_text(c), max_col_width) for c in columns]
    cells = [[truncate(cell_text(v), max_col_width) for v in row] for row in rows]
    widths = [display_width(h) for h in headers]
    for row in cells:
        for i, cell in enumerate(row):
            w = display_width(cell)
            if w > widths[i]:
                widths[i] = w
    return headers, cells, widths


def column_index_at(widths, col_gap, text_before_cursor):
    """Map the slice from row start (after indent) to the cursor onto a 0-based column index."""
    x = display_width(text_before_cursor)
    pos = 0
    for i, w in enumerate(widths):
        end = pos + w
        if x <= end + (col_gap // 2):
            return i
        pos = end + col_gap
    return len(widths) - 1 if widths else None


def render(columns, rows, max_col_width=40, col_gap=3):
    """Return [header, rule, row1, ...] with columns padded to matching widths."""
    headers, cells, widths = column_widths(columns, rows, max_col_width)
    sep = " " * col_gap

    def line(values, raw=None):
        parts = []
        for i, text in enumerate(values):
            right = raw is not None and _is_number(raw[i])
            parts.append(_pad(text, widths[i], right))
        return sep.join(parts)

    header_line = line(headers)
    rule = "─" * display_width(header_line)
    lines = [header_line, rule]
    for raw, row in zip(rows, cells):
        lines.append(line(row, raw))
    return lines
