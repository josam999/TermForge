#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""backup - نسخة مضغوطة من مجلد مع تحقق / zip a folder and verify the archive."""

import argparse
import datetime
import fnmatch
import os
import sys
import zipfile

AR = """backup - نسخة احتياطية مضغوطة

بيضغط المجلد في ملف zip باسم فيه التاريخ والوقت، وبعد ما يخلص
بيفتح الملف تاني ويتأكد منه (testzip) قبل ما يقول تمام.

الاستخدام:
  backup ~/Documents
  backup ~/Documents --keep 5            # سيب آخر 5 نسخ وبس
  backup ~/Documents --exclude '*.mp4' --exclude '.git/*'

خيارات:
  --dest DIR        مكان النسخ (افتراضي ~/backups)
  --keep N          عدد النسخ اللي تفضل (0 = سيب كل حاجة)
  --exclude GLOB    استثني نمط (يتكرر)
  --name NAME       اسم أساسي غير اسم المجلد
  --level 1..9      ضغط 1 أسرع و 9 أصغر (افتراضي 6)

أكواد الخروج:
  0 تمام  ·  1 فشل النسخ أو التحقق  ·  2 استخدام غلط
"""

EN = """backup - verified zip backup of a folder

Zips a folder into a timestamped .zip, then reopens it and checks every entry
(testzip) before reporting success.

Usage:
  backup ~/Documents
  backup ~/Documents --keep 5
  backup ~/Documents --exclude '*.mp4' --exclude '.git/*'

Options:
  --dest DIR        where backups go (default ~/backups)
  --keep N          keep only the newest N backups (0 = keep all)
  --exclude GLOB    skip matching paths (repeatable)
  --name NAME       base name instead of the folder name
  --level 1..9      compression level (default 6)

Exit codes: 0 ok, 1 backup or verification failed, 2 bad usage
"""


def human(size):
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return "%d B" % size if unit == "B" else "%.1f %s" % (size, unit)
        size /= 1024.0


def excluded(rel, patterns):
    for pattern in patterns:
        if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(os.path.basename(rel), pattern):
            return True
    return False


def collect(source, patterns):
    entries = []
    for root, dirs, files in os.walk(source):
        dirs[:] = sorted(d for d in dirs
                         if not excluded(os.path.relpath(os.path.join(root, d), source), patterns))
        for name in sorted(files):
            full = os.path.join(root, name)
            rel = os.path.relpath(full, source)
            if excluded(rel, patterns):
                continue
            if os.path.isfile(full):
                entries.append((full, rel))
    return entries


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="backup",
        formatter_class=argparse.RawTextHelpFormatter,
        description=AR + "\n" + EN,
    )
    ap.add_argument("source", help="المجلد / folder to back up")
    ap.add_argument("--dest", default=None, help="مكان النسخ / destination folder")
    ap.add_argument("--keep", type=int, default=0, help="عدد النسخ / backups to keep")
    ap.add_argument("--exclude", action="append", default=[], help="استثناء / exclude glob")
    ap.add_argument("--name", default=None, help="اسم النسخة / base name")
    ap.add_argument("--level", type=int, default=6, help="مستوى الضغط / compression level")
    args = ap.parse_args(argv)

    source = os.path.abspath(os.path.expanduser(args.source))
    if not os.path.isdir(source):
        sys.stderr.write("backup: مش مجلد / not a folder: %s\n" % source)
        return 1
    dest = os.path.abspath(os.path.expanduser(args.dest)) if args.dest else \
        os.path.join(os.path.expanduser("~"), "backups")
    os.makedirs(dest, exist_ok=True)

    base = args.name or os.path.basename(source.rstrip(os.sep)) or "backup"
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    archive = os.path.join(dest, "%s-%s.zip" % (base, stamp))

    entries = collect(source, args.exclude)
    if not entries:
        sys.stderr.write("backup: مفيش ملفات تتحفظ / nothing to back up in %s\n" % source)
        return 1

    level = max(1, min(9, args.level))
    written = 0
    try:
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=level) as zf:
            for full, rel in entries:
                zf.write(full, rel)
                written += 1
    except OSError as exc:
        sys.stderr.write("backup: فشل الضغط / compression failed: %s\n" % exc)
        if os.path.exists(archive):
            os.remove(archive)
        return 1

    try:
        with zipfile.ZipFile(archive) as zf:
            broken = zf.testzip()
            inside = len(zf.namelist())
    except (zipfile.BadZipFile, OSError) as exc:
        sys.stderr.write("backup: الملف مش سليم / archive is not readable: %s\n" % exc)
        return 1
    if broken is not None:
        sys.stderr.write("backup: %s تالف جوّه الأرشيف / corrupt entry: %s\n" % (archive, broken))
        return 1
    if inside != written:
        sys.stderr.write("backup: عدد الملفات غلط / entry count mismatch: %d vs %d\n"
                         % (inside, written))
        return 1

    size = os.path.getsize(archive)
    print("%s" % archive)
    print("%d ملف / files · %s · اتحقق منه / verified" % (written, human(size)))

    if args.keep > 0:
        pattern = "%s-*.zip" % base
        old = [os.path.join(dest, n) for n in os.listdir(dest) if fnmatch.fnmatch(n, pattern)]
        old = [p for p in old if p != archive]
        old.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        for path in old[max(args.keep - 1, 0):]:
            try:
                os.remove(path)
                print("اتمسحت نسخة قديمة / removed old backup: %s" % path)
            except OSError as exc:
                sys.stderr.write("backup: مقدرتش أمسح / cannot remove %s: %s\n" % (path, exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
