// Command lanmap lists the devices that answer on the local network.
package main

import (
	"context"
	"encoding/json"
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

type device struct {
	IP     string   `json:"ip"`
	MAC    string   `json:"mac,omitempty"`
	Host   string   `json:"host,omitempty"`
	Open   []int    `json:"open_ports,omitempty"`
	Refuse bool     `json:"refused,omitempty"`
	ARP    bool     `json:"arp,omitempty"`
	Via    []string `json:"evidence"`
}

func main() {
	cidr := flag.String("cidr", "", "subnet to scan, e.g. 192.168.1.0/24 (default: this machine's networks)")
	timeout := flag.Duration("timeout", 400*time.Millisecond, "timeout per probe")
	workers := flag.Int("workers", 96, "parallel probes")
	maxHosts := flag.Int("max-hosts", 1024, "refuse to scan more hosts than this")
	probeSpec := flag.String("ports", "22,80,443,53,445", "ports probed to find live hosts")
	noDNS := flag.Bool("no-dns", false, "skip reverse DNS lookups")
	asJSON := flag.Bool("json", false, "print JSON instead of a table")
	flag.Usage = func() {
		fmt.Fprintf(os.Stderr, arHelp)
		fmt.Fprintf(os.Stderr, "usage: lanmap [flags]\n\n")
		fmt.Fprintf(os.Stderr, "Show this machine's addresses, then sweep the local subnet and name the hosts\n")
		fmt.Fprintf(os.Stderr, "that answer, using TCP probes and the ARP table.\n\n")
		fmt.Fprintf(os.Stderr, "examples:\n")
		fmt.Fprintf(os.Stderr, "  lanmap\n")
		fmt.Fprintf(os.Stderr, "  lanmap --cidr 192.168.1.0/24 --ports 22,80,8080\n\n")
		fmt.Fprintf(os.Stderr, "flags:\n")
		flag.PrintDefaults()
	}
	showVersion := flag.Bool("version", false, "print version and exit")
	flag.Parse()

	if *showVersion {
		fmt.Printf("termforge lanmap %s\n", version)
		return
	}
	ports, err := parsePorts(*probeSpec)
	if err != nil {
		fmt.Fprintf(os.Stderr, "lanmap: %v\n", err)
		os.Exit(2)
	}

	subnets, localIPs, ownMACs := localSubnets(*cidr)
	if !*asJSON {
		fmt.Printf("Term Forge lanmap %s\n\n", version)
		for _, ip := range localIPs {
			fmt.Printf("this machine  %s\n", ip)
		}
		for _, s := range subnets {
			fmt.Printf("subnet        %s\n", s)
		}
		fmt.Println()
	}
	if len(subnets) == 0 {
		fmt.Fprintln(os.Stderr, "lanmap: no IPv4 network found")
		os.Exit(1)
	}

	var all []device
	for _, subnet := range subnets {
		hosts, note := hostsIn(subnet, *maxHosts)
		if !*asJSON && note != "" {
			fmt.Printf("%s\n", note)
		}
		if len(hosts) == 0 {
			continue
		}
		start := time.Now()
		found := sweep(hosts, ports, *timeout, *workers)
		arpTable := readARP()
		for i := range found {
			if mac, ok := arpTable[found[i].IP]; ok {
				found[i].MAC = mac
				found[i].ARP = true
				found[i].Via = append(found[i].Via, "arp")
			} else if mac, ok := ownMACs[found[i].IP]; ok {
				found[i].MAC = mac
				found[i].Via = append(found[i].Via, "self")
			}
			if !*noDNS {
				if name := lookupName(found[i].IP, 600*time.Millisecond); name != "" {
					found[i].Host = name
				}
			}
		}
		sort.Slice(found, func(a, b int) bool { return ipLess(found[a].IP, found[b].IP) })
		if !*asJSON {
			fmt.Printf("%d device(s) answered in %s\n\n", len(found), time.Since(start).Round(100*time.Millisecond))
			fmt.Printf("%-16s %-18s %-26s %s\n", "IP", "MAC", "HOST", "OPEN PORTS")
			for _, d := range found {
				mac := d.MAC
				if mac == "" {
					mac = "-"
				}
				host := d.Host
				if host == "" {
					host = "-"
				}
				open := "none (host answered)"
				if len(d.Open) > 0 {
					parts := make([]string, len(d.Open))
					for i, p := range d.Open {
						parts[i] = strconv.Itoa(p)
					}
					open = strings.Join(parts, ",")
				}
				fmt.Printf("%-16s %-18s %-26s %s\n", d.IP, mac, host, open)
			}
			fmt.Println()
		}
		all = append(all, found...)
	}

	if *asJSON {
		enc := json.NewEncoder(os.Stdout)
		enc.SetIndent("", "  ")
		enc.Encode(map[string]any{"devices": all, "subnets": subnets, "local_ips": localIPs})
		return
	}
	fmt.Println("warning: this list is partial. Phones and laptops sleep and drop off the network,")
	fmt.Println("firewalls silently drop probes, and a device only appears here once it has")
	fmt.Println("answered this machine. Devices that stay hidden are normal, not proof they are absent.")
}

func localSubnets(override string) ([]string, []string, map[string]string) {
	var subnets, ips []string
	own := map[string]string{}
	if override != "" {
		_, n, err := net.ParseCIDR(override)
		if err != nil {
			fmt.Fprintf(os.Stderr, "lanmap: bad --cidr: %v\n", err)
			os.Exit(2)
		}
		return []string{n.String()}, ips, own
	}
	ifaces, err := net.Interfaces()
	if err != nil {
		return nil, nil, own
	}
	for _, iface := range ifaces {
		if iface.Flags&net.FlagUp == 0 || iface.Flags&net.FlagLoopback != 0 {
			continue
		}
		name := iface.Name
		if strings.HasPrefix(name, "docker") || strings.HasPrefix(name, "veth") || strings.HasPrefix(name, "br-") {
			continue
		}
		addrs, _ := iface.Addrs()
		for _, a := range addrs {
			ipnet, ok := a.(*net.IPNet)
			if !ok || ipnet.IP.To4() == nil {
				continue
			}
			ips = append(ips, fmt.Sprintf("%s (%s)", ipnet.IP.String(), name))
			subnets = append(subnets, ipnet.String())
			if mac := iface.HardwareAddr.String(); mac != "" {
				own[ipnet.IP.String()] = mac
			}
		}
	}
	return subnets, ips, own
}

// hostsIn returns the host addresses to probe, narrowing a large subnet to the
// /24 around the local address and saying so.
func hostsIn(subnet string, maxHosts int) ([]string, string) {
	_, n, err := net.ParseCIDR(subnet)
	if err != nil {
		return nil, ""
	}
	ones, bits := n.Mask.Size()
	note := ""
	if bits-ones > 10 {
		// Larger than /22: keep the /24 that contains this address.
		ip := n.IP.To4()
		mask := net.CIDRMask(24, 32)
		n = &net.IPNet{IP: ip.Mask(mask), Mask: mask}
		ones = 24
		note = fmt.Sprintf("note: %s is bigger than /22, so only %s was swept (pass --cidr for another range)", subnet, n.String())
	}
	size := 1 << (bits - ones)
	if size > maxHosts+2 {
		note = fmt.Sprintf("note: %s has %d addresses, more than --max-hosts %d; nothing was swept there", subnet, size, maxHosts)
		return nil, note
	}
	var hosts []string
	ip := n.IP.To4()
	first := uint32(ip[0])<<24 | uint32(ip[1])<<16 | uint32(ip[2])<<8 | uint32(ip[3])
	for i := 1; i < size-1; i++ {
		v := first + uint32(i)
		hosts = append(hosts, net.IPv4(byte(v>>24), byte(v>>16), byte(v>>8), byte(v)).String())
	}
	return hosts, note
}

func sweep(hosts []string, ports []int, timeout time.Duration, workers int) []device {
	if workers < 1 {
		workers = 1
	}
	if workers > 512 {
		workers = 512
	}
	jobs := make(chan string)
	var mu sync.Mutex
	var out []device
	var wg sync.WaitGroup
	for i := 0; i < workers; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for ip := range jobs {
				var open []int
				refused := false
				for _, p := range ports {
					conn, err := net.DialTimeout("tcp", net.JoinHostPort(ip, strconv.Itoa(p)), timeout)
					if err == nil {
						conn.Close()
						open = append(open, p)
						continue
					}
					if errors.Is(err, syscall.ECONNREFUSED) {
						refused = true
					}
				}
				if len(open) == 0 && !refused {
					continue
				}
				d := device{IP: ip, Open: open, Refuse: refused}
				if len(open) > 0 {
					d.Via = append(d.Via, "tcp")
				}
				if refused {
					d.Via = append(d.Via, "refused")
				}
				mu.Lock()
				out = append(out, d)
				mu.Unlock()
			}
		}()
	}
	for _, h := range hosts {
		jobs <- h
	}
	close(jobs)
	wg.Wait()
	return out
}

func readARP() map[string]string {
	table := map[string]string{}
	data, err := os.ReadFile("/proc/net/arp")
	if err != nil {
		return table
	}
	for i, line := range strings.Split(string(data), "\n") {
		if i == 0 {
			continue
		}
		f := strings.Fields(line)
		if len(f) < 4 {
			continue
		}
		mac := f[3]
		if mac == "00:00:00:00:00:00" || mac == "" {
			continue
		}
		table[f[0]] = mac
	}
	return table
}

func lookupName(ip string, timeout time.Duration) string {
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	resolver := &net.Resolver{
		PreferGo: true,
		Dial: func(ctx context.Context, network, address string) (net.Conn, error) {
			d := net.Dialer{Timeout: timeout}
			return d.DialContext(ctx, network, address)
		},
	}
	names, err := resolver.LookupAddr(ctx, ip)
	if err != nil || len(names) == 0 {
		return ""
	}
	return strings.TrimSuffix(names[0], ".")
}

func ipLess(a, b string) bool {
	ia, ib := net.ParseIP(a).To4(), net.ParseIP(b).To4()
	if ia == nil || ib == nil {
		return a < b
	}
	for i := 0; i < 4; i++ {
		if ia[i] != ib[i] {
			return ia[i] < ib[i]
		}
	}
	return false
}

func parsePorts(spec string) ([]int, error) {
	var out []int
	seen := map[int]bool{}
	for _, part := range strings.Split(spec, ",") {
		part = strings.TrimSpace(part)
		if part == "" {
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
		return nil, errors.New("no probe ports")
	}
	return out, nil
}

// arHelp is the Arabic half of --help; the English block and the flag list follow it.
const arHelp = `lanmap — أجهزة الشبكة المحلية

بيوريك عناوين الجهاز، وبعدها بيمسح الشبكة المحلية ويسمّي الأجهزة اللي بترد،
بمسبار TCP وجدول ARP.

الاستخدام:
  lanmap [flags]

أمثلة:
  lanmap
  lanmap --cidr 192.168.1.0/24 --ports 22,80,8080

الخيارات:
  --cidr NET       الشبكة اللي يمسحها (افتراضي: شبكات الجهاز)
  --ports LIST     البورتات اللي بيجسّ بيها (افتراضي 22,80,443,53,445)
  --max-hosts N    يرفض يمسح أكتر من كده (افتراضي 1024)
  --no-dns         من غير بحث عكسي عن الأسماء
  --timeout D      مهلة كل مسبار (افتراضي 400ms)
  --workers N      مسابر متوازية (افتراضي 96)
  --json           خروج JSON بدل الجدول
  --version        يطبع الإصدار ويخرج
`
