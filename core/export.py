"""Serialize result rows to basic CSV / JSON for clipboard copy (no Sublime imports)."""
import csv
import io
import json


def _plain(value):
    if isinstance(value, bytes):
        return value.hex()
    return value


def to_csv(columns, rows):
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow(["" if v is None else _plain(v) for v in row])
    return buf.getvalue()


def to_json(columns, rows):
    data = [dict(zip(columns, [_plain(v) for v in row])) for row in rows]
    return json.dumps(data, indent=2, ensure_ascii=False)


def row_to_json(columns, row):
    return json.dumps(dict(zip(columns, [_plain(v) for v in row])), indent=2, ensure_ascii=False)


def copy_value(value):
    if value is None:
        return ""
    return str(_plain(value))
