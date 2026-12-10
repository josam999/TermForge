// Command qr renders any text or URL as a QR code in the terminal.
package main

import (
	"flag"
	"fmt"
	"io"
	"os"
	"strings"

	"github.com/josam999/TermForge/internal/qrterm"
	"rsc.io/qr"
)

const version = "1.0.0"

func main() {
	flag.Usage = func() {
		fmt.Fprintf(os.Stderr, arHelp)
		fmt.Fprintf(os.Stderr, "usage: qr [flags] [text ...]\n\n")
		fmt.Fprintf(os.Stderr, "Render text or a URL as a QR code in the terminal.\n")
		fmt.Fprintf(os.Stderr, "The text comes from the arguments, or from stdin when none are given.\n\n")
		fmt.Fprintf(os.Stderr, "examples:\n")
		fmt.Fprintf(os.Stderr, "  qr https://example.com\n")
		fmt.Fprintf(os.Stderr, "  echo 'wifi:hello' | qr\n")
		fmt.Fprintf(os.Stderr, "  qr --plain --ecc H 'https://example.com/long/path?x=1'\n\n")
		fmt.Fprintf(os.Stderr, "flags:\n")
		flag.PrintDefaults()
	}
	showVersion := flag.Bool("version", false, "print version and exit")
	plain := flag.Bool("plain", false, "no ANSI colors: draw with block characters (for light terminals)")
	invert := flag.Bool("invert", false, "swap light and dark modules")
	ecc := flag.String("ecc", "M", "error correction level: L, M, Q or H")
	quiet := flag.Int("quiet", 2, "quiet zone width in modules")
	flag.Parse()

	if *showVersion {
		fmt.Printf("termforge qr %s\n", version)
		return
	}

	level, err := parseLevel(*ecc)
	if err != nil {
		fmt.Fprintf(os.Stderr, "qr: %v\n", err)
		os.Exit(2)
	}

	text := strings.Join(flag.Args(), " ")
	if text == "" {
		data, err := io.ReadAll(io.LimitReader(os.Stdin, 4<<20))
		if err != nil {
			fmt.Fprintf(os.Stderr, "qr: read stdin: %v\n", err)
			os.Exit(1)
		}
		text = strings.TrimRight(string(data), "\r\n")
	}
	if text == "" {
		fmt.Fprintln(os.Stderr, "qr: no text given (pass an argument or pipe text in)")
		os.Exit(2)
	}

	if err := qrterm.Render(os.Stdout, text, qrterm.Options{
		Level:  level,
		Quiet:  *quiet,
		Invert: *invert,
		Plain:  *plain,
	}); err != nil {
		fmt.Fprintf(os.Stderr, "qr: %v\n", err)
		os.Exit(1)
	}
}

func parseLevel(s string) (qr.Level, error) {
	switch strings.ToUpper(strings.TrimSpace(s)) {
	case "L":
		return qr.L, nil
	case "M", "":
		return qr.M, nil
	case "Q":
		return qr.Q, nil
	case "H":
		return qr.H, nil
	}
	return qr.M, fmt.Errorf("unknown error correction level %q (use L, M, Q or H)", s)
}

// arHelp is the Arabic half of --help; the English block and the flag list follow it.
const arHelp = `qr — QR في الترمنس

بيرسم نص أو لينك QR تقدر تصوّره من موبايل تاني.
النص من الأرجومنتس، أو من stdin لو مفيش أرجومنتس.

الاستخدام:
  qr [flags] [text ...]

أمثلة:
  qr https://example.com
  echo 'wifi:hello' | qr
  qr --plain --ecc H 'https://example.com/long/path?x=1'

الخيارات:
  --ecc L          مستوى تصحيح الخطأ: L أو M أو Q أو H (افتراضي M)
  --plain          من غير ألوان ANSI، بلوكات عادية للترمنال الفاتح
  --invert         يعكس الأبيض والأسود
  --quiet N        عرض الهامش بالوحدات (افتراضي 2)
  --version        يطبع الإصدار ويخرج
`
