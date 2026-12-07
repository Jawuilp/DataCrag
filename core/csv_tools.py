"""Visual CSV / TSV tools (align, shrink, sort) and CSV <-> JSON conversion (no Sublime imports)."""
import csv
import io
import json

from . import export, sources, table


def _quote_cell(val, delimiter):
    text = str(val)
    if any(ch in text for ch in (delimiter, '"', "\n", "\r")):
        return '"' + text.replace('"', '""') + '"'
    return text


def align_columns(text, delimiter=","):
    """Pad CSV/TSV columns with spaces so every column lines up vertically."""
    records = sources.parse_records(text, delimiter)
    if not records:
        return text
    n_cols = max(len(r[2]) for r in records)
    rows = [sources.fit([c.strip() for c in r[2]], n_cols) for r in records]
    quoted = [[_quote_cell(cell, delimiter) for cell in row] for row in rows]
    widths = [max(table.display_width(row[i]) for row in quoted) for i in range(n_cols)]

    out_lines = []
    for row in quoted:
        parts = []
        for i, cell in enumerate(row):
            if i == n_cols - 1:
                parts.append(cell)
            else:
                pad = " " * (widths[i] - table.display_width(cell))
                parts.append(cell + delimiter + " " + pad)
        out_lines.append("".join(parts))
    return "\n".join(out_lines) + ("\n" if text.endswith("\n") else "")


def shrink_columns(text, delimiter=","):
    """Remove alignment padding spaces and emit compact CSV/TSV."""
    records = sources.parse_records(text, delimiter)
    if not records:
        return text
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=delimiter, lineterminator="\n")
    for _, _, fields in records:
        writer.writerow([f.strip() for f in fields])
    res = buf.getvalue()
    if not text.endswith("\n") and res.endswith("\n"):
        res = res[:-1]
    return res


def sort_by_column(text, col_index, delimiter=",", descending=False):
    """Sort data rows by `col_index`, keeping header row 0 fixed and empties last."""
    records = sources.parse_records(text, delimiter)
    if len(records) < 2:
        return text
    header = [f.strip() for f in records[0][2]]
    n_cols = len(header)
    data = [sources.fit([f.strip() for f in r[2]], n_cols) for r in records[1:]]

    non_empty = [row[col_index] for row in data if col_index < len(row) and row[col_index] != ""]
    parsed_vals = [sources.guess_scalar(v) for v in non_empty]
    numeric = bool(parsed_vals) and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in parsed_vals)

    present = []
    empties = []
    for row in data:
        raw = row[col_index] if col_index < len(row) else ""
        if raw == "":
            empties.append(row)
        else:
            key = sources.guess_scalar(raw) if numeric else raw.casefold()
            present.append((key, row))

    present.sort(key=lambda item: item[0], reverse=descending)
    sorted_rows = [header] + [item[1] for item in present] + empties

    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=delimiter, lineterminator="\n")
    writer.writerows(sorted_rows)
    res = buf.getvalue()
    if not text.endswith("\n") and res.endswith("\n"):
        res = res[:-1]
    return res


def csv_to_json(text, delimiter=","):
    records = sources.parse_records(text, delimiter)
    if not records:
        raise ValueError("the CSV file has no rows")
    columns = sources.unique_names(records[0][2])
    n = len(columns)
    out = []
    for _, _, raw_fields in records[1:]:
        row = sources.fit(raw_fields, n)
        obj = {}
        for col, raw in zip(columns, row):
            obj[col] = sources.guess_scalar(raw)
        out.append(obj)
    return json.dumps(out, indent=2, ensure_ascii=False) + "\n"


def json_to_csv(text, file_name=None):
    dict_rows, _, _ = sources.parse_json_rows(text, file_name)
    columns, _, matrix = sources.rows_from_dicts(dict_rows)
    return export.to_csv(columns, matrix)
