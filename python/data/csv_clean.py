#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""csv_clean - تنظيف ملفات CSV / clean and unify CSV files."""

import argparse
import csv
import io
import os
import sys

AR = """csv_clean - تنظيف ملفات CSV

بياخد ملف CSV أو أكتر، ويشيل المسافات الزايدة من أول وآخر كل خانة،
ويحذف الصفوف الفاضية والمكررة، ويوحّد الأعمدة بين الملفات،
ويكتشف الترميز لوحده (utf-8 / utf-8-sig / cp1256 / latin-1)،
ولو الملف مخلوط (سطور UTF-8 وسطور cp1256) بيفك كل سطر بترميزه.

الاستخدام:
  csv_clean data.csv
  csv_clean jan.csv feb.csv --out all.csv --report

خيارات:
  --out PATH       مكان الخروج (افتراضي NAME.clean.csv جنب الملف)
  --report         تقرير بالصفوف الداخلة والخارجة واللي اتشال
  --encoding ENC   ترميز الدخل بالعافية
  --out-encoding   ترميز الخروج (افتراضي utf-8-sig عشان إكسل)
  --keep-blank     سيب الصفوف الفاضية
  --no-dedupe      من غير حذف المكرر
  --no-trim        من غير قص المسافات
  --columns A,B    سيب الأعمدة دي بس
  --delimiter CH   الفاصل (افتراضي: يكتشفه لوحده)

أكواد الخروج:
  0 تمام  ·  1 ملف مقروءش  ·  2 استخدام غلط
"""

EN = """csv_clean - clean and unify CSV files

Reads one or more CSV files, trims every cell, drops blank and duplicate
rows, unifies the column set across files, and detects the encoding
(utf-8, utf-8-sig, cp1256, latin-1). A mixed file (some UTF-8 lines, some
cp1256) is decoded line by line, so one legacy line does not garble the rest.

Usage:
  csv_clean data.csv
  csv_clean jan.csv feb.csv --out all.csv --report

Options:
  --out PATH       output file (default NAME.clean.csv next to the input)
  --report         rows in / out, blanks, duplicates, encoding per file
  --encoding ENC   force the input encoding
  --out-encoding   output encoding (default utf-8-sig, Excel friendly)
  --keep-blank     keep blank rows
  --no-dedupe      keep duplicate rows
  --no-trim        do not trim cells
  --columns A,B    keep only these columns
  --delimiter CH   field separator (default: auto-detect)

Exit codes: 0 ok, 1 unreadable input, 2 bad usage
"""

ENCODINGS = ("utf-8", "cp1256", "latin-1")


def decode_lines(raw):
    """Decode a file line by line when it mixes UTF-8 with a legacy Arabic codec.

    A single stray cp1256 line used to turn the whole file into mojibake. Returns
    None when the file is not actually mixed, so the plain paths still decide.
    """
    lines = raw.splitlines(keepends=True)
    if len(lines) < 2:
        return None
    out = []
    legacy = 0
    for line in lines:
        try:
            out.append(line.decode("utf-8"))
            continue
        except UnicodeDecodeError:
            pass
        try:
            decoded = line.decode("cp1256")
        except UnicodeDecodeError:
            return None
        if not any("\u0600" <= ch <= "\u06ff" for ch in decoded):
            return None      # a Latin-1 byte, not a legacy Arabic line
        out.append(decoded)
        legacy += 1
    if legacy == 0 or legacy == len(lines):
        return None
    return "".join(out)


def detect_encoding(raw):
    """Return (text, encoding name) for raw bytes."""
    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            return raw.decode("utf-8-sig"), "utf-8-sig"
        except UnicodeDecodeError:
            pass
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    mixed = decode_lines(raw)
    if mixed is not None:
        return mixed, "utf-8+cp1256"
    try:
        txt = raw.decode("cp1256")
    except UnicodeDecodeError:
        txt = None
    if txt is not None and any("\u0600" <= ch <= "\u06ff" for ch in txt):
        return txt, "cp1256"
    return raw.decode("latin-1"), "latin-1"


def sniff_delimiter(text, forced=None):
    if forced:
        return forced
    sample = text[:8192]
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except Exception:
        counts = {d: sample.count(d) for d in (",", ";", "\t", "|")}
        best = max(counts, key=lambda k: counts[k])
        return best if counts[best] else ","


def read_table(path, encoding=None, delimiter=None):
    with open(path, "rb") as fh:
        raw = fh.read()
    if encoding:
        try:
            text, enc = raw.decode(encoding), encoding
        except (UnicodeDecodeError, LookupError) as exc:
            raise SystemExit("csv_clean: %s: %s" % (path, exc))
    else:
        text, enc = detect_encoding(raw)
    delim = sniff_delimiter(text, delimiter)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delim)
    rows = [r for r in reader]
    if not rows:
        return [], [], enc, delim
    header = rows[0]
    return header, rows[1:], enc, delim


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="csv_clean",
        formatter_class=argparse.RawTextHelpFormatter,
        description=AR + "\n" + EN,
        add_help=True,
    )
    ap.add_argument("files", nargs="+", help="ملفات الدخل / input CSV files")
    ap.add_argument("--out", default=None, help="ملف الخروج / output file")
    ap.add_argument("--report", action="store_true", help="اطبع تقرير / print a report")
    ap.add_argument("--encoding", default=None, help="ترميز الدخل / input encoding")
    ap.add_argument("--out-encoding", default="utf-8-sig", help="ترميز الخروج / output encoding")
    ap.add_argument("--keep-blank", action="store_true", help="سيب الفاضي / keep blank rows")
    ap.add_argument("--no-dedupe", action="store_true", help="من غير حذف المكرر / keep duplicates")
    ap.add_argument("--no-trim", action="store_true", help="من غير قص المسافات / do not trim")
    ap.add_argument("--columns", default=None, help="أعمدة محددة / comma separated columns")
    ap.add_argument("--delimiter", default=None, help="الفاصل / field separator")
    args = ap.parse_args(argv)

    columns = [c.strip() for c in args.columns.split(",")] if args.columns else None

    out_columns = []
    seen_cols = set()
    records = []          # (origin index, row dict)
    stats = []            # per file: name, encoding, rows in, blank, dup, kept
    total_blank = 0
    total_in = 0

    for index, path in enumerate(args.files):
        if not os.path.isfile(path):
            sys.stderr.write("csv_clean: مفيش ملف بالاسم ده / no such file: %s\n" % path)
            return 1
        header, rows, enc, delim = read_table(path, args.encoding, args.delimiter)
        header = [h.strip() for h in header]
        for name in header:
            if name not in seen_cols:
                seen_cols.add(name)
                out_columns.append(name)
        blank = 0
        kept = 0
        for row in rows:
            cells = row if args.no_trim else [c.strip() for c in row]
            total_in += 1
            if len(cells) < len(header):
                cells = cells + [""] * (len(header) - len(cells))
            record = {}
            for i, name in enumerate(header):
                record[name] = cells[i] if i < len(cells) else ""
            if not args.keep_blank and not any(c.strip() for c in record.values()):
                blank += 1
                continue
            records.append((index, record))
            kept += 1
        stats.append([os.path.basename(path), enc, len(rows), blank, 0, kept])
        total_blank += blank

    # duplicates are judged once, over the final column set, so the same row
    # repeated in two files is caught even when their columns differ
    out_rows = []
    total_dupe = 0
    if not args.no_dedupe:
        seen_rows = set()
        kept_per_file = {}
        for index, record in records:
            key = tuple(record.get(name, "") for name in out_columns)
            if key in seen_rows:
                stats[index][4] += 1
                total_dupe += 1
                stats[index][5] -= 1
                continue
            seen_rows.add(key)
            out_rows.append(record)
    else:
        out_rows = [record for _index, record in records]

    if columns:
        missing = [c for c in columns if c not in seen_cols]
        if missing:
            sys.stderr.write("csv_clean: أعمدة مش موجودة / missing columns: %s\n" % ", ".join(missing))
            return 2
        out_columns = columns

    if not out_columns:
        sys.stderr.write("csv_clean: مفيش أعمدة / no columns found\n")
        return 1

    if args.out == "-":
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=out_columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for rec in out_rows:
            writer.writerow({c: rec.get(c, "") for c in out_columns})
        sys.stdout.write(buf.getvalue())
    else:
        if args.out:
            out_path = args.out
        elif len(args.files) == 1:
            base, _ = os.path.splitext(args.files[0])
            out_path = base + ".clean.csv"
        else:
            out_path = "cleaned.csv"
        with open(out_path, "w", encoding=args.out_encoding, newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=out_columns, extrasaction="ignore", lineterminator="\n")
            writer.writeheader()
            for rec in out_rows:
                writer.writerow({c: rec.get(c, "") for c in out_columns})
        sys.stderr.write("csv_clean: كتبت %d صف في %s / wrote %d rows to %s\n"
                         % (len(out_rows), out_path, len(out_rows), out_path))

    if args.report:
        stream = sys.stderr if args.out == "-" else sys.stdout
        stream.write("\nتقرير / report\n")
        stream.write("-" * 56 + "\n")
        stream.write("%-22s %-10s %6s %6s %6s %6s\n" % ("file", "encoding", "in", "blank", "dup", "out"))
        for name, enc, rows_in, blank, dupe, kept in stats:
            stream.write("%-22s %-10s %6d %6d %6d %6d\n" % (name[:22], enc, rows_in, blank, dupe, kept))
        stream.write("-" * 56 + "\n")
        stream.write("in=%d  out=%d  blank=%d  dup=%d  columns=%d\n"
                     % (total_in, len(out_rows), total_blank, total_dupe, len(out_columns)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
