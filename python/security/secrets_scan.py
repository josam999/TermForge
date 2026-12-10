#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""secrets_scan - دور على مفاتيح وأسرار اتسربت / scan a folder for leaked secrets."""

import argparse
import fnmatch
import json
import math
import os
import re
import sys

AR = """secrets_scan - دور على أسرار اتسربت في ملفاتك

بيدور على مفاتيح خاصة، توكنات (GitHub، AWS، Slack، OpenAI، Stripe،
Google)، كلمات سر مكتوبة في الكود، ونصوص عالية العشوائية.

بيتخطى مجلد .git والملفات الثنائية، وبيمسك الملف والسطر بالظبط،
وبيخفي معظم السر في التقرير عشان ميتنشرش تاني.

الاستخدام:
  secrets_scan ~/projects
  secrets_scan . --json
  secrets_scan . --no-entropy

خيارات:
  --no-entropy        وقّف فحص العشوائية
  --min-entropy N     أقل عشوائية (افتراضي 4.0)
  --exclude GLOB      استثني نمط (يتكرر)
  --max-size BYTES    أكبر ملف يتفحص (افتراضي 2 ميجا)
  --json              خروج JSON
  --quiet             الأسماء بس من غير القيم

أكواد الخروج:
  0 مفيش أسرار  ·  1 لقى أسرار  ·  2 استخدام غلط
"""

EN = """secrets_scan - look for leaked secrets in a folder

Finds private key blocks, tokens (GitHub, AWS, Slack, OpenAI, Stripe, Google),
passwords written into code, and high-entropy strings.

Skips .git and binary files, reports file:line and the pattern, and masks
most of the secret so the report itself does not leak it.

Usage:
  secrets_scan ~/projects
  secrets_scan . --json
  secrets_scan . --no-entropy

Exit codes: 0 nothing found, 1 something found, 2 bad usage
"""

PATTERNS = [
    ("private_key", re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b")),
    ("github_pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("aws_secret", re.compile(r"(?i)aws_?secret_?access_?key\s*[:=]\s*['\"]?([A-Za-z0-9/+=]{40})")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("stripe_key", re.compile(r"\b(?:sk|rk)_live_[A-Za-z0-9]{16,}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
    ("password_assignment",
     re.compile(r"(?i)\b(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key)\b"
                r"\s*[:=]\s*['\"]?([^\s'\"#,;)]{6,})")),
]

CANDIDATE = re.compile(r"[A-Za-z0-9+/=_-]{24,}")


def shannon(text):
    if not text:
        return 0.0
    counts = {}
    for char in text:
        counts[char] = counts.get(char, 0) + 1
    total = float(len(text))
    return -sum((count / total) * math.log(count / total, 2) for count in counts.values())


def mixed(text):
    has_lower = any(c.islower() for c in text)
    has_upper = any(c.isupper() for c in text)
    has_digit = any(c.isdigit() for c in text)
    return has_lower + has_upper + has_digit >= 2


def mask(value):
    value = value.strip()
    if len(value) <= 6:
        return "*" * len(value)
    return value[:4] + "…" + value[-2:]


def skipped(rel, patterns):
    return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(os.path.basename(rel), p)
               for p in patterns)


def scan_file(path, rel, args):
    findings = []
    try:
        size = os.path.getsize(path)
        if size > args.max_size:
            return findings, True
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        return findings, True
    if b"\x00" in raw[:8192]:
        return findings, True
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = raw.decode("latin-1")
        except UnicodeDecodeError:
            return findings, True
    for number, line in enumerate(text.splitlines(), 1):
        for name, pattern in PATTERNS:
            for match in pattern.finditer(line):
                value = match.group(1) if match.groups() else match.group(0)
                findings.append({"file": rel, "line": number, "pattern": name,
                                 "match": mask(value)})
        if not args.no_entropy:
            for match in CANDIDATE.finditer(line):
                token = match.group(0)
                if not mixed(token):
                    continue
                score = shannon(token)
                if score >= args.min_entropy and not token.isdigit():
                    findings.append({"file": rel, "line": number, "pattern": "high_entropy",
                                     "match": mask(token)})
    return findings, False


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="secrets_scan",
        formatter_class=argparse.RawTextHelpFormatter,
        description=AR + "\n" + EN,
    )
    ap.add_argument("paths", nargs="+", help="مجلدات أو ملفات / folders or files")
    ap.add_argument("--no-entropy", action="store_true", help="وقّف فحص العشوائية / skip entropy")
    ap.add_argument("--min-entropy", type=float, default=4.0, help="أقل عشوائية / min entropy")
    ap.add_argument("--exclude", action="append", default=[], help="استثناء / exclude glob")
    ap.add_argument("--max-size", type=int, default=2 * 1024 * 1024, help="أكبر ملف / max file size")
    ap.add_argument("--json", action="store_true", help="خروج JSON / JSON output")
    ap.add_argument("--quiet", action="store_true", help="الأسماء بس / names only")
    args = ap.parse_args(argv)

    for path in args.paths:
        if not os.path.exists(path):
            sys.stderr.write("secrets_scan: مش موجود / not found: %s\n" % path)
            return 2

    findings = []
    scanned = 0
    skipped_files = 0
    for root_path in args.paths:
        if os.path.isfile(root_path):
            candidates = [(root_path, os.path.basename(root_path))]
        else:
            candidates = []
            for root, dirs, files in os.walk(root_path):
                dirs[:] = sorted(d for d in dirs if d not in (".git", "node_modules", "__pycache__", ".venv", "venv"))
                for name in sorted(files):
                    full = os.path.join(root, name)
                    candidates.append((full, os.path.relpath(full, root_path)))
        for full, rel in candidates:
            if skipped(rel, args.exclude):
                continue
            found, was_skipped = scan_file(full, rel, args)
            if was_skipped:
                skipped_files += 1
                continue
            scanned += 1
            findings.extend(found)

    if args.json:
        print(json.dumps({"scanned": scanned, "skipped": skipped_files,
                          "findings": findings}, ensure_ascii=False, indent=2))
        return 1 if findings else 0

    if not findings:
        print("مفيش أسرار ظاهرة / no obvious secrets in %d ملف / files" % scanned)
        return 0

    print("لقيت %d حاجة / found %d findings في %d ملف / in %d files"
          % (len(findings), len(findings), scanned, scanned))
    print("")
    for item in findings:
        if args.quiet:
            print("%s:%d  %s" % (item["file"], item["line"], item["pattern"]))
        else:
            print("%s:%d  %-20s %s" % (item["file"], item["line"], item["pattern"], item["match"]))
    print("")
    print("غيّر المفاتيح دي فورًا لو حقيقية / rotate these if they are real")
    return 1


if __name__ == "__main__":
    sys.exit(main())
