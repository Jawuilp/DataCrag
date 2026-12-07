"""Standalone smoke test for DataCrag core modules. Run: python tests/smoke_test.py"""
import os
import sqlite3
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core import (  # noqa: E402
    csv_tools,
    export,
    json_tools,
    logger,
    record_view,
    sources,
    sql_format,
    sqltext,
    table,
)

# --- SQL text splitting & cursor statement detection
q = "-- header\nSELECT 1 AS a; SELECT ';' AS b; SELECT 2 AS c;"
assert len(sqltext.split_statements(q)) == 3
s, e = sqltext.statement_at(q, 0)
assert q[s:e] == "SELECT 1 AS a", q[s:e]

# --- SQL formatter & minifier
raw_sql = "select id, email from users u left join orders o on o.user_id = u.id where u.active = 1 and o.total > 50;"
fmt_sql = sql_format.format_sql(raw_sql)
assert "SELECT\n" in fmt_sql and "\nFROM users u\nLEFT JOIN orders o" in fmt_sql, fmt_sql
fmt_cols = sql_format.format_sql("select id, settings, p.name as plan from users where settings is not null;")
assert "    settings," in fmt_cols and "WHERE settings IS NOT NULL" in fmt_cols and "AS plan" in fmt_cols, fmt_cols
assert sql_format.minify_sql("-- note\nSELECT id, email FROM users;") == "SELECT id, email FROM users;"

# --- JSON / JSONC / JSONL
sorted_json = json_tools.format_json('{"b": 1, "a": 2} // comment', "test.jsonc", sort_keys=True)
assert sorted_json.index('"a"') < sorted_json.index('"b"')
assert json_tools.minify_json(sorted_json, "test.json") == '{"a":2,"b":1}'
assert json_tools.validate_json('{"x":1}\n{"x":2}\n', "events.jsonl")["ok"] is True
bad_v = json_tools.validate_json('{"a": 1}\n{"b": }', "bad.jsonl")
assert bad_v["ok"] is False and bad_v["line"] == 2

# --- CSV align / shrink / sort & CSV <-> JSON
sample_csv = "id,name,score\n2,Bob,9\n10,Ana,100\n1,Leo,\n"
aligned = csv_tools.align_columns(sample_csv)
assert "Bob, " in aligned and csv_tools.shrink_columns(aligned) == sample_csv
quoted_csv = 'id,note,meta\n1,"a, b","{""k"": 1}"\n2,"line1\nline2",\n'
assert csv_tools.shrink_columns(csv_tools.align_columns(quoted_csv)) == quoted_csv
sorted_num = csv_tools.sort_by_column(sample_csv, 0, descending=False)
assert sorted_num.splitlines()[1].startswith("1,") and sorted_num.splitlines()[3].startswith("10,")
sorted_desc = csv_tools.sort_by_column(sample_csv, 2, descending=True)
assert sorted_desc.splitlines()[1].startswith("10,") and sorted_desc.splitlines()[-1] == "1,Leo,"
conv_json = csv_tools.csv_to_json(sample_csv)
assert '"score": 100' in conv_json
conv_csv = csv_tools.json_to_csv(conv_json, "out.json")
assert conv_csv.splitlines()[0] == "id,name,score"

# --- Local SQLite client (temp DB)
tmp_db = os.path.join(tempfile.gettempdir(), "datacrag_smoke.sqlite")
if os.path.exists(tmp_db):
    os.remove(tmp_db)
conn = sqlite3.connect(tmp_db)
conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, score REAL)")
conn.executemany("INSERT INTO users VALUES (?, ?, ?)", [(1, "Ana", 98.5), (2, "Bob", None)])
conn.commit()
conn.close()

try:
    assert sources.test_sqlite_file(tmp_db) is None
    items, err = sources.inspect_sqlite_schema(tmp_db)
    assert err is None and len(items) == 1 and items[0]["name"] == "users" and items[0]["row_count"] == 2
    res = sources.run_sqlite_file(tmp_db, "SELECT id, name, score FROM users ORDER BY id;", 100)
    assert res.error is None and len(res.rows) == 2 and res.rows[0] == (1, "Ana", 98.5)
    multi = sources.run_sqlite_file(tmp_db, "SELECT 1 AS x; SELECT 2 AS y;", 100)
    assert multi.error is None and multi.rows == [(2,)]
finally:
    os.remove(tmp_db)

# --- Grid, Export & Record View HTML
grid = table.render(["id", "name"], [(1, "Ana"), (2, None)])
assert len(grid) == 4 and "NULL" in grid[3]
assert "Ana" in export.to_csv(["id", "name"], [(1, "Ana")])
assert '"name": "Ana"' in export.to_json(["id", "name"], [(1, "Ana")])
rv_html = record_view.build_html(["id", "name"], [1, "Ana"], 0, 2, "users", "Consolas")
assert "datacrag-record" in rv_html and "Record 1 / 2" in rv_html

# --- Logger
tmp_log = os.path.join(tempfile.gettempdir(), "datacrag_smoke.log")
logger.configure(tmp_log, enabled=True)
logger.write("smoke check")
assert os.path.isfile(tmp_log) and "[DataCrag " in open(tmp_log, encoding="utf-8").read()
os.remove(tmp_log)

print("OK: all DataCrag smoke checks passed")
