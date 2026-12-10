# Term Forge — صندوق أدوات الطرفية / Terminal toolbox

عشر أدوات سطر أوامر بـ Go، تشتغل على ترمنس من غير ما تثبت Go خالص.
Ten command line tools in Go that run in Termux without installing Go at all.

---

# بالعربي

## التثبيت

```sh
curl -fsSL https://raw.githubusercontent.com/josam999/TermForge/main/go/install-go.sh | sh
```

السكربت بيقرأ `uname -m`، بينزّل النسخة الصح لجهازك، بيحطها في `$PREFIX/bin` (وعلى أي لينكس عادي في `~/.local/bin`)،
بيخليها executable، وبعدين بيشغّل كل أداة مرة عشان يتأكد إنها شغالة.

أداة واحدة بس:

```sh
sh install-go.sh qr jsonq
```

## الشبكة — `network/`

### 1. fileserve

بتشارك فولدر على الواي فاي: تصفح، تحميل، ورفع.

```sh
fileserve --port 8080 --auth sami:secret ~/share
```

```
Term Forge fileserve 1.0.0
serving  /data/data/com.termux/files/home/share
port     8080
auth     sami:*** (basic auth required)
local    http://192.168.1.23:8080/

Scan to open:
<QR Code>
```

بتطبع كل عناوين الجهاز المحلية و QR للعنوان الأساسي، تفتحه بكاميرا الموبايل على طول.
الرفع: من الفورم في الصفحة، أو `curl -F "file=@photo.jpg" http://192.168.1.23:8080/upload`،
أو `curl -T photo.jpg http://192.168.1.23:8080/photos/photo.jpg`.
أي مسار فيه `..` أو سيملينك بيخرج بره الفولدر بيترفض بـ 403.

`--port` (افتراضي 8080) · `--auth user:pass` · `--version`

### 2. netcheck

عناوين الجهاز، اختبار `host:port`، ومسح بورتات محدود.

```sh
netcheck
netcheck 192.168.1.1:80 192.168.1.1:22
netcheck --scan 192.168.1.1 --ports 1-1024
```

```
IFACE        STATE    ADDRESS            MAC               MTU
eth0         up       192.168.1.23/24    a2:91:0c:11:7e:31 1500

default gateway 192.168.1.1
gateway answered, port 80 closed (0.4ms)
```

```
$ netcheck 192.168.1.1:80 127.0.0.1:9999
OK    192.168.1.1:80               open in 12.4ms  from 192.168.1.23:41922
FAIL  127.0.0.1:9999              host answered, port closed (0.1ms)
```

`--scan host` · `--ports 22,80,8000-8100` · `--timeout 700ms` · `--workers 128` · `--max-ports 4096`

### 3. fetch

تحميل مع استكمال من نص الطريق (Range)، إعادة محاولة، وشريط تقدم.

```sh
fetch --out ~/Downloads https://example.com/big.iso
fetch --concurrency 3 https://a.example/1.zip https://b.example/2.zip
```

```
Term Forge fetch 1.0.0 - 1 file(s), 1 at a time

  ok    big.iso                          3.8 MB     in 453ms    8.4 MB/s  (resumed from 1.5 MB)

all 1 downloads finished
```

لو التحميل اتقطع، شغّل نفس الأمر تاني: بيبعت `Range: bytes=<حجم الملف>-` ويكمّل من مكانه.
سيرفر بيرجع 500 بيتحاول تاني (2s ثم 4s)، و404 بيوقف على طول.

`--out` (ملف أو فولدر) · `--concurrency 4` · `--retries 3` · `--timeout 60s` · `--quiet`

### 4. uptime

يراقب لينك أو أكتر، يطبع الكود والزمن كل دورة، وينبّه أول ما يقع وأول ما يرجع.

```sh
uptime --interval 10s https://example.com https://api.example.com
uptime --once https://example.com && echo "كله تمام"
```

```
15:11:07  UP    https://example.com  200  39.4ms
15:11:10  ***** DOWN: http://127.0.0.1:19005/ok  connection refused  0.1ms *****
15:11:15  ***** BACK UP: http://127.0.0.1:19005/ok  200  0.5ms  (was down for 5 check(s)) *****

summary
  UP    58.3% of 12 checks  avg 0.2ms  http://127.0.0.1:19005/ok
```

`--interval 30s` · `--timeout 10s` · `--once` (خروج بكود 1 لو حاجة واقعة) · `--quiet`

### 5. speedtest

سرعة التحميل والرفع والـ latency على `speed.cloudflare.com`.

```sh
speedtest
speedtest --down 50 --up 20 --json
```

```
Term Forge speedtest 1.0.0
server https://speed.cloudflare.com

latency   min 26.6 ms   avg 31.7 ms   jitter 4.5 ms  (6 round trips)
download  9.5 MB in 1.25s   64.0 Mbps
upload    4.8 MB in 0.81s   49.3 Mbps
```

`--down 25` ميجا · `--up 10` · `--url` · `--no-download` · `--no-upload` · `--json` · `--timeout 60s`

### 6. lanmap

أجهزة الشبكة المحلية: العنوان والشبكة، مسح محدود، وقراءة جدول ARP.

```sh
lanmap
lanmap --cidr 192.168.1.0/24 --ports 22,80,8080
```

```
this machine  192.168.1.23 (wlan0)
subnet        192.168.1.23/24

3 device(s) answered in 1.8s

IP               MAC                HOST                       OPEN PORTS
192.168.1.1      de:ad:be:ef:ba:be  router                     80
192.168.1.23     a2:91:0c:11:7e:31  phone                      none (host answered)
```

**تحذير:** القائمة ناقصة بطبيعتها. الموبايلات واللابتوبات بتنام وبتختفي، الفايروول بيسكت على البروب،
والجهاز مش بيظهر غير لما يتكلم مع جهازك. اللي مش ظاهر مش معناه إنه مش موجود.

`--cidr` · `--ports 22,80,443,53,445` · `--timeout 400ms` · `--workers 96` · `--max-hosts 1024` · `--no-dns` · `--json`

### 7. httptime

تفصيل زمن لينك واحد: DNS، الاتصال، TLS، أول بايت، الإجمالي — مكرر N مرة في جدول.

```sh
httptime https://example.com
httptime --count 10 --method HEAD https://example.com
```

```
all times in ms

#         DNS  CONNECT      TLS     TTFB    TOTAL  STATUS
1         0.6      5.3     17.1     33.3     33.4  200
2         0.9      5.4      8.4     24.2     24.3  200
3         0.4      5.4     10.1     26.5     26.5  200

average over 3 run(s): total 28.1 ms, ttfb 28.0 ms, connect 5.4 ms, tls 11.9 ms
```

كل محاولة بتفتح اتصال جديد (مفيش reuse) عشان أرقام الاتصال و TLS تبقى حقيقية.

`--count 5` · `--timeout 15s` · `--method GET` · `--json`

## أدوات — `tools/`

### 8. qr

أي نص أو لينك على شكل QR في الطرفية.

```sh
qr https://github.com/josam999/TermForge
echo 'wifi:home-network' | qr
qr --plain --ecc H 'https://example.com/long/path?x=1'
```

أنصاف بلوكات بألوان ANSI، سطرين موديول في كل سطر شاشة، فالكود بيطلع قد نص طوله.
`--plain` بيرسم ببلوكات من غير ألوان، و `--invert` بيقلب الألوان.

`--ecc L|M|Q|H` (افتراضي M) · `--quiet 2` · `--plain` · `--invert` · `--version`

### 9. jsonq

jq صغير: اختيار من JSON بمسار نقطي، فهارس، wildcards، و `--keys`.

```sh
jsonq .author.name data.json
curl -s https://api.example.com/users | jsonq '.users[*].email' --raw
jsonq --keys .config settings.json
```

```
$ jsonq '.tools[*].name' --raw nested.json
fileserve
qr
syncdirs

$ jsonq '.tools[9].name' nested.json
jsonq: path not found: .tools[9].name     (exit 1)
```

المسار: `.a.b` · `[0]` · `[-1]` · `[*]` · `.users[*].name` · `.a.*.b`. الفلاجات بتشتغل قبل أو بعد المسار.

`--raw` · `--keys` · `--compact` · `--version`

## الملفات — `files/`

### 10. syncdirs

مقارنة فولدرين ومزامنة اتجاه واحد. Dry run افتراضيًا، ومفيش مسح غير لما تقوله.

```sh
syncdirs ~/photos /sdcard/photos                  # يقول هيعمل إيه بس
syncdirs --apply ~/photos /sdcard/photos          # ينفّذ
syncdirs --apply --delete-extra ~/notes /sdcard/notes
```

```
would update   edited.txt                               size 4 B -> 34 B
would copy     new.txt                                  new file, 15 B
would copy     sub/inside.txt                           new file, 12 B

3 change(s): 2 copy, 1 update
dry run: nothing was written. Re-run with --apply to make these changes.
```

بيطبع بالظبط إيه اللي هيتغير: `mkdir`, `copy`, `update`, `replace`, `delete`.
المقارنة بالحجم والوقت، و `--checksum` بيقارن sha256.

`--apply` · `--delete-extra` · `--checksum` · `--exclude .git,*.tmp` · `--version`

## الأحجام

| الأداة | linux-arm64 | linux-amd64 |
|---|---:|---:|
| fileserve | 5.38 MB | 5.78 MB |
| netcheck | 2.19 MB | 2.25 MB |
| fetch | 5.25 MB | 5.64 MB |
| uptime | 5.31 MB | 5.70 MB |
| speedtest | 5.38 MB | 5.81 MB |
| lanmap | 2.38 MB | 2.47 MB |
| httptime | 5.38 MB | 5.84 MB |
| qr | 1.69 MB | 1.69 MB |
| jsonq | 2.00 MB | 2.08 MB |
| syncdirs | 1.94 MB | 2.01 MB |

كلها `CGO_ENABLED=0`، static، مقصوصة بـ `-ldflags="-s -w"` و `-trimpath`، مش محتاجة أي مكتبات على الجهاز.

## ملاحظات

- نسخ `linux/arm64` اتبنت واتفحصت بـ `file(1)`: static, stripped, aarch64 — لكن ما اتشغلتش هنا لأن الجهاز amd64.
- اللي اتشغّل فعليًا على ترافيك حقيقي هو نسخ `linux/amd64` (نفس الكود ونفس الفلاجات).
- مفيش أداة بتطلب root.
- `lanmap` مش بيعمل ping حقيقي (محتاج صلاحيات)؛ بيستخدم TCP probes + جدول ARP.
- المستودع فيه النسختين (arm64 و amd64)، والموبايل بينزّل نسخته هو بس. ولو عايز تحميل أصغر على بيانات الموبايل، سمّي الأدوات اللي انت عايزها: `sh install-go.sh qr jsonq` بينزّل دول بس.

---

# English

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/josam999/TermForge/main/go/install-go.sh | sh
```

The script reads `uname -m`, downloads the matching build, installs it to `$PREFIX/bin` in Termux
(or `~/.local/bin` on a plain Linux box), makes it executable, and runs every tool once to prove it starts.

One tool only:

```sh
sh install-go.sh qr jsonq
```

## Network — `network/`

### 1. fileserve

Serve a folder over the LAN: browse, download, upload.

```sh
fileserve --port 8080 --auth sami:secret ~/share
```

```
Term Forge fileserve 1.0.0
serving  /data/data/com.termux/files/home/share
port     8080
auth     sami:*** (basic auth required)
local    http://192.168.1.23:8080/

Scan to open:
<QR Code>
```

Prints every local address plus a terminal QR of the main one, so you open it from the phone camera.
Upload from the page's form, or `curl -F "file=@photo.jpg" http://192.168.1.23:8080/upload`,
or `curl -T photo.jpg http://192.168.1.23:8080/photos/photo.jpg`.
Any path containing `..`, or a symlink that leaves the folder, is refused with 403.

`--port` (default 8080) · `--auth user:pass` · `--version`

### 2. netcheck

Local addresses, `host:port` reachability, and a bounded port scan.

```sh
netcheck
netcheck 192.168.1.1:80 192.168.1.1:22
netcheck --scan 192.168.1.1 --ports 1-1024
```

```
IFACE        STATE    ADDRESS            MAC               MTU
eth0         up       192.168.1.23/24    a2:91:0c:11:7e:31 1500

default gateway 192.168.1.1
gateway answered, port 80 closed (0.4ms)
```

```
$ netcheck 192.168.1.1:80 127.0.0.1:9999
OK    192.168.1.1:80               open in 12.4ms  from 192.168.1.23:41922
FAIL  127.0.0.1:9999              host answered, port closed (0.1ms)
```

`--scan host` · `--ports 22,80,8000-8100` · `--timeout 700ms` · `--workers 128` · `--max-ports 4096`

### 3. fetch

Downloads with Range resume, retries and a progress display.

```sh
fetch --out ~/Downloads https://example.com/big.iso
fetch --concurrency 3 https://a.example/1.zip https://b.example/2.zip
```

```
Term Forge fetch 1.0.0 - 1 file(s), 1 at a time

  ok    big.iso                          3.8 MB     in 453ms    8.4 MB/s  (resumed from 1.5 MB)

all 1 downloads finished
```

If a download breaks, run the same command again: it sends `Range: bytes=<size on disk>-` and continues.
A 500 is retried (2s, then 4s); a 404 stops immediately.

`--out` (file or folder) · `--concurrency 4` · `--retries 3` · `--timeout 60s` · `--quiet`

### 4. uptime

Watch one or more URLs, print status code and response time each check, flag the moment one goes down and when it comes back.

```sh
uptime --interval 10s https://example.com https://api.example.com
uptime --once https://example.com && echo "all good"
```

```
15:11:07  UP    https://example.com  200  39.4ms
15:11:10  ***** DOWN: http://127.0.0.1:19005/ok  connection refused  0.1ms *****
15:11:15  ***** BACK UP: http://127.0.0.1:19005/ok  200  0.5ms  (was down for 5 check(s)) *****

summary
  UP    58.3% of 12 checks  avg 0.2ms  http://127.0.0.1:19005/ok
```

`--interval 30s` · `--timeout 10s` · `--once` (exits 1 if anything is down) · `--quiet`

### 5. speedtest

Download speed, upload speed and latency against `speed.cloudflare.com`.

```sh
speedtest
speedtest --down 50 --up 20 --json
```

```
Term Forge speedtest 1.0.0
server https://speed.cloudflare.com

latency   min 26.6 ms   avg 31.7 ms   jitter 4.5 ms  (6 round trips)
download  9.5 MB in 1.25s   64.0 Mbps
upload    4.8 MB in 0.81s   49.3 Mbps
```

`--down 25` MB · `--up 10` MB · `--url` · `--no-download` · `--no-upload` · `--json` · `--timeout 60s`

### 6. lanmap

Devices on the local network: this machine's address and subnet, a bounded sweep, and the ARP table.

```sh
lanmap
lanmap --cidr 192.168.1.0/24 --ports 22,80,8080
```

```
this machine  192.168.1.23 (wlan0)
subnet        192.168.1.23/24

3 device(s) answered in 1.8s

IP               MAC                HOST                       OPEN PORTS
192.168.1.1      de:ad:be:ef:ba:be  router                     80
192.168.1.23     a2:91:0c:11:7e:31  phone                      none (host answered)
```

**Warning:** this list is partial by nature. Phones and laptops sleep and disappear, firewalls drop probes,
and a device only shows up once it has talked to your machine. A missing device is not an absent device.

`--cidr` · `--ports 22,80,443,53,445` · `--timeout 400ms` · `--workers 96` · `--max-hosts 1024` · `--no-dns` · `--json`

### 7. httptime

The timing breakdown of one URL: DNS, connect, TLS handshake, time to first byte, total, repeated N times in a table.

```sh
httptime https://example.com
httptime --count 10 --method HEAD https://example.com
```

```
all times in ms

#         DNS  CONNECT      TLS     TTFB    TOTAL  STATUS
1         0.6      5.3     17.1     33.3     33.4  200
2         0.9      5.4      8.4     24.2     24.3  200
3         0.4      5.4     10.1     26.5     26.5  200

average over 3 run(s): total 28.1 ms, ttfb 28.0 ms, connect 5.4 ms, tls 11.9 ms
```

Every run opens a fresh connection (keep-alive is off), so the connect and TLS numbers are real.

`--count 5` · `--timeout 15s` · `--method GET` · `--json`

## Tools — `tools/`

### 8. qr

Any text or URL as a QR code in the terminal.

```sh
qr https://github.com/josam999/TermForge
echo 'wifi:home-network' | qr
qr --plain --ecc H 'https://example.com/long/path?x=1'
```

ANSI half blocks put two module rows in every screen row, so the code takes half the height it otherwise would.
`--plain` draws with block characters and no colour; `--invert` swaps light and dark.

`--ecc L|M|Q|H` (default M) · `--quiet 2` · `--plain` · `--invert` · `--version`

### 9. jsonq

A small jq: pick values out of JSON with a dotted path, indexes, wildcards, and `--keys`.

```sh
jsonq .author.name data.json
curl -s https://api.example.com/users | jsonq '.users[*].email' --raw
jsonq --keys .config settings.json
```

```
$ jsonq '.tools[*].name' --raw nested.json
fileserve
qr
syncdirs

$ jsonq '.tools[9].name' nested.json
jsonq: path not found: .tools[9].name     (exit 1)
```

Path syntax: `.a.b` · `[0]` · `[-1]` · `[*]` · `.users[*].name` · `.a.*.b`. Flags work before or after the path.

`--raw` · `--keys` · `--compact` · `--version`

## Files — `files/`

### 10. syncdirs

Compare two folders and sync one way. Dry run by default, and nothing is deleted unless you say so.

```sh
syncdirs ~/photos /sdcard/photos                  # show what would change
syncdirs --apply ~/photos /sdcard/photos          # do it
syncdirs --apply --delete-extra ~/notes /sdcard/notes
```

```
would update   edited.txt                               size 4 B -> 34 B
would copy     new.txt                                  new file, 15 B
would copy     sub/inside.txt                           new file, 12 B

3 change(s): 2 copy, 1 update
dry run: nothing was written. Re-run with --apply to make these changes.
```

It prints exactly what changes: `mkdir`, `copy`, `update`, `replace`, `delete`.
Comparison is size and modification time; `--checksum` compares sha256 instead.

`--apply` · `--delete-extra` · `--checksum` · `--exclude .git,*.tmp` · `--version`

## Sizes

| Tool | linux-arm64 | linux-amd64 |
|---|---:|---:|
| fileserve | 5.38 MB | 5.78 MB |
| netcheck | 2.19 MB | 2.25 MB |
| fetch | 5.25 MB | 5.64 MB |
| uptime | 5.31 MB | 5.70 MB |
| speedtest | 5.38 MB | 5.81 MB |
| lanmap | 2.38 MB | 2.47 MB |
| httptime | 5.38 MB | 5.84 MB |
| qr | 1.69 MB | 1.69 MB |
| jsonq | 2.00 MB | 2.08 MB |
| syncdirs | 1.94 MB | 2.01 MB |

All built with `CGO_ENABLED=0`, statically linked, stripped with `-ldflags="-s -w"` and `-trimpath`.
Nothing needs to be installed on the device.

## Notes

- The `linux/arm64` binaries were built and checked with `file(1)`: static, stripped, aarch64. They were not executed here, because this machine is amd64.
- Everything that was actually run against real traffic was the `linux/amd64` build of the same code with the same flags.
- No tool needs root.
- `lanmap` does not send ICMP pings (that needs privileges); it uses TCP probes plus the ARP table.
- The repo carries both architectures and the phone only fetches its own. To keep the download small on mobile data, name the tools you want: `sh install-go.sh qr jsonq` installs only those.
