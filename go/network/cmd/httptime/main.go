// Command httptime shows the timing breakdown of a URL over several runs.
package main

import (
	"context"
	"crypto/tls"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptrace"
	"os"
	"strings"
	"time"
)

const version = "1.0.0"

type run struct {
	DNS    float64 `json:"dns_ms"`
	Conn   float64 `json:"connect_ms"`
	TLS    float64 `json:"tls_ms"`
	TTFB   float64 `json:"ttfb_ms"`
	Total  float64 `json:"total_ms"`
	Status int     `json:"status"`
	Remote string  `json:"remote,omitempty"`
	Err    string  `json:"error,omitempty"`
}

func main() {
	count := flag.Int("count", 5, "how many times to request the URL")
	timeout := flag.Duration("timeout", 15*time.Second, "timeout per run")
	method := flag.String("method", "GET", "HTTP method")
	asJSON := flag.Bool("json", false, "print JSON instead of a table")
	flag.Usage = func() {
		fmt.Fprintf(os.Stderr, arHelp)
		fmt.Fprintf(os.Stderr, "usage: httptime [flags] <url>\n\n")
		fmt.Fprintf(os.Stderr, "Time DNS, TCP connect, TLS handshake, time to first byte and the whole request,\n")
		fmt.Fprintf(os.Stderr, "repeated a few times and shown as a table.\n\n")
		fmt.Fprintf(os.Stderr, "examples:\n")
		fmt.Fprintf(os.Stderr, "  httptime https://example.com\n")
		fmt.Fprintf(os.Stderr, "  httptime --count 10 --method HEAD https://example.com\n")
		fmt.Fprintf(os.Stderr, "  httptime --json http://192.168.1.10:8080/\n\n")
		fmt.Fprintf(os.Stderr, "flags:\n")
		flag.PrintDefaults()
	}
	showVersion := flag.Bool("version", false, "print version and exit")
	flag.Parse()

	if *showVersion {
		fmt.Printf("termforge httptime %s\n", version)
		return
	}
	if flag.NArg() != 1 {
		flag.Usage()
		os.Exit(2)
	}
	target := flag.Arg(0)
	if !strings.HasPrefix(target, "http://") && !strings.HasPrefix(target, "https://") {
		target = "https://" + target
	}
	if *count < 1 {
		*count = 1
	}

	runs := make([]run, 0, *count)
	for i := 0; i < *count; i++ {
		runs = append(runs, measure(target, *method, *timeout))
	}

	if *asJSON {
		enc := json.NewEncoder(os.Stdout)
		enc.SetIndent("", "  ")
		enc.Encode(map[string]any{"url": target, "runs": runs})
		return
	}

	fmt.Printf("Term Forge httptime %s\n%s\n\n", version, target)
	fmt.Printf("all times in ms\n\n")
	fmt.Printf("%-4s %8s %8s %8s %8s %8s  %s\n", "#", "DNS", "CONNECT", "TLS", "TTFB", "TOTAL", "STATUS")
	for i, r := range runs {
		if r.Err != "" {
			fmt.Printf("%-4d %8s %8s %8s %8s %8s  %s\n", i+1, "-", "-", "-", "-", "-", r.Err)
			continue
		}
		fmt.Printf("%-4d %8.1f %8.1f %8.1f %8.1f %8.1f  %d\n", i+1,
			r.DNS, r.Conn, r.TLS, r.TTFB, r.Total, r.Status)
	}
	if s := summarize(runs); s != "" {
		fmt.Printf("\n%s\n", s)
	}
}

func summarize(runs []run) string {
	var ok []run
	for _, r := range runs {
		if r.Err == "" {
			ok = append(ok, r)
		}
	}
	if len(ok) == 0 {
		return ""
	}
	var total, ttfb, conn, tls float64
	for _, r := range ok {
		total += r.Total
		ttfb += r.TTFB
		conn += r.Conn
		tls += r.TLS
	}
	n := float64(len(ok))
	return fmt.Sprintf("average over %d run(s): total %.1f ms, ttfb %.1f ms, connect %.1f ms, tls %.1f ms",
		len(ok), total/n, ttfb/n, conn/n, tls/n)
}

func measure(url, method string, timeout time.Duration) run {
	var r run
	var dnsStart, connStart, tlsStart, firstByte time.Time
	start := time.Now()

	trace := &httptrace.ClientTrace{
		DNSStart: func(httptrace.DNSStartInfo) { dnsStart = time.Now() },
		DNSDone: func(httptrace.DNSDoneInfo) {
			if !dnsStart.IsZero() {
				r.DNS = ms(time.Since(dnsStart))
			}
		},
		ConnectStart: func(_, _ string) { connStart = time.Now() },
		ConnectDone: func(_, _ string, err error) {
			if err == nil && !connStart.IsZero() {
				r.Conn = ms(time.Since(connStart))
			}
		},
		TLSHandshakeStart: func() { tlsStart = time.Now() },
		TLSHandshakeDone: func(_ tls.ConnectionState, err error) {
			if err == nil && !tlsStart.IsZero() {
				r.TLS = ms(time.Since(tlsStart))
			}
		},
		GotFirstResponseByte: func() { firstByte = time.Now() },
		GotConn: func(info httptrace.GotConnInfo) {
			if info.Conn != nil && info.Conn.RemoteAddr() != nil {
				r.Remote = info.Conn.RemoteAddr().String()
			}
		},
	}

	// A fresh transport per run keeps connect and TLS honest: no reused socket.
	tr := &http.Transport{
		DisableKeepAlives:  true,
		DisableCompression: true,
		DialContext: (&net.Dialer{
			Timeout: timeout,
		}).DialContext,
		TLSHandshakeTimeout: timeout,
	}
	client := &http.Client{Transport: tr, Timeout: timeout}

	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	req, err := http.NewRequestWithContext(httptrace.WithClientTrace(ctx, trace), method, url, nil)
	if err != nil {
		r.Err = err.Error()
		return r
	}
	req.Header.Set("User-Agent", "TermForge-httptime/"+version)

	resp, err := client.Do(req)
	if err != nil {
		r.Err = trimErr(err)
		r.Total = ms(time.Since(start))
		return r
	}
	io.Copy(io.Discard, io.LimitReader(resp.Body, 256<<10))
	resp.Body.Close()
	end := time.Now()

	if !firstByte.IsZero() {
		r.TTFB = ms(firstByte.Sub(start))
	}
	r.Total = ms(end.Sub(start))
	r.Status = resp.StatusCode
	return r
}

func ms(d time.Duration) float64 {
	return float64(d.Microseconds()) / 1000
}

func trimErr(err error) string {
	msg := err.Error()
	if len(msg) > 80 {
		msg = msg[:77] + "..."
	}
	return msg
}

// arHelp is the Arabic half of --help; the English block and the flag list follow it.
const arHelp = `httptime — تفصيل زمن الطلب

بيقيس DNS والاتصال و TLS وأول بايت والطلب كله، ويكرّره كذا مرة ويطلعهم جدول.

الاستخدام:
  httptime [flags] <url>

أمثلة:
  httptime https://example.com
  httptime --count 10 --method HEAD https://example.com
  httptime --json http://192.168.1.10:8080/

الخيارات:
  --count N       كام مرة يطلب اللينك (افتراضي 5)
  --method M      طريقة HTTP (افتراضي GET)
  --timeout D     مهلة كل محاولة (افتراضي 15s)
  --json          خروج JSON بدل الجدول
  --version       يطبع الإصدار ويخرج
`
