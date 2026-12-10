// Command fetch downloads files with resume, retries and progress.
package main

import (
	"errors"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"path"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"
)

const version = "1.0.0"

func main() {
	out := flag.String("out", "", "output file, or output folder for several URLs")
	concurrency := flag.Int("concurrency", 4, "how many URLs to download at once")
	retries := flag.Int("retries", 3, "retries per URL after the first attempt")
	timeout := flag.Duration("timeout", 60*time.Second, "timeout for connecting and for a stalled transfer")
	quiet := flag.Bool("quiet", false, "no progress lines, only results")
	flag.Usage = func() {
		fmt.Fprintf(os.Stderr, arHelp)
		fmt.Fprintf(os.Stderr, "usage: fetch [flags] <url> [url ...]\n\n")
		fmt.Fprintf(os.Stderr, "Download files, resuming a partial file with an HTTP Range request when one exists.\n\n")
		fmt.Fprintf(os.Stderr, "examples:\n")
		fmt.Fprintf(os.Stderr, "  fetch https://example.com/big.iso\n")
		fmt.Fprintf(os.Stderr, "  fetch --out ~/Downloads --concurrency 3 URL1 URL2 URL3\n")
		fmt.Fprintf(os.Stderr, "  fetch --out report.pdf https://example.com/report\n\n")
		fmt.Fprintf(os.Stderr, "flags go before the URLs: fetch --out x.zip https://...\n\n")
		fmt.Fprintf(os.Stderr, "flags:\n")
		flag.PrintDefaults()
	}
	showVersion := flag.Bool("version", false, "print version and exit")
	flag.Parse()

	if *showVersion {
		fmt.Printf("termforge fetch %s\n", version)
		return
	}
	urls := flag.Args()
	for _, arg := range urls {
		if strings.HasPrefix(arg, "-") {
			fmt.Fprintf(os.Stderr, "fetch: %q looks like a flag after a URL / الخيارات لازم تيجي قبل اللينك\n", arg)
			fmt.Fprintf(os.Stderr, "       fetch --out FILE <url>   not   fetch <url> --out FILE\n")
			os.Exit(2)
		}
	}
	if len(urls) == 0 {
		flag.Usage()
		os.Exit(2)
	}
	if *concurrency < 1 {
		*concurrency = 1
	}
	if *retries < 0 {
		*retries = 0
	}

	jobs := make([]job, 0, len(urls))
	used := map[string]bool{}
	for _, raw := range urls {
		jobs = append(jobs, job{url: raw, out: uniqueName(targetPath(raw, *out, len(urls)), used)})
	}
	if *concurrency > len(jobs) {
		*concurrency = len(jobs)
	}

	fmt.Printf("Term Forge fetch %s - %d file(s), %d at a time\n\n", version, len(jobs), *concurrency)

	work := make(chan job)
	var mu sync.Mutex
	var failures int
	var wg sync.WaitGroup
	showProgress := !*quiet && isTerminal(os.Stderr) && len(jobs) == 1
	for i := 0; i < *concurrency && i < len(jobs); i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for j := range work {
				if err := download(j, *retries, *timeout, showProgress); err != nil {
					mu.Lock()
					failures++
					mu.Unlock()
					fmt.Fprintf(os.Stderr, "FAILED %s: %v\n", j.url, err)
				}
			}
		}()
	}
	for _, j := range jobs {
		work <- j
	}
	close(work)
	wg.Wait()

	if failures > 0 {
		fmt.Printf("\n%d of %d downloads failed\n", failures, len(jobs))
		os.Exit(1)
	}
	fmt.Printf("\nall %d downloads finished\n", len(jobs))
}

type job struct {
	url string
	out string
}

// uniqueName keeps two URLs that end in the same file name from overwriting
// each other: the second one becomes name-2, then name-3, and so on.
func uniqueName(p string, used map[string]bool) string {
	if !used[p] {
		used[p] = true
		return p
	}
	dir, base := filepath.Split(p)
	ext := filepath.Ext(base)
	stem := strings.TrimSuffix(base, ext)
	for i := 2; ; i++ {
		cand := filepath.Join(dir, fmt.Sprintf("%s-%d%s", stem, i, ext))
		if !used[cand] {
			used[cand] = true
			return cand
		}
	}
}

func targetPath(rawURL, out string, count int) string {
	name := "download.bin"
	if u, err := url.Parse(rawURL); err == nil {
		if base := path.Base(u.Path); base != "." && base != "/" && base != "" {
			name = base
		}
	}
	if out == "" {
		return name
	}
	if count > 1 || strings.HasSuffix(out, "/") {
		return filepath.Join(out, name)
	}
	if fi, err := os.Stat(out); err == nil && fi.IsDir() {
		return filepath.Join(out, name)
	}
	return out
}

func download(j job, retries int, timeout time.Duration, showProgress bool) error {
	if err := os.MkdirAll(filepath.Dir(j.out), 0o755); err != nil && filepath.Dir(j.out) != "." {
		return err
	}
	var lastErr error
	for attempt := 0; attempt <= retries; attempt++ {
		if attempt > 0 {
			wait := time.Duration(attempt) * 2 * time.Second
			fmt.Fprintf(os.Stderr, "  retry %d/%d for %s in %s (%v)\n", attempt, retries, filepath.Base(j.out), wait, lastErr)
			time.Sleep(wait)
		}
		done, err := attemptDownload(j, timeout, showProgress)
		if err == nil {
			return nil
		}
		lastErr = err
		if errors.Is(err, errFatal) {
			return err
		}
		_ = done
	}
	return lastErr
}

var errFatal = errors.New("fatal")

// attemptDownload performs one request, resuming from the size of the file on disk.
func attemptDownload(j job, timeout time.Duration, showProgress bool) (int64, error) {
	var have int64
	if fi, err := os.Stat(j.out); err == nil {
		have = fi.Size()
	}

	req, err := http.NewRequest(http.MethodGet, j.url, nil)
	if err != nil {
		return have, fmt.Errorf("%w: %v", errFatal, err)
	}
	req.Header.Set("User-Agent", "TermForge-fetch/"+version)
	if have > 0 {
		req.Header.Set("Range", fmt.Sprintf("bytes=%d-", have))
	}

	client := &http.Client{Transport: &http.Transport{
		DialContext:           (&net.Dialer{Timeout: timeout}).DialContext,
		TLSHandshakeTimeout:   timeout,
		ResponseHeaderTimeout: timeout,
		DisableKeepAlives:     true,
	}}
	resp, err := client.Do(req)
	if err != nil {
		return have, err
	}
	defer resp.Body.Close()

	switch {
	case resp.StatusCode == http.StatusRequestedRangeNotSatisfiable:
		// Already complete: the server says the range starts past the end.
		fmt.Printf("  ok    %-32s already complete (%s)\n", filepath.Base(j.out), humanBytes(have))
		return have, nil
	case resp.StatusCode == http.StatusPartialContent:
		start, total, ok := parseContentRange(resp.Header.Get("Content-Range"))
		if !ok || start != have {
			// Server resumed at a different offset: start over.
			have = 0
		}
		_ = total
	case resp.StatusCode == http.StatusOK:
		have = 0 // server ignored the range, so rewrite the file
	case resp.StatusCode >= 500:
		// Worth retrying: the server is having a bad moment.
		return have, fmt.Errorf("HTTP %d %s", resp.StatusCode, resp.Status)
	case resp.StatusCode >= 400:
		return have, fmt.Errorf("%w: HTTP %d %s", errFatal, resp.StatusCode, resp.Status)
	}

	flags := os.O_CREATE | os.O_WRONLY
	if have > 0 {
		flags |= os.O_APPEND
	} else {
		flags |= os.O_TRUNC
	}
	f, err := os.OpenFile(j.out, flags, 0o644)
	if err != nil {
		return have, fmt.Errorf("%w: %v", errFatal, err)
	}
	defer f.Close()

	total := int64(-1)
	if resp.ContentLength > 0 {
		total = have + resp.ContentLength
	}

	start := time.Now()
	w := &progressWriter{dst: f, label: filepath.Base(j.out), total: total, done: have, start: start, last: start, enabled: showProgress}
	if have > 0 && showProgress {
		fmt.Fprintf(os.Stderr, "\r  resuming %s at %s\n", filepath.Base(j.out), humanBytes(have))
	}
	n, err := io.Copy(w, resp.Body)
	w.finish()
	if err != nil {
		return have + n, err
	}
	took := time.Since(start)
	rate := float64(have+n) / took.Seconds()
	fmt.Printf("  ok    %-32s %-10s in %-8s %s/s%s\n", filepath.Base(j.out), humanBytes(have+n),
		took.Round(time.Millisecond), humanBytes(int64(rate)), resumedNote(have))
	return have + n, nil
}

func resumedNote(resumedFrom int64) string {
	if resumedFrom > 0 {
		return fmt.Sprintf("  (resumed from %s)", humanBytes(resumedFrom))
	}
	return ""
}

func parseContentRange(h string) (start, total int64, ok bool) {
	// bytes 100-199/200
	if !strings.HasPrefix(h, "bytes ") {
		return 0, 0, false
	}
	rest := strings.TrimPrefix(h, "bytes ")
	slash := strings.Index(rest, "/")
	if slash < 0 {
		return 0, 0, false
	}
	rangePart, totalPart := rest[:slash], rest[slash+1:]
	dash := strings.Index(rangePart, "-")
	if dash < 0 {
		return 0, 0, false
	}
	s, err := strconv.ParseInt(strings.TrimSpace(rangePart[:dash]), 10, 64)
	if err != nil {
		return 0, 0, false
	}
	t := int64(-1)
	if totalPart != "*" {
		if v, err := strconv.ParseInt(strings.TrimSpace(totalPart), 10, 64); err == nil {
			t = v
		}
	}
	return s, t, true
}

type progressWriter struct {
	dst     io.Writer
	label   string
	total   int64
	done    int64
	start   time.Time
	last    time.Time
	enabled bool
	printed bool
}

func (p *progressWriter) Write(b []byte) (int, error) {
	n, err := p.dst.Write(b)
	p.done += int64(n)
	if p.enabled && time.Since(p.last) > 120*time.Millisecond {
		p.last = time.Now()
		p.print()
	}
	return n, err
}

func (p *progressWriter) print() {
	p.printed = true
	elapsed := time.Since(p.start).Seconds()
	rate := 0.0
	if elapsed > 0 {
		rate = float64(p.done) / elapsed
	}
	if p.total > 0 {
		fmt.Fprintf(os.Stderr, "\r  %-28s %5.1f%%  %s / %s  %s/s   ",
			truncate(p.label, 28), float64(p.done)/float64(p.total)*100, humanBytes(p.done), humanBytes(p.total), humanBytes(int64(rate)))
		return
	}
	fmt.Fprintf(os.Stderr, "\r  %-28s %s  %s/s   ", truncate(p.label, 28), humanBytes(p.done), humanBytes(int64(rate)))
}

func (p *progressWriter) finish() {
	if p.printed {
		fmt.Fprint(os.Stderr, "\r"+strings.Repeat(" ", 78)+"\r")
	}
}

func truncate(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return s[:n-1] + "…"
}

func humanBytes(n int64) string {
	const unit = 1024
	if n < unit {
		return fmt.Sprintf("%d B", n)
	}
	div, exp := int64(unit), 0
	for m := n / unit; m >= unit; m /= unit {
		div *= unit
		exp++
	}
	return fmt.Sprintf("%.1f %cB", float64(n)/float64(div), "KMGTPE"[exp])
}

func isTerminal(f *os.File) bool {
	fi, err := f.Stat()
	if err != nil {
		return false
	}
	return fi.Mode()&os.ModeCharDevice != 0
}

// arHelp is the Arabic half of --help; the English block and the flag list follow it.
const arHelp = `fetch — تنزيل ملفات من الترمنس

بينزّل لينك أو أكتر، ولو الملف موجود ناقص بيكمّل من نص الطريق (Range)،
وبيعيد المحاولة لو الاتصال قطع، وبينزّل كذا لينك في نفس الوقت.

الاستخدام:
  fetch [flags] <url> [url ...]

أمثلة:
  fetch https://example.com/big.iso
  fetch --out ~/Downloads --concurrency 3 URL1 URL2 URL3
  fetch --out report.pdf https://example.com/report

الخيارات:
  --out PATH        ملف الخروج، أو مجلد لو أكتر من لينك
  --concurrency N   كام لينك في نفس الوقت (افتراضي 4)
  --retries N       محاولات إضافية بعد الأولى (افتراضي 3)
  --timeout D       مهلة الاتصال والتحميل الواقف (افتراضي 1m0s)
  --quiet           النتايج بس، من غير سطر التقدم
  --version         يطبع الإصدار ويخرج

خلي الخيارات قبل اللينك:  fetch --out x.zip https://...
`
