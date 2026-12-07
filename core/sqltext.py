"""SQL text helpers: find the statement under the cursor (no Sublime imports)."""


def quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def statement_regions(text):
    """Split on ';' outside quotes and comments. Returns [(start, end)] where end is the ';' index or len(text)."""
    regions = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in ("'", '"', "`"):
            j = i + 1
            while j < n:
                if text[j] == c:
                    if j + 1 < n and text[j + 1] == c:
                        j += 2
                        continue
                    break
                j += 1
            i = j + 1
            continue
        if c == "-" and text.startswith("--", i):
            j = text.find("\n", i)
            i = n if j == -1 else j + 1
            continue
        if c == "/" and text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j == -1 else j + 2
            continue
        if c == ";":
            regions.append((start, i))
            start = i + 1
        i += 1
    regions.append((start, n))
    return regions


def _is_blank(segment):
    """True if the segment has only whitespace and comments."""
    stripped = []
    i = 0
    n = len(segment)
    while i < n:
        if segment.startswith("--", i):
            j = segment.find("\n", i)
            i = n if j == -1 else j + 1
            continue
        if segment.startswith("/*", i):
            j = segment.find("*/", i + 2)
            i = n if j == -1 else j + 2
            continue
        stripped.append(segment[i])
        i += 1
    return not "".join(stripped).strip()


def _trim(text, start, end):
    """Skip leading whitespace/comments and trailing whitespace."""
    i = start
    while i < end:
        if text[i].isspace():
            i += 1
        elif text.startswith("--", i):
            j = text.find("\n", i)
            i = end if j == -1 or j > end else j + 1
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = end if j == -1 or j > end else j + 2
        else:
            break
    right = len(text[i:end].rstrip())
    return i, i + right


def statement_at(text, point):
    """Return (start, end) of the statement around `point`, or None."""
    regions = statement_regions(text)
    idx = len(regions) - 1
    for k, (s, e) in enumerate(regions):
        if s <= point <= e + 1:
            idx = k
            break
    for k in range(idx, -1, -1):
        s, e = regions[k]
        if not _is_blank(text[s:e]):
            return _trim(text, s, e)
    for s, e in regions[idx + 1:]:
        if not _is_blank(text[s:e]):
            return _trim(text, s, e)
    return None


def split_statements(text):
    """Return non-empty SQL statements split on ';' outside quotes and comments."""
    out = []
    for s, e in statement_regions(text or ""):
        if not _is_blank(text[s:e]):
            ts, te = _trim(text, s, e)
            stmt = text[ts:te].strip()
            if stmt:
                out.append(stmt)
    return out
