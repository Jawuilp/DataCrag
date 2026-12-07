"""Results panel: separated header toolbar (minihtml) + clean native text grid."""
import html
import sublime

from . import export, logger, table

PANEL_NAME = "datacrag"
ROW_OFFSET = 4
COL_GAP = 3
_PACKAGE = __package__.split(".")[0]
_SYNTAX = "Packages/{}/DataCragResults.sublime-syntax".format(_PACKAGE)

_states = {}         # window id -> ResultState
_phantom_sets = {}   # panel view id -> PhantomSet
_render_size = {}    # panel view id -> viewport width in px used in the last render

_HEADER_CSS = """
body {{ margin: 0; padding: 0.55rem 0 0 0; }}
.bar {{
    width: {width}px;
    padding: 0.45rem 0 0.5rem 0;
    background-color: color(var(--background) blend(var(--foreground) 91%));
    border-top: 1px solid color(var(--foreground) alpha(0.14));
    border-bottom: 1px solid color(var(--foreground) alpha(0.16));
}}
.meta {{ margin: 0 1.0rem 0.35rem 1.0rem; }}
.ok {{ color: var(--greenish); font-weight: bold; }}
.err {{ color: var(--redish); font-weight: bold; }}
.summary {{ color: var(--foreground); }}
.query {{ color: color(var(--foreground) alpha(0.52)); }}
.actions {{ margin: 0 1.0rem; padding-top: 0.25rem; }}
.btn {{
    text-decoration: none;
    color: var(--foreground);
    border-radius: 3px;
    padding: 0.08rem 0.5rem;
    margin-right: 0.25rem;
    border: 1px solid color(var(--foreground) alpha(0.16));
    background-color: color(var(--foreground) alpha(0.06));
}}
.off {{
    color: color(var(--foreground) alpha(0.28));
    border: 1px solid color(var(--foreground) alpha(0.06));
    background-color: transparent;
}}
.key {{ color: color(var(--foreground) alpha(0.45)); font-size: 0.85rem; }}
.sep {{ color: color(var(--foreground) alpha(0.18)); padding: 0 0.45rem 0 0.2rem; }}
"""


class ResultState(object):
    def __init__(self, result, rerun):
        self.result = result
        self.rerun = rerun
        self.page = 0
        self.indent = 0
        self.col_widths = []


def _settings():
    return sublime.load_settings("DataCrag.sublime-settings")


def page_size():
    return max(10, int(_settings().get("page_size", 200)))


def page_count(state):
    return max(1, -(-len(state.result.rows) // page_size()))


def get_state(window):
    return _states.get(window.id()) if window else None


def get_panel(window, create=True):
    panel = window.find_output_panel(PANEL_NAME)
    if panel is None and create:
        panel = window.create_output_panel(PANEL_NAME)
    if panel is not None:
        _setup(panel)
    return panel


def _setup(panel):
    s = panel.settings()
    padding = int(_settings().get("results_line_padding", 2))
    first_time = not s.get("datacrag_results")
    s.set("datacrag_results", True)
    for key, value in (
        ("word_wrap", False), ("line_numbers", False), ("gutter", False),
        ("margin", 0),
        ("line_padding_top", padding), ("line_padding_bottom", padding),
        ("scroll_past_end", False), ("draw_white_space", "none"), ("highlight_line", True),
        ("fold_buttons", False), ("draw_indent_guides", False), ("rulers", []),
        ("spell_check", False), ("auto_complete", False), ("translate_tabs_to_spaces", False),
    ):
        s.set(key, value)
    if first_time:
        panel.assign_syntax(_SYNTAX)
    panel.set_read_only(True)


def show(window, result, rerun=None):
    state = ResultState(result, rerun)
    _states[window.id()] = state
    get_panel(window, create=True)
    window.run_command("show_panel", {"panel": "output." + PANEL_NAME})
    render(window)
    _, summary_text = _summary_parts(state)
    sublime.status_message("DataCrag: " + summary_text)
    panel = window.find_output_panel(PANEL_NAME)
    if panel is not None:
        ext = panel.viewport_extent()
        if ext[1] < 24:
            logger.write("WARN results panel height is small ({:.0f}px)".format(ext[1]))
    sublime.set_timeout(lambda: refresh_if_resized(window), 60)


def _viewport_px(panel):
    return int(panel.viewport_extent()[0])


def _available_chars(panel):
    width_px = panel.viewport_extent()[0]
    em = panel.em_width() or 1.0
    return int(width_px / em) - 2


def refresh_if_resized(window):
    panel = window.find_output_panel(PANEL_NAME)
    if panel is None or get_state(window) is None:
        return
    if _viewport_px(panel) != _render_size.get(panel.id()):
        render(window, keep_caret=True)


def _ms(value):
    return "{:.1f} ms".format(value) if value < 10 else "{:,.0f} ms".format(value)


def _one_line(sql, limit=140):
    text = " ".join(sql.split())
    return text if len(text) <= limit else text[:max(1, limit - 1)] + "…"


def _summary_parts(state):
    r = state.result
    if r.error is not None:
        return True, "Query error  ·  {}".format(r.source)
    if not r.columns:
        if r.rowcount is None or r.rowcount < 0:
            what = "Statement executed"
        else:
            what = "{:,} row{} affected".format(r.rowcount, "" if r.rowcount == 1 else "s")
        return False, "{}  ·  {}  ·  {}".format(what, _ms(r.elapsed_ms), r.source)
    n = len(r.rows)
    rows = "{:,} row{}".format(n, "" if n == 1 else "s")
    if r.truncated:
        rows += " (first {:,} only)".format(n)
    text = "{}  ·  {}  ·  {}".format(rows, _ms(r.elapsed_ms), r.source)
    pages = page_count(state)
    if pages > 1:
        text += "  ·  page {}/{}".format(state.page + 1, pages)
    return False, text


def render(window, keep_caret=False):
    state = get_state(window)
    panel = get_panel(window)
    if state is None or panel is None:
        return
    r = state.result
    grid = []
    state.col_widths = []
    if r.error is None and r.columns:
        size = page_size()
        start = state.page * size
        page_rows = r.rows[start:start + size]
        max_w = int(_settings().get("max_column_width", 40))
        _, _, state.col_widths = table.column_widths(r.columns, page_rows, max_w)
        grid = table.render(r.columns, page_rows, max_w, COL_GAP)

    available = _available_chars(panel)
    _render_size[panel.id()] = _viewport_px(panel)
    min_pad = max(1, int(_settings().get("results_left_pad", 4)))
    pad = min_pad
    if grid and _settings().get("results_center", False) and available > 0:
        pad = max(min_pad, (available - table.display_width(grid[0])) // 2)
    state.indent = pad
    indent = " " * pad

    lines = ["", ""]
    if r.error is not None:
        lines.append(indent + "✗ " + r.error)
    elif grid:
        lines.extend(indent + line for line in grid)

    caret_line = ROW_OFFSET if grid and len(grid) > 2 else 0
    if keep_caret and len(panel.sel()):
        caret_line = min(panel.rowcol(panel.sel()[0].b)[0], len(lines) - 1)
    panel.set_read_only(False)
    panel.run_command("datacrag_set_content", {"text": "\n".join(lines), "caret_line": caret_line, "caret_col": pad})
    panel.set_read_only(True)
    _update_toolbar(window, panel, state)


def _btn(label, href, enabled=True, key=None):
    hint = ' <span class="key">{}</span>'.format(key) if key else ""
    if not enabled:
        return '<span class="btn off">{}</span>'.format(label)
    return '<a class="btn" href="{}">{}{}</a>'.format(href, label, hint)


def _update_toolbar(window, panel, state):
    ps = _phantom_sets.get(panel.id())
    if ps is None:
        ps = _phantom_sets[panel.id()] = sublime.PhantomSet(panel, "datacrag_toolbar")
    r = state.result
    is_error, summary_text = _summary_parts(state)
    icon = '<span class="err">✗</span>' if is_error else '<span class="ok">✓</span>'
    max_q = max(24, min(120, _available_chars(panel) - len(summary_text) - 10))
    query_html = html.escape(_one_line(r.sql, max_q), quote=False)

    groups = []
    if r.error is None and r.columns:
        pages = page_count(state)
        if pages > 1:
            groups.append(_btn("◀ Prev", "prev", state.page > 0, "p") + _btn("Next ▶", "next", state.page < pages - 1, "n"))
        has_rows = bool(r.rows)
        groups.append(_btn("Record", "record", has_rows, "↵"))
        groups.append(
            _btn("Copy CSV", "copy_csv", has_rows)
            + _btn("Copy JSON", "copy_json", has_rows)
        )
    if state.rerun:
        groups.append(_btn("⟳ Re-run", "rerun", True, "r"))

    actions_html = '<span class="sep">|</span>'.join(groups)
    width = max(480, _viewport_px(panel))
    css = _HEADER_CSS.format(width=width)
    body = (
        '<body id="datacrag-toolbar"><style>{css}</style>'
        '<div class="bar">'
        '<div class="meta">{icon} <span class="summary">{summary}</span>'
        '<span class="sep">·</span><span class="query">{query}</span></div>'
        '<div class="actions">{actions}</div>'
        '</div></body>'
    ).format(css=css, icon=icon, summary=html.escape(summary_text, quote=False),
             query=query_html, actions=actions_html)

    def on_navigate(href):
        window.run_command("datacrag_results_action", {"action": href})

    ps.update([sublime.Phantom(sublime.Region(0, 0), body, sublime.LAYOUT_INLINE, on_navigate)])


def change_page(window, delta):
    state = get_state(window)
    if state is None:
        return
    new_page = min(max(state.page + delta, 0), page_count(state) - 1)
    if new_page != state.page:
        state.page = new_page
        render(window)


def row_index_at(window, view, point):
    state = get_state(window)
    if state is None or not state.result.columns:
        return None
    k = view.rowcol(point)[0] - ROW_OFFSET
    start = state.page * page_size()
    on_page = min(page_size(), len(state.result.rows) - start)
    if 0 <= k < on_page:
        return start + k
    return None


def cell_at(window, view, point):
    state = get_state(window)
    row_idx = row_index_at(window, view, point)
    if state is None or row_idx is None or not state.col_widths:
        return None
    line_region = view.line(point)
    line_text = view.substr(sublime.Region(line_region.begin(), point))
    before = line_text[state.indent:] if len(line_text) > state.indent else ""
    col_idx = table.column_index_at(state.col_widths, COL_GAP, before)
    if col_idx is None:
        return None
    row = state.result.rows[row_idx]
    val = row[col_idx] if col_idx < len(row) else None
    return row_idx, col_idx, state.result.columns[col_idx], val


def copy_cell(window, view, point):
    hit = cell_at(window, view, point)
    if hit is None:
        return False
    _, _, col_name, value = hit
    sublime.set_clipboard(export.copy_value(value))
    sublime.status_message("DataCrag: copied " + col_name)
    return True


def copy_row_json(window, view, point):
    state = get_state(window)
    row_idx = row_index_at(window, view, point)
    if state is None or row_idx is None:
        return False
    r = state.result
    sublime.set_clipboard(export.row_to_json(r.columns, r.rows[row_idx]))
    sublime.status_message("DataCrag: row copied as JSON")
    return True


def copy_all(window, fmt):
    state = get_state(window)
    if state is None or not state.result.columns:
        return
    r = state.result
    text = export.to_csv(r.columns, r.rows) if fmt == "csv" else export.to_json(r.columns, r.rows)
    sublime.set_clipboard(text)
    sublime.status_message("DataCrag: copied {:,} rows as {}".format(len(r.rows), fmt.upper()))


def clear_all():
    for ps in _phantom_sets.values():
        ps.update([])
    _phantom_sets.clear()
    _states.clear()
    _render_size.clear()
