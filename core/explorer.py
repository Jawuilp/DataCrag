"""Sidebar SQLite schema explorer rendered inside a left-split HtmlSheet."""
import html
import os

import sublime

from . import logger, results, sources

SHEET_NAME = "DataCrag Explorer"

_sheets = {}         # window id -> HtmlSheet
_saved_layouts = {}  # window id -> previous layout dict
_expanded = {}       # window id -> set of expanded table names
_schemas = {}        # window id -> (path, items, error)

_CSS = """
body {{
    font-family: {font};
    margin: 0;
    padding: 0;
    color: var(--foreground);
}}
.hdr {{
    padding: 0.55rem 0.75rem;
    background-color: color(var(--background) blend(var(--foreground) 90%));
    border-bottom: 1px solid color(var(--foreground) alpha(0.14));
}}
.hdr-title {{
    font-size: 0.82rem;
    font-weight: bold;
    letter-spacing: 0.05rem;
    color: color(var(--foreground) alpha(0.75));
}}
.hdr-actions {{ margin-top: 0.4rem; }}
.btn {{
    text-decoration: none;
    color: var(--foreground);
    font-size: 0.85rem;
    border-radius: 3px;
    padding: 0.08rem 0.45rem;
    margin-right: 0.25rem;
    border: 1px solid color(var(--foreground) alpha(0.16));
    background-color: color(var(--foreground) alpha(0.06));
}}
.btn-primary {{
    text-decoration: none;
    color: var(--foreground);
    font-size: 0.9rem;
    border-radius: 3px;
    padding: 0.28rem 0.65rem;
    border: 1px solid color(var(--bluish) alpha(0.55));
    background-color: color(var(--bluish) alpha(0.18));
}}
.section {{
    padding: 0.55rem 0.75rem 0.22rem 0.75rem;
    font-size: 0.78rem;
    font-weight: bold;
    color: color(var(--foreground) alpha(0.45));
}}
.conns {{
    padding-bottom: 0.4rem;
    border-bottom: 1px solid color(var(--foreground) alpha(0.1));
}}
.conn-row {{ padding: 0.18rem 0.75rem; }}
.conn-active {{
    padding: 0.22rem 0.75rem;
    background-color: color(var(--foreground) alpha(0.05));
}}
.dot-on {{ color: var(--greenish); }}
.dot-off {{ color: color(var(--foreground) alpha(0.3)); }}
.conn-link {{ text-decoration: none; color: color(var(--foreground) alpha(0.75)); }}
.conn-link-on {{ text-decoration: none; color: var(--foreground); font-weight: bold; }}
.badge {{
    font-size: 0.75rem;
    padding: 0.02rem 0.35rem;
    border-radius: 3px;
    color: var(--bluish);
    background-color: color(var(--bluish) alpha(0.14));
}}
.rm {{
    text-decoration: none;
    font-size: 0.8rem;
    color: color(var(--foreground) alpha(0.35));
    padding: 0 0.25rem;
}}
.row {{ padding: 0.16rem 0.75rem; }}
.arrow {{
    text-decoration: none;
    color: color(var(--foreground) alpha(0.55));
    padding: 0.05rem 0.28rem 0.05rem 0.05rem;
}}
.tbl {{ text-decoration: none; color: var(--foreground); }}
.cnt {{ font-size: 0.82rem; color: color(var(--foreground) alpha(0.4)); }}
.run {{
    text-decoration: none;
    font-size: 0.82rem;
    color: var(--greenish);
    padding: 0 0.3rem;
    border-radius: 3px;
    background-color: color(var(--greenish) alpha(0.12));
}}
.col {{
    padding: 0.07rem 0.75rem 0.07rem 1.85rem;
    font-size: 0.88rem;
}}
.col-name {{ text-decoration: none; color: color(var(--foreground) alpha(0.85)); }}
.col-type {{ font-size: 0.78rem; color: color(var(--foreground) alpha(0.45)); }}
.pk {{
    font-size: 0.72rem;
    font-weight: bold;
    color: var(--yellowish);
    padding: 0 0.25rem;
}}
.empty {{
    padding: 1.0rem 0.75rem;
    color: color(var(--foreground) alpha(0.55));
    font-size: 0.9rem;
}}
.hint {{
    margin-top: 0.55rem;
    font-size: 0.82rem;
    color: color(var(--foreground) alpha(0.42));
}}
.err {{
    padding: 0.65rem 0.75rem;
    color: var(--redish);
    font-size: 0.88rem;
}}
"""


def _settings():
    return sublime.load_settings("DataCrag.sublime-settings")


def _font(window):
    view = window.active_view() if window else None
    if view:
        face = view.settings().get("font_face")
        if face:
            return '"{}"'.format(face.replace('"', ""))
    return "sans-serif"


def _store():
    return sublime.load_settings("DataCragConnections.sublime-settings")


def list_databases():
    return list(_store().get("sqlite_files") or [])


def get_active_path():
    active = _store().get("active_sqlite")
    dbs = list_databases()
    if active and active in dbs:
        return active
    return dbs[0] if dbs else None


def save_database(path):
    norm = os.path.abspath(path)
    dbs = list_databases()
    if norm not in dbs:
        dbs.append(norm)
    s = _store()
    s.set("sqlite_files", dbs)
    s.set("active_sqlite", norm)
    sublime.save_settings("DataCragConnections.sublime-settings")
    return norm


def set_active(path):
    s = _store()
    s.set("active_sqlite", path)
    sublime.save_settings("DataCragConnections.sublime-settings")


def remove_database(path):
    dbs = [p for p in list_databases() if p != path]
    s = _store()
    s.set("sqlite_files", dbs)
    if s.get("active_sqlite") == path:
        s.set("active_sqlite", dbs[0] if dbs else None)
    sublime.save_settings("DataCragConnections.sublime-settings")


def _sheet_alive(window, sheet):
    if sheet is None:
        return False
    return any(s.id() == sheet.id() for s in window.sheets())


def find_sheet(window):
    cached = _sheets.get(window.id())
    if _sheet_alive(window, cached):
        return cached
    _sheets.pop(window.id(), None)
    return None


def _ensure_left_group(window):
    if window.num_groups() >= 2:
        return 0
    _saved_layouts[window.id()] = window.layout()
    width = float(_settings().get("explorer_width", 0.24))
    width = min(max(width, 0.14), 0.45)
    prev_sheets = list(window.sheets_in_group(0))
    active_sheet = window.active_sheet_in_group(0)
    window.set_layout({
        "cols": [0.0, width, 1.0],
        "rows": [0.0, 1.0],
        "cells": [[0, 0, 1, 1], [1, 0, 2, 1]],
    })
    for idx, sh in enumerate(prev_sheets):
        window.set_sheet_index(sh, 1, idx)
    if active_sheet is not None:
        window.focus_sheet(active_sheet)
    return 0


def _restore_layout_if_empty(window):
    if window.num_groups() == 2 and not window.sheets_in_group(0):
        saved = _saved_layouts.pop(window.id(), None)
        right_sheets = list(window.sheets_in_group(1))
        active = window.active_sheet_in_group(1)
        window.set_layout(saved or {"cols": [0.0, 1.0], "rows": [0.0, 1.0], "cells": [[0, 0, 1, 1]]})
        for idx, sh in enumerate(right_sheets):
            window.set_sheet_index(sh, 0, idx)
        if active is not None:
            window.focus_sheet(active)


def is_open(window):
    return find_sheet(window) is not None


def open_explorer(window, refresh_schema=True):
    prev_view = window.active_view()
    sheet = find_sheet(window)
    if sheet is None:
        group = _ensure_left_group(window)
        window.focus_group(group)
        sheet = window.new_html_sheet(SHEET_NAME, _build_html(window, loading=refresh_schema))
        _sheets[window.id()] = sheet
        if prev_view is not None:
            window.focus_view(prev_view)
    else:
        render(window, loading=refresh_schema)
    if refresh_schema:
        reload_schema(window)
    return sheet


def close_explorer(window):
    sheet = find_sheet(window)
    if sheet is not None:
        sheet.close()
        _sheets.pop(window.id(), None)
    _restore_layout_if_empty(window)


def reload_schema(window):
    path = get_active_path()
    if path is None:
        _schemas[window.id()] = (None, [], None)
        render(window)
        return
    render(window, loading=True)

    def work():
        items, err = sources.inspect_sqlite_schema(path)
        if err:
            logger.write("SCHEMA ERR {} -> {}".format(os.path.basename(path), err))
        else:
            logger.write("SCHEMA OK  {} -> {} objects".format(os.path.basename(path), len(items)))

        def done():
            _schemas[window.id()] = (path, items, err)
            render(window)

        sublime.set_timeout(done, 0)

    sublime.set_timeout_async(work, 0)


def render(window, loading=False):
    sheet = find_sheet(window)
    if sheet is None:
        return
    sheet.set_contents(_build_html(window, loading=loading))


def _build_html(window, loading=False):
    dbs = list_databases()
    active_path = get_active_path()
    expanded = _expanded.setdefault(window.id(), set())
    cached = _schemas.get(window.id())

    parts = [
        '<div class="hdr">'
        '<div class="hdr-title">DATACRAG EXPLORER</div>'
        '<div class="hdr-actions">'
        '<a class="btn" href="subl:datacrag_connect_sqlite">+ SQLite</a>'
        '<a class="btn" href="subl:datacrag_explorer_action {&quot;action&quot;:&quot;refresh&quot;}">↻</a>'
        '<a class="btn" href="subl:datacrag_close_explorer">✕</a>'
        '</div></div>'
    ]

    if not dbs:
        parts.append(
            '<div class="empty">'
            '<div>No SQLite database connected yet.</div>'
            '<div style="margin-top:0.65rem">'
            '<a class="btn-primary" href="subl:datacrag_connect_sqlite">+ Connect Local SQLite…</a>'
            '</div>'
            '<div class="hint">Open a .sqlite or .db file to inspect tables, columns and run SELECT queries.</div>'
            '</div>'
        )
    else:
        parts.append('<div class="section">SQLITE DATABASES ({})</div><div class="conns">'.format(len(dbs)))
        for idx, path in enumerate(dbs):
            is_act = path == active_path
            dot = '<span class="dot-on">●</span>' if is_act else '<span class="dot-off">○</span>'
            cls = "conn-active" if is_act else "conn-row"
            link_cls = "conn-link-on" if is_act else "conn-link"
            name = html.escape(os.path.basename(path))
            parts.append(
                '<div class="{cls}">{dot} '
                '<a class="{lcls}" href="subl:datacrag_explorer_action '
                '{{&quot;action&quot;:&quot;switch&quot;,&quot;index&quot;:{idx}}}">{name}</a> '
                '<span class="badge">SQLite</span> '
                '<a class="rm" href="subl:datacrag_explorer_action '
                '{{&quot;action&quot;:&quot;remove&quot;,&quot;index&quot;:{idx}}}">×</a>'
                '</div>'.format(cls=cls, dot=dot, lcls=link_cls, idx=idx, name=name)
            )
        parts.append('</div>')

        if loading:
            parts.append('<div class="empty">Loading schema…</div>')
        elif cached and cached[0] == active_path:
            _, items, err = cached
            if err:
                parts.append('<div class="err">✗ {}</div>'.format(html.escape(err)))
            elif not items:
                parts.append('<div class="empty">No tables or views found.</div>')
            else:
                tables = [it for it in items if it["kind"] == "table"]
                views = [it for it in items if it["kind"] != "table"]
                for title, group in (("TABLES", tables), ("VIEWS", views)):
                    if not group:
                        continue
                    parts.append('<div class="section">{} ({})</div>'.format(title, len(group)))
                    for item in group:
                        tname = item["name"]
                        is_exp = tname in expanded
                        arrow = "▾" if is_exp else "▸"
                        cnt = ""
                        if item.get("row_count") is not None:
                            cnt = ' <span class="cnt">{:,}</span>'.format(item["row_count"])
                        tname_attr = html.escape(tname, quote=True)
                        parts.append(
                            '<div class="row">'
                            '<a class="arrow" href="subl:datacrag_explorer_action '
                            '{{&quot;action&quot;:&quot;toggle&quot;,&quot;table&quot;:&quot;{ta}&quot;}}">{arrow}</a>'
                            '<a class="tbl" href="subl:datacrag_explorer_action '
                            '{{&quot;action&quot;:&quot;toggle&quot;,&quot;table&quot;:&quot;{ta}&quot;}}">{label}</a>'
                            '{cnt} '
                            '<a class="run" href="subl:datacrag_explorer_action '
                            '{{&quot;action&quot;:&quot;select&quot;,&quot;table&quot;:&quot;{ta}&quot;}}">▶</a>'
                            '</div>'.format(
                                ta=tname_attr, arrow=arrow,
                                label=html.escape(tname), cnt=cnt,
                            )
                        )
                        if is_exp:
                            for col in item.get("columns", []):
                                cname = col["name"]
                                cname_attr = html.escape(cname, quote=True)
                                pk = '<span class="pk">PK</span>' if col.get("pk") else ""
                                parts.append(
                                    '<div class="col">'
                                    '<a class="col-name" href="subl:datacrag_explorer_action '
                                    '{{&quot;action&quot;:&quot;insert&quot;,&quot;text&quot;:&quot;{ca}&quot;}}">{cl}</a> '
                                    '<span class="col-type">{ct}</span>{pk}'
                                    '</div>'.format(
                                        ca=cname_attr, cl=html.escape(cname),
                                        ct=html.escape(col.get("type") or ""), pk=pk,
                                    )
                                )

    css = _CSS.format(font=_font(window))
    return '<body id="datacrag-explorer"><style>{}</style>{}</body>'.format(css, "".join(parts))


def toggle_table(window, table_name):
    exp = _expanded.setdefault(window.id(), set())
    if table_name in exp:
        exp.remove(table_name)
    else:
        exp.add(table_name)
    render(window)


def find_item(window, table_name):
    cached = _schemas.get(window.id())
    if not cached:
        return None
    for item in cached[1]:
        if item["name"] == table_name:
            return item
    return None


def insert_into_editor(window, text):
    target_group = 1 if window.num_groups() >= 2 else 0
    view = window.active_view_in_group(target_group)
    if view is None:
        return
    window.focus_view(view)
    view.run_command("insert", {"characters": text})


def run_table_preview(window, table_name):
    path = get_active_path()
    if path is None:
        return
    item = find_item(window, table_name)
    sql = item["select_sql"] if item else 'SELECT * FROM "{}" LIMIT 1000'.format(table_name.replace('"', '""'))
    max_rows = int(_settings().get("max_rows", 10000))

    def execute_now():
        sublime.status_message("DataCrag: running on {}…".format(os.path.basename(path)))
        logger.write("RUN {} -> {}".format(os.path.basename(path), sql))

        def work():
            res = sources.run_sqlite_file(path, sql, max_rows)
            if res.error:
                logger.write("ERR {} ({:.0f}ms) -> {}".format(os.path.basename(path), res.elapsed_ms, res.error))
            else:
                logger.write("OK  {} ({:.0f}ms) -> {} rows".format(os.path.basename(path), res.elapsed_ms, len(res.rows)))
            sublime.set_timeout(lambda: results.show(window, res, rerun=execute_now), 0)

        sublime.set_timeout_async(work, 0)

    execute_now()
