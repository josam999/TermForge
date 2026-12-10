// Command fileserve serves a folder over the LAN with listing, upload and download.
package main

import (
	"crypto/subtle"
	"flag"
	"fmt"
	"html"
	"io"
	"log"
	"net"
	"net/http"
	"net/url"
	"os"
	"path"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"github.com/josam999/TermForge/internal/qrterm"
	"rsc.io/qr"
)

const version = "1.0.0"

type server struct {
	root     string
	user     string
	pass     string
	hasAuth  bool
	started  time.Time
	maxBytes int64
}

func main() {
	port := flag.Int("port", 8080, "port to listen on")
	auth := flag.String("auth", "", "require basic auth, as user:pass")
	flag.Usage = func() {
		fmt.Fprintf(os.Stderr, arHelp)
		fmt.Fprintf(os.Stderr, "usage: fileserve [flags] <folder>\n\n")
		fmt.Fprintf(os.Stderr, "Serve a folder over the local network: browse it, download from it, upload to it.\n\n")
		fmt.Fprintf(os.Stderr, "examples:\n")
		fmt.Fprintf(os.Stderr, "  fileserve ~/share\n")
		fmt.Fprintf(os.Stderr, "  fileserve --port 9000 --auth sami:secret ~/share\n\n")
		fmt.Fprintf(os.Stderr, "flags:\n")
		flag.PrintDefaults()
	}
	showVersion := flag.Bool("version", false, "print version and exit")
	flag.Parse()

	if *showVersion {
		fmt.Printf("termforge fileserve %s\n", version)
		return
	}
	if flag.NArg() != 1 {
		flag.Usage()
		os.Exit(2)
	}
	root, err := filepath.Abs(flag.Arg(0))
	if err != nil {
		fatalf("resolve folder: %v", err)
	}
	if fi, err := os.Stat(root); err != nil || !fi.IsDir() {
		fatalf("%s is not a readable folder", root)
	}
	s := &server{root: root, started: time.Now(), maxBytes: 8 << 30}
	if *auth != "" {
		parts := strings.SplitN(*auth, ":", 2)
		if len(parts) != 2 || parts[0] == "" {
			fatalf("--auth must be user:pass")
		}
		s.user, s.pass, s.hasAuth = parts[0], parts[1], true
	}

	ln, err := net.Listen("tcp", fmt.Sprintf(":%d", *port))
	if err != nil {
		fatalf("listen on port %d: %v", *port, err)
	}
	realPort := ln.Addr().(*net.TCPAddr).Port

	urls := localURLs(realPort)
	fmt.Printf("Term Forge fileserve %s\n", version)
	fmt.Printf("serving  %s\n", root)
	fmt.Printf("port     %d\n", realPort)
	if s.hasAuth {
		fmt.Printf("auth     %s:*** (basic auth required)\n", s.user)
	} else {
		fmt.Printf("auth     off (anyone on the network can read and write)\n")
	}
	if len(urls) == 0 {
		fmt.Printf("local    no network address found, try http://127.0.0.1:%d/\n", realPort)
	} else {
		for i, u := range urls {
			if i == 0 {
				fmt.Printf("local    %s\n", u)
			} else {
				fmt.Printf("         %s\n", u)
			}
		}
		fmt.Printf("\nScan to open:\n")
		if err := qrterm.Render(os.Stdout, urls[0], qrterm.Options{Level: qr.M, Quiet: 2}); err != nil {
			fmt.Fprintf(os.Stderr, "qr: %v\n", err)
		}
	}
	fmt.Printf("\nctrl-c to stop\n\n")

	log.SetFlags(0)
	log.SetOutput(os.Stderr)
	srv := &http.Server{
		Handler:           s,
		ReadHeaderTimeout: 20 * time.Second,
	}
	if err := srv.Serve(ln); err != nil {
		fatalf("serve: %v", err)
	}
}

func fatalf(format string, args ...any) {
	fmt.Fprintf(os.Stderr, "fileserve: "+format+"\n", args...)
	os.Exit(1)
}

// localURLs returns http://ip:port for every usable IPv4 address, best first.
func localURLs(port int) []string {
	type cand struct {
		ip    net.IP
		score int
	}
	var cands []cand
	ifaces, err := net.Interfaces()
	if err != nil {
		return nil
	}
	for _, iface := range ifaces {
		if iface.Flags&net.FlagUp == 0 || iface.Flags&net.FlagLoopback != 0 {
			continue
		}
		name := iface.Name
		if strings.HasPrefix(name, "docker") || strings.HasPrefix(name, "veth") ||
			strings.HasPrefix(name, "br-") || strings.HasPrefix(name, "virbr") {
			continue
		}
		addrs, err := iface.Addrs()
		if err != nil {
			continue
		}
		for _, a := range addrs {
			ipnet, ok := a.(*net.IPNet)
			if !ok {
				continue
			}
			ip4 := ipnet.IP.To4()
			if ip4 == nil || ip4.IsLoopback() || ip4.IsLinkLocalUnicast() {
				continue
			}
			score := 10
			switch {
			case ip4[0] == 192 && ip4[1] == 168:
				score = 0
			case ip4[0] == 10:
				score = 1
			case ip4[0] == 172 && ip4[1] >= 16 && ip4[1] <= 31:
				score = 2
			}
			cands = append(cands, cand{ip: ip4, score: score})
		}
	}
	sort.SliceStable(cands, func(i, j int) bool { return cands[i].score < cands[j].score })
	seen := map[string]bool{}
	var out []string
	for _, c := range cands {
		u := fmt.Sprintf("http://%s:%d/", c.ip.String(), port)
		if seen[u] {
			continue
		}
		seen[u] = true
		out = append(out, u)
	}
	return out
}

func (s *server) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	sw := &statusWriter{ResponseWriter: w, status: 200}
	start := time.Now()
	s.route(sw, r)
	log.Printf("%s %s %d %s %s", clientIP(r), r.Method, sw.status, r.URL.Path, time.Since(start).Round(time.Millisecond))
}

type statusWriter struct {
	http.ResponseWriter
	status int
}

func (w *statusWriter) WriteHeader(code int) {
	w.status = code
	w.ResponseWriter.WriteHeader(code)
}

func clientIP(r *http.Request) string {
	host, _, err := net.SplitHostPort(r.RemoteAddr)
	if err != nil {
		return r.RemoteAddr
	}
	return host
}

func (s *server) route(w http.ResponseWriter, r *http.Request) {
	if s.hasAuth && !s.authorized(r) {
		w.Header().Set("WWW-Authenticate", `Basic realm="Term Forge fileserve", charset="UTF-8"`)
		http.Error(w, "401 unauthorized", http.StatusUnauthorized)
		return
	}
	switch {
	case r.Method == http.MethodPost && (r.URL.Path == "/upload" || strings.HasSuffix(r.URL.Path, "/upload")):
		s.handleUpload(w, r)
	case r.Method == http.MethodPut:
		s.handlePut(w, r)
	case r.Method == http.MethodGet || r.Method == http.MethodHead:
		s.handleGet(w, r)
	default:
		w.Header().Set("Allow", "GET, HEAD, PUT, POST")
		http.Error(w, "405 method not allowed", http.StatusMethodNotAllowed)
	}
}

func (s *server) authorized(r *http.Request) bool {
	u, p, ok := r.BasicAuth()
	if !ok {
		return false
	}
	userOK := subtle.ConstantTimeCompare([]byte(u), []byte(s.user)) == 1
	passOK := subtle.ConstantTimeCompare([]byte(p), []byte(s.pass)) == 1
	return userOK && passOK
}

// resolve maps a URL path onto the served folder and refuses anything that
// escapes it, including ".." segments and symlinks pointing outside.
func (s *server) resolve(urlPath string) (string, bool) {
	if strings.ContainsRune(urlPath, 0) {
		return "", false
	}
	clean := strings.ReplaceAll(urlPath, "\\", "/")
	for _, seg := range strings.Split(clean, "/") {
		if seg == ".." {
			return "", false
		}
	}
	p := path.Clean("/" + clean)
	full := filepath.Join(s.root, filepath.FromSlash(strings.TrimPrefix(p, "/")))
	rel, err := filepath.Rel(s.root, full)
	if err != nil || rel == ".." || strings.HasPrefix(rel, ".."+string(os.PathSeparator)) {
		return "", false
	}
	if real, err := filepath.EvalSymlinks(full); err == nil {
		rootReal, err := filepath.EvalSymlinks(s.root)
		if err != nil {
			return "", false
		}
		rel, err := filepath.Rel(rootReal, real)
		if err != nil || rel == ".." || strings.HasPrefix(rel, ".."+string(os.PathSeparator)) {
			return "", false
		}
	}
	return full, true
}

func (s *server) handleGet(w http.ResponseWriter, r *http.Request) {
	full, ok := s.resolve(r.URL.Path)
	if !ok {
		http.Error(w, "403 forbidden: path outside the served folder", http.StatusForbidden)
		return
	}
	fi, err := os.Stat(full)
	if err != nil {
		if os.IsNotExist(err) {
			http.Error(w, "404 not found", http.StatusNotFound)
			return
		}
		http.Error(w, "500 "+err.Error(), http.StatusInternalServerError)
		return
	}
	if fi.IsDir() {
		s.listDir(w, r, full)
		return
	}
	f, err := os.Open(full)
	if err != nil {
		http.Error(w, "500 "+err.Error(), http.StatusInternalServerError)
		return
	}
	defer f.Close()
	w.Header().Set("Content-Type", contentTypeFor(fi.Name()))
	w.Header().Set("Content-Disposition", fmt.Sprintf("attachment; filename=%q", fi.Name()))
	http.ServeContent(w, r, fi.Name(), fi.ModTime(), f)
}

func contentTypeFor(name string) string {
	switch strings.ToLower(filepath.Ext(name)) {
	case ".txt", ".md", ".log":
		return "text/plain; charset=utf-8"
	case ".html", ".htm":
		return "text/html; charset=utf-8"
	case ".json":
		return "application/json"
	case ".jpg", ".jpeg":
		return "image/jpeg"
	case ".png":
		return "image/png"
	case ".mp4":
		return "video/mp4"
	case ".mp3":
		return "audio/mpeg"
	case ".pdf":
		return "application/pdf"
	case ".apk":
		return "application/vnd.android.package-archive"
	}
	return "application/octet-stream"
}

func humanSize(n int64) string {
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

func (s *server) listDir(w http.ResponseWriter, r *http.Request, full string) {
	entries, err := os.ReadDir(full)
	if err != nil {
		http.Error(w, "500 "+err.Error(), http.StatusInternalServerError)
		return
	}
	type row struct {
		name  string
		isDir bool
		size  int64
		mod   time.Time
	}
	var rows []row
	for _, e := range entries {
		info, err := e.Info()
		if err != nil {
			continue
		}
		rows = append(rows, row{name: e.Name(), isDir: e.IsDir(), size: info.Size(), mod: info.ModTime()})
	}
	sort.Slice(rows, func(i, j int) bool {
		if rows[i].isDir != rows[j].isDir {
			return rows[i].isDir
		}
		return strings.ToLower(rows[i].name) < strings.ToLower(rows[j].name)
	})

	urlPath := path.Clean("/" + strings.ReplaceAll(r.URL.Path, "\\", "/"))
	var crumbs strings.Builder
	crumbs.WriteString(`<a href="/">/</a>`)
	acc := ""
	for _, seg := range strings.Split(strings.TrimPrefix(urlPath, "/"), "/") {
		if seg == "" {
			continue
		}
		acc += "/" + seg
		crumbs.WriteString(fmt.Sprintf(` / <a href="%s">%s</a>`,
			html.EscapeString((&url.URL{Path: acc + "/"}).EscapedPath()), html.EscapeString(seg)))
	}

	var b strings.Builder
	b.WriteString(`<!doctype html><html lang="en"><head><meta charset="utf-8">`)
	b.WriteString(`<meta name="viewport" content="width=device-width,initial-scale=1">`)
	b.WriteString(`<title>` + html.EscapeString(urlPath) + ` - Term Forge fileserve</title>`)
	b.WriteString(`<style>
body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:0;padding:16px;background:#111;color:#eee}
h1{font-size:1.05rem;margin:0 0 4px;color:#9ad}
.path{margin:0 0 14px;font-size:.9rem;color:#aaa}
a{color:#7bd}
table{width:100%;border-collapse:collapse;font-size:.92rem}
th,td{text-align:left;padding:8px 6px;border-bottom:1px solid #2a2a2a}
th{color:#888;font-weight:600;font-size:.78rem;text-transform:uppercase;letter-spacing:.04em}
td.n{white-space:nowrap;color:#999;font-variant-numeric:tabular-nums}
form{margin:0 0 18px;padding:12px;background:#1b1b1b;border:1px solid #2a2a2a;border-radius:8px}
button{background:#2d6cdf;color:#fff;border:0;border-radius:6px;padding:8px 14px;font-size:.9rem}
input[type=file]{color:#ccc;margin-bottom:8px;display:block}
.dir{color:#e8c46a}
</style></head><body>`)
	b.WriteString(`<h1>Term Forge fileserve</h1>`)
	b.WriteString(`<p class="path">` + crumbs.String() + `</p>`)
	b.WriteString(fmt.Sprintf(`<form method="post" action="%s" enctype="multipart/form-data"><input type="file" name="file" multiple><button type="submit">Upload here</button></form>`,
		html.EscapeString((&url.URL{Path: path.Join(urlPath, "/upload")}).EscapedPath())))
	b.WriteString(`<table><tr><th>Name</th><th>Size</th><th>Modified</th></tr>`)
	if urlPath != "/" {
		parent := path.Dir(urlPath)
		if parent != "/" {
			parent += "/"
		}
		b.WriteString(fmt.Sprintf(`<tr><td><a href="%s">..</a></td><td class="n"></td><td class="n"></td></tr>`,
			html.EscapeString((&url.URL{Path: parent}).EscapedPath())))
	}
	for _, rw := range rows {
		name := rw.name
		href := path.Join(urlPath, name)
		if rw.isDir {
			name += "/"
			href += "/"
		}
		cls, size := "", humanSize(rw.size)
		if rw.isDir {
			cls, size = ` class="dir"`, "-"
		}
		b.WriteString(fmt.Sprintf(`<tr><td><a href="%s"%s>%s</a></td><td class="n">%s</td><td class="n">%s</td></tr>`,
			html.EscapeString((&url.URL{Path: href}).EscapedPath()), cls, html.EscapeString(name), size,
			rw.mod.Format("2006-01-02 15:04")))
	}
	if len(rows) == 0 {
		b.WriteString(`<tr><td colspan="3" class="n">empty folder</td></tr>`)
	}
	b.WriteString(`</table></body></html>`)
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	io.WriteString(w, b.String())
}

func (s *server) handleUpload(w http.ResponseWriter, r *http.Request) {
	if err := r.ParseMultipartForm(32 << 20); err != nil {
		http.Error(w, "400 "+err.Error(), http.StatusBadRequest)
		return
	}
	dir := r.URL.Query().Get("dir")
	if dir == "" {
		dir = path.Dir(path.Clean("/" + r.URL.Path))
		if strings.HasSuffix(r.URL.Path, "/upload") {
			dir = path.Dir(path.Clean("/" + r.URL.Path))
		}
	}
	destDir, ok := s.resolve(dir)
	if !ok {
		http.Error(w, "403 forbidden: path outside the served folder", http.StatusForbidden)
		return
	}
	if fi, err := os.Stat(destDir); err != nil || !fi.IsDir() {
		http.Error(w, "400 upload target is not a folder", http.StatusBadRequest)
		return
	}
	var saved, failed []string
	for _, headers := range r.MultipartForm.File {
		for _, fh := range headers {
			name := filepath.Base(strings.ReplaceAll(fh.Filename, "\\", "/"))
			if name == "." || name == ".." || name == "" || name == "/" {
				failed = append(failed, fmt.Sprintf("%q (bad name)", fh.Filename))
				continue
			}
			dest, ok := s.resolve(path.Join(dir, name))
			if !ok {
				failed = append(failed, name+" (outside folder)")
				continue
			}
			src, err := fh.Open()
			if err != nil {
				failed = append(failed, name+" ("+err.Error()+")")
				continue
			}
			out, err := os.OpenFile(dest, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o644)
			if err != nil {
				src.Close()
				failed = append(failed, name+" ("+err.Error()+")")
				continue
			}
			n, err := io.Copy(out, io.LimitReader(src, s.maxBytes))
			out.Close()
			src.Close()
			if err != nil {
				failed = append(failed, name+" ("+err.Error()+")")
				continue
			}
			saved = append(saved, fmt.Sprintf("%s (%s)", name, humanSize(n)))
		}
	}
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	if len(saved) == 0 && len(failed) == 0 {
		http.Error(w, "400 no files in the request", http.StatusBadRequest)
		return
	}
	var b strings.Builder
	b.WriteString(`<!doctype html><meta charset="utf-8"><body style="font-family:system-ui;background:#111;color:#eee;padding:16px">`)
	b.WriteString(`<h3>Upload finished</h3><ul>`)
	for _, f := range saved {
		b.WriteString("<li>saved " + html.EscapeString(f) + "</li>")
	}
	for _, f := range failed {
		b.WriteString("<li>failed " + html.EscapeString(f) + "</li>")
	}
	b.WriteString(`</ul><p><a href="` + html.EscapeString((&url.URL{Path: dir}).EscapedPath()) + `" style="color:#7bd">back to the folder</a></p>`)
	io.WriteString(w, b.String())
}

func (s *server) handlePut(w http.ResponseWriter, r *http.Request) {
	dest, ok := s.resolve(r.URL.Path)
	if !ok {
		http.Error(w, "403 forbidden: path outside the served folder", http.StatusForbidden)
		return
	}
	if err := os.MkdirAll(filepath.Dir(dest), 0o755); err != nil {
		http.Error(w, "500 "+err.Error(), http.StatusInternalServerError)
		return
	}
	f, err := os.OpenFile(dest, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o644)
	if err != nil {
		http.Error(w, "500 "+err.Error(), http.StatusInternalServerError)
		return
	}
	n, err := io.Copy(f, io.LimitReader(r.Body, s.maxBytes))
	if cerr := f.Close(); err == nil {
		err = cerr
	}
	if err != nil {
		http.Error(w, "500 "+err.Error(), http.StatusInternalServerError)
		return
	}
	w.WriteHeader(http.StatusCreated)
	fmt.Fprintf(w, "stored %d bytes at %s\n", n, r.URL.Path)
}

// arHelp is the Arabic half of --help; the English block and the flag list follow it.
const arHelp = `fileserve — شارك فولدر على الواي فاي

بيشغّل سيرفر صغير على الجهاز: أي حد على نفس الشبكة يفتح الفولدر،
ينزّل منه، ويرفع عليه، ومعاه QR تفتحه من الموبايل التاني.

الاستخدام:
  fileserve [flags] <folder>

أمثلة:
  fileserve ~/share
  fileserve --port 9000 --auth sami:secret ~/share

الخيارات:
  --port N          البورت اللي يسمع عليه (افتراضي 8080)
  --auth user:pass  كلمة سر بسيطة قبل ما حد يفتح
  --version         يطبع الإصدار ويخرج
`
