#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""photos_sort - ترتيب الصور حسب تاريخ التصوير من EXIF / sort photos by EXIF date."""

import argparse
import datetime
import json
import os
import shutil
import struct
import sys

AR = """photos_sort - ترتيب الصور بتاريخ التصوير

بيقرا تاريخ التصوير من هيدر JPEG بنفسه (من غير مكتبات)، ويرتب الصور
في مجلدات سنة/شهر. الصور اللي ملهاش تاريخ بتروح لمجلد لوحدها.

مهم: من غير --apply هو بس بيوريك الخطة، ومفيش صورة بتتحرك.
ومع --apply بيتكتب سجل ترجع بيه كل حاجة بـ --undo.

الاستخدام:
  photos_sort ~/DCIM/Camera               # تجربة
  photos_sort ~/DCIM/Camera --apply
  photos_sort ~/DCIM/Camera --apply --copy   # نسخ بدل نقل
  photos_sort ~/DCIM/Camera --undo

خيارات:
  --apply              نفّذ
  --undo               رجّع آخر عملية
  --dest DIR           مجلد الهدف (افتراضي نفس المجلد)
  --copy               انسخ بدل ما تنقل
  --no-date-dir NAME   مجلد اللي من غير تاريخ (افتراضي _no_date)
  --log PATH           ملف السجل

أكواد الخروج:
  0 تمام  ·  1 مشكلة  ·  2 استخدام غلط
"""

EN = """photos_sort - sort photos into YYYY/MM by capture date

Reads the capture date straight out of the JPEG EXIF header, no libraries,
and files photos into year/month folders. Photos with no date go to a
separate folder.

Nothing moves without --apply, and --apply writes an undo log.

Usage:
  photos_sort ~/DCIM/Camera               # dry run
  photos_sort ~/DCIM/Camera --apply
  photos_sort ~/DCIM/Camera --apply --copy
  photos_sort ~/DCIM/Camera --undo

Exit codes: 0 ok, 1 problem, 2 bad usage
"""

JPEG_EXTS = {".jpg", ".jpeg", ".jpe", ".jfif"}
TAG_DATETIME = 0x0132
TAG_EXIF_IFD = 0x8769
TAG_DATETIME_ORIGINAL = 0x9003
TAG_DATETIME_DIGITIZED = 0x9004


def _read_ifd(data, offset, endian):
    entries = {}
    if offset + 2 > len(data):
        return entries
    count = struct.unpack(endian + "H", data[offset:offset + 2])[0]
    if count > 512:
        return entries
    for index in range(count):
        base = offset + 2 + index * 12
        if base + 12 > len(data):
            break
        tag, kind, number = struct.unpack(endian + "HHI", data[base:base + 8])
        size = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}.get(kind, 1)
        total = size * number
        if total <= 4:
            raw = data[base + 8:base + 8 + total]
        else:
            pointer = struct.unpack(endian + "I", data[base + 8:base + 12])[0]
            raw = data[pointer:pointer + total] if pointer < len(data) else b""
        if kind == 2:
            value = raw.split(b"\x00")[0].decode("ascii", "ignore")
        elif kind == 3:
            value = struct.unpack(endian + "H", raw[:2])[0] if len(raw) >= 2 else None
        elif kind == 4:
            value = struct.unpack(endian + "I", raw[:4])[0] if len(raw) >= 4 else None
        else:
            value = raw
        entries[tag] = value
    return entries


def parse_exif_datetime(tiff):
    if len(tiff) < 8:
        return None
    order = tiff[:2]
    if order == b"II":
        endian = "<"
    elif order == b"MM":
        endian = ">"
    else:
        return None
    if struct.unpack(endian + "H", tiff[2:4])[0] != 42:
        return None
    first = struct.unpack(endian + "I", tiff[4:8])[0]
    ifd0 = _read_ifd(tiff, first, endian)
    candidates = []
    exif_pointer = ifd0.get(TAG_EXIF_IFD)
    if isinstance(exif_pointer, int):
        sub = _read_ifd(tiff, exif_pointer, endian)
        candidates.extend([sub.get(TAG_DATETIME_ORIGINAL), sub.get(TAG_DATETIME_DIGITIZED)])
    candidates.append(ifd0.get(TAG_DATETIME))
    for value in candidates:
        if not isinstance(value, str):
            continue
        for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d"):
            try:
                return datetime.datetime.strptime(value.strip()[:19], fmt)
            except ValueError:
                continue
    return None


def jpeg_datetime(path):
    try:
        with open(path, "rb") as fh:
            data = fh.read(4 * 1024 * 1024)
    except OSError:
        return None
    if not data.startswith(b"\xff\xd8"):
        return None
    index = 2
    while index + 4 < len(data):
        if data[index] != 0xFF:
            index += 1
            continue
        marker = data[index + 1]
        if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
            index += 2
            continue
        length = int.from_bytes(data[index + 2:index + 4], "big")
        if marker == 0xE1 and data[index + 4:index + 10] == b"Exif\x00\x00":
            return parse_exif_datetime(data[index + 10:index + 2 + length])
        if marker == 0xDA:
            break
        index += 2 + max(length, 2)
    return None


def unique_path(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    counter = 1
    while True:
        candidate = "%s (%d)%s" % (base, counter, ext)
        if not os.path.exists(candidate):
            return candidate
        counter += 1


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="photos_sort",
        formatter_class=argparse.RawTextHelpFormatter,
        description=AR + "\n" + EN,
    )
    ap.add_argument("folder", help="مجلد الصور / photo folder")
    ap.add_argument("--apply", action="store_true", help="نفّذ / apply")
    ap.add_argument("--undo", action="store_true", help="ارجع آخر عملية / undo")
    ap.add_argument("--dest", default=None, help="مجلد الهدف / destination")
    ap.add_argument("--copy", action="store_true", help="انسخ بدل النقل / copy instead of move")
    ap.add_argument("--no-date-dir", default="_no_date", help="مجلد بدون تاريخ / no-date folder")
    ap.add_argument("--log", default=None, help="ملف السجل / undo log")
    args = ap.parse_args(argv)

    folder = os.path.abspath(os.path.expanduser(args.folder))
    if not os.path.isdir(folder):
        sys.stderr.write("photos_sort: مش مجلد / not a folder: %s\n" % folder)
        return 1
    log_path = args.log or os.path.join(folder, ".photos_sort_undo.json")

    if args.undo:
        if not os.path.isfile(log_path):
            sys.stderr.write("photos_sort: مفيش سجل رجوع / no undo log: %s\n" % log_path)
            return 1
        with open(log_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        restored = 0
        for move in reversed(data.get("moves", [])):
            src = move["from"]
            dst = move["to"]
            if not os.path.isfile(dst):
                continue
            os.makedirs(os.path.dirname(src) or folder, exist_ok=True)
            if os.path.abspath(src) == os.path.abspath(dst):
                continue
            os.replace(dst, unique_path(src))
            restored += 1
        for created in sorted(data.get("created_dirs", []), key=len, reverse=True):
            try:
                os.rmdir(created)
            except OSError:
                pass
        os.remove(log_path)
        print("اترجّع %d صورة / restored %d photos" % (restored, restored))
        return 0

    dest = os.path.abspath(os.path.expanduser(args.dest)) if args.dest else folder
    photos = [n for n in sorted(os.listdir(folder))
              if os.path.isfile(os.path.join(folder, n))
              and os.path.splitext(n)[1].lower() in JPEG_EXTS]
    if not photos:
        print("مفيش صور JPEG في المجلد / no JPEG photos in %s" % folder)
        return 0

    plan = []
    undated = 0
    for name in photos:
        full = os.path.join(folder, name)
        moment = jpeg_datetime(full)
        if moment:
            target_dir = os.path.join(dest, moment.strftime("%Y"), moment.strftime("%m"))
        else:
            undated += 1
            target_dir = os.path.join(dest, args.no_date_dir)
        plan.append((full, unique_path(os.path.join(target_dir, name)), moment))

    print("%s (%d صورة / photos، %d من غير تاريخ / no date)"
          % ("الخطة / plan" if not args.apply else "بنرتب / sorting", len(plan), undated))
    for src, dst, moment in plan[:40]:
        print("  %s -> %s" % (os.path.basename(src), os.path.relpath(dst, dest)))
    if len(plan) > 40:
        print("  ... و %d كمان / and %d more" % (len(plan) - 40, len(plan) - 40))

    if not args.apply:
        print("\nدي تجربة بس. زوّد --apply عشان تتنفذ / dry run only, add --apply")
        return 0

    created = set()
    moves = []
    for src, dst, _moment in plan:
        target_dir = os.path.dirname(dst)
        if not os.path.isdir(target_dir):
            probe = target_dir
            while os.path.abspath(probe) != folder and not os.path.isdir(probe):
                created.add(probe)
                parent = os.path.dirname(probe)
                if parent == probe:
                    break
                probe = parent
            os.makedirs(target_dir, exist_ok=True)
        final = unique_path(dst)
        if args.copy:
            shutil.copy2(src, final)
        else:
            os.replace(src, final)
        if os.path.abspath(src) != os.path.abspath(final):
            moves.append({"from": src, "to": final})
    with open(log_path, "w", encoding="utf-8") as fh:
        json.dump({"when": datetime.datetime.now().isoformat(timespec="seconds"),
                   "folder": folder, "copy": args.copy,
                   "moves": moves, "created_dirs": sorted(created)}, fh,
                  ensure_ascii=False, indent=2)
    print("اتظبط %d صورة / sorted %d photos · الرجوع: photos_sort %s --undo"
          % (len(moves), len(moves), folder))
    return 0


if __name__ == "__main__":
    sys.exit(main())
