#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""text_stats - إحصائيات نص عربي/إنجليزي / word and reading statistics."""

import argparse
import json
import re
import sys
import unicodedata

AR = """text_stats - إحصائيات النص

كلمات، حروف، سطور، كلمات مختلفة، أكتر الكلمات تكرارًا، ووقت القراءة.
بيتعامل مع العربي صح: بيشيل التشكيل والتطويل قبل العد.

الاستخدام:
  text_stats notes.txt
  text_stats article.md --top 15
  cat letter.txt | text_stats
  text_stats a.txt b.txt --json

خيارات:
  --top N            عدد الكلمات المتكررة (افتراضي 10)
  --min-length N     أقل طول للكلمة تدخل العد (افتراضي 2)
  --ignore-stopwords شيل كلمات الوقف (عربي وإنجليزي)
  --json             خروج JSON
  --encoding ENC     ترميز الملفات (افتراضي utf-8)

أكواد الخروج:
  0 تمام  ·  1 مشكلة في ملف  ·  2 استخدام غلط
"""

EN = """text_stats - text statistics

Words, characters, lines, unique words, top words and reading time.
Arabic aware: diacritics and tatweel are stripped before counting.

Usage:
  text_stats notes.txt
  text_stats article.md --top 15
  cat letter.txt | text_stats
  text_stats a.txt b.txt --json

Exit codes: 0 ok, 1 unreadable file, 2 bad usage
"""

ARABIC_DIACRITICS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)

STOPWORDS = set("""
a an the and or but if then than that this these those of in on at to for from by with
as is are was were be been being it its it's i you he she we they them his her their our
not no do does did so such about into over after before more most other some any
في من على إلى عن مع هذا هذه ذلك تلك التي الذي الذين كان كانت يكون تكون هو هي هم أنا
ان لا ما هل ثم قد كل بعض غير بين عند لكن أو او و يا أن إن اذا إذا كما منذ حتى
""".split())


def clean(text):
    text = unicodedata.normalize("NFC", text)
    return ARABIC_DIACRITICS.sub("", text)


def words_of(text):
    return [w.lower() for w in WORD_RE.findall(clean(text))]


def read_text(path, encoding):
    if path == "-":
        return sys.stdin.read(), "<stdin>"
    with open(path, "rb") as fh:
        raw = fh.read()
    for enc in (encoding, "utf-8-sig", "utf-8", "cp1256", "latin-1"):
        if not enc:
            continue
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        if looks_binary(text):
            raise ValueError("مش ملف نص / not a text file")
        return text, path
    text = raw.decode("latin-1", "replace")
    if looks_binary(text):
        raise ValueError("مش ملف نص / not a text file")
    return text, path


def looks_binary(text):
    """True when a big share of the characters are control bytes, not text."""
    if not text:
        return False
    sample = text[:200000]
    odd = 0
    for ch in sample:
        code = ord(ch)
        if code == 0xfffd or (code < 32 and ch not in "\t\n\r\f\v") or 0x7f <= code <= 0x9f:
            odd += 1
    return odd / len(sample) > 0.05


def stats_for(text, top, min_length, skip_stop):
    words = [w for w in words_of(text) if len(w) >= min_length]
    if skip_stop:
        words = [w for w in words if w not in STOPWORDS]
    counts = {}
    for word in words:
        counts[word] = counts.get(word, 0) + 1
    top_words = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:top]
    arabic_words = sum(1 for w in words if any("\u0600" <= ch <= "\u06ff" for ch in w))
    rate = 180 if words and arabic_words / len(words) > 0.5 else 200
    minutes = len(words) / rate if rate else 0
    return {
        "characters": len(text),
        "characters_no_spaces": len(re.sub(r"\s", "", text)),
        "lines": text.count("\n") + (1 if text and not text.endswith("\n") else 0),
        "words": len(words),
        "unique_words": len(counts),
        "arabic_words": arabic_words,
        "reading_minutes": round(minutes, 1),
        "reading_rate": rate,
        "top": top_words,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="text_stats",
        formatter_class=argparse.RawTextHelpFormatter,
        description=AR + "\n" + EN,
    )
    ap.add_argument("files", nargs="*", help="ملفات (أو stdin) / files or stdin")
    ap.add_argument("--top", type=int, default=10, help="عدد الكلمات / top words")
    ap.add_argument("--min-length", type=int, default=2, help="أقل طول للكلمة / min word length")
    ap.add_argument("--ignore-stopwords", action="store_true", help="شيل كلمات الوقف / drop stopwords")
    ap.add_argument("--json", action="store_true", help="خروج JSON / JSON output")
    ap.add_argument("--encoding", default="utf-8", help="الترميز / encoding")
    args = ap.parse_args(argv)

    paths = args.files or ["-"]
    results = []
    for path in paths:
        try:
            text, label = read_text(path, args.encoding)
        except OSError as exc:
            sys.stderr.write("text_stats: مقدرتش أقرا / cannot read %s: %s\n" % (path, exc))
            return 1
        except ValueError as exc:
            sys.stderr.write("text_stats: %s: %s\n" % (path, exc))
            return 1
        results.append((label, stats_for(text, args.top, args.min_length, args.ignore_stopwords)))

    if args.json:
        payload = {label: data for label, data in results}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    for label, data in results:
        if len(results) > 1:
            print("=== %s" % label)
        print("كلمات / words:        %d" % data["words"])
        print("حروف / characters:    %d (من غير مسافات / no spaces: %d)"
              % (data["characters"], data["characters_no_spaces"]))
        print("سطور / lines:         %d" % data["lines"])
        print("كلمات مختلفة / unique: %d" % data["unique_words"])
        print("عربي / arabic words:  %d" % data["arabic_words"])
        print("وقت القراءة / reading: ~%.1f دقيقة / min (%d كلمة/دقيقة)"
              % (data["reading_minutes"], data["reading_rate"]))
        if data["top"]:
            print("أكتر الكلمات / top words:")
            for word, count in data["top"]:
                print("   %-20s %d" % (word[:20], count))
        if len(results) > 1:
            print()

    if len(results) > 1:
        total_words = sum(d["words"] for _l, d in results)
        total_chars = sum(d["characters"] for _l, d in results)
        total_minutes = sum(d["reading_minutes"] for _l, d in results)
        print("المجموع / total: %d كلمة · %d حرف · ~%.1f دقيقة"
              % (total_words, total_chars, total_minutes))
    return 0


if __name__ == "__main__":
    sys.exit(main())
