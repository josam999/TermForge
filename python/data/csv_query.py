#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""csv_query - SQL حقيقي على ملفات CSV / real SQL over CSV files."""

import argparse
import csv
import io
import json
import os
import re
import sqlite3
import sys

AR = """csv_query - SQL حقيقي على ملفات CSV

بيحمّل ملفات CSV في قاعدة sqlite3 في الذاكرة، وبعدين تشتغل عليها
أي SELECT فيه JOIN بين كذا ملف، تجميع، وترتيب. مفيش مكتبات زيادة.

اسم الجدول = اسم الملف من غير الامتداد (حروف صغيرة، وأي رمز يتحول _).
مثال: Sales-2026.csv  ->  sales_2026

الاستخدام:
  csv_query sales.csv --where "amount > 100" --order "amount DESC" --limit 5
  csv_query sales.csv clients.csv \\
      --sql "SELECT s.name, sum(s.amount) t FROM sales s \\
             JOIN clients c ON s.cid = c.id GROUP BY 1 ORDER BY t DESC"

خيارات:
  --sql "..."      استعلام كامل (اللي بيتكتب هنا هو اللي بيتنفذ)
  --where "..."    شرط بدل ما تكتب SELECT كامل
  --order "..."    ترتيب (مثال: amount DESC)
  --limit N        عدد الصفوف
  --table NAME=FILE  اسم جدول على مزاجك
  --list-tables    اعرض الجداول والأعمدة وبس
  --format table|csv|json   شكل الخروج (افتراضي table)
  --out PATH       اكتب النتيجة في ملف
  --max-width N    أقصى عرض للعمود في الجدول (افتراضي 24)
  --all-text       خزّن كل حاجة كنص (مفيد لو الأرقام فيها أصفار شمال)

أكواد الخروج:
  0 تمام  ·  1 مشكلة في الدخل  ·  2 استخدام أو SQL غلط
"""

EN = """csv_query - real SQL over CSV files

Loads CSV files into an in-memory sqlite3 database, then runs any SELECT:
joins across files, grouping, ordering. Standard library only.

Table name = file name without extension (lowercase, symbols become _).
Example: Sales-2026.csv  ->  sales_2026

Usage:
  csv_query sales.csv --where "amount > 100" --order "amount DESC" --limit 5
  csv_query sales.csv clients.csv \\
      --sql "SELECT s.name, sum(s.amount) t FROM sales s \\
             JOIN clients c ON s.cid = c.id GROUP BY 1 ORDER BY t DESC"

Options:
  --sql "..."      full statement
  --where "..."    filter, without writing a full SELECT
  --order "..."    ordering, e.g. "amount DESC"
  --limit N        row limit
  --table NAME=FILE  choose a table name
  --list-tables    show tables, columns and row counts, then stop
  --format table|csv|json   output shape (default table)
  --out PATH       write the result to a file
  --max-width N    max column width in the table (default 24)
  --all-text       keep every column as text

Exit codes: 0 ok, 1 bad input, 2 bad usage or bad SQL
"""


def sanitize(name):
    cleaned = re.sub(r"\W+", "_", name, flags=re.UNICODE).strip("_").lower()
    if not cleaned:
        cleaned = "t"
    if cleaned[0].isdigit():
        cleaned = "t_" + cleaned
    return cleaned


def detect_encoding(raw):
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        text = raw.decode("cp1256")
        if any("\u0600" <= ch <= "\u06ff" for ch in text):
            return text
    except UnicodeDecodeError:
        pass
    return raw.decode("latin-1")


def unique_header(header):
    """sqlite refuses a table with two columns of the same name, and CSV exports do
    repeat one ("total" twice). The first keeps its name, the rest take _2, _3 ...
    """
    taken = set()
    out = []
    renamed = []
    for name in header:
        candidate = name
        n = 1
        while candidate in taken:
            n += 1
            candidate = "%s_%d" % (name, n)
        if candidate != name:
            renamed.append((name, candidate))
        taken.add(candidate)
        out.append(candidate)
    return out, renamed


def read_csv(path, delimiter=None):
    with open(path, "rb") as fh:
        text = detect_encoding(fh.read())
    if delimiter is None:
        try:
            delimiter = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|").delimiter
        except Exception:
            delimiter = ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    rows = list(reader)
    if not rows:
        return [], [], []
    header, renamed = unique_header([h.strip() or "col%d" % (i + 1) for i, h in enumerate(rows[0])])
    return header, rows[1:], renamed


def column_types(header, rows, all_text):
    """Guess a sqlite type per column: INTEGER, REAL or TEXT."""
    types = []
    for index in range(len(header)):
        any_int = any_float = any_value = False
        text_found = False
        for row in rows:
            value = row[index].strip() if index < len(row) else ""
            if value == "":
                continue
            any_value = True
            if re.fullmatch(r"-?\d+", value):
                any_int = True
            elif re.fullmatch(r"-?\d*\.\d+", value):
                any_float = True
            else:
                text_found = True
                break
        if all_text or text_found or not any_value:
            types.append("TEXT")
        elif any_float:
            types.append("REAL")
        elif any_int:
            types.append("INTEGER")
        else:
            types.append("TEXT")
    return types


def load(conn, name, header, rows, all_text):
    types = column_types(header, rows, all_text)
    columns = []
    for index, col in enumerate(header):
        columns.append('"%s" %s' % (col.replace('"', '""'), types[index]))
    conn.execute('CREATE TABLE "%s" (%s)' % (name, ", ".join(columns)))
    placeholders = ", ".join("?" for _ in header)
    payload = []
    for row in rows:
        record = []
        for index in range(len(header)):
            raw = row[index].strip() if index < len(row) else ""
            if raw == "":
                record.append(None)
            elif types[index] == "INTEGER":
                record.append(int(raw))
            elif types[index] == "REAL":
                record.append(float(raw))
            else:
                record.append(raw)
        payload.append(record)
    conn.executemany('INSERT INTO "%s" VALUES (%s)' % (name, placeholders), payload)
    return len(payload)


def fit(text, width):
    text = "" if text is None else str(text)
    if len(text) <= width:
        return text
    if width <= 1:
        return text[:width]
    return text[: width - 1] + "…"


def print_table(columns, rows, max_width, stream):
    body = [[("" if v is None else str(v)) for v in row] for row in rows]
    widths = []
    for index, col in enumerate(columns):
        longest = len(col)
        for row in body:
            longest = max(longest, len(row[index]))
        widths.append(min(longest, max_width))
    numeric = []
    for index in range(len(columns)):
        is_num = True
        for row in body:
            value = row[index].strip()
            if value and not re.fullmatch(r"-?\d+(\.\d+)?", value):
                is_num = False
                break
        numeric.append(is_num and bool(body))
    header_cells = [fit(col, widths[i]) for i, col in enumerate(columns)]
    stream.write(" | ".join(header_cells) + "\n")
    stream.write("-+-".join("-" * w for w in widths) + "\n")
    for row in body:
        cells = []
        for index, value in enumerate(row):
            text = fit(value, widths[index])
            cells.append(text.rjust(widths[index]) if numeric[index] else text.ljust(widths[index]))
        stream.write(" | ".join(cells) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="csv_query",
        formatter_class=argparse.RawTextHelpFormatter,
        description=AR + "\n" + EN,
    )
    ap.add_argument("files", nargs="*", help="ملفات CSV / CSV files")
    ap.add_argument("--sql", default=None, help="استعلام كامل / full SQL statement")
    ap.add_argument("--where", default=None, help="شرط / WHERE clause")
    ap.add_argument("--order", default=None, help="ترتيب / ORDER BY clause")
    ap.add_argument("--limit", type=int, default=None, help="حد أقصى للصفوف / row limit")
    ap.add_argument("--table", action="append", default=None, help="NAME=FILE / table name")
    ap.add_argument("--list-tables", action="store_true", help="اعرض الجداول / list tables")
    ap.add_argument("--format", choices=["table", "csv", "json"], default="table",
                    help="شكل الخروج / output format")
    ap.add_argument("--out", default=None, help="ملف الخروج / output file")
    ap.add_argument("--max-width", type=int, default=24, help="أقصى عرض للعمود / max column width")
    ap.add_argument("--all-text", action="store_true", help="كله نص / keep everything as text")
    ap.add_argument("--delimiter", default=None, help="فاصل CSV / CSV delimiter")
    args = ap.parse_args(argv)

    tables = []
    for path in args.files:
        if not os.path.isfile(path):
            sys.stderr.write("csv_query: مفيش ملف بالاسم ده / no such file: %s\n" % path)
            return 1
        tables.append((sanitize(os.path.splitext(os.path.basename(path))[0]), path))
    for spec in args.table or []:
        if "=" not in spec:
            sys.stderr.write("csv_query: --table لازم يبقى NAME=FILE / expected NAME=FILE\n")
            return 2
        name, path = spec.split("=", 1)
        if not os.path.isfile(path):
            sys.stderr.write("csv_query: مفيش ملف بالاسم ده / no such file: %s\n" % path)
            return 1
        tables.append((sanitize(name), path))
    if not tables:
        sys.stderr.write("csv_query: هات ملف CSV واحد على الأقل / give at least one CSV file\n")
        return 2
    # two files can land on the same table name (sales.csv and Sales.csv, my-data.csv
    # and my_data.csv), and the failure used to surface as a raw sqlite error
    by_name = {}
    for name, path in tables:
        if name in by_name:
            sys.stderr.write(
                "csv_query: الملفين دول هيبقوا نفس الجدول \"%s\": %s و %s\n"
                "            use --table name=file to give one of them another name\n"
                % (name, by_name[name], path))
            return 2
        by_name[name] = path

    conn = sqlite3.connect(":memory:")
    counts = []
    for name, path in tables:
        header, rows, renamed = read_csv(path, args.delimiter)
        if not header:
            sys.stderr.write("csv_query: الملف فاضي / empty file: %s\n" % path)
            return 1
        for old_name, new_name in renamed:
            sys.stderr.write("csv_query: عمود مكرر \"%s\" بقى \"%s\" / duplicate column renamed\n"
                             % (old_name, new_name))
        loaded = load(conn, name, header, rows, args.all_text)
        counts.append((name, header, loaded))

    if args.list_tables:
        for name, header, loaded in counts:
            print("%s (%d صف / rows)" % (name, loaded))
            print("   " + ", ".join(header))
        return 0

    if args.sql:
        statement = args.sql.strip()
    elif args.where or args.order or args.limit:
        statement = "SELECT * FROM \"%s\"" % counts[0][0]
        if args.where:
            statement += " WHERE " + args.where
        if args.order:
            statement += " ORDER BY " + args.order
        if args.limit:
            statement += " LIMIT %d" % args.limit
    else:
        statement = "SELECT * FROM \"%s\"" % counts[0][0]
        if args.limit:
            statement += " LIMIT %d" % args.limit

    head = re.sub(r"^\s*(--[^\n]*\n|\s)+", "", statement).lower()
    if not (head.startswith("select") or head.startswith("with")):
        sys.stderr.write("csv_query: SELECT بس هو المسموح / only SELECT statements are allowed\n")
        return 2

    try:
        cursor = conn.execute(statement)
        columns = [d[0] for d in cursor.description or []]
        rows = cursor.fetchall()
    except sqlite3.Error as exc:
        sys.stderr.write("csv_query: خطأ في SQL / SQL error: %s\n" % exc)
        sys.stderr.write("الجداول المتاحة / available tables: %s\n"
                         % ", ".join(name for name, _h, _c in counts))
        for name, header, _c in counts:
            sys.stderr.write("  %s: %s\n" % (name, ", ".join(header)))
        return 2

    if args.out and args.out != "-":
        with open(args.out, "w", encoding="utf-8-sig" if args.format == "csv" else "utf-8",
                  newline="") as fh:
            if args.format == "json":
                fh.write(json.dumps([dict(zip(columns, row)) for row in rows],
                                    ensure_ascii=False, indent=2) + "\n")
            elif args.format == "csv":
                writer = csv.writer(fh, lineterminator="\n")
                writer.writerow(columns)
                writer.writerows(rows)
            else:
                print_table(columns, rows, args.max_width, fh)
    else:
        if args.format == "json":
            sys.stdout.write(json.dumps([dict(zip(columns, row)) for row in rows],
                                        ensure_ascii=False, indent=2) + "\n")
        elif args.format == "csv":
            writer = csv.writer(sys.stdout, lineterminator="\n")
            writer.writerow(columns)
            writer.writerows(rows)
        else:
            print_table(columns, rows, args.max_width, sys.stdout)
    sys.stderr.write("%d صف / rows\n" % len(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
