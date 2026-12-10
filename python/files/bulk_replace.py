#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bulk_replace - بحث واستبدال بالـ regex في مجلد / regex search and replace."""

import argparse
import datetime
import fnmatch
import json
import os
import re
import shutil
import sys

AR = """bulk_replace - استبدال نصي جماعي

بيدور بـ regex في كل ملفات مجلد ويستبدل. الملفات الثنائية بتتخطى،
والملفات الكبيرة بتتخطى (تقدر تظبط الحد).

مهم: من غير --apply هو بس بيوريك هيعمل إيه. ومع --apply بياخد نسخة
من كل ملف قبل ما يلمسه، فتقدر ترجع بـ --undo.

الاستخدام:
  bulk_replace ~/notes --pattern 'TODO' --replacement 'DONE'
  bulk_replace ~/notes --pattern '\\b2025\\b' --replacement '2026' --glob '*.md' --apply
  bulk_replace ~/notes --undo

خيارات:
  --pattern REGEX      اللي بتدور عليه
  --replacement TEXT   الجديد (افتراضي: فاضي = امسح)
  --glob PATTERN       ملفات معينة (يتكرر، افتراضي كل الملفات)
  --apply              نفّذ
  --undo               رجّع آخر عملية
  --ignore-case        من غير حساسية لحالة الحروف
  --max-size BYTES     أكبر ملف يتلمس (افتراضي 5 ميجا)
  --encoding ENC       ترميز الملفات (افتراضي utf-8)
  --log DIR            مجلد نسخ الرجوع

أكواد الخروج:
  0 تمام  ·  1 مشكلة  ·  2 استخدام غلط
"""

EN = """bulk_replace - regex search and replace across a folder

Searches every text file in a folder and replaces matches. Binary files are
skipped, oversized files are skipped.

Nothing is written without --apply. With --apply every file is copied to an
undo folder first, so --undo puts everything back.

Usage:
  bulk_replace ~/notes --pattern 'TODO' --replacement 'DONE'
  bulk_replace ~/notes --pattern '\\b2025\\b' --replacement '2026' --glob '*.md' --apply
  bulk_replace ~/notes --undo

Exit codes: 0 ok, 1 problem, 2 bad usage
"""

DEFAULT_LOG = ".bulk_replace_undo"


def is_binary(data):
    return b"\x00" in data[:8192]


def matches_globs(rel, globs):
    if not globs:
        return True
    return any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(os.path.basename(rel), g) for g in globs)


def iter_files(folder, globs, log_dir, max_size, encoding):
    skipped = {"binary": 0, "big": 0, "encoding": 0}
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if os.path.join(root, d) != log_dir)
        for name in sorted(files):
            full = os.path.join(root, name)
            rel = os.path.relpath(full, folder)
            if not matches_globs(rel, globs):
                continue
            try:
                size = os.path.getsize(full)
            except OSError:
                continue
            if size > max_size:
                skipped["big"] += 1
                continue
            try:
                with open(full, "rb") as fh:
                    data = fh.read()
            except OSError:
                continue
            if is_binary(data):
                skipped["binary"] += 1
                continue
            try:
                text = data.decode(encoding)
            except UnicodeDecodeError:
                skipped["encoding"] += 1
                continue
            yield full, rel, text
    sys.stderr.write("اتخطى / skipped: ثنائي %d · كبير %d · ترميز %d\n"
                     % (skipped["binary"], skipped["big"], skipped["encoding"]))


def latest_log(log_dir):
    if not os.path.isdir(log_dir):
        return None
    runs = [os.path.join(log_dir, d) for d in os.listdir(log_dir)
            if os.path.isdir(os.path.join(log_dir, d))]
    if not runs:
        return None
    runs.sort(key=lambda p: os.path.getmtime(p))
    return runs[-1]


def write_manifest(manifest, path):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def undo_runs(log_dir):
    """Newest first, only runs that actually wrote a manifest."""
    if not os.path.isdir(log_dir):
        return []
    runs = [os.path.join(log_dir, d) for d in os.listdir(log_dir)
            if os.path.isdir(os.path.join(log_dir, d))]
    runs.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return [r for r in runs if os.path.isfile(os.path.join(r, "manifest.json"))]


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="bulk_replace",
        formatter_class=argparse.RawTextHelpFormatter,
        description=AR + "\n" + EN,
    )
    ap.add_argument("folder", help="المجلد / folder")
    ap.add_argument("--pattern", default=None, help="regex البحث / search regex")
    ap.add_argument("--replacement", default="", help="البديل / replacement text")
    ap.add_argument("--glob", action="append", default=[], help="نمط الملفات / file glob")
    ap.add_argument("--apply", action="store_true", help="نفّذ / apply changes")
    ap.add_argument("--undo", action="store_true", help="ارجع آخر عملية / undo last run")
    ap.add_argument("--ignore-case", action="store_true", help="من غير حساسية / ignore case")
    ap.add_argument("--max-size", type=int, default=5 * 1024 * 1024, help="أكبر ملف / max file size")
    ap.add_argument("--encoding", default="utf-8", help="ترميز الملفات / file encoding")
    ap.add_argument("--log", default=None, help="مجلد السجل / undo folder")
    args = ap.parse_args(argv)

    folder = os.path.abspath(os.path.expanduser(args.folder))
    if not os.path.isdir(folder):
        sys.stderr.write("bulk_replace: مش مجلد / not a folder: %s\n" % folder)
        return 1
    log_dir = os.path.abspath(os.path.expanduser(args.log)) if args.log else \
        os.path.join(folder, DEFAULT_LOG)

    if args.undo:
        runs = undo_runs(log_dir)
        if not runs:
            sys.stderr.write("bulk_replace: مفيش سجل رجوع / no undo log in %s\n" % log_dir)
            return 1
        run_dir = runs[0]
        manifest_path = os.path.join(run_dir, "manifest.json")
        try:
            with open(manifest_path, "r", encoding="utf-8") as fh:
                manifest = json.load(fh)
        except (OSError, ValueError) as exc:
            sys.stderr.write("bulk_replace: سجل الرجوع تالف / undo log unreadable: %s\n" % exc)
            return 1
        restored = 0
        failed = []
        for entry in manifest.get("files", []):
            backup = os.path.join(run_dir, "files", entry["rel"])
            target = os.path.join(folder, entry["rel"])
            if not os.path.isfile(backup):
                failed.append((entry["rel"], "النسخة الاحتياطية مش موجودة / backup missing"))
                continue
            try:
                os.makedirs(os.path.dirname(target) or folder, exist_ok=True)
                shutil.copy2(backup, target)
            except OSError as exc:
                failed.append((entry["rel"], exc.strerror or str(exc)))
                continue
            restored += 1
        if failed:
            for rel, why in failed:
                sys.stderr.write("bulk_replace: مقدرتش أرجّع %s / could not restore: %s\n" % (rel, why))
            sys.stderr.write("bulk_replace: اتارجع %d من %d · السجل سايب زي ما هو / restored %d of %d, log kept\n"
                             % (restored, restored + len(failed), restored, restored + len(failed)))
            return 1
        shutil.rmtree(run_dir)
        print("اترجّع %d ملف / restored %d files" % (restored, restored))
        return 0

    if not args.pattern:
        sys.stderr.write("bulk_replace: لازم --pattern / --pattern is required\n")
        return 2
    flags = re.MULTILINE | (re.IGNORECASE if args.ignore_case else 0)
    try:
        regex = re.compile(args.pattern, flags)
    except re.error as exc:
        sys.stderr.write("bulk_replace: regex غلط / bad regex: %s\n" % exc)
        return 2

    changes = []
    total_matches = 0
    for full, rel, text in iter_files(folder, args.glob, log_dir, args.max_size, args.encoding):
        hits = list(regex.finditer(text))
        if not hits:
            continue
        total_matches += len(hits)
        preview = []
        for hit in hits[:3]:
            line_no = text.count("\n", 0, hit.start()) + 1
            line = text.splitlines()[line_no - 1] if text.splitlines() else ""
            preview.append((line_no, line.strip()[:70]))
        changes.append({"full": full, "rel": rel, "text": text, "count": len(hits),
                        "preview": preview})

    if not changes:
        print("مفيش مطابقات / no matches")
        return 0

    for change in changes:
        print("%s: %d مطابقة / matches" % (change["rel"], change["count"]))
        for line_no, line in change["preview"]:
            print("   %d: %s" % (line_no, line))
    print("\n%d ملف · %d مطابقة / %d files, %d matches"
          % (len(changes), total_matches, len(changes), total_matches))

    if not args.apply:
        print("دي تجربة بس. زوّد --apply عشان تتنفذ / dry run only, add --apply")
        return 0

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = os.path.join(log_dir, stamp)
    backup_root = os.path.join(run_dir, "files")
    manifest_path = os.path.join(run_dir, "manifest.json")
    manifest = {"when": stamp, "folder": folder, "pattern": args.pattern,
                "replacement": args.replacement, "files": []}
    os.makedirs(run_dir, exist_ok=True)
    # The undo log is written before the first file changes and again after each
    # one, so an interrupted or half-failed run still leaves an exact way back.
    write_manifest(manifest, manifest_path)
    written = 0
    skipped = []
    for change in changes:
        backup = os.path.join(backup_root, change["rel"])
        new_text = regex.sub(args.replacement, change["text"])
        try:
            os.makedirs(os.path.dirname(backup), exist_ok=True)
            shutil.copy2(change["full"], backup)
            with open(change["full"], "w", encoding=args.encoding, newline="") as fh:
                fh.write(new_text)
        except OSError as exc:
            skipped.append((change["rel"], exc.strerror or str(exc)))
            continue
        manifest["files"].append({"rel": change["rel"], "matches": change["count"]})
        write_manifest(manifest, manifest_path)
        written += 1
    if written:
        print("اتعدل %d ملف / changed %d files · الرجوع: bulk_replace %s --undo"
              % (written, written, folder))
    if skipped:
        for rel, why in skipped:
            sys.stderr.write("bulk_replace: مقدرتش أكتب %s / cannot write: %s\n" % (rel, why))
        sys.stderr.write("bulk_replace: اتخطى %d ملف · الملفات دي زي ما هي / skipped %d files, left untouched\n"
                         % (len(skipped), len(skipped)))
        return 1
    if not written:
        shutil.rmtree(run_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
