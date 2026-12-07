"""DataCrag — Lightweight SQL, SQLite, CSV, TSV & JSON toolkit for Sublime Text 4."""
import os
import sys

import sublime
import sublime_plugin

from .core import (
    csv_tools,
    explorer,
    export,
    json_tools,
    logger,
    record_view,
    results,
    sources,
    sql_format,
    sqltext,
)

_DATA_EXTS = (".csv", ".tsv", ".json", ".jsonl", ".ndjson", ".jsonc")
_CSV_EXTS = (".csv", ".tsv")
_JSON_EXTS = (".json", ".jsonl", ".ndjson", ".jsonc")
_SQLITE_EXTS = (".sqlite", ".sqlite3", ".db", ".s3db")


def _settings():
    return sublime.load_settings("DataCrag.sublime-settings")


def _configure_logger():
    log_path = os.path.join(sublime.packages_path(), "User", "datacrag.log")
    logger.configure(log_path, enabled=bool(_settings().get("debug_log", False)))


def plugin_loaded():
    _configure_logger()
    logger.write("LOADED python={}".format(sys.version.split()[0]))
    _refresh_all_status()


def plugin_unloaded():
    results.clear_all()
    for w in sublime.windows():
        for v in w.views():
            v.erase_status("datacrag_db")


def _is_results_view(view):
    return bool(view is not None and view.settings().get("datacrag_results"))


def _is_sql_view(view):
    if view is None or view.settings().get("datacrag_results"):
        return False
    name = (view.file_name() or "").lower()
    if name.endswith(".sql"):
        return True
    return view.match_selector(0, "source.sql")


def _is_data_view(view):
    if view is None or view.settings().get("datacrag_results"):
        return False
    name = (view.file_name() or "").lower()
    if name.endswith(_DATA_EXTS):
        return True
    return view.match_selector(0, "source.json")


def _is_csv_view(view):
    if view is None:
        return False
    return (view.file_name() or "").lower().endswith(_CSV_EXTS)


def _is_json_view(view):
    if view is None:
        return False
    name = (view.file_name() or "").lower()
    return name.endswith(_JSON_EXTS) or view.match_selector(0, "source.json")


def _refresh_status(view):
    if view is None or view.settings().get("datacrag_results"):
        return
    if _is_sql_view(view):
        active = explorer.get_active_path()
        if active:
            view.set_status("datacrag_db", "SQLite: {}".format(os.path.basename(active)))
        else:
            view.set_status("datacrag_db", "DataCrag: No SQLite DB")
    else:
        view.erase_status("datacrag_db")


def _refresh_all_status():
    for w in sublime.windows():
        _refresh_status(w.active_view())


def _find_sqlite_files(window, limit=40):
    found = []
    seen = set()
    skip = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}
    for folder in (window.folders() if window else []):
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if d not in skip and not d.startswith(".")]
            for fn in files:
                if fn.lower().endswith(_SQLITE_EXTS):
                    full = os.path.abspath(os.path.join(root, fn))
                    if full not in seen:
                        seen.add(full)
                        found.append(full)
                        if len(found) >= limit:
                            return found
    return found


class DatacragOpenExplorerCommand(sublime_plugin.WindowCommand):
    def is_visible(self, from_context=False):
        if not from_context:
            return True
        v = self.window.active_view()
        return _is_sql_view(v) or _is_data_view(v) or _is_results_view(v)

    def run(self, from_context=False):
        explorer.open_explorer(self.window, refresh_schema=True)


class DatacragCloseExplorerCommand(sublime_plugin.WindowCommand):
    def run(self):
        explorer.close_explorer(self.window)


class DatacragExplorerActionCommand(sublime_plugin.WindowCommand):
    def run(self, action="", index=None, table="", text=""):
        if action == "refresh":
            explorer.reload_schema(self.window)
            return
        if action == "switch" and index is not None:
            dbs = explorer.list_databases()
            if 0 <= index < len(dbs):
                explorer.set_active(dbs[index])
                _refresh_all_status()
                explorer.reload_schema(self.window)
            return
        if action == "remove" and index is not None:
            dbs = explorer.list_databases()
            if 0 <= index < len(dbs):
                explorer.remove_database(dbs[index])
                _refresh_all_status()
                explorer.reload_schema(self.window)
            return
        if action == "toggle" and table:
            explorer.toggle_table(self.window, table)
            return
        if action == "select" and table:
            explorer.run_table_preview(self.window, table)
            return
        if action == "insert" and text:
            explorer.insert_into_editor(self.window, text)


class DatacragConnectSqliteCommand(sublime_plugin.WindowCommand):
    def run(self):
        found = _find_sqlite_files(self.window)
        items = [["Enter SQLite file path…", "Type or paste full path to a .sqlite / .db file"]]
        for path in found:
            items.append([os.path.basename(path), path])

        def on_pick(idx):
            if idx == -1:
                return
            if idx == 0:
                self._prompt_path()
            else:
                self._connect(found[idx - 1])

        self.window.show_quick_panel(items, on_pick)

    def _prompt_path(self):
        self.window.show_input_panel(
            "SQLite file path:",
            "",
            lambda raw: self._connect(raw.strip().strip('"').strip("'")),
            None,
            None,
        )

    def _connect(self, path):
        if not path:
            return
        err = sources.test_sqlite_file(path)
        if err:
            sublime.error_message("DataCrag: " + err)
            return
        saved = explorer.save_database(path)
        _refresh_all_status()
        explorer.open_explorer(self.window, refresh_schema=True)
        sublime.status_message("DataCrag: connected to " + os.path.basename(saved))


class DatacragListTablesCommand(sublime_plugin.WindowCommand):
    def run(self):
        path = explorer.get_active_path()
        if not path:
            self.window.run_command("datacrag_connect_sqlite")
            return
        items, err = sources.inspect_sqlite_schema(path)
        if err:
            sublime.error_message("DataCrag: " + err)
            return
        if not items:
            sublime.status_message("DataCrag: no tables found in " + os.path.basename(path))
            return

        rows = []
        for it in items:
            cnt = "{:,} rows".format(it["row_count"]) if it.get("row_count") is not None else it["kind"]
            rows.append([it["name"], "{} · {} columns".format(cnt, len(it.get("columns", [])))])

        def on_pick(idx):
            if idx != -1:
                explorer.run_table_preview(self.window, items[idx]["name"])

        self.window.show_quick_panel(rows, on_pick)


class DatacragRunQueryCommand(sublime_plugin.WindowCommand):
    def is_visible(self, from_context=False):
        return (not from_context) or _is_sql_view(self.window.active_view())

    def run(self, from_context=False):
        view = self.window.active_view()
        if view is None:
            return
        path = explorer.get_active_path()
        if not path:
            sublime.status_message("DataCrag: connect a local SQLite file first")
            self.window.run_command("datacrag_connect_sqlite")
            return

        sel = view.sel()[0] if len(view.sel()) else sublime.Region(0, 0)
        if not sel.empty():
            sql = view.substr(sel).strip()
        else:
            full = view.substr(sublime.Region(0, view.size()))
            span = sqltext.statement_at(full, sel.b)
            if span is None:
                sublime.status_message("DataCrag: no SQL statement at cursor")
                return
            sql = full[span[0]:span[1]].strip()
        if not sql:
            sublime.status_message("DataCrag: empty SQL statement")
            return

        max_rows = int(_settings().get("max_rows", 10000))
        window = self.window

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


class DatacragSetContentCommand(sublime_plugin.TextCommand):
    def run(self, edit, text="", caret_line=0, caret_col=0):
        self.view.replace(edit, sublime.Region(0, self.view.size()), text)
        pt = self.view.text_point(caret_line, caret_col)
        self.view.sel().clear()
        self.view.sel().add(sublime.Region(pt, pt))
        self.view.show(pt)


class DatacragResultsActionCommand(sublime_plugin.WindowCommand):
    def run(self, action=""):
        state = results.get_state(self.window)
        if action == "prev":
            results.change_page(self.window, -1)
        elif action == "next":
            results.change_page(self.window, 1)
        elif action == "copy_csv":
            results.copy_all(self.window, "csv")
        elif action == "copy_json":
            results.copy_all(self.window, "json")
        elif action == "record":
            self.window.run_command("datacrag_record_view")
        elif action == "rerun" and state and state.rerun:
            state.rerun()


class DatacragCopyCellCommand(sublime_plugin.TextCommand):
    def is_visible(self, from_context=False):
        return _is_results_view(self.view)

    def run(self, edit, from_context=False):
        if self.view.settings().get("datacrag_results") and len(self.view.sel()):
            results.copy_cell(self.view.window(), self.view, self.view.sel()[0].b)


class DatacragCopyRowJsonCommand(sublime_plugin.TextCommand):
    def is_visible(self, from_context=False):
        return _is_results_view(self.view)

    def run(self, edit, from_context=False):
        if self.view.settings().get("datacrag_results") and len(self.view.sel()):
            results.copy_row_json(self.view.window(), self.view, self.view.sel()[0].b)


class DatacragRecordViewCommand(sublime_plugin.WindowCommand):
    def is_visible(self, from_context=False):
        if not from_context:
            return True
        v = self.window.active_view()
        return _is_results_view(v) or _is_data_view(v)

    def run(self, from_context=False):
        view = self.window.active_view()
        if view is None:
            return
        if view.settings().get("datacrag_results"):
            self._from_results(view)
        elif _is_json_view(view):
            self._from_json(view)
        elif _is_csv_view(view):
            self._from_csv(view)
        else:
            panel = self.window.find_output_panel(results.PANEL_NAME)
            if panel is not None and results.get_state(self.window) is not None:
                self._from_results(panel)
            else:
                sublime.status_message("DataCrag: open a SQL result, CSV, or JSON tab for Record View")

    def _show_popup(self, view, columns, rows, index, subtitle):
        if not rows:
            sublime.status_message("DataCrag: no rows to inspect")
            return
        total = len(rows)
        index = max(0, min(index, total - 1))
        font_face = view.settings().get("font_face") or "monospace"
        body = record_view.build_html(columns, rows[index], index, total, subtitle, font_face)

        def on_navigate(href):
            if href == "close":
                view.hide_popup()
            elif href == "prev":
                self._show_popup(view, columns, rows, index - 1, subtitle)
            elif href == "next":
                self._show_popup(view, columns, rows, index + 1, subtitle)
            elif href == "copy_json":
                sublime.set_clipboard(export.row_to_json(columns, rows[index]))
                sublime.status_message("DataCrag: row copied as JSON")
            elif href.startswith("copy:"):
                col_i = int(href.split(":", 1)[1])
                val = rows[index][col_i] if col_i < len(rows[index]) else None
                sublime.set_clipboard(export.copy_value(val))
                sublime.status_message("DataCrag: copied " + columns[col_i])

        view.show_popup(body, max_width=760, max_height=520, on_navigate=on_navigate)

    def _from_results(self, panel):
        state = results.get_state(self.window)
        if state is None or not state.result.rows:
            return
        pt = panel.sel()[0].b if len(panel.sel()) else 0
        idx = results.row_index_at(self.window, panel, pt)
        if idx is None:
            idx = state.page * results.page_size()
        self._show_popup(panel, state.result.columns, state.result.rows, idx, state.result.source)

    def _from_csv(self, view):
        text = view.substr(sublime.Region(0, view.size()))
        delim = sources.sniff_delimiter(text, view.file_name())
        records = sources.parse_records(text, delim)
        if len(records) < 2:
            sublime.status_message("DataCrag: CSV needs a header and at least one data row")
            return
        columns = sources.unique_names(records[0][2])
        n = len(columns)
        rows = [[sources.guess_scalar(c) for c in sources.fit(r[2], n)] for r in records[1:]]
        cur_line = view.rowcol(view.sel()[0].b)[0] if len(view.sel()) else 1
        idx = 0
        for i, (first_l, last_l, _) in enumerate(records[1:]):
            if first_l <= cur_line <= last_l:
                idx = i
                break
        label = os.path.basename(view.file_name() or "CSV")
        self._show_popup(view, columns, rows, idx, label)

    def _from_json(self, view):
        text = view.substr(sublime.Region(0, view.size()))
        try:
            dict_rows, spans, is_jsonl = sources.parse_json_rows(text, view.file_name())
            columns, _, matrix = sources.rows_from_dicts(dict_rows)
        except Exception as e:
            sublime.status_message("DataCrag: invalid JSON — {}".format(e))
            return
        pt = view.sel()[0].b if len(view.sel()) else 0
        idx = 0
        if is_jsonl and spans:
            cur_line = view.rowcol(pt)[0]
            for i, (first_l, last_l) in enumerate(spans):
                if first_l <= cur_line <= last_l:
                    idx = i
                    break
        else:
            idx = sources.json_array_index_at(text, pt)
        label = os.path.basename(view.file_name() or "JSON")
        self._show_popup(view, columns, matrix, idx, label)


def _target_region(view):
    sel = view.sel()[0] if len(view.sel()) else sublime.Region(0, 0)
    return sel if not sel.empty() else sublime.Region(0, view.size())


class DatacragFormatSqlCommand(sublime_plugin.TextCommand):
    def is_visible(self, from_context=False):
        return (not from_context) or _is_sql_view(self.view)

    def run(self, edit, from_context=False):
        reg = _target_region(self.view)
        src = self.view.substr(reg)
        out = sql_format.format_sql(src)
        self.view.replace(edit, reg, out)
        sublime.status_message("DataCrag: SQL formatted")


class DatacragMinifySqlCommand(sublime_plugin.TextCommand):
    def is_visible(self, from_context=False):
        return (not from_context) or _is_sql_view(self.view)

    def run(self, edit, from_context=False):
        reg = _target_region(self.view)
        src = self.view.substr(reg)
        out = sql_format.minify_sql(src)
        self.view.replace(edit, reg, out)
        sublime.status_message("DataCrag: SQL minified")


class DatacragFormatJsonCommand(sublime_plugin.TextCommand):
    def is_visible(self, sort_keys=False, from_context=False):
        return (not from_context) or _is_json_view(self.view)

    def run(self, edit, sort_keys=False, from_context=False):
        reg = _target_region(self.view)
        src = self.view.substr(reg)
        try:
            out = json_tools.format_json(src, self.view.file_name(), sort_keys=bool(sort_keys))
        except Exception as e:
            sublime.status_message("DataCrag: JSON error — {}".format(e))
            return
        self.view.replace(edit, reg, out)
        sublime.status_message("DataCrag: JSON formatted" + (" (keys sorted)" if sort_keys else ""))


class DatacragMinifyJsonCommand(sublime_plugin.TextCommand):
    def is_visible(self, from_context=False):
        return (not from_context) or _is_json_view(self.view)

    def run(self, edit, from_context=False):
        reg = _target_region(self.view)
        src = self.view.substr(reg)
        try:
            out = json_tools.minify_json(src, self.view.file_name())
        except Exception as e:
            sublime.status_message("DataCrag: JSON error — {}".format(e))
            return
        self.view.replace(edit, reg, out)
        sublime.status_message("DataCrag: JSON minified")


class DatacragValidateJsonCommand(sublime_plugin.TextCommand):
    def is_visible(self, from_context=False):
        return (not from_context) or _is_json_view(self.view)

    def run(self, edit, from_context=False):
        src = self.view.substr(sublime.Region(0, self.view.size()))
        res = json_tools.validate_json(src, self.view.file_name())
        if res["ok"]:
            sublime.status_message("DataCrag: ✓ " + res["message"])
        else:
            if res.get("line"):
                pt = self.view.text_point(res["line"] - 1, max(0, (res.get("col") or 1) - 1))
                self.view.sel().clear()
                self.view.sel().add(sublime.Region(pt, pt))
                self.view.show_at_center(pt)
            sublime.error_message("DataCrag JSON Validation Error:\n\n" + res["message"])


class DatacragCsvAlignCommand(sublime_plugin.TextCommand):
    def is_visible(self, from_context=False):
        return (not from_context) or _is_csv_view(self.view)

    def run(self, edit, from_context=False):
        reg = sublime.Region(0, self.view.size())
        src = self.view.substr(reg)
        delim = sources.sniff_delimiter(src, self.view.file_name())
        self.view.settings().set("word_wrap", False)
        self.view.replace(edit, reg, csv_tools.align_columns(src, delim))
        sublime.status_message("DataCrag: CSV columns aligned")


class DatacragCsvShrinkCommand(sublime_plugin.TextCommand):
    def is_visible(self, from_context=False):
        return (not from_context) or _is_csv_view(self.view)

    def run(self, edit, from_context=False):
        reg = sublime.Region(0, self.view.size())
        src = self.view.substr(reg)
        delim = sources.sniff_delimiter(src, self.view.file_name())
        self.view.replace(edit, reg, csv_tools.shrink_columns(src, delim))
        sublime.status_message("DataCrag: CSV columns shrunk")


class DatacragCsvSortCommand(sublime_plugin.WindowCommand):
    def is_visible(self, from_context=False):
        return (not from_context) or _is_csv_view(self.window.active_view())

    def run(self, from_context=False):
        view = self.window.active_view()
        if view is None:
            return
        src = view.substr(sublime.Region(0, view.size()))
        delim = sources.sniff_delimiter(src, view.file_name())
        records = sources.parse_records(src, delim)
        if len(records) < 2:
            sublime.status_message("DataCrag: CSV needs a header and at least one data row")
            return
        headers = [h.strip() or "col{}".format(i + 1) for i, h in enumerate(records[0][2])]
        choices = []
        for i, h in enumerate(headers):
            choices.append(["{} ↑ (Ascending)".format(h), "Column {}".format(i + 1)])
            choices.append(["{} ↓ (Descending)".format(h), "Column {}".format(i + 1)])

        def on_pick(idx):
            if idx == -1:
                return
            col_i = idx // 2
            desc = (idx % 2) == 1
            out = csv_tools.sort_by_column(src, col_i, delim, descending=desc)
            view.run_command("datacrag_replace_all", {"text": out})
            sublime.status_message("DataCrag: sorted by {} ({})".format(headers[col_i], "DESC" if desc else "ASC"))

        self.window.show_quick_panel(choices, on_pick)


class DatacragReplaceAllCommand(sublime_plugin.TextCommand):
    def run(self, edit, text=""):
        self.view.replace(edit, sublime.Region(0, self.view.size()), text)


class DatacragCsvToJsonCommand(sublime_plugin.WindowCommand):
    def is_visible(self, from_context=False):
        return (not from_context) or _is_csv_view(self.window.active_view())

    def run(self, from_context=False):
        view = self.window.active_view()
        if view is None:
            return
        src = view.substr(sublime.Region(0, view.size()))
        delim = sources.sniff_delimiter(src, view.file_name())
        try:
            out = csv_tools.csv_to_json(src, delim)
        except Exception as e:
            sublime.error_message("DataCrag: " + str(e))
            return
        nv = self.window.new_file()
        nv.set_scratch(True)
        nv.assign_syntax("Packages/JSON/JSON.sublime-syntax")
        nv.run_command("datacrag_replace_all", {"text": out})


class DatacragJsonToCsvCommand(sublime_plugin.WindowCommand):
    def is_visible(self, from_context=False):
        return (not from_context) or _is_json_view(self.window.active_view())

    def run(self, from_context=False):
        view = self.window.active_view()
        if view is None:
            return
        src = view.substr(sublime.Region(0, view.size()))
        try:
            out = csv_tools.json_to_csv(src, view.file_name())
        except Exception as e:
            sublime.error_message("DataCrag: " + str(e))
            return
        nv = self.window.new_file()
        nv.set_scratch(True)
        nv.assign_syntax("Packages/DataCrag/DataCragCSV.sublime-syntax")
        nv.run_command("datacrag_replace_all", {"text": out})


def _sync_csv_syntax(view):
    if view is None or not (view.file_name() or "").lower().endswith(".csv"):
        return
    sample = view.substr(sublime.Region(0, min(view.size(), 4096)))
    if sources.sniff_delimiter(sample, view.file_name()) == ";":
        syn = "Packages/DataCrag/DataCragCSV_Semicolon.sublime-syntax"
        if (view.settings().get("syntax") or "") != syn:
            view.assign_syntax(syn)
            view.settings().set("word_wrap", False)


class DatacragListener(sublime_plugin.EventListener):
    def on_load_async(self, view):
        _sync_csv_syntax(view)

    def on_activated_async(self, view):
        _refresh_status(view)
        _sync_csv_syntax(view)
        if view.settings().get("datacrag_results") and view.window():
            sublime.set_timeout(lambda: results.refresh_if_resized(view.window()), 20)

    def on_query_context(self, view, key, operator, operand, match_all):
        val = None
        if key == "datacrag_results":
            val = bool(view.settings().get("datacrag_results"))
        elif key == "datacrag_data_file":
            val = _is_data_view(view)
        elif key == "datacrag_sql_file":
            val = _is_sql_view(view)
        elif key == "datacrag_csv_file":
            val = _is_csv_view(view)
        elif key == "datacrag_json_file":
            val = _is_json_view(view)
        else:
            return None
        if operator == sublime.OP_EQUAL:
            return val == operand
        if operator == sublime.OP_NOT_EQUAL:
            return val != operand
        return None
