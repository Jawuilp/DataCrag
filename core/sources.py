"""Local SQLite client and CSV/JSON row parsing helpers (pure stdlib, no Sublime imports)."""
import csv
import io
import json
import os
import re
import sqlite3
import time

from . import sqltext
from .sqltext import quote_ident

_SQLITE_MAGIC = b"SQLite format 3\x00"
_INT_RE = re.compile(r"^[+-]?(0|[1-9][0-9]*)$")
_REAL_RE = re.compile(r"^[+-]?([0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)([eE][+-]?[0-9]+)?$")
_JSON_EXTS = (".json", ".jsonl", ".ndjson", ".jsonc")


class QueryResult(object):
    def __init__(self, source, sql, columns=None, rows=None, elapsed_ms=0.0,
                 truncated=False, rowcount=None, error=None):
        self.source = source
        self.sql = sql
        self.columns = columns or []
        self.rows = rows or []
        self.elapsed_ms = elapsed_ms
        self.truncated = truncated
        self.rowcount = rowcount
        self.error = error


def _elapsed_ms(start):
    return (time.perf_counter() - start) * 1000.0


def check_sqlite_file(path):
    """Return an error message, or None if the path looks like a SQLite database."""
    if not path or not os.path.isfile(path):
        return "File not found:\n{}".format(path)
    with open(path, "rb") as f:
        head = f.read(16)
    if head and head != _SQLITE_MAGIC:
        return "This file is not a SQLite database:\n{}".format(path)
    return None


def _execute_conn(conn, sql, max_rows, source):
    start = time.perf_counter()
    try:
        cur = conn.cursor()
        cur.execute(sql)
        if cur.description is None:
            conn.commit()
            return QueryResult(source, sql, elapsed_ms=_elapsed_ms(start), rowcount=cur.rowcount)
        columns = [d[0] for d in cur.description]
        rows = cur.fetchmany(max_rows + 1)
        truncated = len(rows) > max_rows
        return QueryResult(source, sql, columns, rows[:max_rows], _elapsed_ms(start), truncated)
    except (sqlite3.Error, sqlite3.Warning, ValueError) as e:
        return QueryResult(source, sql, elapsed_ms=_elapsed_ms(start), error=str(e))


def test_sqlite_file(path):
    err = check_sqlite_file(path)
    if err:
        return err
    try:
        conn = sqlite3.connect(path)
        conn.execute("SELECT 1").fetchone()
        conn.close()
        return None
    except sqlite3.Error as e:
        return str(e)


def run_sqlite_file(path, sql, max_rows):
    source = os.path.basename(path)
    err = check_sqlite_file(path)
    if err:
        return QueryResult(source, sql, error=err)
    stmts = sqltext.split_statements(sql)
    if not stmts:
        return QueryResult(source, sql, error="Empty SQL statement")
    try:
        conn = sqlite3.connect(path)
    except sqlite3.Error as e:
        return QueryResult(source, sql, error=str(e))
    try:
        total_ms = 0.0
        last_res = None
        for idx, stmt in enumerate(stmts):
            res = _execute_conn(conn, stmt, max_rows, source)
            total_ms += res.elapsed_ms
            if res.error is not None:
                if len(stmts) > 1:
                    res.error = "Statement {}/{}: {}".format(idx + 1, len(stmts), res.error)
                res.elapsed_ms = total_ms
                return res
            last_res = res
        last_res.elapsed_ms = total_ms
        return last_res
    finally:
        conn.close()


def inspect_sqlite_schema(path):
    """Return (items, error) where each item is {name, kind, row_count, columns, select_sql}."""
    err = check_sqlite_file(path)
    if err:
        return [], err
    try:
        conn = sqlite3.connect(path)
        try:
            objects = conn.execute(
                "SELECT name, type FROM sqlite_master "
                "WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' "
                "ORDER BY CASE type WHEN 'table' THEN 0 ELSE 1 END, name"
            ).fetchall()
            items = []
            for name, kind in objects:
                qname = quote_ident(name)
                cols = [
                    {
                        "name": row[1],
                        "type": (row[2] or "ANY").upper(),
                        "notnull": bool(row[3]),
                        "pk": bool(row[5]),
                    }
                    for row in conn.execute("PRAGMA table_info({})".format(qname)).fetchall()
                ]
                count = None
                if kind == "table":
                    try:
                        count = conn.execute("SELECT COUNT(*) FROM {}".format(qname)).fetchone()[0]
                    except sqlite3.Error:
                        count = None
                items.append({
                    "name": name,
                    "kind": kind,
                    "row_count": count,
                    "columns": cols,
                    "select_sql": "SELECT * FROM {} LIMIT 1000".format(qname),
                })
            return items, None
        finally:
            conn.close()
    except sqlite3.Error as e:
        return [], str(e)


def unique_names(header):
    names = []
    used = set()
    for i, raw in enumerate(header):
        base = (raw or "").strip() or "col{}".format(i + 1)
        name = base
        k = 1
        while name.lower() in used:
            k += 1
            name = "{}_{}".format(base, k)
        used.add(name.lower())
        names.append(name)
    return names


def fit(fields, n):
    return (list(fields) + [""] * n)[:n]


def sniff_delimiter(text, file_name=None):
    if file_name and file_name.lower().endswith(".tsv"):
        return "\t"
    try:
        return csv.Sniffer().sniff(text[:20000], delimiters=",;\t|").delimiter
    except csv.Error:
        return ","


def parse_records(text, delimiter):
    """Return [(first_line, last_line, fields)] with 0-based line numbers; blank lines are skipped."""
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, skipinitialspace=True)
    records = []
    prev = 0
    for fields in reader:
        end = reader.line_num
        if fields:
            records.append((prev, end - 1, fields))
        prev = end
    return records


def guess_scalar(value):
    """Best-effort typing of a single CSV field (for Record View & CSV -> JSON)."""
    s = value.strip()
    if not s:
        return None
    if _INT_RE.match(s):
        return int(s)
    if _REAL_RE.match(s) and not (len(s) > 1 and s[0] == "0" and s[1] != "."):
        return float(s)
    return value


def strip_json_comments(text):
    """Remove // and /* */ comments outside JSON strings (JSONC support)."""
    out = []
    i = 0
    n = len(text)
    in_str = False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == '"':
                in_str = False
            i += 1
            continue
        if c == '"':
            in_str = True
            out.append(c)
            i += 1
        elif c == "/" and text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j == -1 else j
        elif c == "/" and text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j == -1 else j + 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _extract_rows_from_json_doc(doc):
    if isinstance(doc, list):
        return [item if isinstance(item, dict) else {"value": item} for item in doc]
    if isinstance(doc, dict):
        list_candidates = [
            v for v in doc.values()
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v)
        ]
        if list_candidates:
            return max(list_candidates, key=len)
        return [doc]
    return [{"value": doc}]


def _parse_jsonl(text):
    rows = []
    spans = []
    for line_no, raw in enumerate(text.splitlines()):
        stripped = raw.strip()
        if not stripped:
            continue
        obj = json.loads(stripped)
        rows.append(obj if isinstance(obj, dict) else {"value": obj})
        spans.append((line_no, line_no))
    return rows, spans


def parse_json_rows(text, file_name=None):
    """Parse JSON, JSONC, or JSONL/NDJSON into (rows_as_dicts, line_spans, is_jsonl)."""
    lower = (file_name or "").lower()
    if lower.endswith((".jsonl", ".ndjson")):
        rows, spans = _parse_jsonl(text)
        if not rows:
            raise ValueError("the JSONL file has no records")
        return rows, spans, True

    cleaned = strip_json_comments(text).strip()
    if not cleaned:
        raise ValueError("the file is empty")
    try:
        doc = json.loads(cleaned)
        rows = _extract_rows_from_json_doc(doc)
        if not rows:
            raise ValueError("the JSON array is empty")
        return rows, [], False
    except json.JSONDecodeError:
        rows, spans = _parse_jsonl(text)
        if not rows:
            raise
        return rows, spans, True


def json_array_index_at(text, offset):
    """Find the 0-based index of the array element containing `offset` in a top-level JSON array."""
    cleaned = strip_json_comments(text)
    n = len(cleaned)
    i = 0
    while i < n and cleaned[i].isspace():
        i += 1
    if i >= n or cleaned[i] != "[":
        return 0
    i += 1
    decoder = json.JSONDecoder()
    idx = 0
    while i < n:
        while i < n and (cleaned[i].isspace() or cleaned[i] == ","):
            i += 1
        if i >= n or cleaned[i] == "]":
            break
        try:
            _, end = decoder.raw_decode(cleaned, i)
        except json.JSONDecodeError:
            break
        if offset <= end:
            return idx
        idx += 1
        i = end
    return max(0, idx - 1)


def _infer_json_type(values):
    kind = "INTEGER"
    for v in values:
        if v is None:
            continue
        if isinstance(v, bool):
            return "TEXT"
        if isinstance(v, int):
            continue
        if isinstance(v, float):
            kind = "REAL"
            continue
        return "TEXT"
    return kind


def _convert_json_cell(value, col_type):
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    if col_type == "TEXT":
        return str(value)
    return value


def _collect_json_columns(rows):
    seen = {}
    ordered = []
    for row in rows:
        for k in row.keys():
            ks = str(k)
            if ks not in seen:
                seen[ks] = True
                ordered.append(ks)
    return ordered


def rows_from_dicts(dict_rows):
    raw_keys = _collect_json_columns(dict_rows)
    if not raw_keys:
        raise ValueError("no columns found in JSON objects")
    columns = unique_names(raw_keys)
    types = [_infer_json_type(r.get(k) for r in dict_rows) for k in raw_keys]
    matrix = [
        [_convert_json_cell(r.get(k), t) for k, t in zip(raw_keys, types)]
        for r in dict_rows
    ]
    return columns, types, matrix


def is_json_filename(file_name):
    return bool(file_name and file_name.lower().endswith(_JSON_EXTS))
