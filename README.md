<div dir="rtl">

# Term Forge — صندوق أدوات سطر الأوامر
![Term Forge](og.png)

أدوات صغيرة تشتغل في ترمنس على موبايل أندرويد ضعيف، من غير ما تثبت حاجة تقيلة.
نص الأدوات بـ Python (مكتبة قياسية بس، من غير pip) ونصها بـ Go (ملفات جاهزة، مش محتاجة Go).

## التثبيت بأمر واحد

```sh
curl -fsSL https://raw.githubusercontent.com/josam999/TermForge/main/install.sh | bash
```

أو من نسخة على الجهاز:

```sh
git clone https://github.com/josam999/TermForge && cd TermForge && bash install.sh
```

السكربت بيحط أدوات بايثون في `$PREFIX/bin` (ترمنس) أو `~/.local/bin` (لينكس عادي)،
بيخليها executable، بيتأكد إن المجلد على `PATH`، وبيشغّل `go/install-go.sh` لو موجود.

كل أداة فيها `--help` بالعربي والإنجليزي:

```sh
csv_clean --help
```

## الأدوات

### البيانات

| الأداة | بتعمل إيه |
|---|---|
| `csv_clean` | تنضيف CSV: مسافات، صفوف فاضية، مكرر، توحيد أعمدة، كشف الترميز، تقرير |
| `csv_query` | SQL حقيقي على ملفات CSV: JOIN بين كذا ملف، `--where`، `--order`، خروج جدول/CSV/JSON |
| `xlsx2csv` | يقرا `.xlsx` بـ zipfile+xml بس: كل الشيتات أو شيت واحد، تواريخ، خلايا فاضية |
| `xlsx_write` | يعمل `.xlsx` حقيقي من CSV أو JSON: عنوان غامق، عرض أعمدة، أرقام أرقام |
| `json_csv` | تحويل في الاتجاهين، تفكيك المفاتيح بنقطة، مصفوفات أوبجكت |

### الملفات

| الأداة | بتعمل إيه |
|---|---|
| `tidy_folder` | ترتيب مجلد في مجلدات فرعية حسب النوع أو التاريخ (سنة/شهر) |
| `dupes` | المكرر بالحجم ثم sha256، بيوريك المساحة الضايعة |
| `backup` | ضغط مجلد في zip بتاريخ، تحقق `testzip`، دوران النسخ بـ `--keep` |
| `bulk_replace` | بحث واستبدال بـ regex في مجلد، مع سجل رجوع |
| `hash_check` | بصمات ملفات للتحقق بعدين: اتغير / ناقص / جديد |
| `photos_sort` | ترتيب الصور بتاريخ EXIF من هيدر JPEG، سنة/شهر |
| `syncdirs` | مزامنة مجلدين في اتجاه واحد (Go) |

### النصوص

| الأداة | بتعمل إيه |
|---|---|
| `text_stats` | كلمات، حروف، سطور، كلمات مختلفة، أكتر الكلمات، وقت القراءة، عربي صح |
| `pdf_text` | نص من PDF بـ zlib، صفحة صفحة، وبيقول بصراحة اللي مقدرش يقراه |

### الأمان

| الأداة | بتعمل إيه |
|---|---|
| `secrets_scan` | مفاتيح وتوكنات وكلمات سر وعشوائية عالية، مع إخفاء القيمة |

### الشبكة

| الأداة | بتعمل إيه |
|---|---|
| `fileserve` | تشارك فولدر على الواي فاي: تصفح وتحميل ورفع، مع QR |
| `netcheck` | عناوين الجهاز، اختبار `host:port`، مسح بورتات محدود |
| `fetch` | تحميل مع استكمال من نص الطريق (Range)، إعادة محاولة، وشريط تقدم |
| `uptime` | مراقبة موقع: كل كام ثانية، وبيقولك امتى وقع |
| `speedtest` | قياس سرعة النت من غير تطبيق تقيل |
| `lanmap` | أجهزة الشبكة المحلية: العنوان والشبكة وجدول ARP |
| `httptime` | تفصيل الزمن: DNS، اتصال، TLS، أول بايت، الإجمالي |

### أدوات

| الأداة | بتعمل إيه |
|---|---|
| `qr` | QR في الترمنال من نص أو لينك |
| `jsonq` | سؤال سريع في JSON من غير ما تفتح محرر |

## أمثلة حقيقية

```sh
# تنضيف ملفين ودمجهم مع تقرير
$ csv_clean jan.csv feb.csv --out all.csv --report

file                   encoding       in  blank    dup    out
jan.csv                utf-8           5      1      2      2
feb.csv                cp1256          2      0      0      2
in=7  out=4  blank=1  dup=2  columns=4
```

```sh
# سؤال SQL بين ملفين
$ csv_query sales.csv clients.csv --sql "SELECT c.city, sum(s.amount) total \
  FROM sales s JOIN clients c ON s.cid = c.id GROUP BY 1 ORDER BY total DESC"

city | deals | total
-------+-------+-------
الجيزة |     2 | 2750.5
Cairo  |     2 | 1000.0
```

```sh
# شوف الخطة قبل ما أي حاجة تتحرك
$ tidy_folder ~/Download
الخطة / plan (8 ملف / files)
  photo1.jpg -> images/photo1.jpg
  doc.pdf -> documents/doc.pdf
دي تجربة بس. زوّد --apply عشان تتنفذ / dry run only, add --apply to move
```

```sh
# نص من PDF، بصراحة عن الصفحات اللي مش مقروءة
$ pdf_text book.pdf --summary
book.pdf: 12/14 صفحة اتقرت / pages read · 2 فشلت / failed
   صفحة 9: مفيش طبقة نص (صفحة صورة؟) / no text layer (scanned?)
```

## الأمان: كل أداة تقدر تعمل إيه، وإزاي ترجع

| الأداة | الخطر | الرجوع |
|---|---|---|
| `csv_clean` · `xlsx2csv` · `xlsx_write` · `json_csv` | بتكتب ملف الخروج اللي انت سميته وبس، الأصل مش بيتلمس | امسح ملف الخروج |
| `csv_query` | قراءة بس، بترفض أي حاجة غير `SELECT` | مفيش حاجة تتغير |
| `tidy_folder` | بتنقل ملفات (بس مع `--apply`) | `tidy_folder FOLDER --undo` |
| `backup` | `--keep N` بيمسح النسخ القديمة نهائي | مفيش رجوع للمسح؛ شيل `--keep` لو مش متأكد |
| `dupes` | `--delete-dupes` بيمسح نهائي، مفيش سلة محذوفات | بيسيب نسخة واحدة على الأقل؛ جرّب من غيره الأول |
| `bulk_replace` | `--apply` بيعدل الملفات في مكانها | نسخة كل ملف في `.bulk_replace_undo/`، و`--undo` بيرجعها |
| `hash_check` | قراءة بس، بيكتب ملف البصمات | امسح ملف البصمات |
| `photos_sort` | بتنقل الصور (بس مع `--apply`) | `photos_sort FOLDER --undo` |
| `syncdirs` | بينسخ من مجلد لمجلد، مفيش كتابة غير مع `--apply`، و`--delete-extra` بيمسح ملفات في الوجهة نهائي | مفيش مسح من غير `--delete-extra`، والمسح مفيش له رجوع: جرّبه من غير `--apply` الأول |
| `fileserve` | بيشارك مجلد على الواي فاي مع رفع، فأي جهاز على الشبكة يقدر يكتب فيه | وقّف السيرفر وامسح الملفات المرفوعة، و`--auth user:pass` بيطلب باسورد |
| `fetch` | بينزّل في الملف أو المجلد اللي انت سميته | امسح الملفات |
| `netcheck` | قراءة بس، و`--scan` بيفتح اتصالات على جهاز تاني، خليه على شبكتك انت | مفيش حاجة تتغير |
| `uptime` · `speedtest` · `lanmap` · `httptime` · `qr` · `jsonq` | قراءة بس | مفيش حاجة تتغير |
| `text_stats` · `pdf_text` · `secrets_scan` | قراءة بس | مفيش حاجة تتغير |
| `install.sh` | بينسخ ملفات في `$PREFIX/bin` أو `~/.local/bin` | امسح الملفات من المجلد |

قاعدة واحدة: أي أداة بتلمس ملفات ليها وضع تجربة من غيره مفيش حاجة بتتحرك.
`tidy_folder` و`bulk_replace` و`photos_sort` و`syncdirs` بيعرضوا الخطة الأول، والتنفيذ محتاج `--apply`.

</div>

---

# Term Forge — a terminal toolbox

Small tools that run in Termux on a weak Android phone without installing anything heavy.
Half the tools are Python (standard library only, no pip), half are Go (prebuilt binaries, no Go needed).

## Install with one command

```sh
curl -fsSL https://raw.githubusercontent.com/josam999/TermForge/main/install.sh | bash
```

Or from a checkout:

```sh
git clone https://github.com/josam999/TermForge && cd TermForge && bash install.sh
```

It copies the Python tools into `$PREFIX/bin` (Termux) or `~/.local/bin` (plain Linux),
makes them executable, makes sure the folder is on `PATH`, and runs `go/install-go.sh` when present.

Every tool has `--help` in Arabic and English.

## Tools

### Data

| Tool | What it does |
|---|---|
| `csv_clean` | Clean CSV: trim, drop blank and duplicate rows, unify columns, detect encoding, report |
| `csv_query` | Real SQL over CSV files: joins, `--where`, `--order`, table/CSV/JSON output |
| `xlsx2csv` | Read `.xlsx` with zipfile+xml only: all sheets or one, dates, empty cells kept |
| `xlsx_write` | Build a real `.xlsx` from CSV or JSON: bold header, column widths, numbers as numbers |
| `json_csv` | Convert both ways, nested keys flattened with dots, arrays of objects |

### Files

| Tool | What it does |
|---|---|
| `tidy_folder` | Sort a folder into subfolders by type or date (YYYY/MM) |
| `dupes` | Duplicates by size then sha256, reports wasted space |
| `backup` | Timestamped zip, verified with `testzip`, `--keep N` rotation |
| `bulk_replace` | Regex search and replace across a folder, with an undo log |
| `hash_check` | Checksums for a folder, then report changed, missing and extra files |
| `photos_sort` | Sort photos by EXIF capture date into year/month folders |
| `syncdirs` | One-way folder sync (Go) |

### Text

| Tool | What it does |
|---|---|
| `text_stats` | Words, characters, lines, unique words, top words, reading time, Arabic aware |
| `pdf_text` | Text from a PDF with zlib, page by page, and it says which pages it could not read |

### Security

| Tool | What it does |
|---|---|
| `secrets_scan` | Private keys, tokens, passwords and high-entropy strings, values masked |

### Network

| Tool | What it does |
|---|---|
| `fileserve` | Share a folder over the local Wi-Fi: browse, download, upload, QR code |
| `netcheck` | Device addresses, `host:port` test, bounded port scan |
| `fetch` | Downloads with resume (Range), retries and a progress bar |
| `uptime` | Watch a site and tell you when it went down |
| `speedtest` | Network speed without a heavy app |
| `lanmap` | Local devices with the network and the ARP table |
| `httptime` | Timing breakdown: DNS, connect, TLS, first byte, total |

### Tools

| Tool | What it does |
|---|---|
| `qr` | QR code in the terminal from text or a link |
| `jsonq` | Quick question against JSON without opening an editor |

## Real examples

```sh
$ csv_clean jan.csv feb.csv --out all.csv --report
in=7  out=4  blank=1  dup=2  columns=4

$ csv_query sales.csv clients.csv --sql "SELECT c.city, sum(s.amount) total \
  FROM sales s JOIN clients c ON s.cid = c.id GROUP BY 1 ORDER BY total DESC"
city | deals | total
-------+-------+-------
الجيزة |     2 | 2750.5
Cairo  |     2 | 1000.0

$ tidy_folder ~/Download          # shows the plan, moves nothing
$ tidy_folder ~/Download --apply  # moves, writes .tidy_undo.json
$ tidy_folder ~/Download --undo   # puts everything back
```

## Safety: what each tool can destroy, and how to undo it

| Tool | Risk | Undo |
|---|---|---|
| `csv_clean`, `xlsx2csv`, `xlsx_write`, `json_csv` | writes only the output file you name; the input is not touched | delete the output |
| `csv_query` | read only, refuses anything that is not `SELECT` | nothing changes |
| `tidy_folder` | moves files, and only with `--apply` | `tidy_folder FOLDER --undo` |
| `backup` | `--keep N` deletes older backups for good | no undo for the deleted ones; drop `--keep` if unsure |
| `dupes` | `--delete-dupes` deletes for good, there is no trash | one copy is always kept; run it without the flag first |
| `bulk_replace` | `--apply` rewrites files in place | a copy of every file in `.bulk_replace_undo/`, `--undo` restores |
| `hash_check` | read only, writes the checksum file | delete the checksum file |
| `photos_sort` | moves photos, and only with `--apply` | `photos_sort FOLDER --undo` |
| `syncdirs` | copies SRC into DST; nothing is written without `--apply`, and `--delete-extra` deletes files in DST for good | nothing is deleted without `--delete-extra`, and there is no undo for the deleted ones: run it as a dry run first |
| `fileserve` | serves a folder over the local network with upload, so another device can write into it | stop the server and delete the uploaded files; `--auth user:pass` asks for a password |
| `fetch` | downloads into the file or folder you name | delete the files |
| `netcheck` | read only; `--scan` opens connections to another machine, so keep it to your own network | nothing changes |
| `uptime`, `speedtest`, `lanmap`, `httptime`, `qr`, `jsonq` | read only | nothing changes |
| `text_stats`, `pdf_text`, `secrets_scan` | read only | nothing changes |
| `install.sh` | copies files into `$PREFIX/bin` or `~/.local/bin` | delete them from that folder |

One rule: every tool that touches files has a dry-run mode. `tidy_folder`, `bulk_replace` and
`photos_sort` and `syncdirs` show the plan first and need `--apply` to act.

## Requirements

- Python 3.9 or newer for the Python half, standard library only.
- Termux on Android (arm64) or any Linux box for the Go half.
- UTF-8 everywhere; Arabic file names and content are fine.

## Testing

```sh
python3 python/selftest.py
```

It builds real fixtures (CSV with duplicates and Arabic, a cp1256 file, a real `.xlsx`,
a folder tree with duplicates, JPEGs with EXIF, a PDF, fake secrets), runs every Python tool
and checks the result. `--keep` leaves the test folder behind so you can look at it.
