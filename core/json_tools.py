"""Format, minify, validate and sort keys for JSON, JSONC and JSONL (no Sublime imports)."""
import json

from . import sources


def _is_jsonl(text, file_name=None):
    if file_name and file_name.lower().endswith((".jsonl", ".ndjson")):
        return True
    cleaned = sources.strip_json_comments(text).strip()
    if not cleaned:
        return False
    try:
        json.loads(cleaned)
        return False
    except json.JSONDecodeError:
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        if len(lines) > 1:
            try:
                for line in lines:
                    json.loads(line)
                return True
            except json.JSONDecodeError:
                pass
        return False


def format_json(text, file_name=None, indent=2, sort_keys=False):
    if _is_jsonl(text, file_name):
        out = []
        for raw in text.splitlines():
            s = raw.strip()
            if not s:
                continue
            obj = json.loads(s)
            out.append(json.dumps(obj, ensure_ascii=False, sort_keys=sort_keys))
        return "\n".join(out) + ("\n" if text.endswith("\n") else "")

    cleaned = sources.strip_json_comments(text).strip()
    obj = json.loads(cleaned)
    return json.dumps(obj, indent=indent, ensure_ascii=False, sort_keys=sort_keys) + (
        "\n" if text.endswith("\n") else ""
    )


def minify_json(text, file_name=None):
    if _is_jsonl(text, file_name):
        out = []
        for raw in text.splitlines():
            s = raw.strip()
            if not s:
                continue
            obj = json.loads(s)
            out.append(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
        return "\n".join(out) + ("\n" if text.endswith("\n") else "")

    cleaned = sources.strip_json_comments(text).strip()
    obj = json.loads(cleaned)
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def validate_json(text, file_name=None):
    """Return {ok, message, line, col} using 1-based line/col."""
    lower = (file_name or "").lower()
    if lower.endswith((".jsonl", ".ndjson")):
        count = 0
        for line_no, raw in enumerate(text.splitlines(), start=1):
            s = raw.strip()
            if not s:
                continue
            count += 1
            try:
                json.loads(s)
            except json.JSONDecodeError as e:
                return {
                    "ok": False,
                    "message": "Line {}: {} (col {})".format(line_no, e.msg, e.colno),
                    "line": line_no,
                    "col": e.colno,
                }
        if count == 0:
            return {"ok": False, "message": "Empty JSONL document", "line": 1, "col": 1}
        return {"ok": True, "message": "Valid JSONL ({:,} records)".format(count), "line": None, "col": None}

    cleaned = sources.strip_json_comments(text)
    try:
        doc = json.loads(cleaned)
    except json.JSONDecodeError as e:
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        if len(lines) > 1:
            try:
                for line in lines:
                    json.loads(line)
                return {
                    "ok": True,
                    "message": "Valid JSONL ({:,} records)".format(len(lines)),
                    "line": None,
                    "col": None,
                }
            except json.JSONDecodeError:
                pass
        return {
            "ok": False,
            "message": "{} (line {}, col {})".format(e.msg, e.lineno, e.colno),
            "line": e.lineno,
            "col": e.colno,
        }

    if isinstance(doc, list):
        detail = "{:,} items".format(len(doc))
    elif isinstance(doc, dict):
        detail = "{:,} keys".format(len(doc))
    else:
        detail = type(doc).__name__
    kind = "JSONC" if cleaned != text else "JSON"
    return {"ok": True, "message": "Valid {} ({})".format(kind, detail), "line": None, "col": None}
