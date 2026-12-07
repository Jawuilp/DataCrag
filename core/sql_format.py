"""Zero-dependency SQL formatter & minifier (pure Python, no Sublime imports)."""
import re

_MULTI_OPS = ("<>", "!=", "<=", ">=", "||", "::", "->>", "->", "~*", "!~")

_KEYWORDS = {
    "SELECT", "DISTINCT", "ALL", "TOP", "FROM", "WHERE", "AND", "OR", "NOT", "IN",
    "IS", "NULL", "TRUE", "FALSE", "AS", "ON", "USING", "JOIN", "INNER", "LEFT",
    "RIGHT", "FULL", "OUTER", "CROSS", "NATURAL", "APPLY", "LATERAL",
    "GROUP", "BY", "HAVING", "ORDER", "ASC", "DESC", "NULLS", "FIRST", "LAST",
    "LIMIT", "OFFSET", "FETCH", "NEXT", "ROWS", "ONLY", "QUALIFY", "PREWHERE",
    "UNION", "INTERSECT", "EXCEPT",
    "INSERT", "INTO", "VALUES", "UPDATE", "SET", "DELETE", "MERGE", "WHEN",
    "MATCHED", "THEN", "ELSE", "END", "CASE", "RETURNING", "ON", "CONFLICT", "DO", "NOTHING",
    "CREATE", "REPLACE", "ALTER", "DROP", "TRUNCATE", "TABLE", "VIEW", "INDEX",
    "IF", "EXISTS", "PRIMARY", "KEY", "FOREIGN", "REFERENCES", "UNIQUE", "CHECK",
    "DEFAULT", "CONSTRAINT", "ADD", "COLUMN", "CASCADE", "RESTRICT", "AUTOINCREMENT",
    "AUTO_INCREMENT", "SERIAL", "BIGSERIAL", "WITH", "RECURSIVE", "EXPLAIN", "ANALYZE",
    "BEGIN", "COMMIT", "ROLLBACK", "TRANSACTION", "LIKE", "ILIKE",
    "BETWEEN", "OVER", "PARTITION", "WINDOW", "WITHIN", "CAST", "COALESCE",
    "COUNT", "SUM", "AVG", "MIN", "MAX", "NOLOCK",
}

_MAJOR_CLAUSES_2 = {
    ("GROUP", "BY"), ("ORDER", "BY"), ("INSERT", "INTO"), ("DELETE", "FROM"),
    ("LEFT", "JOIN"), ("RIGHT", "JOIN"), ("INNER", "JOIN"), ("FULL", "JOIN"),
    ("CROSS", "JOIN"), ("NATURAL", "JOIN"), ("CROSS", "APPLY"), ("OUTER", "APPLY"),
    ("UNION", "ALL"), ("ON", "CONFLICT"), ("DO", "UPDATE"), ("DO", "NOTHING"),
    ("QUERY", "PLAN"),
}
_MAJOR_CLAUSES_3 = {
    ("LEFT", "OUTER", "JOIN"), ("RIGHT", "OUTER", "JOIN"), ("FULL", "OUTER", "JOIN"),
    ("CREATE", "OR", "REPLACE"), ("EXPLAIN", "QUERY", "PLAN"),
}
_MAJOR_CLAUSES_1 = {
    "SELECT", "FROM", "WHERE", "HAVING", "LIMIT", "OFFSET", "FETCH", "QUALIFY",
    "PREWHERE", "UNION", "INTERSECT", "EXCEPT", "JOIN",
    "VALUES", "SET", "UPDATE", "RETURNING", "WITH", "ON", "USING",
}
_AND_OR = {"AND", "OR"}


def _tokenize(sql):
    """Yield (kind, value) tokens: 'comment', 'string', 'ident', 'word', 'number', 'op', 'punct'."""
    tokens = []
    i = 0
    n = len(sql)
    while i < n:
        c = sql[i]
        if c.isspace():
            i += 1
            continue
        if c == "-" and sql.startswith("--", i):
            j = sql.find("\n", i)
            end = n if j == -1 else j
            tokens.append(("comment", sql[i:end]))
            i = end
            continue
        if c == "/" and sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            end = n if j == -1 else j + 2
            tokens.append(("comment", sql[i:end]))
            i = end
            continue
        if c == "'":
            j = i + 1
            while j < n:
                if sql[j] == "'":
                    if j + 1 < n and sql[j + 1] == "'":
                        j += 2
                        continue
                    j += 1
                    break
                if sql[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                j += 1
            tokens.append(("string", sql[i:j]))
            i = j
            continue
        if c in ('"', "`"):
            j = i + 1
            while j < n:
                if sql[j] == c:
                    if j + 1 < n and sql[j + 1] == c:
                        j += 2
                        continue
                    j += 1
                    break
                j += 1
            tokens.append(("ident", sql[i:j]))
            i = j
            continue
        if c == "[":
            j = sql.find("]", i + 1)
            end = n if j == -1 else j + 1
            tokens.append(("ident", sql[i:end]))
            i = end
            continue
        if c.isdigit():
            m = re.match(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", sql[i:])
            val = m.group(0)
            tokens.append(("number", val))
            i += len(val)
            continue
        if c.isalpha() or c in ("_", "$", "@", ":"):
            m = re.match(r"[A-Za-z_@$][A-Za-z0-9_$]*|:[A-Za-z_][A-Za-z0-9_]*", sql[i:])
            if m:
                val = m.group(0)
                tokens.append(("word", val))
                i += len(val)
                continue
        matched_op = False
        for op in _MULTI_OPS:
            if sql.startswith(op, i):
                tokens.append(("op", op))
                i += len(op)
                matched_op = True
                break
        if matched_op:
            continue
        if c in ("(", ")", ",", ";", "."):
            tokens.append(("punct", c))
            i += 1
            continue
        tokens.append(("op", c))
        i += 1
    return tokens


def _split_statements(tokens):
    stmts = []
    cur = []
    for tok in tokens:
        if tok == ("punct", ";"):
            stmts.append(cur)
            cur = []
        else:
            cur.append(tok)
    if cur:
        stmts.append(cur)
    return stmts


def _word_upper(tok):
    return tok[1].upper() if tok[0] == "word" else None


def _is_short_paren(tokens, idx):
    """True if parenthesized group starting at `idx` has <= 50 chars and no sub-SELECT/CREATE."""
    depth = 0
    length = 0
    for k in range(idx, len(tokens)):
        kind, val = tokens[k]
        if kind == "comment":
            return False
        if kind == "punct" and val == "(":
            depth += 1
        elif kind == "punct" and val == ")":
            depth -= 1
            if depth == 0:
                return length <= 50
        else:
            if kind == "word" and val.upper() in ("SELECT", "FROM", "WHERE", "UNION", "CREATE"):
                return False
            length += len(val) + 1
    return False


def _format_statement(tokens, indent_size):
    lines = []
    buf = []
    depth = 0
    select_depths = []
    short_depth = None

    def flush():
        text = "".join(buf).rstrip()
        if text:
            lines.append((" " * (depth * indent_size)) + text)
        buf.clear()

    def close_select_if_needed():
        nonlocal depth
        if select_depths and depth == select_depths[-1]:
            select_depths.pop()
            depth = max(0, depth - 1)

    def push_text(s):
        buf.append(s)

    i = 0
    n = len(tokens)
    while i < n:
        kind, val = tokens[i]

        if kind == "comment":
            if val.startswith("--"):
                if buf:
                    push_text("  " + val)
                else:
                    lines.append((" " * (depth * indent_size)) + val)
                flush()
            else:
                if buf and not buf[-1].endswith((" ", "(")):
                    push_text(" ")
                push_text(val)
            i += 1
            continue

        w0 = _word_upper(tokens[i])
        w1 = _word_upper(tokens[i + 1]) if i + 1 < n else None
        w2 = _word_upper(tokens[i + 2]) if i + 2 < n else None

        if short_depth is None and w0 and w1 and w2 and (w0, w1, w2) in _MAJOR_CLAUSES_3:
            flush()
            close_select_if_needed()
            push_text("{} {} {}".format(w0, w1, w2))
            i += 3
            continue

        if short_depth is None and w0 and w1 and (w0, w1) in _MAJOR_CLAUSES_2:
            flush()
            close_select_if_needed()
            push_text("{} {}".format(w0, w1))
            i += 2
            continue

        if short_depth is None and w0 in _MAJOR_CLAUSES_1:
            flush()
            close_select_if_needed()
            push_text(w0)
            if w0 == "SELECT" and _select_has_comma(tokens, i + 1):
                flush()
                depth += 1
                select_depths.append(depth)
            i += 1
            continue

        if short_depth is None and w0 in _AND_OR:
            flush()
            push_text("  " + w0)
            i += 1
            continue

        if kind == "punct" and val == "(":
            if short_depth is None and _is_short_paren(tokens, i):
                if buf and not buf[-1].endswith((" ", "(")) and not _prev_is_func(tokens, i):
                    push_text(" ")
                push_text("(")
                short_depth = depth
                depth += 1
            elif short_depth is not None:
                push_text("(")
                depth += 1
            else:
                if buf and not buf[-1].endswith((" ", "(")):
                    push_text(" ")
                push_text("(")
                flush()
                depth += 1
            i += 1
            continue

        if kind == "punct" and val == ")":
            if short_depth is not None:
                depth = max(0, depth - 1)
                push_text(")")
                if depth == short_depth:
                    short_depth = None
            else:
                flush()
                close_select_if_needed()
                depth = max(0, depth - 1)
                push_text(")")
            i += 1
            continue

        if kind == "punct" and val == ",":
            push_text(",")
            in_sel = bool(select_depths and depth == select_depths[-1])
            if short_depth is None and (in_sel or _in_create_or_values(lines, buf)):
                flush()
            i += 1
            continue

        if kind == "punct" and val == ".":
            if buf and buf[-1].endswith(" "):
                buf[-1] = buf[-1][:-1]
            push_text(".")
            i += 1
            continue

        out_val = w0 if (kind == "word" and w0 in _KEYWORDS) else val

        if buf and not buf[-1].endswith((" ", "(", ".", "::")):
            if not (kind == "op" and val == "::"):
                push_text(" ")
        push_text(out_val)
        i += 1

    flush()
    while select_depths:
        select_depths.pop()
        depth = max(0, depth - 1)
    return "\n".join(lines)


def _prev_is_func(tokens, idx):
    if idx == 0:
        return False
    prev = tokens[idx - 1]
    return prev[0] == "word" and prev[1].upper() not in (
        "IN", "AND", "OR", "NOT", "VALUES", "ON", "AS", "EXISTS", "ANY", "ALL", "SOME", "CASE", "WHEN",
    )


def _select_has_comma(tokens, start_idx):
    depth = 0
    for k in range(start_idx, len(tokens)):
        kind, val = tokens[k]
        if kind == "punct":
            if val == "(":
                depth += 1
            elif val == ")":
                if depth == 0:
                    return False
                depth -= 1
            elif val == "," and depth == 0:
                return True
        elif kind == "word" and depth == 0 and val.upper() in ("FROM", "WHERE", "UNION", "INTO", "LIMIT"):
            return False
    return False


def _in_create_or_values(lines, buf):
    if not lines:
        return False
    first = lines[0].lstrip().upper()
    return first.startswith("CREATE ")


def format_sql(text, indent_size=4):
    """Format one or more SQL statements cleanly without external dependencies."""
    tokens = _tokenize(text)
    if not tokens:
        return text
    stmts = _split_statements(tokens)
    has_trailing_semi = tokens[-1] == ("punct", ";")
    formatted = []
    for idx, st in enumerate(stmts):
        if not st:
            continue
        block = _format_statement(st, indent_size)
        if idx < len(stmts) - 1 or has_trailing_semi:
            block = block.rstrip() + ";"
        formatted.append(block)
    return "\n\n".join(formatted) + ("\n" if text.endswith("\n") else "")


def minify_sql(text):
    """Collapse SQL into minimal single-line statements, stripping comments outside strings."""
    tokens = [t for t in _tokenize(text) if t[0] != "comment"]
    if not tokens:
        return ""
    out = []
    for i, (kind, val) in enumerate(tokens):
        if kind == "word" and val.upper() in _KEYWORDS:
            val = val.upper()
        if not out:
            out.append(val)
            continue
        prev_kind, prev_val = tokens[i - 1]
        no_space_before = (
            (kind == "punct" and val in (")", ",", ";", "."))
            or (kind == "punct" and val == "(" and _prev_is_func(tokens, i))
            or (kind == "op" and val == "::")
        )
        no_space_after = (
            (prev_kind == "punct" and prev_val in ("(", "."))
            or (prev_kind == "op" and prev_val == "::")
        )
        if not no_space_before and not no_space_after:
            out.append(" ")
        out.append(val)
    return "".join(out)
