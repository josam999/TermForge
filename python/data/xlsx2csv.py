#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""xlsx2csv - قراءة ملفات Excel بدون أي مكتبة / read .xlsx with the stdlib only."""

import argparse
import csv
import datetime
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
NS_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
NS_PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"

DATE_BUILTIN = set(range(14, 23)) | {45, 46, 47}

AR = """xlsx2csv - تحويل ملفات Excel لـ CSV

بيقرا ملف .xlsx من غير openpyxl ولا أي مكتبة: zipfile + xml بس.
بيتعامل مع النصوص المشتركة، النصوص داخل الخلية، خلايا التاريخ،
والخلايا الفاضية بتتحفظ في مكانها.

الاستخدام:
  xlsx2csv report.xlsx                 # كل الشيتات
  xlsx2csv report.xlsx --list          # اعرض أسماء الشيتات
  xlsx2csv report.xlsx --sheet Sales   # شيت واحد
  xlsx2csv report.xlsx --out-dir out/

خيارات:
  --list           اعرض الشيتات وبس
  --sheet NAME     شيت معين (يتكرر، أو رقم الشيت)
  --out-dir DIR    مكان ملفات CSV (افتراضي: جنب الملف)
  --delimiter CH   الفاصل (افتراضي ,)
  --encoding ENC   ترميز الخروج (افتراضي utf-8-sig)

أكواد الخروج:
  0 تمام  ·  1 ملف مقروءش  ·  2 استخدام غلط  ·  3 شيت مش موجود
"""

EN = """xlsx2csv - turn .xlsx sheets into CSV files

Reads .xlsx with zipfile + xml only, no openpyxl. Handles shared strings,
inline strings, date cells (via number formats) and keeps empty cells in
place.

Usage:
  xlsx2csv report.xlsx                 # every sheet
  xlsx2csv report.xlsx --list          # list sheet names
  xlsx2csv report.xlsx --sheet Sales   # one sheet
  xlsx2csv report.xlsx --out-dir out/

Exit codes: 0 ok, 1 unreadable file, 2 bad usage, 3 sheet not found
"""


def is_date_format(code):
    if not code:
        return False
    text = re.sub(r'"[^"]*"', "", code)
    text = re.sub(r"\[[^\]]*\]", "", text)
    text = text.lower()
    if text.strip() in ("general", "@", ""):
        return False
    return any(ch in text for ch in "ymdhs")


def read_shared_strings(zf, names):
    if "xl/sharedStrings.xml" not in names:
        return []
    root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    out = []
    for si in root.findall(NS + "si"):
        out.append("".join(t.text or "" for t in si.iter(NS + "t")))
    return out


def read_styles(zf, names):
    """Return (set of date cell-xf indexes, nothing else)."""
    if "xl/styles.xml" not in names:
        return set()
    root = ET.fromstring(zf.read("xl/styles.xml"))
    custom = {}
    numfmts = root.find(NS + "numFmts")
    if numfmts is not None:
        for fmt in numfmts.findall(NS + "numFmt"):
            try:
                custom[int(fmt.get("numFmtId"))] = fmt.get("formatCode") or ""
            except (TypeError, ValueError):
                continue
    date_xf = set()
    cellxfs = root.find(NS + "cellXfs")
    if cellxfs is not None:
        for index, xf in enumerate(cellxfs.findall(NS + "xf")):
            try:
                fmt_id = int(xf.get("numFmtId") or 0)
            except ValueError:
                fmt_id = 0
            if fmt_id in DATE_BUILTIN or is_date_format(custom.get(fmt_id)):
                date_xf.add(index)
    return date_xf


def read_sheets(zf, names):
    if "xl/workbook.xml" not in names:
        raise ValueError("xl/workbook.xml مش موجود / missing xl/workbook.xml")
    root = ET.fromstring(zf.read("xl/workbook.xml"))
    rels = {}
    if "xl/_rels/workbook.xml.rels" in names:
        rel_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        for rel in rel_root.findall(NS_PKG + "Relationship"):
            rels[rel.get("Id")] = rel.get("Target") or ""
    sheets = []
    date1904 = False
    pr = root.find(NS + "workbookPr")
    if pr is not None and (pr.get("date1904") or "").lower() in ("1", "true"):
        date1904 = True
    container = root.find(NS + "sheets")
    if container is not None:
        for sheet in container.findall(NS + "sheet"):
            name = sheet.get("name") or "Sheet"
            rid = sheet.get(NS_R + "id")
            target = rels.get(rid, "")
            if target.startswith("/"):
                path = target.lstrip("/")
            elif target.startswith("xl/"):
                path = target
            else:
                path = "xl/" + target
            if path not in names:
                base = os.path.basename(path)
                candidates = [n for n in names if n.endswith("/" + base)]
                path = candidates[0] if candidates else path
            sheets.append((name, path))
    return sheets, date1904


def serial_to_text(value, date1904):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return value
    base = datetime.datetime(1904, 1, 1) if date1904 else datetime.datetime(1899, 12, 30)
    moment = base + datetime.timedelta(days=number)
    if abs(number - int(number)) < 1e-9:
        return moment.strftime("%Y-%m-%d")
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def column_index(ref):
    index = 0
    for ch in ref:
        if ch.isalpha():
            index = index * 26 + (ord(ch.upper()) - 64)
        else:
            break
    return max(index - 1, 0)


def cell_text(cell, shared, date_xf, date1904):
    kind = cell.get("t")
    value = cell.find(NS + "v")
    if kind == "inlineStr":
        holder = cell.find(NS + "is")
        if holder is None:
            return ""
        return "".join(t.text or "" for t in holder.iter(NS + "t"))
    if kind == "s" and value is not None and value.text is not None:
        try:
            idx = int(value.text)
        except ValueError:
            return ""
        return shared[idx] if 0 <= idx < len(shared) else ""
    if kind == "b" and value is not None:
        return "TRUE" if (value.text or "").strip() == "1" else "FALSE"
    if kind in ("str", "e", "d") and value is not None:
        return value.text or ""
    if value is None or value.text is None:
        return ""
    style = cell.get("s")
    if style is not None:
        try:
            if int(style) in date_xf:
                return serial_to_text(value.text, date1904)
        except ValueError:
            pass
    raw = value.text
    try:
        number = float(raw)
    except ValueError:
        return raw
    if abs(number) < 1e15 and number == int(number):
        return str(int(number))
    return raw


def sheet_rows(zf, path, shared, date_xf, date1904):
    with zf.open(path) as handle:
        for _event, element in ET.iterparse(handle, events=("end",)):
            if element.tag != NS + "row":
                continue
            row = []
            for cell in element.findall(NS + "c"):
                ref = cell.get("r") or ""
                index = column_index(ref) if ref else len(row)
                while len(row) < index:
                    row.append("")
                text = cell_text(cell, shared, date_xf, date1904)
                if len(row) == index:
                    row.append(text)
                else:
                    row[index] = text
            element.clear()
            yield row


def safe_name(name):
    cleaned = re.sub(r"[^\w\u0600-\u06ff.-]+", "_", name, flags=re.UNICODE).strip("_")
    return cleaned or "sheet"


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="xlsx2csv",
        formatter_class=argparse.RawTextHelpFormatter,
        description=AR + "\n" + EN,
    )
    ap.add_argument("files", nargs="+", help="ملفات xlsx / .xlsx files")
    ap.add_argument("--list", action="store_true", help="اعرض الشيتات / list sheets")
    ap.add_argument("--sheet", action="append", default=None, help="شيت / sheet name or number")
    ap.add_argument("--out-dir", default=None, help="مجلد الخروج / output directory")
    ap.add_argument("--delimiter", default=",", help="الفاصل / delimiter")
    ap.add_argument("--encoding", default="utf-8-sig", help="ترميز الخروج / output encoding")
    args = ap.parse_args(argv)

    for path in args.files:
        if not os.path.isfile(path):
            sys.stderr.write("xlsx2csv: مفيش ملف بالاسم ده / no such file: %s\n" % path)
            return 1
        try:
            zf = zipfile.ZipFile(path)
        except zipfile.BadZipFile:
            sys.stderr.write("xlsx2csv: %s مش ملف xlsx صالح / not a valid .xlsx\n" % path)
            return 1
        with zf:
            names = set(zf.namelist())
            try:
                sheets, date1904 = read_sheets(zf, names)
                shared = read_shared_strings(zf, names)
                date_xf = read_styles(zf, names)
            except (ET.ParseError, ValueError) as exc:
                sys.stderr.write("xlsx2csv: %s: %s\n" % (path, exc))
                return 1

            if args.list:
                print("%s" % path)
                for i, (name, target) in enumerate(sheets, 1):
                    print("  %d  %s" % (i, name))
                continue

            chosen = sheets
            if args.sheet:
                chosen = []
                for wanted in args.sheet:
                    hit = None
                    for i, (name, target) in enumerate(sheets, 1):
                        if name.strip().lower() == wanted.strip().lower():
                            hit = (name, target)
                            break
                    if hit is None and wanted.isdigit() and 1 <= int(wanted) <= len(sheets):
                        hit = sheets[int(wanted) - 1]
                    if hit is None:
                        sys.stderr.write("xlsx2csv: شيت مش موجود / no such sheet: %s\n" % wanted)
                        return 3
                    chosen.append(hit)

            out_dir = args.out_dir or os.path.dirname(os.path.abspath(path))
            os.makedirs(out_dir, exist_ok=True)
            stem = os.path.splitext(os.path.basename(path))[0]
            for name, target in chosen:
                if target not in names:
                    sys.stderr.write("xlsx2csv: شيت %s ناقص في الملف / sheet part missing: %s\n"
                                     % (name, target))
                    continue
                out_path = os.path.join(out_dir, "%s_%s.csv" % (stem, safe_name(name)))
                rows = list(sheet_rows(zf, target, shared, date_xf, date1904))
                width = max([len(r) for r in rows] or [0])
                with open(out_path, "w", encoding=args.encoding, newline="") as fh:
                    writer = csv.writer(fh, delimiter=args.delimiter, lineterminator="\n")
                    for row in rows:
                        if len(row) < width:
                            row = row + [""] * (width - len(row))
                        writer.writerow(row)
                count = len(rows)
                sys.stderr.write("xlsx2csv: %s -> %s (%d صف / rows)\n" % (name, out_path, count))
    return 0


if __name__ == "__main__":
    sys.exit(main())
