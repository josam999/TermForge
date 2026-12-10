#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest - تشغيل كل أدوات Term Forge على بيانات حقيقية / test every tool."""

import base64
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
PYTHON = sys.executable

AR = """selftest - اختبار كل أدوات بايثون في Term Forge

بيعمل مجلد مؤقت، يبني فيه ملفات حقيقية (CSV فيه مكرر وعربي، ملف cp1256،
ملف xlsx، شجرة مجلدات فيها مكرر، صور فيها EXIF، ملف PDF، وأسرار وهمية)،
وبعدين يشغّل كل أداة ويتأكد من النتيجة. مفيش مكتبات خارجية.

الاستخدام:
  python3 selftest.py
  python3 selftest.py --keep     # سيب مجلد الاختبار عشان تشوفه

أكواد الخروج: 0 كله عدى  ·  1 فيه فشل
"""

EN = """selftest - exercise every Python tool in Term Forge

Builds a temp folder with real fixtures (a CSV with duplicates and Arabic, a
cp1256 file, a real .xlsx, a folder tree with duplicates, JPEGs with EXIF, a
PDF, and fake secrets), runs every tool, and checks the result. Stdlib only.

Usage:
  python3 selftest.py
  python3 selftest.py --keep     # keep the temp folder to look at it

Exit codes: 0 everything passed, 1 something failed
"""

RESULTS = []


def tool(relative):
    return os.path.join(HERE, *relative.split("/"))


def run(relative, *args, **kwargs):
    stdin = kwargs.pop("stdin", None)
    path = tool(relative)
    process = subprocess.run([PYTHON, path] + [str(a) for a in args],
                             input=stdin.encode("utf-8") if stdin else None,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return (process.returncode,
            process.stdout.decode("utf-8", "replace"),
            process.stderr.decode("utf-8", "replace"))


def check(name, condition, detail=""):
    if condition:
        RESULTS.append((name, True, ""))
        print("PASS  %s" % name)
    else:
        RESULTS.append((name, False, detail))
        print("FAIL  %s  %s" % (name, detail))


def write(path, text, encoding="utf-8"):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding=encoding, newline="") as fh:
        fh.write(text)


# ---------------------------------------------------------------- fixtures

def make_csv(root):
    write(os.path.join(root, "jan.csv"),
          "name,city,amount\n"
          "  منى  ,الجيزة, 1250.5 \n"
          "منى,الجيزة,1250.5\n"
          ",,\n"
          "Ali,Cairo,980\n")
    write(os.path.join(root, "feb.csv"),
          "name,city,note\nمنى,الجيزة,VIP\nSara,Alex,\n", encoding="cp1256")
    write(os.path.join(root, "clients.csv"), "id,city\n1,الجيزة\n2,Cairo\n")
    write(os.path.join(root, "sales.csv"),
          "name,cid,amount\nمنى,1,1250.5\nAli,2,980\nسارة,1,1500\n")


def make_xlsx(root):
    """A small but real .xlsx: shared strings, inline string, a date, a gap."""
    sheet = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetData>'
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c>'
        '<c r="C1" t="s"><v>2</v></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>منى</t></is></c>'
        '<c r="B2" s="1"><v>45678</v></c><c r="D2"><v>7</v></c></row>'
        '<row r="3"><c r="A3" t="s"><v>3</v></c><c r="B3"><v>12.5</v></c></row>'
        '</sheetData></worksheet>')
    shared = ('<?xml version="1.0" encoding="UTF-8"?>'
              '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="4" uniqueCount="4">'
              '<si><t>name</t></si><si><t>date</t></si><si><t>amount</t></si><si><t>Ali</t></si></sst>')
    styles = ('<?xml version="1.0" encoding="UTF-8"?>'
              '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>')
    workbook = ('<?xml version="1.0" encoding="UTF-8"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Sales" sheetId="1" r:id="rId1"/>'
                '<sheet name="Notes" sheetId="2" r:id="rId2"/></sheets></workbook>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="worksheet" Target="worksheets/sheet2.xml"/>'
            '</Relationships>')
    sheet2 = ('<?xml version="1.0" encoding="UTF-8"?>'
              '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>ملاحظة</t></is></c></row>'
              '</sheetData></worksheet>')
    path = os.path.join(root, "book.xlsx")
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr("xl/sharedStrings.xml", shared)
        zf.writestr("xl/styles.xml", styles)
        zf.writestr("xl/worksheets/sheet1.xml", sheet)
        zf.writestr("xl/worksheets/sheet2.xml", sheet2)
    return path


def exif_block(dt_original=None, dt_ifd0=None):
    count = (1 if dt_ifd0 else 0) + (1 if dt_original else 0)
    ifd0_size = 2 + 12 * count + 4
    strings_at = 8 + ifd0_size
    strings = b""
    offsets = {}
    for key, value in (("ifd0", dt_ifd0), ("exif", dt_original)):
        if value:
            offsets[key] = strings_at + len(strings)
            chunk = value.encode("ascii") + b"\x00"
            strings += chunk + b"\x00" * (20 - len(chunk))
    exif_ifd_at = strings_at + len(strings)
    tiff = b"II" + struct.pack("<H", 42) + struct.pack("<I", 8)
    ifd0 = struct.pack("<H", count)
    if dt_ifd0:
        ifd0 += struct.pack("<HHI", 0x0132, 2, 20) + struct.pack("<I", offsets["ifd0"])
    if dt_original:
        ifd0 += struct.pack("<HHI", 0x8769, 4, 1) + struct.pack("<I", exif_ifd_at)
    ifd0 += struct.pack("<I", 0)
    body = tiff + ifd0 + strings
    if dt_original:
        body += struct.pack("<H", 1) + struct.pack("<HHI", 0x9003, 2, 20) \
            + struct.pack("<I", offsets["exif"]) + struct.pack("<I", 0)
    return b"Exif\x00\x00" + body


def write_jpeg(path, exif=None):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    segment = b""
    if exif:
        segment = b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif
    with open(path, "wb") as fh:
        fh.write(b"\xff\xd8" + segment + b"\xff\xfe" + struct.pack(">H", 4)
                 + b"\x00" * 500 + b"\xff\xd9")


def make_pdf(path, pages, ascii85=False):
    """Build a real PDF: FlateDecode content streams and a font resource.

    ascii85=True wraps the stream as [ /ASCII85Decode /FlateDecode ], the filter
    chain ReportLab and several office exporters use.
    """
    objects = []
    page_numbers = [4 + index * 2 for index in range(len(pages))]
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join("%d 0 R" % number for number in page_numbers)
    objects.append(("<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(pages))).encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for index, text in enumerate(pages):
        content = zlib.compress(("BT /F1 14 Tf 72 720 Td (%s) Tj ET" % text).encode("latin-1"))
        if ascii85:
            content = base64.a85encode(content) + b"~>"
            filters = b"/Filter [ /ASCII85Decode /FlateDecode ]"
        else:
            filters = b"/Filter /FlateDecode"
        objects.append(("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                        "/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>"
                        % (page_numbers[index] + 1)).encode())
        objects.append(b"<< /Length %d " % len(content) + filters + b" >>\nstream\n"
                       + content + b"\nendstream")
    data = bytearray(b"%PDF-1.4\n")
    for number, body in enumerate(objects, 1):
        data += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    data += b"trailer\n<< /Root 1 0 R /Size %d >>\n%%%%EOF\n" % (len(objects) + 1)
    with open(path, "wb") as fh:
        fh.write(bytes(data))


def make_tree(root):
    folder = os.path.join(root, "messy")
    os.makedirs(folder, exist_ok=True)
    write(os.path.join(folder, "photo.jpg"), "JPEG" * 20)
    write(os.path.join(folder, "photo_copy.jpg"), "JPEG" * 20)
    write(os.path.join(folder, "doc.pdf"), "%PDF-1.4 fake")
    write(os.path.join(folder, "notes.txt"), "hello TODO world\nTODO again\n")
    write(os.path.join(folder, "sub", "deep.md"), "TODO deep\n")
    with open(os.path.join(folder, "blob.bin"), "wb") as fh:
        fh.write(b"\x00\x01TODO\x02")
    return folder


def make_secrets(root):
    folder = os.path.join(root, "secrets")
    write(os.path.join(folder, "config.py"),
          'API_KEY = "ghp_%s"\n'
          'aws_access_key_id = "AKIAIOSFODNN7EXAMPLE"\n'
          'password = "hunter2secret"\n' % ("A" * 36))
    write(os.path.join(folder, "id_rsa"),
          "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEAfake\n-----END RSA PRIVATE KEY-----\n")
    write(os.path.join(folder, "notes.txt"), "nothing to see here\n")
    return folder


# ---------------------------------------------------------------- tests

def test_csv_clean(root):
    out_file = os.path.join(root, "all.csv")
    code, out, err = run("data/csv_clean.py", os.path.join(root, "jan.csv"),
                         os.path.join(root, "feb.csv"), "--out", out_file, "--report")
    text = open(out_file, encoding="utf-8-sig").read()
    rows = [line for line in text.splitlines() if line.strip()]
    check("csv_clean: exit 0", code == 0, err)
    check("csv_clean: duplicates and blanks removed", len(rows) == 5, text)
    check("csv_clean: Arabic kept", "منى,الجيزة" in text, text)
    check("csv_clean: columns unified", rows and rows[0] == "name,city,amount,note", rows[:1])
    mixed = os.path.join(root, "mixed.csv")
    with open(mixed, "wb") as fh:
        fh.write("الاسم,المبلغ\nأحمد,100\n".encode("utf-8") + "خالد,5\n".encode("cp1256"))
    mixed_out = os.path.join(root, "mixed.out.csv")
    code, out, err = run("data/csv_clean.py", mixed, "--out", mixed_out, "--report")
    text = open(mixed_out, encoding="utf-8-sig").read()
    check("csv_clean: utf-8 file with one cp1256 line stays readable",
          code == 0 and "الاسم" in text and "خالد" in text, text + err)


def test_csv_query(root):
    code, out, err = run("data/csv_query.py", os.path.join(root, "sales.csv"),
                         os.path.join(root, "clients.csv"),
                         "--sql", "SELECT c.city, sum(s.amount) t FROM sales s "
                                  "JOIN clients c ON s.cid = c.id GROUP BY 1 ORDER BY t DESC")
    check("csv_query: exit 0", code == 0, err)
    check("csv_query: join and sum", "2750.5" in out and "Cairo" in out, out)
    code, out, err = run("data/csv_query.py", os.path.join(root, "sales.csv"),
                         "--sql", "DELETE FROM sales")
    check("csv_query: refuses writes", code == 2, out + err)
    # a CSV export can repeat a column name, and sqlite refuses that outright
    dup = os.path.join(root, "dup_header.csv")
    with open(dup, "w", encoding="utf-8", newline="") as fh:
        fh.write("id,total,total\n1,10,20\n2,30,40\n")
    code, out, err = run("data/csv_query.py", dup, "--sql", "SELECT total_2 FROM dup_header")
    check("csv_query: repeated column name is renamed, not a crash",
          code == 0 and "20" in out and "total_2" in out, out + err)
    # two files can map to the same table name (sales.csv and Sales.csv)
    twin = os.path.join(root, "Sales.csv")
    shutil.copyfile(os.path.join(root, "sales.csv"), twin)
    code, out, err = run("data/csv_query.py", os.path.join(root, "sales.csv"), twin,
                         "--sql", "SELECT count(*) FROM sales")
    check("csv_query: two files on one table name is a clear error",
          code == 2 and "--table" in err and "Traceback" not in err, out + err)


def test_xlsx2csv(root):
    book = make_xlsx(root)
    code, out, err = run("data/xlsx2csv.py", book, "--list")
    check("xlsx2csv: lists sheets", code == 0 and "Sales" in out and "Notes" in out, out + err)
    out_dir = os.path.join(root, "xlsx_out")
    code, out, err = run("data/xlsx2csv.py", book, "--out-dir", out_dir)
    path = os.path.join(out_dir, "book_Sales.csv")
    text = open(path, encoding="utf-8-sig").read() if os.path.exists(path) else ""
    check("xlsx2csv: wrote the sheet", os.path.exists(path), err)
    check("xlsx2csv: shared string and inline Arabic", "منى" in text and "name" in text, text)
    check("xlsx2csv: date cell converted", "2025-01-21" in text, text)
    check("xlsx2csv: empty cell kept", ",7" in text.replace(" ", ""), text)


def test_xlsx_write(root):
    source = os.path.join(root, "jan.csv")
    target = os.path.join(root, "written.xlsx")
    code, out, err = run("data/xlsx_write.py", source, "--out", target)
    check("xlsx_write: exit 0", code == 0, err)
    with zipfile.ZipFile(target) as zf:
        parts = set(zf.namelist())
    check("xlsx_write: real xlsx parts",
          "xl/workbook.xml" in parts and "xl/worksheets/sheet1.xml" in parts, str(parts))
    out_dir = os.path.join(root, "roundtrip")
    run("data/xlsx2csv.py", target, "--out-dir", out_dir)
    path = os.path.join(out_dir, "written_Sheet1.csv")
    text = open(path, encoding="utf-8-sig").read() if os.path.exists(path) else ""
    check("xlsx_write: round trip keeps Arabic", "منى" in text, text)
    check("xlsx_write: round trip keeps numbers", "1250.5" in text, text)


def test_json_csv(root):
    data = os.path.join(root, "data.json")
    write(data, '{"rows": [{"user": {"name": "Ali", "age": 30}, "tags": ["a", "b"]},'
                ' {"user": {"name": "منى", "age": 25}, "tags": []}]}')
    out_csv = os.path.join(root, "data.csv")
    code, out, err = run("data/json_csv.py", data, "--to", "csv", "--out", out_csv)
    text = open(out_csv, encoding="utf-8-sig").read()
    check("json_csv: json to csv", code == 0 and "user.name" in text, text + err)
    check("json_csv: Arabic survives", "منى" in text, text)
    back = os.path.join(root, "back.json")
    code, out, err = run("data/json_csv.py", out_csv, "--to", "json", "--types", "--out", back)
    payload = open(back, encoding="utf-8").read()
    check("json_csv: csv to json with types",
          code == 0 and '"user.age": 30' in payload, payload + err)
    default_csv = os.path.join(root, "default.csv")
    code, out, err = run("data/json_csv.py", data, "--out", default_csv)
    default_text = open(default_csv, encoding="utf-8-sig").read() if os.path.exists(default_csv) else ""
    check("json_csv: a .json name means JSON to CSV without --to",
          code == 0 and "user.name" in default_text, default_text + err)
    broken = os.path.join(root, "broken.json")
    write(broken, "{not json")
    code, out, err = run("data/json_csv.py", broken)
    check("json_csv: bad input is a clean error, not a traceback",
          code == 1 and "Traceback" not in err, err)


def test_tidy(root):
    folder = make_tree(root)
    code, out, err = run("files/tidy_folder.py", folder)
    check("tidy_folder: dry run moves nothing", code == 0
          and os.path.isfile(os.path.join(folder, "photo.jpg")), out + err)
    code, out, err = run("files/tidy_folder.py", folder, "--apply", "--by", "type")
    check("tidy_folder: applied", code == 0
          and os.path.isfile(os.path.join(folder, "images", "photo.jpg")), out + err)
    code, out, err = run("files/tidy_folder.py", folder, "--undo")
    check("tidy_folder: undo", code == 0
          and os.path.isfile(os.path.join(folder, "photo.jpg"))
          and not os.path.isdir(os.path.join(folder, "images")), out + err)


def test_backup(root):
    folder = make_tree(root)
    dest = os.path.join(root, "backups")
    code, out, err = run("files/backup.py", folder, "--dest", dest)
    archives = [n for n in os.listdir(dest) if n.endswith(".zip")] if os.path.isdir(dest) else []
    check("backup: archive created", code == 0 and len(archives) == 1, out + err)
    check("backup: says verified", "verified" in out, out)
    if archives:
        with zipfile.ZipFile(os.path.join(dest, archives[0])) as zf:
            check("backup: archive reads back",
                  zf.testzip() is None and "notes.txt" in zf.namelist(), str(zf.namelist()))


def test_dupes(root):
    folder = make_tree(root)
    code, out, err = run("files/dupes.py", folder)
    check("dupes: finds the pair", code == 0 and "photo_copy.jpg" in out, out + err)
    check("dupes: deletes nothing by default",
          os.path.isfile(os.path.join(folder, "photo_copy.jpg")), out)
    run("files/dupes.py", folder, "--delete-dupes")
    remaining = [n for n in os.listdir(folder) if n.startswith("photo")]
    check("dupes: keeps exactly one copy", len(remaining) == 1, str(remaining))


def test_bulk_replace(root):
    folder = make_tree(root)
    code, out, err = run("files/bulk_replace.py", folder, "--pattern", "TODO",
                         "--replacement", "DONE")
    check("bulk_replace: dry run leaves files", code == 0
          and "TODO" in open(os.path.join(folder, "notes.txt"), encoding="utf-8").read(),
          out + err)
    code, out, err = run("files/bulk_replace.py", folder, "--pattern", "TODO",
                         "--replacement", "DONE", "--apply")
    text = open(os.path.join(folder, "notes.txt"), encoding="utf-8").read()
    check("bulk_replace: applied", code == 0 and "DONE" in text, text + err)
    check("bulk_replace: binary untouched",
          open(os.path.join(folder, "blob.bin"), "rb").read() == b"\x00\x01TODO\x02",
          "binary changed")
    code, out, err = run("files/bulk_replace.py", folder, "--undo")
    text = open(os.path.join(folder, "notes.txt"), encoding="utf-8").read()
    check("bulk_replace: undo", code == 0 and "TODO" in text, text + err)

    ro_folder = os.path.join(root, "readonly")
    os.makedirs(ro_folder, exist_ok=True)
    write(os.path.join(ro_folder, "open.txt"), "cairo\n")
    write(os.path.join(ro_folder, "locked.txt"), "cairo\n")
    os.chmod(os.path.join(ro_folder, "locked.txt"), 0o444)
    code, out, err = run("files/bulk_replace.py", ro_folder, "--pattern", "cairo",
                         "--replacement", "CAIRO", "--apply")
    check("bulk_replace: read-only file is reported, not a crash",
          code == 1 and "Traceback" not in err, out + err)
    opened = open(os.path.join(ro_folder, "open.txt"), encoding="utf-8").read()
    locked = open(os.path.join(ro_folder, "locked.txt"), encoding="utf-8").read()
    check("bulk_replace: writable file changed, read-only one untouched",
          "CAIRO" in opened and "cairo" in locked, opened + locked)
    code, out, err = run("files/bulk_replace.py", ro_folder, "--undo")
    opened = open(os.path.join(ro_folder, "open.txt"), encoding="utf-8").read()
    check("bulk_replace: undo still works after a partial run",
          code == 0 and "cairo" in opened, out + err)
    os.chmod(os.path.join(ro_folder, "locked.txt"), 0o644)


def test_hash_check(root):
    folder = make_tree(root)
    code, out, err = run("files/hash_check.py", folder, "--write")
    check("hash_check: wrote checksums", code == 0, out + err)
    code, out, err = run("files/hash_check.py", folder, "--verify")
    check("hash_check: clean verify", code == 0, out + err)
    write(os.path.join(folder, "notes.txt"), "changed\n")
    write(os.path.join(folder, "new.txt"), "new\n")
    os.remove(os.path.join(folder, "doc.pdf"))
    code, out, err = run("files/hash_check.py", folder, "--verify")
    check("hash_check: reports changed/missing/extra", code == 1
          and "notes.txt" in out and "doc.pdf" in out and "new.txt" in out, out + err)


def test_photos(root):
    folder = os.path.join(root, "photos")
    write_jpeg(os.path.join(folder, "a.jpg"), exif_block(dt_original="2023:05:04 10:20:30"))
    write_jpeg(os.path.join(folder, "b.jpg"), exif_block(dt_ifd0="2026:11:20 08:00:00"))
    write_jpeg(os.path.join(folder, "c.jpg"))
    code, out, err = run("files/photos_sort.py", folder)
    check("photos_sort: dry run", code == 0
          and os.path.isfile(os.path.join(folder, "a.jpg")), out + err)
    code, out, err = run("files/photos_sort.py", folder, "--apply")
    check("photos_sort: EXIF year/month folders", code == 0
          and os.path.isfile(os.path.join(folder, "2023", "05", "a.jpg"))
          and os.path.isfile(os.path.join(folder, "2026", "11", "b.jpg")), out + err)
    check("photos_sort: no-date folder",
          os.path.isfile(os.path.join(folder, "_no_date", "c.jpg")), out)
    code, out, err = run("files/photos_sort.py", folder, "--undo")
    check("photos_sort: undo", code == 0
          and os.path.isfile(os.path.join(folder, "a.jpg")), out + err)


def test_text_stats(root):
    path = os.path.join(root, "text.txt")
    write(path, "السلام عليكم ورحمة الله\nكلمات كلمات كلمات\nEnglish words here\n")
    code, out, err = run("text/text_stats.py", path, "--top", "3")
    check("text_stats: counts words", code == 0 and "كلمات / words:" in out, out + err)
    check("text_stats: Arabic tokenising", "كلمات" in out, out)
    check("text_stats: reading time", "min" in out, out)
    code, out, err = run("text/text_stats.py", stdin="one two two three")
    check("text_stats: reads stdin", code == 0 and "4" in out, out + err)
    blob = os.path.join(root, "blob.bin")
    with open(blob, "wb") as fh:
        fh.write(bytes(range(256)) * 4)
    code, out, err = run("text/text_stats.py", blob)
    check("text_stats: says so for a binary file instead of counting noise",
          code == 1 and "not a text file" in err, out + err)


def test_pdf_text(root):
    path = os.path.join(root, "doc.pdf")
    make_pdf(path, ["Hello page one", "Second page here"])
    code, out, err = run("text/pdf_text.py", path)
    check("pdf_text: reads both pages", code == 0 and "Hello page one" in out
          and "Second page here" in out, out + err)
    code, out, err = run("text/pdf_text.py", path, "--pages", "2")
    check("pdf_text: page range", code == 0 and "Second page" in out and "Hello" not in out,
          out + err)
    empty = os.path.join(root, "scan.pdf")
    make_pdf(empty, [""])
    code, out, err = run("text/pdf_text.py", empty)
    check("pdf_text: honest about a page with no text",
          code == 4 and "no text layer" in out, out + err)
    chained = os.path.join(root, "chained.pdf")
    make_pdf(chained, ["Stream after two filters"], ascii85=True)
    code, out, err = run("text/pdf_text.py", chained)
    check("pdf_text: reads a [ /ASCII85Decode /FlateDecode ] stream",
          code == 0 and "Stream after two filters" in out, out + err)


def test_secrets(root):
    folder = make_secrets(root)
    code, out, err = run("security/secrets_scan.py", folder)
    check("secrets_scan: exit 1 when it finds something", code == 1, out + err)
    check("secrets_scan: finds the github token", "github_token" in out, out)
    check("secrets_scan: finds the private key", "private_key" in out, out)
    check("secrets_scan: masks the value", "ghp_AAAA" not in out, out)
    clean = os.path.join(root, "clean")
    write(os.path.join(clean, "a.txt"), "hello world\n")
    code, out, err = run("security/secrets_scan.py", clean)
    check("secrets_scan: exit 0 on a clean folder", code == 0, out + err)


def main():
    keep = "--keep" in sys.argv
    print(AR if "--ar" in sys.argv else EN)
    print("")
    root = tempfile.mkdtemp(prefix="termforge-selftest-")
    try:
        make_csv(root)
        test_csv_clean(root)
        test_csv_query(root)
        test_xlsx2csv(root)
        test_xlsx_write(root)
        test_json_csv(root)
        test_tidy(root)
        test_backup(root)
        test_dupes(root)
        test_bulk_replace(root)
        test_hash_check(root)
        test_photos(root)
        test_text_stats(root)
        test_pdf_text(root)
        test_secrets(root)
    finally:
        if keep:
            print("\nمجلد الاختبار / test folder: %s" % root)
        else:
            shutil.rmtree(root, ignore_errors=True)

    failed = [name for name, ok, _detail in RESULTS if not ok]
    print("")
    print("%d اختبار عدى / passed · %d فشل / failed" % (len(RESULTS) - len(failed), len(failed)))
    for name, ok, detail in RESULTS:
        if not ok:
            print("  FAIL %s: %s" % (name, detail.strip()[:300]))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
