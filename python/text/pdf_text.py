#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pdf_text - استخراج نص من PDF بـ zlib / pull text out of a PDF, honestly."""

import argparse
import base64
import json
import os
import re
import sys
import zlib

AR = """pdf_text - نص من ملف PDF

بيفك ضغط محتوى الصفحات (Flate و ASCII85 و ASCIIHex و LZW) وبيقرا أوامر النص بنفسه.
بيقرا جداول ToUnicode لما تكون موجودة، عشان الحروف تطلع صح مش رموز.

بصراحة: مش كل PDF هينفع. الصفحات الممسوحة (صور) ملهاش نص أصلًا،
وبعض الخطوط بترميز غريب مش هتتقرا. الأداة بتقولك صفحة صفحة
اللي قدرت تقراها واللي لأ، ومش بتطبع كلام ملهوش معنى.

الاستخدام:
  pdf_text book.pdf
  pdf_text book.pdf --pages 1-5
  pdf_text book.pdf --summary
  pdf_text book.pdf --out book.txt

خيارات:
  --pages RANGE    صفحات معينة (مثال: 1-5 أو 3)
  --out FILE       اكتب في ملف بدل الشاشة
  --summary        ملخص بس من غير نص
  --json           ملخص JSON

أكواد الخروج:
  0 كل الصفحات اتقرت  ·  3 فيه صفحات مقدرتش تتقرا  ·  4 مفيش نص خالص
  1 مشكلة في الملف  ·  2 استخدام غلط
"""

EN = """pdf_text - text from a PDF

Decompresses page content (Flate, ASCII85, ASCIIHex and LZW filters) and reads
the text operators itself. Uses ToUnicode maps when the file has them, so
letters come out as letters.

Honestly: not every PDF will work. Scanned pages have no text layer, and some
fonts use encodings this cannot map. The tool tells you page by page what it
read and what it could not, and never prints garbage as if it were text.

Usage:
  pdf_text book.pdf
  pdf_text book.pdf --pages 1-5
  pdf_text book.pdf --summary
  pdf_text book.pdf --out book.txt

Exit codes: 0 every page read, 3 some pages unreadable, 4 no text at all,
1 file problem, 2 bad usage
"""

OBJ_RE = re.compile(rb"(\d+)\s+(\d+)\s+obj\b")
TF_RE = re.compile(rb"/([A-Za-z0-9_.+-]+)\s+[-+]?[\d.]+\s+Tf")
FONT_NAME_RE = re.compile(r"/([A-Za-z0-9_.+-]+)\s+(\d+)\s+(\d+)\s+R")


class PDF(object):
    def __init__(self, data):
        self.data = data
        self.objects = {}
        self._parse()
        self._expand_object_streams()

    def _parse(self):
        data = self.data
        for match in OBJ_RE.finditer(data):
            number = int(match.group(1))
            start = match.end()
            end = data.find(b"endobj", start)
            if end == -1:
                end = len(data)
            body = data[start:end]
            dict_text, stream = split_dict_stream(body)
            self.objects[number] = {"dict": dict_text, "stream": stream}

    def _expand_object_streams(self):
        additions = {}
        for number, obj in list(self.objects.items()):
            text = obj["dict"]
            if "/ObjStm" not in text:
                continue
            payload = decode_stream(text, obj["stream"])
            if payload is None:
                continue
            count_match = re.search(r"/N\s+(\d+)", text)
            first_match = re.search(r"/First\s+(\d+)", text)
            if not count_match or not first_match:
                continue
            count = int(count_match.group(1))
            first = int(first_match.group(1))
            header = payload[:first].split()
            pairs = []
            for index in range(0, min(len(header), 2 * count), 2):
                try:
                    pairs.append((int(header[index]), int(header[index + 1])))
                except (ValueError, IndexError):
                    break
            for index, (inner_number, offset) in enumerate(pairs):
                stop = pairs[index + 1][1] if index + 1 < len(pairs) else len(payload) - first
                body = payload[first + offset: first + stop]
                additions.setdefault(inner_number, {"dict": body.decode("latin-1"), "stream": None})
        for number, obj in additions.items():
            self.objects.setdefault(number, obj)

    def text_of(self, number):
        obj = self.objects.get(number)
        return obj["dict"] if obj else ""

    def stream_of(self, number):
        obj = self.objects.get(number)
        if not obj:
            return None
        return decode_stream(obj["dict"], obj["stream"])

    def pages(self):
        catalog = None
        for number, obj in self.objects.items():
            if "/Type" in obj["dict"] and "/Catalog" in obj["dict"]:
                catalog = obj["dict"]
                break
        ordered = []
        if catalog:
            root = re.search(r"/Pages\s+(\d+)\s+0\s+R", catalog)
            if root:
                self._walk(int(root.group(1)), ordered, set())
        if not ordered:
            for number, obj in sorted(self.objects.items()):
                if "/Type" in obj["dict"] and "/Page" in obj["dict"] and "/Pages" not in obj["dict"]:
                    ordered.append(number)
        return ordered

    def _walk(self, number, out, seen):
        if number in seen or len(seen) > 5000:
            return
        seen.add(number)
        text = self.text_of(number)
        if not text:
            return
        if "/Type" in text and "/Pages" in text:
            kids = re.search(r"/Kids\s*\[(.*?)\]", text, re.S)
            if not kids:
                return
            for match in re.finditer(r"(\d+)\s+0\s+R", kids.group(1)):
                self._walk(int(match.group(1)), out, seen)
        elif "/Type" in text and "/Page" in text:
            out.append(number)

    def page_content(self, number):
        text = self.text_of(number)
        streams = []
        single = re.search(r"/Contents\s+(\d+)\s+0\s+R", text)
        many = re.search(r"/Contents\s*\[(.*?)\]", text, re.S)
        if single:
            data = self.stream_of(int(single.group(1)))
            if data is not None:
                streams.append(data)
        elif many:
            for match in re.finditer(r"(\d+)\s+0\s+R", many.group(1)):
                data = self.stream_of(int(match.group(1)))
                if data is not None:
                    streams.append(data)
        return b"\n".join(streams) if streams else None

    def sub_dict(self, text, key):
        """Return the dict text after /key, resolving an indirect reference."""
        direct = re.search(r"/%s\s+(\d+)\s+0\s+R" % key, text)
        if direct:
            return self.text_of(int(direct.group(1)))
        start = re.search(r"/%s\s*<<" % key, text)
        if not start:
            return ""
        index = start.end() - 2
        depth = 0
        while index < len(text) - 1:
            pair = text[index:index + 2]
            if pair == "<<":
                depth += 1
                index += 2
                continue
            if pair == ">>":
                depth -= 1
                index += 2
                if depth == 0:
                    break
                continue
            index += 1
        return text[start.end() - 2:index]

    def page_resources(self, number):
        text = self.text_of(number)
        hops = 0
        while text and hops < 20:
            if "/Resources" in text:
                return self.sub_dict(text, "Resources")
            parent = re.search(r"/Parent\s+(\d+)\s+0\s+R", text)
            if not parent:
                break
            text = self.text_of(int(parent.group(1)))
            hops += 1
        return ""

    def page_fonts(self, number):
        fonts = {}
        block = self.sub_dict(self.page_resources(number), "Font")
        if not block:
            return fonts
        for match in FONT_NAME_RE.finditer(block):
            fonts[match.group(1)] = self._font_map(int(match.group(2)))
        return fonts

    def _font_map(self, font_number):
        text = self.text_of(font_number)
        two_byte = "/Type0" in text
        mapping = {}
        cmap_ref = re.search(r"/ToUnicode\s+(\d+)\s+0\s+R", text)
        if cmap_ref:
            payload = self.stream_of(int(cmap_ref.group(1)))
            if payload:
                mapping = parse_cmap(payload)
                if mapping and max(mapping) > 255:
                    two_byte = True
        return {"map": mapping, "two_byte": two_byte}


def split_dict_stream(body):
    start = body.find(b"<<")
    if start == -1:
        return "", None
    depth = 0
    index = start
    while index < len(body) - 1:
        pair = body[index:index + 2]
        if pair == b"<<":
            depth += 1
            index += 2
            continue
        if pair == b">>":
            depth -= 1
            index += 2
            if depth == 0:
                break
            continue
        index += 1
    dict_text = body[start:index].decode("latin-1")
    rest = body[index:]
    stream_at = rest.find(b"stream")
    if stream_at == -1:
        return dict_text, None
    position = stream_at + 6
    if rest[position:position + 2] == b"\r\n":
        position += 2
    elif rest[position:position + 1] in (b"\n", b"\r"):
        position += 1
    end = rest.find(b"endstream", position)
    if end == -1:
        end = len(rest)
    return dict_text, rest[position:end]


def stream_filters(dict_text):
    """The /Filter chain of a stream, in the order it must be undone."""
    many = re.search(r"/Filter\s*\[(.*?)\]", dict_text, re.S)
    if many:
        return re.findall(r"/([A-Za-z0-9]+)", many.group(1))
    single = re.search(r"/Filter\s*/([A-Za-z0-9]+)", dict_text)
    if single:
        return [single.group(1)]
    return []


def ascii85_decode(data):
    text = data.strip()
    if text.startswith(b"<~"):
        text = text[2:]
    end = text.find(b"~>")
    if end != -1:
        text = text[:end]
    text = b"".join(text.split())
    try:
        return base64.a85decode(text)
    except ValueError:
        return None


def asciihex_decode(data):
    text = data.strip()
    if text.endswith(b">"):
        text = text[:-1]
    text = b"".join(text.split())
    if len(text) % 2:
        text += b"0"
    try:
        return bytes.fromhex(text.decode("latin-1"))
    except ValueError:
        return None


def inflate(data):
    try:
        return zlib.decompress(data)
    except zlib.error:
        try:
            return zlib.decompressobj().decompress(data)
        except zlib.error:
            return None


# Filters that carry images or data we cannot read as text: say so instead of
# handing back the raw bytes as if they were page text.
OPAQUE_FILTERS = ("DCTDecode", "JPXDecode", "CCITTFaxDecode", "JBIG2Decode",
                  "RunLengthDecode", "Crypt")


def decode_stream(dict_text, stream):
    if stream is None:
        return None
    data = stream
    for name in stream_filters(dict_text):
        if name in ("ASCII85Decode", "A85"):
            data = ascii85_decode(data)
        elif name in ("ASCIIHexDecode", "AHx"):
            data = asciihex_decode(data)
        elif name in ("FlateDecode", "Fl"):
            data = inflate(data)
        elif name in ("LZWDecode", "LZW"):
            data = lzw_decode(data)
        elif name in OPAQUE_FILTERS:
            return None
        else:
            return None
        if data is None:
            return None
    return data


def lzw_decode(data):
    """Plain PDF LZW (EarlyChange=1, the default)."""
    out = bytearray()
    table = [bytes([i]) for i in range(256)] + [b"", b""]
    width = 9
    bits = 0
    buffer = 0
    prev = None
    for byte in data:
        buffer = (buffer << 8) | byte
        bits += 8
        while bits >= width:
            code = (buffer >> (bits - width)) & ((1 << width) - 1)
            bits -= width
            if code == 256:
                table = table[:258]
                width = 9
                prev = None
                continue
            if code == 257:
                return bytes(out)
            if code < len(table):
                entry = table[code]
            elif prev is not None:
                entry = prev + prev[:1]
            else:
                return None
            out += entry
            if prev is not None:
                table.append(prev + entry[:1])
            prev = entry
            size = len(table) + 2
            if size >= (1 << width) and width < 12:
                width += 1
    return bytes(out)


def hex_to_text(hex_text):
    hex_text = hex_text.strip()
    if len(hex_text) % 2:
        hex_text += "0"
    raw = bytes.fromhex(hex_text)
    if len(raw) >= 2 and raw[0] == 0xFE and raw[1] == 0xFF:
        return raw[2:].decode("utf-16-be", "replace")
    if len(raw) == 2:
        return chr(int.from_bytes(raw, "big"))
    try:
        return raw.decode("utf-16-be")
    except UnicodeDecodeError:
        return raw.decode("latin-1", "replace")


def parse_cmap(payload):
    text = payload.decode("latin-1", "replace")
    mapping = {}
    for block in re.finditer(r"beginbfchar(.*?)endbfchar", text, re.S):
        for pair in re.finditer(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>", block.group(1)):
            try:
                mapping[int(pair.group(1), 16)] = hex_to_text(pair.group(2))
            except ValueError:
                continue
    for block in re.finditer(r"beginbfrange(.*?)endbfrange", text, re.S):
        for item in re.finditer(
                r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<([0-9A-Fa-f]+)>|\[(.*?)\])",
                block.group(1), re.S):
            low = int(item.group(1), 16)
            high = int(item.group(2), 16)
            if high - low > 65535:
                continue
            if item.group(4):
                base = item.group(4)
                if len(base) % 4 == 0 and len(base) >= 4:
                    start = int(base[-4:], 16)
                    head = base[:-4]
                    for offset in range(high - low + 1):
                        mapping[low + offset] = hex_to_text(head + "%04X" % (start + offset))
                else:
                    value = int(base, 16)
                    for offset in range(high - low + 1):
                        mapping[low + offset] = chr(value + offset)
            elif item.group(5):
                parts = re.findall(r"<([0-9A-Fa-f]*)>", item.group(5))
                for offset, part in enumerate(parts):
                    if low + offset > high:
                        break
                    mapping[low + offset] = hex_to_text(part)
    return mapping


def read_literal(data, index):
    depth = 0
    out = bytearray()
    index += 1
    while index < len(data):
        char = data[index:index + 1]
        if char == b"\\":
            nxt = data[index + 1:index + 2]
            simple = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b",
                      b"f": b"\f", b"(": b"(", b")": b")", b"\\": b"\\"}
            if nxt in simple:
                out += simple[nxt]
                index += 2
                continue
            octal = re.match(rb"[0-7]{1,3}", data[index + 1:index + 4])
            if octal:
                out.append(int(octal.group(0), 8) & 0xFF)
                index += 1 + len(octal.group(0))
                continue
            index += 2
            continue
        if char == b"(":
            depth += 1
            out += char
            index += 1
            continue
        if char == b")":
            if depth == 0:
                return bytes(out), index + 1
            depth -= 1
            out += char
            index += 1
            continue
        out += char
        index += 1
    return bytes(out), index


def read_hex(data, index):
    end = data.find(b">", index)
    if end == -1:
        return b"", index + 1
    body = re.sub(rb"[^0-9A-Fa-f]", b"", data[index + 1:end])
    if len(body) % 2:
        body += b"0"
    try:
        return bytes.fromhex(body.decode("ascii")), end + 1
    except ValueError:
        return b"", end + 1


def decode_string(raw, font):
    if font and font["map"]:
        mapping = font["map"]
        out = []
        if font["two_byte"]:
            for index in range(0, len(raw) - 1, 2):
                code = (raw[index] << 8) | raw[index + 1]
                out.append(mapping.get(code, ""))
        else:
            for byte in raw:
                out.append(mapping.get(byte, ""))
        return "".join(out)
    if font and font["two_byte"]:
        try:
            return raw.decode("utf-16-be", "ignore")
        except Exception:
            return ""
    return raw.decode("latin-1", "replace")


RTL_CHARS = "\u0590-\u065f\u066a-\u06ef\u06fa-\u08ff\ufb1d-\ufdff\ufe70-\ufeff"
RTL_RUN = re.compile("[%s]+" % RTL_CHARS)
SPLIT_RUN = re.compile("[%s]+|[^%s]+" % (RTL_CHARS, RTL_CHARS))
DELIMS = b" \t\r\n\x00\x0c()<>[]{}/%"


NON_RTL_RUN = re.compile("[^%s]+" % RTL_CHARS)


def rebuild_rtl(segments):
    """Put an RTL page back into reading order.

    PDF stores right-to-left text in visual order: glyphs and words run the
    other way round. Group by line, join the pieces left to right, then
    reverse the line and restore numbers and Latin words inside it.
    """
    if not segments:
        return ""
    lines = []
    for x, y, chunk in segments:
        for line in lines:
            if abs(line["y"] - y) <= 2.0:
                line["items"].append((x, chunk))
                break
        else:
            lines.append({"y": y, "items": [(x, chunk)]})
    lines.sort(key=lambda line: -line["y"])
    rendered = []
    for line in lines:
        items = sorted(line["items"], key=lambda item: item[0])
        visual = "".join(chunk for _x, chunk in items)
        logical = visual[::-1]
        logical = NON_RTL_RUN.sub(lambda m: m.group(0)[::-1], logical)
        logical = re.sub(r"\s+", " ", logical).strip()
        # a sentence-final mark sits at the visual left edge, so it comes back
        # at the front of the line; put it back where it belongs
        while logical[:1] in ".،؛؟!:" and len(logical) > 1:
            logical = logical[1:] + logical[:1]
        if logical:
            rendered.append(logical)
    return "\n".join(rendered)


def extract_text(content, fonts):
    """Read the text operators of a content stream, keeping line structure."""
    out = []
    index = 0
    length = len(content)
    font_positions = [(m.start(), m.group(1).decode("latin-1")) for m in TF_RE.finditer(content)]
    font_index = 0
    operands = []
    local_y = 0.0
    local_x = 0.0
    last_y = None
    segments = []
    state = {"first": True}

    def font_at(position):
        nonlocal font_index
        while font_index + 1 < len(font_positions) and font_positions[font_index + 1][0] <= position:
            font_index += 1
        if font_positions and font_positions[font_index][0] <= position:
            return fonts.get(font_positions[font_index][1])
        return None

    def emit(chunk):
        nonlocal last_y
        if not chunk:
            return
        if last_y is None:
            if out and not out[-1].endswith("\n"):
                out.append("\n")
        elif abs(local_y - last_y) > 1.0:
            if not out or not out[-1].endswith("\n"):
                out.append("\n")
        elif out and not out[-1].endswith((" ", "\n")):
            out.append(" ")
        out.append(chunk)
        segments.append((local_x, local_y, chunk))
        last_y = local_y

    while index < length:
        char = content[index:index + 1]
        if char == b"(":
            current = font_at(index)
            raw, index = read_literal(content, index)
            emit(decode_string(raw, current))
            continue
        if char == b"<" and content[index:index + 2] != b"<<":
            current = font_at(index)
            raw, index = read_hex(content, index)
            emit(decode_string(raw, current))
            continue
        if char == b"[":
            current = font_at(index)
            index += 1
            chunk = []
            while index < length and content[index:index + 1] != b"]":
                token = content[index:index + 1]
                if token == b"(":
                    raw, index = read_literal(content, index)
                    chunk.append(decode_string(raw, current))
                elif token == b"<":
                    raw, index = read_hex(content, index)
                    chunk.append(decode_string(raw, current))
                else:
                    match = re.match(rb"[-+]?[\d.]+", content[index:index + 24])
                    if match:
                        try:
                            if float(match.group(0)) < -150:
                                chunk.append(" ")
                        except ValueError:
                            pass
                        index += len(match.group(0))
                    else:
                        index += 1
            index += 1
            emit("".join(chunk))
            continue
        if char in (b"-", b"+", b".") or char.isdigit():
            match = re.match(rb"[-+]?[\d.]+", content[index:index + 24])
            if match:
                operands.append(match.group(0))
                del operands[:-8]
                index += len(match.group(0))
                continue
            index += 1
            continue
        if char == b"/":
            index += 1
            while index < length and content[index:index + 1] not in DELIMS:
                index += 1
            continue
        if char.isalpha() or char in (b"'", b'"'):
            begin = index
            index += 1
            while index < length and content[index:index + 1] not in DELIMS:
                index += 1
            operator = content[begin:index]
            if operator in (b"Td", b"TD"):
                if len(operands) >= 2:
                    try:
                        tx = float(operands[-2])
                        ty = float(operands[-1])
                    except ValueError:
                        tx = ty = 0.0
                    local_y += ty
                    local_x += tx
                    if state["first"]:
                        state["first"] = False
                    elif abs(ty) > 0.1:
                        if out and not out[-1].endswith("\n"):
                            out.append("\n")
                        last_y = None
                    elif tx > 0.5:
                        if out and not out[-1].endswith((" ", "\n")):
                            out.append(" ")
                operands = []
            elif operator == b"Tm":
                if len(operands) >= 6:
                    try:
                        local_x = float(operands[-2])
                        local_y = float(operands[-1])
                    except ValueError:
                        pass
                    state["first"] = False
                operands = []
            elif operator == b"T*":
                if out and not out[-1].endswith("\n"):
                    out.append("\n")
                last_y = None
                operands = []
            elif operator == b"BT":
                local_y = 0.0
                local_x = 0.0
                state["first"] = True
                operands = []
            elif operator == b"ET":
                operands = []
            elif operator in (b"Tf", b"TL", b"Tc", b"Tw", b"Tz"):
                operands = []
            continue
        index += 1

    text = "".join(out)
    rtl = sum(len(m) for m in RTL_RUN.findall(text))
    letters = sum(1 for ch in text if ch.isalpha())
    if letters and rtl / float(letters) > 0.5:
        return rebuild_rtl(segments)
    return text


def quality(text):
    if not text.strip():
        return 0.0
    good = sum(1 for ch in text if ch.isprintable() or ch in "\n\t ")
    return good / float(len(text))


def clean_page_text(text):
    text = text.replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return "\n".join(line.strip() for line in text.splitlines()).strip()


def parse_range(spec, total):
    if not spec:
        return list(range(1, total + 1))
    pages = set()
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            low, high = part.split("-", 1)
            try:
                pages.update(range(int(low), int(high) + 1))
            except ValueError:
                continue
        elif part.isdigit():
            pages.add(int(part))
    return sorted(p for p in pages if 1 <= p <= total)


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="pdf_text",
        formatter_class=argparse.RawTextHelpFormatter,
        description=AR + "\n" + EN,
    )
    ap.add_argument("files", nargs="+", help="ملفات PDF / PDF files")
    ap.add_argument("--pages", default=None, help="صفحات / page range, e.g. 1-5")
    ap.add_argument("--out", default=None, help="ملف الخروج / output file")
    ap.add_argument("--summary", action="store_true", help="ملخص بس / summary only")
    ap.add_argument("--json", action="store_true", help="ملخص JSON / JSON summary")
    args = ap.parse_args(argv)

    report = []
    output = []
    any_text = False
    partial = False

    for path in args.files:
        if not os.path.isfile(path):
            sys.stderr.write("pdf_text: مفيش ملف بالاسم ده / no such file: %s\n" % path)
            return 1
        with open(path, "rb") as fh:
            data = fh.read()
        if not data.startswith(b"%PDF"):
            sys.stderr.write("pdf_text: %s مش PDF / not a PDF file\n" % path)
            return 1
        pdf = PDF(data)
        page_numbers = pdf.pages()
        selected = parse_range(args.pages, len(page_numbers))
        entries = []
        for number in selected:
            object_number = page_numbers[number - 1]
            content = pdf.page_content(object_number)
            fonts = pdf.page_fonts(object_number)
            if content is None:
                entries.append({"page": number, "status": "unreadable",
                                "reason": "مفيش محتوى مقروء / no readable content stream"})
                continue
            text = clean_page_text(extract_text(content, fonts))
            if not text:
                entries.append({"page": number, "status": "empty",
                                "reason": "مفيش طبقة نص (صفحة صورة؟) / no text layer (scanned?)"})
                continue
            score = quality(text)
            if score < 0.75:
                entries.append({"page": number, "status": "unreadable",
                                "reason": "الترميز مش مفهوم / unmapped font encoding (%.0f%% printable)"
                                          % (score * 100)})
                continue
            entries.append({"page": number, "status": "ok", "text": text, "quality": round(score, 2)})
            any_text = True
        ok = sum(1 for e in entries if e["status"] == "ok")
        bad = len(entries) - ok
        if bad:
            partial = True
        report.append({"file": path, "pages_total": len(page_numbers),
                       "pages_selected": len(entries), "pages_ok": ok,
                       "pages_unreadable": bad, "pages": entries})

        if not args.summary and not args.json:
            output.append("=== %s · %d صفحة / pages" % (path, len(page_numbers)))
            for entry in entries:
                output.append("--- صفحة %d / page %d ---" % (entry["page"], entry["page"]))
                if entry["status"] == "ok":
                    output.append(entry["text"])
                else:
                    output.append("[%s]" % entry["reason"])

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif args.summary:
        for item in report:
            print("%s: %d/%d صفحة اتقرت / pages read · %d فشلت / failed"
                  % (item["file"], item["pages_ok"], item["pages_selected"], item["pages_unreadable"]))
            for entry in item["pages"]:
                if entry["status"] != "ok":
                    print("   صفحة %d: %s" % (entry["page"], entry["reason"]))
    else:
        body = "\n\n".join(output)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as fh:
                fh.write(body + "\n")
            print("كتبت %d صفحة في %s / wrote %d pages to %s"
                  % (sum(1 for e in report for x in e["pages"] if x["status"] == "ok"),
                     args.out,
                     sum(1 for e in report for x in e["pages"] if x["status"] == "ok"), args.out))
        else:
            sys.stdout.write(body + "\n")
        for item in report:
            sys.stderr.write("%s: %d/%d صفحة / pages ok\n"
                             % (item["file"], item["pages_ok"], item["pages_selected"]))

    if not any_text:
        return 4
    return 3 if partial else 0


if __name__ == "__main__":
    sys.exit(main())
