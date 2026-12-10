// Command speedtest measures download and upload speed and latency.
package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
	"time"
)

const version = "1.0.0"

type report struct {
	Server        string   `json:"server"`
	LatencyMinMS  float64  `json:"latency_min_ms"`
	LatencyAvgMS  float64  `json:"latency_avg_ms"`
	JitterMS      float64  `json:"jitter_ms"`
	DownloadMbps  float64  `json:"download_mbps"`
	DownloadBytes int64    `json:"download_bytes"`
	DownloadSecs  float64  `json:"download_seconds"`
	UploadMbps    float64  `json:"upload_mbps"`
	UploadBytes   int64    `json:"upload_bytes"`
	UploadSecs    float64  `json:"upload_seconds"`
	Errors        []string `json:"errors,omitempty"`
}

func main() {
	base := flag.String("url", "https://speed.cloudflare.com", "speed test endpoint")
	downMB := flag.Int("down", 25, "megabytes to download")
	upMB := flag.Int("up", 10, "megabytes to upload")
	timeout := flag.Duration("timeout", 60*time.Second, "timeout per transfer")
	skipDown := flag.Bool("no-download", false, "skip the download test")
	skipUp := flag.Bool("no-upload", false, "skip the upload test")
	asJSON := flag.Bool("json", false, "print JSON instead of a table")
	flag.Usage = func() {
		fmt.Fprintf(os.Stderr, arHelp)
		fmt.Fprintf(os.Stderr, "usage: speedtest [flags]\n\n")
		fmt.Fprintf(os.Stderr, "Measure latency, download speed and upload speed against a public endpoint.\n\n")
		fmt.Fprintf(os.Stderr, "examples:\n")
		fmt.Fprintf(os.Stderr, "  speedtest\n")
		fmt.Fprintf(os.Stderr, "  speedtest --down 50 --up 20\n")
		fmt.Fprintf(os.Stderr, "  speedtest --json\n\n")
		fmt.Fprintf(os.Stderr, "flags:\n")
		flag.PrintDefaults()
	}
	showVersion := flag.Bool("version", false, "print version and exit")
	flag.Parse()

	if *showVersion {
		fmt.Printf("termforge speedtest %s\n", version)
		return
	}
	baseURL := strings.TrimRight(*base, "/")
	rep := report{Server: baseURL}
	client := &http.Client{Timeout: *timeout}
	progress := isTerminal(os.Stderr)

	if !*asJSON {
		fmt.Printf("Term Forge speedtest %s\nserver %s\n\n", version, baseURL)
	}

	// Latency: one warm connection, so the numbers are round trips and not
	// TLS handshakes. Jitter is the average change between consecutive samples.
	latClient := &http.Client{Timeout: *timeout, Transport: &http.Transport{MaxIdleConnsPerHost: 1}}
	warm, err := latClient.Get(baseURL + "/__down?bytes=0")
	if err != nil {
		rep.Errors = append(rep.Errors, "latency: "+err.Error())
	} else {
		io.Copy(io.Discard, warm.Body)
		warm.Body.Close()
	}
	var rtts []float64
	for i := 0; i < 6 && err == nil; i++ {
		start := time.Now()
		resp, rerr := latClient.Get(baseURL + "/__down?bytes=0")
		if rerr != nil {
			rep.Errors = append(rep.Errors, "latency: "+rerr.Error())
			break
		}
		io.Copy(io.Discard, resp.Body)
		resp.Body.Close()
		rtts = append(rtts, float64(time.Since(start).Microseconds())/1000)
	}
	if len(rtts) > 0 {
		min, sum := rtts[0], 0.0
		for _, v := range rtts {
			if v < min {
				min = v
			}
			sum += v
		}
		jitter := 0.0
		if len(rtts) > 1 {
			for i := 1; i < len(rtts); i++ {
				d := rtts[i] - rtts[i-1]
				if d < 0 {
					d = -d
				}
				jitter += d
			}
			jitter /= float64(len(rtts) - 1)
		}
		rep.LatencyMinMS = round1(min)
		rep.LatencyAvgMS = round1(sum / float64(len(rtts)))
		rep.JitterMS = round1(jitter)
		if !*asJSON {
			fmt.Printf("latency   min %.1f ms   avg %.1f ms   jitter %.1f ms  (%d round trips)\n",
				rep.LatencyMinMS, rep.LatencyAvgMS, rep.JitterMS, len(rtts))
		}
	}

	if !*skipDown {
		bytesWanted := int64(*downMB) * 1000 * 1000
		start := time.Now()
		resp, err := client.Get(fmt.Sprintf("%s/__down?bytes=%d", baseURL, bytesWanted))
		if err != nil {
			rep.Errors = append(rep.Errors, "download: "+err.Error())
			fmt.Fprintf(os.Stderr, "download failed: %v\n", err)
		} else {
			var got int64
			buf := make([]byte, 64<<10)
			last := time.Now()
			for {
				n, err := resp.Body.Read(buf)
				got += int64(n)
				if progress && time.Since(last) > 200*time.Millisecond {
					last = time.Now()
					elapsed := time.Since(start).Seconds()
					fmt.Fprintf(os.Stderr, "\r  download %s / %s   %.1f Mbps   ",
						humanBytes(got), humanBytes(bytesWanted), mbps(got, elapsed))
				}
				if err != nil {
					break
				}
			}
			resp.Body.Close()
			if progress {
				fmt.Fprint(os.Stderr, "\r"+strings.Repeat(" ", 72)+"\r")
			}
			secs := time.Since(start).Seconds()
			rep.DownloadBytes = got
			rep.DownloadSecs = round2(secs)
			rep.DownloadMbps = round1(mbps(got, secs))
			if !*asJSON {
				fmt.Printf("download  %s in %.2fs   %.1f Mbps\n", humanBytes(got), secs, rep.DownloadMbps)
			}
		}
	}

	if !*skipUp {
		bytesWanted := int64(*upMB) * 1000 * 1000
		body := &zeroReader{remaining: bytesWanted}
		req, err := http.NewRequest(http.MethodPost, baseURL+"/__up", body)
		if err != nil {
			fmt.Fprintf(os.Stderr, "upload: %v\n", err)
			os.Exit(1)
		}
		req.ContentLength = bytesWanted
		req.Header.Set("Content-Type", "application/octet-stream")
		start := time.Now()
		resp, err := client.Do(req)
		if err != nil {
			rep.Errors = append(rep.Errors, "upload: "+err.Error())
			fmt.Fprintf(os.Stderr, "upload failed: %v\n", err)
		} else {
			io.Copy(io.Discard, resp.Body)
			resp.Body.Close()
			secs := time.Since(start).Seconds()
			rep.UploadBytes = body.sent
			rep.UploadSecs = round2(secs)
			rep.UploadMbps = round1(mbps(body.sent, secs))
			if !*asJSON {
				fmt.Printf("upload    %s in %.2fs   %.1f Mbps\n", humanBytes(body.sent), secs, rep.UploadMbps)
			}
		}
	}

	if *asJSON {
		enc := json.NewEncoder(os.Stdout)
		enc.SetIndent("", "  ")
		enc.Encode(rep)
		return
	}
	if len(rep.Errors) > 0 {
		fmt.Printf("\nproblems: %s\n", strings.Join(rep.Errors, "; "))
		os.Exit(1)
	}
}

type zeroReader struct {
	remaining int64
	sent      int64
}

func (z *zeroReader) Read(p []byte) (int, error) {
	if z.remaining <= 0 {
		return 0, io.EOF
	}
	n := int64(len(p))
	if n > z.remaining {
		n = z.remaining
	}
	for i := int64(0); i < n; i++ {
		p[i] = 0
	}
	z.remaining -= n
	z.sent += n
	return int(n), nil
}

func mbps(bytes int64, secs float64) float64 {
	if secs <= 0 {
		return 0
	}
	return float64(bytes) * 8 / secs / 1e6
}

func round1(f float64) float64 { return float64(int(f*10+0.5)) / 10 }
func round2(f float64) float64 { return float64(int(f*100+0.5)) / 100 }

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

var _ = errors.New

// arHelp is the Arabic half of --help; the English block and the flag list follow it.
const arHelp = `speedtest — سرعة النت من الترمنس

بيقيس زمن الاستجابة وسرعة التنزيل وسرعة الرفع مع سيرفر عام.

الاستخدام:
  speedtest [flags]

أمثلة:
  speedtest
  speedtest --down 50 --up 20
  speedtest --json

الخيارات:
  --down N         ميجابايت تتنزّل (افتراضي 25)
  --up N           ميجابايت تترفع (افتراضي 10)
  --no-download    من غير اختبار التنزيل
  --no-upload      من غير اختبار الرفع
  --url URL        سيرفر الاختبار (افتراضي https://speed.cloudflare.com)
  --timeout D      مهلة كل نقل (افتراضي 1m0s)
  --json           خروج JSON بدل الجدول
  --version        يطبع الإصدار ويخرج
`
