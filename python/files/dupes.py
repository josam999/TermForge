#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dupes - كشف الملفات المكررة / find duplicate files by size then sha256."""

import argparse
import hashlib
import json
import os
import sys

AR = """dupes - الملفات المكررة

بيشوف الملفات اللي نفس الحجم الأول، وبعدين يقارن بصمة sha256،
فمش بيقرا الملفات كلها عبث. بيوريك المجموعات والمساحة الضايعة.

مهم: مفيش حاجة بتتمسح غير لو كتبت --delete-dupes، وساعتها بيسيب
نسخة واحدة في كل مجموعة على الأقل.

الاستخدام:
  dupes ~/Download                 # تقرير وبس
  dupes ~/Download --json          # تقرير للبرامج
  dupes ~/Download --delete-dupes  # امسح الزيادة (بيسيب واحدة)

خيارات:
  --delete-dupes        امسح المكرر
  --keep first|oldest|newest  أنهي نسخة تفضل (افتراضي first)
  --min-size BYTES      أصغر حجم يتشاف (افتراضي 1)
  --json                خروج JSON
  --follow-links        يمشي ورا الروابط الرمزية

أكواد الخروج:
  0 تمام  ·  1 مشكلة  ·  2 استخدام غلط
"""

EN = """dupes - duplicate files

Groups files by size first, then compares sha256 hashes, so it does not read
every byte twice. Reports the groups and the wasted space.

Nothing is deleted unless you pass --delete-dupes, and then one copy of each
group is always kept.

Usage:
  dupes ~/Download                 # report only
  dupes ~/Download --json
  dupes ~/Download --delete-dupes  # remove the extra copies

Exit codes: 0 ok, 1 problem, 2 bad usage
"""


def human(size):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return "%.1f %s" % (size, unit) if unit != "B" else "%d B" % size
        size /= 1024.0


def walk(folders, follow):
    for folder in folders:
        if os.path.isfile(folder):
            yield folder
            continue
        for root, dirs, files in os.walk(folder, followlinks=follow):
            dirs[:] = sorted(d for d in dirs if d != ".git")
            for name in sorted(files):
                path = os.path.join(root, name)
                if os.path.islink(path) and not follow:
                    continue
                if os.path.isfile(path):
                    yield path


def digest(path, chunk=1 << 20):
    hasher = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            hasher.update(block)
    return hasher.hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="dupes",
        formatter_class=argparse.RawTextHelpFormatter,
        description=AR + "\n" + EN,
    )
    ap.add_argument("folders", nargs="+", help="مجلدات / folders or files")
    ap.add_argument("--delete-dupes", action="store_true", help="امسح المكرر / delete duplicates")
    ap.add_argument("--keep", choices=["first", "oldest", "newest"], default="first",
                    help="النسخة اللي تفضل / which copy to keep")
    ap.add_argument("--min-size", type=int, default=1, help="أصغر حجم / minimum size in bytes")
    ap.add_argument("--json", action="store_true", help="خروج JSON / JSON output")
    ap.add_argument("--follow-links", action="store_true", help="اتبع الروابط / follow symlinks")
    args = ap.parse_args(argv)

    for folder in args.folders:
        if not os.path.exists(folder):
            sys.stderr.write("dupes: مش موجود / not found: %s\n" % folder)
            return 1

    by_size = {}
    for path in walk(args.folders, args.follow_links):
        try:
            size = os.path.getsize(path)
        except OSError:
            continue
        if size < args.min_size:
            continue
        by_size.setdefault(size, []).append(path)

    groups = []
    for size, paths in by_size.items():
        if len(paths) < 2:
            continue
        by_hash = {}
        for path in paths:
            try:
                by_hash.setdefault(digest(path), []).append(path)
            except OSError as exc:
                sys.stderr.write("dupes: مقدرتش أقرا / cannot read %s: %s\n" % (path, exc))
        for hash_value, same in by_hash.items():
            if len(same) > 1:
                groups.append({"hash": hash_value, "size": size, "paths": same})

    groups.sort(key=lambda g: (g["size"] * (len(g["paths"]) - 1)), reverse=True)
    wasted = sum(g["size"] * (len(g["paths"]) - 1) for g in groups)

    removed = []
    if args.delete_dupes:
        for group in groups:
            paths = group["paths"]
            if args.keep == "oldest":
                keep = min(paths, key=lambda p: os.path.getmtime(p))
            elif args.keep == "newest":
                keep = max(paths, key=lambda p: os.path.getmtime(p))
            else:
                keep = paths[0]
            for path in paths:
                if path == keep:
                    continue
                try:
                    os.remove(path)
                    removed.append(path)
                except OSError as exc:
                    sys.stderr.write("dupes: مقدرتش أمسح / cannot delete %s: %s\n" % (path, exc))

    if args.json:
        print(json.dumps({"groups": groups, "wasted_bytes": wasted,
                          "removed": removed,
                          "kept": args.keep if args.delete_dupes else None},
                         ensure_ascii=False, indent=2))
        return 0

    if not groups:
        print("مفيش مكرر / no duplicates found")
        return 0
    print("%d مجموعة مكررة / duplicate groups · %s مهدرة / wasted"
          % (len(groups), human(wasted)))
    for index, group in enumerate(groups, 1):
        print("\n%d) %d نسخ · %s لكل نسخة · مهدر %s"
              % (index, len(group["paths"]), human(group["size"]),
                 human(group["size"] * (len(group["paths"]) - 1))))
        for path in group["paths"]:
            print("   %s" % path)
    if removed:
        print("\nاتمسح %d ملف / deleted %d files" % (len(removed), len(removed)))
    else:
        print("\nمفيش حاجة اتمسحت. زوّد --delete-dupes عشان تمسح / nothing deleted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
