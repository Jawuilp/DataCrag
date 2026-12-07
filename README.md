# DataCrag for Sublime Text 4

Zero-dependency SQL, SQLite, CSV, TSV, JSON, JSONC, and JSONL toolkit for Sublime Text 4. Built in 100% Python standard library — no Node.js, no external CLIs, no heavy runtime.

---

## Features

- **Local SQLite Client & Explorer:** Connect local `.sqlite` / `.db` files via the left-split **DataCrag Explorer** (`HtmlSheet`), browse tables, views, row counts, and columns (`PK` badges), run `SELECT` queries (cursor statement, selection, or multi-statement), paginate results, and copy as CSV or JSON.
- **CSV / TSV Highlighting & Tools (RFC 4180):**
  - Native column-based syntax highlighting for `.csv` (comma `,` and auto-detected semicolon `;`) and `.tsv` (tabs), working with **any** Sublime Text color scheme (no bundled color scheme).
  - Handles RFC 4180 quoted multi-line fields and embedded JSON without breaking alignment or colors, and automatically disables `word_wrap` on CSV/TSV files.
  - `CSV Align Columns`, `CSV Shrink Columns`, `CSV Sort by Column...` (numeric-aware), and `Convert CSV -> JSON`.
- **JSON / JSONC / JSONL Tools:** `Format`, `Format & Sort Keys`, `Minify`, `Validate` (jumps to exact error line/column), and `Convert JSON -> CSV` for standard JSON, JSON with comments (`JSONC`), and newline-delimited JSON (`JSONL` / `NDJSON`).
- **SQL Formatter & Minifier:** Zero-dependency `Format SQL` and `Minify SQL` in pure Python.
- **Vertical Record View:** Inspect any row from SQL results, `.csv`/`.tsv`, or `.json`/`.jsonc`/`.jsonl` in a vertical `Column : Value` popup with `Prev`/`Next` navigation, pretty-printed nested JSON, and one-click field or row copy.

---

## Installation

Install via **Package Control**:
1. Open the Command Palette (`Ctrl+Shift+P` / `Cmd+Shift+P`).
2. Run **Package Control: Install Package**.
3. Search for **`DataCrag`**.

---

## Configuration & Key Bindings

- **Settings:** `Preferences → Package Settings → DataCrag → Settings` (or `Preferences: DataCrag Settings` in the Command Palette).
- **Key Bindings:** `Preferences → Package Settings → DataCrag → Key Bindings` (or `Preferences: DataCrag Key Bindings`).

DataCrag does not override global editor shortcuts by default. Only single-key navigation inside the read-only results panel (`Enter` / `i` for Record View, `n` / `p` for pagination, `r` to re-run) is bound automatically. Suggested editor shortcuts (`F5` / `Ctrl+Alt+Enter` to run SQL, `Alt+Enter` for Record View on data files) are provided commented out in `Default.sublime-keymap` so you can opt in from your User keymap.

---

## License

GPL-3.0 — © Jawuil Pineda. See [LICENSE](./LICENSE).
