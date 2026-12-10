// Command syncdirs compares two folders and copies one way, dry-run by default.
package main

import (
	"crypto/sha256"
	"encoding/hex"
	"flag"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"
)

const version = "1.0.0"

type action struct {
	kind   string // mkdir, copy, update, replace, delete
	rel    string
	reason string
}

func main() {
	apply := flag.Bool("apply", false, "make the changes (default is a dry run)")
	deleteExtra := flag.Bool("delete-extra", false, "also delete files in DST that do not exist in SRC")
	checksum := flag.Bool("checksum", false, "compare file contents with sha256 instead of size and time")
	excludes := flag.String("exclude", "", "comma separated names or globs to skip, e.g. .git,*.tmp")
	flag.Usage = func() {
		fmt.Fprintf(os.Stderr, arHelp)
		fmt.Fprintf(os.Stderr, "usage: syncdirs [flags] <src> <dst>\n\n")
		fmt.Fprintf(os.Stderr, "Compare two folders and sync SRC into DST, one way. Nothing is written\n")
		fmt.Fprintf(os.Stderr, "unless you pass --apply, and nothing is deleted unless you pass --delete-extra.\n\n")
		fmt.Fprintf(os.Stderr, "examples:\n")
		fmt.Fprintf(os.Stderr, "  syncdirs ~/photos /sdcard/photos\n")
		fmt.Fprintf(os.Stderr, "  syncdirs --apply ~/notes /sdcard/notes\n")
		fmt.Fprintf(os.Stderr, "  syncdirs --apply --delete-extra --exclude .git ~/project /sdcard/project\n\n")
		fmt.Fprintf(os.Stderr, "flags:\n")
		flag.PrintDefaults()
	}
	showVersion := flag.Bool("version", false, "print version and exit")
	flag.Parse()

	if *showVersion {
		fmt.Printf("termforge syncdirs %s\n", version)
		return
	}
	if flag.NArg() != 2 {
		flag.Usage()
		os.Exit(2)
	}
	src, err := filepath.Abs(flag.Arg(0))
	if err != nil {
		fail("src: %v", err)
	}
	dst, err := filepath.Abs(flag.Arg(1))
	if err != nil {
		fail("dst: %v", err)
	}
	if src == dst {
		fail("src and dst are the same folder")
	}
	if fi, err := os.Stat(src); err != nil || !fi.IsDir() {
		fail("%s is not a folder", src)
	}
	if fi, err := os.Stat(dst); err == nil && !fi.IsDir() {
		fail("%s is a file, not a folder", dst)
	}

	ex := parseExcludes(*excludes)
	srcTree, err := scan(src, ex)
	if err != nil {
		fail("read src: %v", err)
	}
	dstTree, err := scan(dst, ex)
	if err != nil {
		fail("read dst: %v", err)
	}

	plan := buildPlan(src, dst, srcTree, dstTree, *deleteExtra, *checksum)

	fmt.Printf("Term Forge syncdirs %s\nsrc %s\ndst %s\n\n", version, src, dst)
	if len(plan) == 0 {
		fmt.Println("the two folders already match, nothing to do")
		return
	}

	verb := "would"
	if *apply {
		verb = ""
	}
	var counts = map[string]int{}
	for _, a := range plan {
		counts[a.kind]++
		if *apply {
			if err := execute(src, dst, a); err != nil {
				fmt.Printf("FAILED %-8s %s: %v\n", a.kind, a.rel, err)
				os.Exit(1)
			}
			fmt.Printf("%-8s %-40s %s\n", a.kind, a.rel, a.reason)
			continue
		}
		fmt.Printf("%s %-8s %-40s %s\n", verb, a.kind, a.rel, a.reason)
	}

	fmt.Printf("\n%d change(s):", len(plan))
	var parts []string
	for _, k := range []string{"mkdir", "copy", "update", "replace", "delete"} {
		if counts[k] > 0 {
			parts = append(parts, fmt.Sprintf("%d %s", counts[k], k))
		}
	}
	fmt.Printf(" %s\n", strings.Join(parts, ", "))
	if !*apply {
		fmt.Println("dry run: nothing was written. Re-run with --apply to make these changes.")
	} else {
		fmt.Println("done")
	}
}

func fail(format string, args ...any) {
	fmt.Fprintf(os.Stderr, "syncdirs: "+format+"\n", args...)
	os.Exit(1)
}

func parseExcludes(spec string) []string {
	var out []string
	for _, p := range strings.Split(spec, ",") {
		p = strings.TrimSpace(p)
		if p != "" {
			out = append(out, p)
		}
	}
	return out
}

func excluded(rel string, patterns []string) bool {
	base := filepath.Base(rel)
	for _, p := range patterns {
		if p == base {
			return true
		}
		if ok, _ := filepath.Match(p, base); ok {
			return true
		}
		if ok, _ := filepath.Match(p, rel); ok {
			return true
		}
	}
	return false
}

type entry struct {
	isDir bool
	size  int64
	mod   time.Time
	path  string
}

func scan(root string, excludes []string) (map[string]entry, error) {
	tree := map[string]entry{}
	if _, err := os.Stat(root); os.IsNotExist(err) {
		return tree, nil
	}
	err := filepath.WalkDir(root, func(p string, d os.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if p == root {
			return nil
		}
		rel, err := filepath.Rel(root, p)
		if err != nil {
			return err
		}
		if excluded(rel, excludes) {
			if d.IsDir() {
				return filepath.SkipDir
			}
			return nil
		}
		info, err := d.Info()
		if err != nil {
			return err
		}
		if !d.IsDir() && !info.Mode().IsRegular() {
			return nil // symlinks and devices are left alone
		}
		tree[rel] = entry{isDir: d.IsDir(), size: info.Size(), mod: info.ModTime(), path: p}
		return nil
	})
	return tree, err
}

func buildPlan(src, dst string, srcTree, dstTree map[string]entry, deleteExtra, checksum bool) []action {
	var plan []action
	var rels []string
	for rel := range srcTree {
		rels = append(rels, rel)
	}
	sort.Strings(rels)

	for _, rel := range rels {
		s := srcTree[rel]
		d, exists := dstTree[rel]
		switch {
		case !exists:
			if s.isDir {
				plan = append(plan, action{"mkdir", rel, "folder missing in dst"})
			} else {
				plan = append(plan, action{"copy", rel, fmt.Sprintf("new file, %s", humanSize(s.size))})
			}
		case s.isDir && !d.isDir:
			plan = append(plan, action{"replace", rel, "dst has a file where src has a folder"})
		case !s.isDir && d.isDir:
			plan = append(plan, action{"replace", rel, "dst has a folder where src has a file"})
		case !s.isDir && !d.isDir:
			if reason := differs(srcTree[rel].path, d.path, s, d, checksum); reason != "" {
				plan = append(plan, action{"update", rel, reason})
			}
		}
	}

	if deleteExtra {
		var extra []string
		for rel := range dstTree {
			if _, ok := srcTree[rel]; !ok {
				extra = append(extra, rel)
			}
		}
		sort.Strings(extra)
		// Delete children before their parent folders.
		sort.Slice(extra, func(i, j int) bool {
			return strings.Count(extra[i], string(os.PathSeparator)) > strings.Count(extra[j], string(os.PathSeparator))
		})
		for _, rel := range extra {
			what := "file"
			if dstTree[rel].isDir {
				what = "folder"
			}
			plan = append(plan, action{"delete", rel, "extra " + what + " in dst"})
		}
	}
	_ = dst
	return plan
}

func differs(srcPath, dstPath string, s, d entry, checksum bool) string {
	if s.size != d.size {
		return fmt.Sprintf("size %s -> %s", humanSize(d.size), humanSize(s.size))
	}
	if checksum {
		a, err1 := hashFile(srcPath)
		b, err2 := hashFile(dstPath)
		if err1 == nil && err2 == nil && a != b {
			return "same size, different content"
		}
		return ""
	}
	if s.mod.Sub(d.mod) > time.Second || d.mod.Sub(s.mod) > time.Second {
		if s.mod.After(d.mod) {
			return "src is newer"
		}
		return "dst is newer"
	}
	return ""
}

func hashFile(p string) (string, error) {
	f, err := os.Open(p)
	if err != nil {
		return "", err
	}
	defer f.Close()
	h := sha256.New()
	if _, err := io.Copy(h, f); err != nil {
		return "", err
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

func execute(src, dst string, a action) error {
	srcPath := filepath.Join(src, a.rel)
	dstPath := filepath.Join(dst, a.rel)
	switch a.kind {
	case "mkdir":
		return os.MkdirAll(dstPath, 0o755)
	case "copy", "update":
		return copyFile(srcPath, dstPath)
	case "replace":
		if err := os.RemoveAll(dstPath); err != nil {
			return err
		}
		if fi, err := os.Stat(srcPath); err == nil && fi.IsDir() {
			return os.MkdirAll(dstPath, 0o755)
		}
		return copyFile(srcPath, dstPath)
	case "delete":
		return os.RemoveAll(dstPath)
	}
	return fmt.Errorf("unknown action %q", a.kind)
}

func copyFile(srcPath, dstPath string) error {
	if err := os.MkdirAll(filepath.Dir(dstPath), 0o755); err != nil {
		return err
	}
	in, err := os.Open(srcPath)
	if err != nil {
		return err
	}
	defer in.Close()
	info, err := in.Stat()
	if err != nil {
		return err
	}
	tmp := dstPath + ".part"
	out, err := os.OpenFile(tmp, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, info.Mode().Perm())
	if err != nil {
		return err
	}
	if _, err := io.Copy(out, in); err != nil {
		out.Close()
		os.Remove(tmp)
		return err
	}
	if err := out.Close(); err != nil {
		os.Remove(tmp)
		return err
	}
	if err := os.Rename(tmp, dstPath); err != nil {
		os.Remove(tmp)
		return err
	}
	return os.Chtimes(dstPath, info.ModTime(), info.ModTime())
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

// arHelp is the Arabic half of --help; the English block and the flag list follow it.
const arHelp = `syncdirs — مزامنة مجلدين في اتجاه واحد

بيقارن مجلدين وينسخ من SRC لـ DST. مفيش حاجة بتتكتب من غير --apply،
ومفيش حاجة بتتمسح من غير --delete-extra.

الاستخدام:
  syncdirs [flags] <src> <dst>

أمثلة:
  syncdirs ~/photos /sdcard/photos
  syncdirs --apply ~/notes /sdcard/notes
  syncdirs --apply --delete-extra --exclude .git ~/project /sdcard/project

الخيارات:
  --apply          نفّذ التغييرات (من غيره تجربة بس)
  --delete-extra   امسح كمان اللي في DST ومش في SRC
  --checksum       قارن المحتوى بـ sha256 بدل الحجم والوقت
  --exclude LIST   أسماء أو أنماط تتخطاها، مثال .git,*.tmp
  --version        يطبع الإصدار ويخرج
`
