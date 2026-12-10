#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tidy_folder - ترتيب مجلد في مجلدات فرعية / sort a folder into subfolders."""

import argparse
import datetime
import fnmatch
import json
import os
import sys

AR = """tidy_folder - ترتيب مجلد بالمجلدات الفرعية

بيقسّم ملفات المجلد على مجلدات فرعية حسب النوع (صور، مستندات، ...)
أو حسب التاريخ (سنة/شهر) أو الاتنين مع بعض.

مهم: مفيش حاجة بتتحرك غير لما تكتب --apply.
من غيرها هي بس بتوريك الخطة.

الاستخدام:
  tidy_folder ~/Download                  # تجربة: اعرض الخطة وبس
  tidy_folder ~/Download --apply          # نفّذ
  tidy_folder ~/Download --by date --apply
  tidy_folder ~/Download --undo           # رجّع آخر مرة زي ما كانت

خيارات:
  --by type|date|both   الترتيب (افتراضي type)
  --apply               نفّذ الحركة فعلاً
  --undo                ارجع آخر عملية
  --dest DIR            مجلد الهدف (افتراضي نفس المجلد)
  --recursive           شوف جوّه المجلدات كمان
  --include-hidden      خُد الملفات المخفية كمان
  --log PATH            ملف سجل الرجوع (افتراضي .tidy_undo.json)

أكواد الخروج:
  0 تمام  ·  1 مشكلة  ·  2 استخدام غلط
"""

EN = """tidy_folder - sort a folder into subfolders

Splits a folder's files into subfolders by type, by date (YYYY/MM), or both.
Nothing moves unless you pass --apply: without it you only see the plan.

Usage:
  tidy_folder ~/Download                  # dry run: show the plan
  tidy_folder ~/Download --apply          # do it
  tidy_folder ~/Download --by date --apply
  tidy_folder ~/Download --undo           # put everything back

Exit codes: 0 ok, 1 problem, 2 bad usage
"""

TYPE_MAP = [
    ("images", {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".svg", ".tif", ".tiff"}),
    ("videos", {".mp4", ".mkv", ".mov", ".avi", ".webm", ".3gp", ".m4v"}),
    ("audio", {".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac", ".amr"}),
    ("documents", {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt",
                   ".csv", ".md", ".odt", ".ods", ".rtf", ".epub"}),
    ("archives", {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz"}),
    ("code", {".py", ".js", ".go", ".html", ".css", ".json", ".sh", ".java", ".c",
              ".cpp", ".h", ".xml", ".yml", ".yaml", ".sql"}),
    ("apk", {".apk", ".xapk", ".apks"}),
]


def bucket_for(name):
    ext = os.path.splitext(name)[1].lower()
    for label, extensions in TYPE_MAP:
        if ext in extensions:
            return label
    return "other"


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


def plan(folder, dest, by, recursive, include_hidden):
    moves = []
    for entry in sorted(os.listdir(folder)):
        if not include_hidden and entry.startswith("."):
            continue
        full = os.path.join(folder, entry)
        if os.path.isdir(full):
            continue
        if not os.path.isfile(full):
            continue
        stamp = datetime.datetime.fromtimestamp(os.path.getmtime(full))
        parts = []
        if by in ("type", "both"):
            parts.append(bucket_for(entry))
        if by in ("date", "both"):
            parts.extend([stamp.strftime("%Y"), stamp.strftime("%m")])
        target_dir = os.path.join(dest, *parts) if parts else dest
        moves.append((full, unique_path(os.path.join(target_dir, entry))))
    return moves


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="tidy_folder",
        formatter_class=argparse.RawTextHelpFormatter,
        description=AR + "\n" + EN,
    )
    ap.add_argument("folder", help="المجلد / the folder to tidy")
    ap.add_argument("--by", choices=["type", "date", "both"], default="type", help="الترتيب / sort by")
    ap.add_argument("--apply", action="store_true", help="نفّذ الحركة / really move files")
    ap.add_argument("--undo", action="store_true", help="ارجع آخر عملية / undo the last run")
    ap.add_argument("--dest", default=None, help="مجلد الهدف / destination root")
    ap.add_argument("--recursive", action="store_true", help="جوّه المجلدات / include subfolders")
    ap.add_argument("--include-hidden", action="store_true", help="الملفات المخفية / include hidden")
    ap.add_argument("--log", default=None, help="ملف السجل / undo log path")
    args = ap.parse_args(argv)

    folder = os.path.abspath(os.path.expanduser(args.folder))
    if not os.path.isdir(folder):
        sys.stderr.write("tidy_folder: مش مجلد / not a folder: %s\n" % folder)
        return 1
    log_path = args.log or os.path.join(folder, ".tidy_undo.json")

    if args.undo:
        if not os.path.isfile(log_path):
            sys.stderr.write("tidy_folder: مفيش سجل رجوع / no undo log: %s\n" % log_path)
            return 1
        with open(log_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        restored = 0
        missing = 0
        for move in reversed(data.get("moves", [])):
            src = os.path.join(folder, move["src"])
            dst = os.path.join(folder, move["dst"])
            if not os.path.isfile(dst):
                missing += 1
                continue
            os.makedirs(os.path.dirname(src) or folder, exist_ok=True)
            os.replace(dst, unique_path(src))
            restored += 1
        for created in sorted(data.get("created_dirs", []), key=len, reverse=True):
            path = os.path.join(folder, created)
            try:
                os.rmdir(path)
            except OSError:
                pass
        os.remove(log_path)
        print("اترجّع %d ملف / restored %d files (%d كانوا مش موجودين / missing)"
              % (restored, restored, missing))
        return 0

    dest = os.path.abspath(os.path.expanduser(args.dest)) if args.dest else folder
    moves = plan(folder, dest, args.by, args.recursive, args.include_hidden)
    if not moves:
        print("مفيش ملفات تتحرك / nothing to move")
        return 0

    print("%s (%d ملف / files)" % ("الخطة / plan" if not args.apply else "بننقل / moving", len(moves)))
    for src, dst in moves:
        print("  %s -> %s" % (os.path.relpath(src, folder),
                              os.path.relpath(dst, folder if dest == folder else dest)))

    if not args.apply:
        print("\nدي تجربة بس. زوّد --apply عشان تتنفذ / dry run only, add --apply to move")
        return 0

    created_dirs = set()
    done = []
    for src, dst in moves:
        target_dir = os.path.dirname(dst)
        if not os.path.isdir(target_dir):
            probe = target_dir
            while os.path.abspath(probe) != folder and not os.path.isdir(probe):
                created_dirs.add(os.path.relpath(probe, folder))
                parent = os.path.dirname(probe)
                if parent == probe:
                    break
                probe = parent
            os.makedirs(target_dir, exist_ok=True)
        final = unique_path(dst)
        os.replace(src, final)
        done.append({"src": os.path.relpath(src, folder), "dst": os.path.relpath(final, folder)})
    with open(log_path, "w", encoding="utf-8") as fh:
        json.dump({"when": datetime.datetime.now().isoformat(timespec="seconds"),
                   "folder": folder,
                   "moves": done,
                   "created_dirs": sorted(created_dirs)}, fh, ensure_ascii=False, indent=2)
    print("اتنقل %d ملف / moved %d files" % (len(done), len(done)))
    print("للرجوع: %s --undo / to undo: tidy_folder %s --undo" % (log_path, folder))
    return 0


if __name__ == "__main__":
    sys.exit(main())
