// Command uptime watches URLs and reports status code, response time and outages.
package main

import (
	"context"
	"flag"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/signal"
	"strings"
	"sync"
	"syscall"
	"time"
)

const version = "1.0.0"

type target struct {
	url      string
	known    bool
	up       bool
	checks   int
	good     int
	total    time.Duration
	lastCode int
	lastErr  string
	downFor  int
}

type check struct {
	code int
	ms   time.Duration
	err  error
}

func main() {
	interval := flag.String("interval", "30s", "seconds between rounds, or a duration like 90s")
	timeout := flag.Duration("timeout", 10*time.Second, "timeout per request")
	once := flag.Bool("once", false, "check once and exit, non-zero if any URL is down")
	quiet := flag.Bool("quiet", false, "only print state changes and the final summary")
	flag.Usage = func() {
		fmt.Fprintf(os.Stderr, arHelp)
		fmt.Fprintf(os.Stderr, "usage: uptime [flags] <url> [url ...]\n\n")
		fmt.Fprintf(os.Stderr, "Check each URL, print its status code and response time, and shout when one\n")
		fmt.Fprintf(os.Stderr, "goes down and when it comes back.\n\n")
		fmt.Fprintf(os.Stderr, "examples:\n")
		fmt.Fprintf(os.Stderr, "  uptime https://example.com\n")
		fmt.Fprintf(os.Stderr, "  uptime --interval 10s --timeout 3s https://a.example https://b.example\n")
		fmt.Fprintf(os.Stderr, "  uptime --once https://example.com && echo all good\n\n")
		fmt.Fprintf(os.Stderr, "flags:\n")
		flag.PrintDefaults()
	}
	showVersion := flag.Bool("version", false, "print version and exit")
	flag.Parse()

	if *showVersion {
		fmt.Printf("termforge uptime %s\n", version)
		return
	}
	urls := flag.Args()
	if len(urls) == 0 {
		flag.Usage()
		os.Exit(2)
	}
	for i, u := range urls {
		if !strings.HasPrefix(u, "http://") && !strings.HasPrefix(u, "https://") {
			urls[i] = "https://" + u
		}
	}
	gap, err := parseInterval(*interval)
	if err != nil {
		fmt.Fprintf(os.Stderr, "uptime: %v\n", err)
		os.Exit(2)
	}

	targets := make([]*target, len(urls))
	for i, u := range urls {
		targets[i] = &target{url: u}
	}
	client := &http.Client{Timeout: *timeout}

	if *once {
		fmt.Printf("Term Forge uptime %s - single check, timeout %s\n\n", version, *timeout)
	} else {
		fmt.Printf("Term Forge uptime %s - watching %d URL(s) every %s, timeout %s\n\n", version, len(urls), gap, *timeout)
	}

	stop := make(chan os.Signal, 1)
	signal.Notify(stop, os.Interrupt, syscall.SIGTERM)
	done := make(chan struct{})
	go func() {
		<-stop
		close(done)
	}()

	round := func() bool {
		results := make([]check, len(targets))
		var wg sync.WaitGroup
		for i, t := range targets {
			wg.Add(1)
			go func(i int, url string) {
				defer wg.Done()
				results[i] = probe(client, url)
			}(i, t.url)
		}
		wg.Wait()
		allUp := true
		for i, t := range targets {
			if !report(t, results[i], *quiet) {
				allUp = false
			}
		}
		return allUp
	}

	if *once {
		if round() {
			fmt.Println("\nall URLs are up")
			return
		}
		fmt.Println("\nsome URLs are down")
		os.Exit(1)
	}

	ticker := time.NewTicker(gap)
	defer ticker.Stop()
	round()
	for {
		select {
		case <-done:
			summarize(targets)
			return
		case <-ticker.C:
			round()
		}
	}
}

func probe(client *http.Client, url string) check {
	start := time.Now()
	req, err := http.NewRequestWithContext(context.Background(), http.MethodGet, url, nil)
	if err != nil {
		return check{err: err, ms: time.Since(start)}
	}
	req.Header.Set("User-Agent", "TermForge-uptime/"+version)
	resp, err := client.Do(req)
	if err != nil {
		return check{err: err, ms: time.Since(start)}
	}
	io.Copy(io.Discard, io.LimitReader(resp.Body, 64<<10))
	resp.Body.Close()
	return check{code: resp.StatusCode, ms: time.Since(start)}
}

// report prints one line and returns whether this URL counts as up.
func report(t *target, c check, quiet bool) bool {
	now := time.Now().Format("15:04:05")
	t.checks++
	up := c.err == nil && c.code < 400
	if up {
		t.good++
	}
	t.total += c.ms

	detail := ""
	if c.err != nil {
		detail = shortErr(c.err)
		t.lastErr = detail
		t.lastCode = 0
	} else {
		detail = fmt.Sprintf("%d", c.code)
		t.lastCode = c.code
		t.lastErr = ""
	}
	took := fmtDur(c.ms)

	switch {
	case !t.known:
		t.known, t.up = true, up
		if up {
			fmt.Printf("%s  UP    %s  %s  %s\n", now, t.url, detail, took)
		} else {
			fmt.Printf("%s  DOWN  %s  %s  %s   <- down now\n", now, t.url, detail, took)
		}
	case t.up && !up:
		t.up = false
		t.downFor = 0
		fmt.Printf("%s  ***** DOWN: %s  %s  %s *****\n", now, t.url, detail, took)
	case !t.up && up:
		fmt.Printf("%s  ***** BACK UP: %s  %s  %s  (was down for %d check(s)) *****\n",
			now, t.url, detail, took, t.downFor)
		t.up = true
	default:
		if !quiet {
			state := "UP   "
			if !up {
				state = "DOWN "
			}
			fmt.Printf("%s  %s %s  %s  %s\n", now, state, t.url, detail, took)
		}
	}
	if !t.up {
		t.downFor++
	}
	return up
}

func summarize(targets []*target) {
	fmt.Printf("\nsummary\n")
	for _, t := range targets {
		if t.checks == 0 {
			continue
		}
		state := "UP"
		if !t.up {
			state = "DOWN"
		}
		avg := time.Duration(0)
		if t.checks > 0 {
			avg = t.total / time.Duration(t.checks)
		}
		fmt.Printf("  %-4s %5.1f%% of %d checks  avg %s  %s\n",
			state, float64(t.good)/float64(t.checks)*100, t.checks, fmtDur(avg), t.url)
	}
}

func parseInterval(s string) (time.Duration, error) {
	if n, err := time.ParseDuration(s); err == nil {
		if n < time.Second {
			return 0, fmt.Errorf("interval must be at least 1s")
		}
		return n, nil
	}
	var secs int
	if _, err := fmt.Sscanf(s, "%d", &secs); err == nil && secs > 0 {
		return time.Duration(secs) * time.Second, nil
	}
	return 0, fmt.Errorf("bad interval %q (use 30s, 2m or a number of seconds)", s)
}

// shortErr turns a transport error into something readable in one column.
func shortErr(err error) string {
	msg := err.Error()
	switch {
	case strings.Contains(msg, "connection refused"):
		msg = "connection refused"
	case strings.Contains(msg, "no such host"):
		msg = "host not found"
	case strings.Contains(msg, "i/o timeout") || strings.Contains(msg, "deadline exceeded"):
		msg = "timed out"
	case strings.Contains(msg, "connection reset"):
		msg = "connection reset"
	case strings.Contains(msg, "certificate"):
		msg = "TLS certificate error"
	case strings.Contains(msg, "server gave HTTP response to HTTPS"):
		msg = "server is plain HTTP, not HTTPS"
	}
	if len(msg) > 60 {
		msg = msg[:57] + "..."
	}
	return msg
}

// fmtDur prints sub-second times in milliseconds, which is what a check feels like.
func fmtDur(d time.Duration) string {
	if d < time.Second {
		return fmt.Sprintf("%.1fms", float64(d.Microseconds())/1000)
	}
	return d.Round(10 * time.Millisecond).String()
}

// arHelp is the Arabic half of --help; the English block and the flag list follow it.
const arHelp = `uptime — راقب موقع واعرف امتى وقع

بيختبر كل لينك، ويطبع كود الحالة وزمن الرد، وبينبّه لما يقع ولما يرجع.

الاستخدام:
  uptime [flags] <url> [url ...]

أمثلة:
  uptime https://example.com
  uptime --interval 10s --timeout 3s https://a.example https://b.example
  uptime --once https://example.com && echo all good

الخيارات:
  --interval D     الوقت بين الدورات (افتراضي 30s)
  --once           مرة واحدة ويخرج، بكود مش صفر لو أي لينك واقع
  --quiet          التغييرات والملخص بس
  --timeout D      مهلة كل طلب (افتراضي 10s)
  --version        يطبع الإصدار ويخرج
`
