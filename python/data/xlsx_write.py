#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""xlsx_write - عمل ملف Excel من CSV أو JSON بدون مكتبات / build .xlsx from CSV or JSON."""

import argparse
import csv
import io
import json
import os
import re
import sys
import zipfile

AR = """xlsx_write - يعمل ملف .xlsx حقيقي من CSV أو JSON

من غير openpyxl: بيكتب الملف بنفسه بـ zipfile + XML.
عنوان غامق، عرض أعمدة مظبوط، الأرقام أرقام (مش نص)،
والعربي سليم زي ما هو.

الاستخدام:
  xlsx_write data.csv --out data.xlsx
  xlsx_write data.json --out data.xlsx --sheet التقرير
  xlsx_write data.csv --out data.xlsx --text-columns A,B

خيارات:
  --out PATH        ملف الخروج (لازم)
  --sheet NAME      اسم الشيت (افتراضي Sheet1)
  --delimiter CH    فاصل الـ CSV
  --encoding ENC    ترميز الـ CSV
  --no-header       أول صف بيانات مش عنوان
  --text-columns    أعمدة تخليها نص مهما كان شكلها (A,B أو أسماء)

أكواد الخروج:
  0 تمام  ·  1 مدخل غلط  ·  2 استخدام غلط
"""

EN = """xlsx_write - build a real .xlsx from CSV or JSON

No openpyxl: the file is written directly with zipfile + XML. Bold header
row, sensible column widths, numbers stored as numbers, Arabic kept intact.

Usage:
  xlsx_write data.csv --out data.xlsx
  xlsx_write data.json --out data.xlsx --sheet Report
  xlsx_write data.csv --out data.xlsx --text-columns A,B

Exit codes: 0 ok, 1 bad input, 2 bad usage
"""


def xml_escape(text):
    text = str(text)
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = text.replace('"', "&quot;")
    text = "".join(ch for ch in text if ch >= " " or ch in "\t\n")
    return text


def column_letter(index):
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def as_number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > 18:
        return None
    if re.fullmatch(r"-?\d+", text):
        if text.startswith("0") and len(text.lstrip("-")) > 1:
            return None          # keep IDs like 007 as text
        return int(text)
    if re.fullmatch(r"-?\d*\.\d+", text):
        return float(text)
    return None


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


def read_input(path, args):
    if not os.path.isfile(path):
        raise SystemExit("xlsx_write: مفيش ملف بالاسم ده / no such file: %s" % path)
    with open(path, "rb") as fh:
        raw = fh.read()
    text = raw.decode(args.encoding) if args.encoding else detect_encoding(raw)
    if path.lower().endswith(".json"):
        data = json.loads(text)
        if isinstance(data, dict):
            lists = [v for v in data.values() if isinstance(v, list)]
            data = lists[0] if lists else [data]
        if not isinstance(data, list):
            data = [data]
        rows = []
        if data and isinstance(data[0], dict):
            columns = []
            for item in data:
                for key in item:
                    if key not in columns:
                        columns.append(key)
            rows.append(columns)
            for item in data:
                rows.append([item.get(c, "") for c in columns])
        else:
            for item in data:
                rows.append(item if isinstance(item, list) else [item])
        return rows
    delimiter = args.delimiter
    if delimiter is None:
        try:
            delimiter = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|").delimiter
        except Exception:
            delimiter = ","
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    return rows


def build_sheet(rows, header_row, text_cols):
    body = []
    widths = {}
    for r_index, row in enumerate(rows):
        cells = []
        for c_index, value in enumerate(row):
            ref = "%s%d" % (column_letter(c_index), r_index + 1)
            label = str(value)
            widths[c_index] = max(widths.get(c_index, 0), len(label))
            is_header = r_index == 0 and header_row
            force_text = c_index in text_cols or column_letter(c_index) in text_cols
            number = None if (is_header or force_text) else as_number(value)
            style = ' s="1"' if is_header else ""
            if number is not None:
                cells.append('<c r="%s"%s><v>%s</v></c>' % (ref, style, number))
            elif label == "":
                cells.append('<c r="%s"%s/>' % (ref, style))
            else:
                cells.append('<c r="%s"%s t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>'
                             % (ref, style, xml_escape(label)))
        body.append('<row r="%d">%s</row>' % (r_index + 1, "".join(cells)))

    cols = []
    for c_index in sorted(widths):
        width = min(max(8.0, widths[c_index] * 1.15 + 2), 60.0)
        cols.append('<col min="%d" max="%d" width="%.1f" customWidth="1"/>'
                    % (c_index + 1, c_index + 1, width))
    pane = ""
    if header_row:
        pane = ('<sheetViews><sheetView workbookViewId="0">'
                '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
                '</sheetView></sheetViews>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '%s<cols>%s</cols><sheetData>%s</sheetData></worksheet>'
            % (pane, "".join(cols), "".join(body)))


STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
          '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
          '<fonts count="2">'
          '<font><sz val="11"/><name val="Calibri"/></font>'
          '<font><b/><sz val="11"/><name val="Calibri"/></font>'
          '</fonts>'
          '<fills count="2"><fill><patternFill patternType="none"/></fill>'
          '<fill><patternFill patternType="gray125"/></fill></fills>'
          '<borders count="1"><border/></borders>'
          '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
          '<cellXfs count="2">'
          '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
          '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
          '</cellXfs>'
          '</styleSheet>')

CONTENT_TYPES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                 '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                 '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                 '<Default Extension="xml" ContentType="application/xml"/>'
                 '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                 '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                 '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                 '</Types>')

ROOT_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
             '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
             '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
             '</Relationships>')

WORKBOOK_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                 '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                 '</Relationships>')


def workbook_xml(sheet_name):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="%s" sheetId="1" r:id="rId1"/></sheets></workbook>'
            % xml_escape(sheet_name[:31]))


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="xlsx_write",
        formatter_class=argparse.RawTextHelpFormatter,
        description=AR + "\n" + EN,
    )
    ap.add_argument("input", help="ملف CSV أو JSON / CSV or JSON input")
    ap.add_argument("--out", required=True, help="ملف الخروج .xlsx / output .xlsx")
    ap.add_argument("--sheet", default="Sheet1", help="اسم الشيت / sheet name")
    ap.add_argument("--delimiter", default=None, help="فاصل CSV / CSV delimiter")
    ap.add_argument("--encoding", default=None, help="ترميز CSV / CSV encoding")
    ap.add_argument("--no-header", action="store_true", help="مفيش صف عنوان / no header row")
    ap.add_argument("--text-columns", default="", help="أعمدة نص / columns to keep as text")
    args = ap.parse_args(argv)

    text_cols = set()
    for token in re.split(r"[, ]+", args.text_columns.strip()):
        if token:
            text_cols.add(token.upper())

    try:
        rows = read_input(args.input, args)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        sys.stderr.write("xlsx_write: %s\n" % exc)
        return 1
    if not rows:
        sys.stderr.write("xlsx_write: الملف فاضي / input is empty\n")
        return 1

    sheet = build_sheet(rows, not args.no_header, text_cols)
    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    with zipfile.ZipFile(args.out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES)
        zf.writestr("_rels/.rels", ROOT_RELS)
        zf.writestr("xl/workbook.xml", workbook_xml(args.sheet))
        zf.writestr("xl/_rels/workbook.xml.rels", WORKBOOK_RELS)
        zf.writestr("xl/styles.xml", STYLES)
        zf.writestr("xl/worksheets/sheet1.xml", sheet)
    size = os.path.getsize(args.out)
    sys.stderr.write("xlsx_write: كتبت %d صف في %s (%d بايت) / wrote %d rows to %s (%d bytes)\n"
                     % (len(rows), args.out, size, len(rows), args.out, size))
    return 0


if __name__ == "__main__":
    sys.exit(main())
