#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hash_check - بصمات ملفات للتحقق بعدين / checksums for a folder, then verify."""

import argparse
import fnmatch
import hashlib
import json
import os
import sys

AR = """hash_check - تحقق من الملفات بالبصمة

بيكتب ملف بصمات لكل ملفات مجلد، وبعدين تقدر تتأكد بعدين إن مفيش حاجة
اتغيرت ولا اتمسحت ولا اتضافت. الملف اللي بيتكتب متوافق مع sha256sum -c كمان.

الاستخدام:
  hash_check ~/Download --write            # اكتب البصمات
  hash_check ~/Download --verify           # اتأكد بعدين
  hash_check ~/Download --verify --algo md5

خيارات:
  --write / --verify      اكتب ولا اتأكد
  --file PATH             ملف البصمات (افتراضي .checksums.sha256 جوّه المجلد)
  --algo sha256|sha1|md5  نوع البصمة (افتراضي sha256)
  --exclude GLOB          استثني نمط (يتكرر)
  --json                  خروج JSON

أكواد الخروج:
  0 تمام (أو كله سليم)  ·  1 فيه فرق أو مشكلة  ·  2 استخدام غلط
"""

EN = """hash_check - checksum a folder now, verify it later

Writes a checksums file for every file in a folder, then later reports what
changed, what went missing and what is new. The file stays compatible with
`sha256sum -c` when you use the default algorithm.

Usage:
  hash_check ~/Download --write
  hash_check ~/Download --verify
  hash_check ~/Download --verify --algo md5

Exit codes: 0 clean (or written), 1 differences or a problem, 2 bad usage
"""

ALGOS = {"sha256": hashlib.sha256, "sha1": hashlib.sha1, "md5": hashlib.md5}
DEFAULT_NAME = {name: ".checksums.%s" % name for name in ALGOS}


def digest(path, algo, chunk=1 << 20):
    hasher = ALGOS[algo]()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            hasher.update(block)
    return hasher.hexdigest()


def excluded(rel, patterns):
    return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(os.path.basename(rel), p)
               for p in patterns)


def walk(folder, patterns, skip):
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d != ".git")
        for name in sorted(files):
            full = os.path.join(root, name)
            if os.path.abspath(full) == os.path.abspath(skip):
                continue
            rel = os.path.relpath(full, folder)
            if excluded(rel, patterns):
                continue
            if os.path.isfile(full):
                yield full, rel


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="hash_check",
        formatter_class=argparse.RawTextHelpFormatter,
        description=AR + "\n" + EN,
    )
    ap.add_argument("folder", help="المجلد / folder")
    ap.add_argument("--write", action="store_true", help="اكتب البصمات / write checksums")
    ap.add_argument("--verify", action="store_true", help="اتأكد / verify checksums")
    ap.add_argument("--file", default=None, help="ملف البصمات / checksum file")
    ap.add_argument("--algo", choices=sorted(ALGOS), default="sha256", help="نوع البصمة / algorithm")
    ap.add_argument("--exclude", action="append", default=[], help="استثناء / exclude glob")
    ap.add_argument("--json", action="store_true", help="خروج JSON / JSON output")
    args = ap.parse_args(argv)

    if args.write == args.verify:
        sys.stderr.write("hash_check: اختار --write أو --verify / choose --write or --verify\n")
        return 2
    folder = os.path.abspath(os.path.expanduser(args.folder))
    if not os.path.isdir(folder):
        sys.stderr.write("hash_check: مش مجلد / not a folder: %s\n" % folder)
        return 1
    check_file = args.file or os.path.join(folder, DEFAULT_NAME[args.algo])

    if args.write:
        lines = []
        for full, rel in walk(folder, args.exclude, check_file):
            try:
                lines.append("%s  %s" % (digest(full, args.algo), rel.replace(os.sep, "/")))
            except OSError as exc:
                sys.stderr.write("hash_check: مقدرتش أقرا / cannot read %s: %s\n" % (full, exc))
                return 1
        with open(check_file, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        print("كتبت %d بصمة في %s / wrote %d checksums to %s"
              % (len(lines), check_file, len(lines), check_file))
        return 0

    if not os.path.isfile(check_file):
        sys.stderr.write("hash_check: مفيش ملف بصمات / no checksum file: %s\n" % check_file)
        return 1
    expected = {}
    with open(check_file, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            parts = line.split(None, 1)
            if len(parts) != 2:
                continue
            expected[parts[1].strip().lstrip("*")] = parts[0].strip()

    changed, missing, ok = [], [], 0
    for rel, want in expected.items():
        full = os.path.join(folder, rel)
        if not os.path.isfile(full):
            missing.append(rel)
            continue
        try:
            if digest(full, args.algo) == want:
                ok += 1
            else:
                changed.append(rel)
        except OSError:
            missing.append(rel)
    extra = [rel for _full, rel in walk(folder, args.exclude, check_file)
             if rel.replace(os.sep, "/") not in expected]

    clean = not changed and not missing and not extra
    if args.json:
        print(json.dumps({"ok": ok, "changed": changed, "missing": missing,
                          "extra": extra, "clean": clean}, ensure_ascii=False, indent=2))
        return 0 if clean else 1

    print("سليم %d · اتغير %d · ناقص %d · جديد %d"
          % (ok, len(changed), len(missing), len(extra)))
    for label, items in (("اتغير / changed", changed), ("ناقص / missing", missing),
                         ("جديد / extra", extra)):
        if items:
            print("%s:" % label)
            for item in items:
                print("   %s" % item)
    if clean:
        print("كله زي ما هو / everything matches")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
