#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""json_csv - تحويل بين JSON و CSV / convert between JSON and CSV."""

import argparse
import csv
import io
import json
import sys

AR = """json_csv - تحويل بين JSON و CSV

بيحوّل في الاتجاهين. المفاتيح المتداخلة بتتفك بنقطة:
  {"user":{"name":"Ali"}}  ->  العمود user.name
ومصفوفة من الأوبجكت شغالة عادي.

الاستخدام:
  json_csv data.json                    # JSON -> CSV
  json_csv data.csv --to json           # CSV -> JSON
  json_csv data.json --to csv --out out.csv
  cat data.json | json_csv - --to csv

خيارات:
  --to csv|json    الاتجاه (افتراضي: من امتداد الملف)
  --out PATH       ملف الخروج ('-' للشاشة)
  --delimiter CH   الفاصل في CSV
  --encoding ENC   ترميز ملف CSV
  --indent N       تنسيق JSON (افتراضي 2)
  --types          في CSV->JSON خمّن الأرقام و true/false/null
  --no-flatten     من غير تفكيك المفاتيح المتداخلة

أكواد الخروج:
  0 تمام  ·  1 مدخل غلط  ·  2 استخدام غلط
"""

EN = """json_csv - convert between JSON and CSV

Both directions. Nested keys are flattened with dots:
  {"user":{"name":"Ali"}}  ->  column user.name
Arrays of objects work out of the box.

Usage:
  json_csv data.json                    # JSON -> CSV
  json_csv data.csv --to json           # CSV -> JSON
  json_csv data.json --to csv --out out.csv
  cat data.json | json_csv - --to csv

Options:
  --to csv|json    direction (default: from the file extension)
  --out PATH       output file ('-' for stdout)
  --delimiter CH   CSV separator
  --encoding ENC   CSV file encoding
  --indent N       JSON indentation (default 2)
  --types          CSV->JSON: infer numbers, true/false, null
  --no-flatten     keep nested objects as JSON text

Exit codes: 0 ok, 1 bad input, 2 bad usage
"""


def flatten(obj, prefix="", out=None):
    if out is None:
        out = {}
    if isinstance(obj, dict):
        for key, value in obj.items():
            name = "%s.%s" % (prefix, key) if prefix else str(key)
            flatten(value, name, out)
    elif isinstance(obj, (list, tuple)):
        out[prefix] = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    elif obj is None:
        out[prefix] = ""
    elif isinstance(obj, bool):
        out[prefix] = "true" if obj else "false"
    else:
        out[prefix] = obj
    return out


def json_to_rows(data, do_flatten=True):
    if isinstance(data, dict):
        lists = [v for v in data.values() if isinstance(v, list)]
        if len(lists) == 1 and len(data) == 1:
            items = lists[0]
        elif lists and len(lists) == len(data) and len({len(v) for v in lists}) == 1:
            keys = list(data.keys())
            items = [dict(zip(keys, row)) for row in zip(*[data[k] for k in keys])]
        else:
            items = [data]
    elif isinstance(data, list):
        items = data
    else:
        items = [data]

    rows = []
    for item in items:
        if isinstance(item, dict):
            if do_flatten:
                rows.append(flatten(item))
            else:
                rows.append({k: (json.dumps(v, ensure_ascii=False)
                                 if isinstance(v, (dict, list)) else v)
                             for k, v in item.items()})
        elif isinstance(item, (list, tuple)):
            rows.append({"col%d" % (i + 1): v for i, v in enumerate(item)})
        else:
            rows.append({"value": item})
    return rows


def columns_of(rows):
    cols = []
    seen = set()
    for row in rows:
        for key in row:
            if key not in seen:
                seen.add(key)
                cols.append(key)
    return cols


def infer(value):
    if value is None:
        return None
    text = value.strip()
    if text == "":
        return ""
    low = text.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "none"):
        return None
    try:
        if text.lstrip("-").isdigit():
            return int(text)
        return float(text)
    except ValueError:
        return value


def read_csv(path, delimiter, encoding):
    if path == "-":
        raw = sys.stdin.buffer.read()
        text = raw.decode(encoding or "utf-8-sig")
        name = "<stdin>"
    else:
        with open(path, "rb") as fh:
            raw = fh.read()
        for enc in ([encoding] if encoding else ["utf-8-sig", "utf-8", "cp1256", "latin-1"]):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw.decode("latin-1")
        name = path
    if delimiter is None:
        sample = text[:8192]
        try:
            delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except Exception:
            delimiter = ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter)
    return list(reader), delimiter, name


def write_csv(rows, out, delimiter, encoding):
    cols = columns_of(rows)
    if not cols:
        sys.stderr.write("json_csv: مفيش أعمدة / no columns to write\n")
        return 1
    if out == "-":
        writer = csv.DictWriter(sys.stdout, fieldnames=cols, delimiter=delimiter,
                                lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c, "") for c in cols})
    else:
        with open(out, "w", encoding=encoding, newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=cols, delimiter=delimiter,
                                    lineterminator="\n", extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({c: row.get(c, "") for c in cols})
        sys.stderr.write("json_csv: كتبت %d صف في %s / wrote %d rows to %s\n"
                         % (len(rows), out, len(rows), out))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="json_csv",
        formatter_class=argparse.RawTextHelpFormatter,
        description=AR + "\n" + EN,
    )
    ap.add_argument("inputs", nargs="+", help="ملفات الدخل / input files ('-' = stdin)")
    ap.add_argument("--to", choices=["csv", "json"], default=None, help="الاتجاه / direction")
    ap.add_argument("--out", default=None, help="ملف الخروج / output file")
    ap.add_argument("--delimiter", default=None, help="الفاصل / CSV separator")
    ap.add_argument("--encoding", default=None, help="ترميز CSV / CSV encoding")
    ap.add_argument("--indent", type=int, default=2, help="تنسيق JSON / JSON indent")
    ap.add_argument("--types", action="store_true", help="خمّن الأنواع / infer types")
    ap.add_argument("--no-flatten", action="store_true", help="من غير تفكيك / no flattening")
    args = ap.parse_args(argv)

    direction = args.to
    if direction is None:
        first = args.inputs[0]
        if first == "-":
            sys.stderr.write("json_csv: قول --to مع stdin / use --to with stdin\n")
            return 2
        # --to names the OUTPUT format: a .json input means JSON -> CSV.
        direction = "csv" if first.lower().endswith(".json") else "json"

    if direction == "csv":
        rows = []
        for path in args.inputs:
            try:
                if path == "-":
                    data = json.load(sys.stdin)
                else:
                    with open(path, "r", encoding=args.encoding or "utf-8") as fh:
                        data = json.load(fh)
            except OSError as exc:
                sys.stderr.write("json_csv: مقدرتش أفتح الملف / cannot open %s: %s\n"
                                 % (path, exc.strerror or exc))
                return 1
            except (ValueError, UnicodeDecodeError) as exc:
                sys.stderr.write("json_csv: %s مش JSON صح / not valid JSON: %s\n"
                                 % (path, exc))
                return 1
            rows.extend(json_to_rows(data, not args.no_flatten))
        out = args.out or "-"
        return write_csv(rows, out, args.delimiter or ",", "utf-8-sig")

    records = []
    delimiter = args.delimiter
    for path in args.inputs:
        try:
            rows, delimiter, _name = read_csv(path, delimiter, args.encoding)
        except OSError as exc:
            sys.stderr.write("json_csv: مقدرتش أفتح الملف / cannot open %s: %s\n"
                             % (path, exc.strerror or exc))
            return 1
        except UnicodeDecodeError as exc:
            sys.stderr.write("json_csv: ترميز غلط في %s / cannot decode: %s\n" % (path, exc))
            return 1
        records.extend(rows)
    if args.types:
        records = [{k: infer(v) for k, v in row.items()} for row in records]
    text = json.dumps(records, ensure_ascii=False, indent=args.indent)
    if args.out and args.out != "-":
        try:
            with open(args.out, "w", encoding="utf-8") as fh:
                fh.write(text + "\n")
        except OSError as exc:
            sys.stderr.write("json_csv: مقدرتش أكتب %s / cannot write %s: %s\n"
                             % (args.out, args.out, exc.strerror or exc))
            return 1
        sys.stderr.write("json_csv: كتبت %d صف في %s / wrote %d rows to %s\n"
                         % (len(records), args.out, len(records), args.out))
    else:
        sys.stdout.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
