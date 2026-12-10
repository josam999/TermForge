// Command netcheck lists local addresses, tests host:port reachability and scans ports.
package main

import (
	"errors"
	"flag"
	"fmt"
	"net"
	"os"
	"sort"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
)

const version = "1.0.0"

func main() {
	scanHost := flag.String("scan", "", "scan every port of this host")
	ports := flag.String("ports", "22,80,443,8080", "ports to scan: comma list and ranges, e.g. 22,80,8000-8010")
	timeout := flag.Duration("timeout", 700*time.Millisecond, "timeout per connection")
	workers := flag.Int("workers", 128, "parallel connections")
	maxPorts := flag.Int("max-ports", 4096, "refuse to scan more ports than this")
	flag.Usage = func() {
		fmt.Fprintf(os.Stderr, arHelp)
		fmt.Fprintf(os.Stderr, "usage: netcheck [flags] [host:port ...]\n\n")
		fmt.Fprintf(os.Stderr, "With no arguments it lists the local addresses and the default gateway.\n")
		fmt.Fprintf(os.Stderr, "With host:port arguments it tests each one.\n")
		fmt.Fprintf(os.Stderr, "With --scan it scans a host's ports.\n\n")
		fmt.Fprintf(os.Stderr, "examples:\n")
		fmt.Fprintf(os.Stderr, "  netcheck\n")
		fmt.Fprintf(os.Stderr, "  netcheck 192.168.1.1:80 192.168.1.1:22\n")
		fmt.Fprintf(os.Stderr, "  netcheck --scan 192.168.1.1 --ports 1-1024\n\n")
		fmt.Fprintf(os.Stderr, "flags:\n")
		flag.PrintDefaults()
	}
	showVersion := flag.Bool("version", false, "print version and exit")
	flag.Parse()

	if *showVersion {
		fmt.Printf("termforge netcheck %s\n", version)
		return
	}

	switch {
	case *scanHost != "":
		os.Exit(scan(*scanHost, *ports, *timeout, *workers, *maxPorts))
	case flag.NArg() > 0:
		os.Exit(testHosts(flag.Args(), *timeout))
	default:
		os.Exit(listLocal())
	}
}

func listLocal() int {
	fmt.Printf("Term Forge netcheck %s\n\n", version)
	ifaces, err := net.Interfaces()
	if err != nil {
		fmt.Fprintf(os.Stderr, "netcheck: list interfaces: %v\n", err)
		return 1
	}
	fmt.Printf("%-12s %-8s %-18s %-17s %s\n", "IFACE", "STATE", "ADDRESS", "MAC", "MTU")
	for _, iface := range ifaces {
		state := "down"
		if iface.Flags&net.FlagUp != 0 {
			state = "up"
		}
		if iface.Flags&net.FlagLoopback != 0 {
			state += ",loop"
		}
		addrs, _ := iface.Addrs()
		mac := iface.HardwareAddr.String()
		if mac == "" {
			mac = "-"
		}
		printed := false
		for _, a := range addrs {
			ipnet, ok := a.(*net.IPNet)
			if !ok || ipnet.IP.To4() == nil {
				continue
			}
			fmt.Printf("%-12s %-8s %-18s %-17s %d\n", iface.Name, state, ipnet.String(), mac, iface.MTU)
			printed = true
		}
		if !printed && iface.Flags&net.FlagUp != 0 && iface.Flags&net.FlagLoopback == 0 {
			fmt.Printf("%-12s %-8s %-18s %-17s %d\n", iface.Name, state, "(no IPv4)", mac, iface.MTU)
		}
	}
	if gw := defaultGateway(); gw != "" {
		fmt.Printf("\ndefault gateway %s\n", gw)
		start := time.Now()
		conn, err := net.DialTimeout("tcp", net.JoinHostPort(gw, "80"), 700*time.Millisecond)
		if err == nil {
			conn.Close()
			fmt.Printf("gateway reachable on port 80 (%s)\n", fmtDur(time.Since(start)))
		} else if isRefused(err) {
			fmt.Printf("gateway answered, port 80 closed (%s)\n", fmtDur(time.Since(start)))
		} else {
			fmt.Printf("gateway not reachable on port 80: %v\n", shortErr(err))
		}
	}
	return 0
}

func defaultGateway() string {
	data, err := os.ReadFile("/proc/net/route")
	if err != nil {
		return ""
	}
	lines := strings.Split(string(data), "\n")
	for _, line := range lines[1:] {
		fields := strings.Fields(line)
		if len(fields) < 4 || fields[1] != "00000000" {
			continue
		}
		hex := fields[2]
		if len(hex) != 8 {
			continue
		}
		b := make([]byte, 4)
		for i := 0; i < 4; i++ {
			v, err := strconv.ParseUint(hex[i*2:i*2+2], 16, 8)
			if err != nil {
				return ""
			}
			b[3-i] = byte(v)
		}
		return net.IP(b).String()
	}
	return ""
}

func testHosts(targets []string, timeout time.Duration) int {
	bad := 0
	for _, t := range targets {
		host, port, err := net.SplitHostPort(t)
		if err != nil {
			fmt.Printf("FAIL  %-28s not host:port\n", t)
			bad++
			continue
		}
		start := time.Now()
		conn, err := net.DialTimeout("tcp", net.JoinHostPort(host, port), timeout)
		elapsed := fmtDur(time.Since(start))
		switch {
		case err == nil:
			local := conn.LocalAddr().String()
			conn.Close()
			fmt.Printf("OK    %-28s open in %-7s from %s\n", t, elapsed, local)
		case isRefused(err):
			fmt.Printf("FAIL  %-28s host answered, port closed (%s)\n", t, elapsed)
			bad++
		case isTimeout(err):
			fmt.Printf("FAIL  %-28s timed out after %s (filtered or host down)\n", t, timeout)
			bad++
		default:
			fmt.Printf("FAIL  %-28s %v\n", t, shortErr(err))
			bad++
		}
	}
	return boolInt(bad > 0)
}

func scan(host, portSpec string, timeout time.Duration, workers, maxPorts int) int {
	portList, err := parsePorts(portSpec)
	if err != nil {
		fmt.Fprintf(os.Stderr, "netcheck: %v\n", err)
		return 2
	}
	if len(portList) > maxPorts {
		fmt.Fprintf(os.Stderr, "netcheck: %d ports is more than --max-ports %d\n", len(portList), maxPorts)
		return 2
	}
	if workers < 1 {
		workers = 1
	}
	if workers > 512 {
		workers = 512
	}
	fmt.Printf("scanning %s, %d ports, %d workers, %s timeout\n", host, len(portList), workers, timeout)

	type result struct {
		port int
		ms   int64
	}
	jobs := make(chan int)
	var mu sync.Mutex
	var open []result
	var wg sync.WaitGroup
	start := time.Now()
	for i := 0; i < workers; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for p := range jobs {
				t0 := time.Now()
				conn, err := net.DialTimeout("tcp", net.JoinHostPort(host, strconv.Itoa(p)), timeout)
				if err == nil {
					conn.Close()
					mu.Lock()
					open = append(open, result{port: p, ms: time.Since(t0).Milliseconds()})
					mu.Unlock()
					fmt.Printf("  open  %5d  %s\n", p, fmtDur(time.Since(t0)))
				}
			}
		}()
	}
	for _, p := range portList {
		jobs <- p
	}
	close(jobs)
	wg.Wait()
	elapsed := fmtDur(time.Since(start))
	sort.Slice(open, func(i, j int) bool { return open[i].port < open[j].port })
	fmt.Printf("\n%d open of %d ports scanned in %s\n", len(open), len(portList), elapsed)
	if len(open) == 0 {
		fmt.Printf("nothing answered; the host may be down, or a firewall is dropping probes\n")
	}
	return 0
}

func parsePorts(spec string) ([]int, error) {
	seen := map[int]bool{}
	var out []int
	for _, part := range strings.Split(spec, ",") {
		part = strings.TrimSpace(part)
		if part == "" {
			continue
		}
		if strings.Contains(part, "-") {
			ends := strings.SplitN(part, "-", 2)
			lo, err1 := strconv.Atoi(strings.TrimSpace(ends[0]))
			hi, err2 := strconv.Atoi(strings.TrimSpace(ends[1]))
			if err1 != nil || err2 != nil {
				return nil, fmt.Errorf("bad port range %q", part)
			}
			if lo > hi {
				lo, hi = hi, lo
			}
			if lo < 1 || hi > 65535 {
				return nil, fmt.Errorf("port range %q is outside 1-65535", part)
			}
			for p := lo; p <= hi; p++ {
				if !seen[p] {
					seen[p] = true
					out = append(out, p)
				}
			}
			continue
		}
		p, err := strconv.Atoi(part)
		if err != nil || p < 1 || p > 65535 {
			return nil, fmt.Errorf("bad port %q", part)
		}
		if !seen[p] {
			seen[p] = true
			out = append(out, p)
		}
	}
	if len(out) == 0 {
		return nil, errors.New("no ports given")
	}
	return out, nil
}

// fmtDur prints sub-second durations in milliseconds.
func fmtDur(d time.Duration) string {
	if d < time.Second {
		return fmt.Sprintf("%.1fms", float64(d.Microseconds())/1000)
	}
	return d.Round(10 * time.Millisecond).String()
}

func isRefused(err error) bool {
	return errors.Is(err, syscall.ECONNREFUSED)
}

func isTimeout(err error) bool {
	var ne net.Error
	return errors.Is(err, os.ErrDeadlineExceeded) || (errors.As(err, &ne) && ne.Timeout())
}

func shortErr(err error) error {
	var ne net.Error
	if errors.As(err, &ne) && ne.Timeout() {
		return errors.New("timeout")
	}
	return err
}

func boolInt(b bool) int {
	if b {
		return 1
	}
	return 0
}

// arHelp is the Arabic half of --help; the English block and the flag list follow it.
const arHelp = `netcheck — عناوين الجهاز واختبار البورتات

من غير أي حاجة: بيوريك عناوين الجهاز والجيت واي.
بـ host:port: بيختبر كل واحد فيهم.
بـ --scan: بيمسح بورتات جهاز.

الاستخدام:
  netcheck [flags] [host:port ...]

أمثلة:
  netcheck
  netcheck 192.168.1.1:80 192.168.1.1:22
  netcheck --scan 192.168.1.1 --ports 1-1024

الخيارات:
  --scan HOST      يمسح بورتات الجهاز ده
  --ports LIST     البورتات: قايمة ومدى، مثال 22,80,8000-8010 (افتراضي 22,80,443,8080)
  --max-ports N    يرفض يمسح أكتر من كده (افتراضي 4096)
  --timeout D      مهلة كل اتصال (افتراضي 700ms)
  --workers N      اتصالات متوازية (افتراضي 128)
  --version        يطبع الإصدار ويخرج
`
