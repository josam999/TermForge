// Command jsonq selects values out of JSON with a small path language.
package main

import (
	"bytes"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"os"
	"sort"
	"strconv"
	"strings"
)

const version = "1.0.0"

type segKind int

const (
	field segKind = iota
	index
	wild
)

type seg struct {
	kind  segKind
	name  string
	index int
}

func main() {
	keys := flag.Bool("keys", false, "list the keys of the selected object instead of its value")
	raw := flag.Bool("raw", false, "print strings and numbers without JSON quoting")
	compact := flag.Bool("compact", false, "print on one line")
	flag.Usage = func() {
		fmt.Fprintf(os.Stderr, arHelp)
		fmt.Fprintf(os.Stderr, "usage: jsonq [flags] <path> [file]\n\n")
		fmt.Fprintf(os.Stderr, "Read JSON from a file or stdin and select part of it.\n")
		fmt.Fprintf(os.Stderr, "Path syntax: .name, .a.b, [0], [-1], [*], .users[*].name, .a.*.b\n\n")
		fmt.Fprintf(os.Stderr, "examples:\n")
		fmt.Fprintf(os.Stderr, "  jsonq .name data.json\n")
		fmt.Fprintf(os.Stderr, "  curl -s https://api.example.com/users | jsonq '.users[*].email' --raw\n")
		fmt.Fprintf(os.Stderr, "  jsonq --keys .config settings.json\n")
		fmt.Fprintf(os.Stderr, "  jsonq '.items[0]' cart.json\n\n")
		fmt.Fprintf(os.Stderr, "flags:\n")
		flag.PrintDefaults()
	}
	showVersion := flag.Bool("version", false, "print version and exit")
	// Flags are accepted before or after the path: split them out, then parse.
	var flagArgs, positional []string
	for _, a := range os.Args[1:] {
		if len(a) > 1 && strings.HasPrefix(a, "-") {
			flagArgs = append(flagArgs, a)
			continue
		}
		positional = append(positional, a)
	}
	flag.CommandLine.Parse(flagArgs)

	if *showVersion {
		fmt.Printf("termforge jsonq %s\n", version)
		return
	}
	if len(positional) < 1 {
		flag.Usage()
		os.Exit(2)
	}
	pathArg := positional[0]
	var data []byte
	var err error
	if len(positional) > 1 && positional[1] != "-" {
		data, err = os.ReadFile(positional[1])
		if err != nil {
			fail("%v", err)
		}
	} else {
		data, err = io.ReadAll(io.LimitReader(os.Stdin, 64<<20))
		if err != nil {
			fail("read stdin: %v", err)
		}
	}

	dec := json.NewDecoder(bytes.NewReader(data))
	dec.UseNumber()
	var root any
	if err := dec.Decode(&root); err != nil {
		fail("input is not valid JSON: %v", err)
	}

	segs, err := parsePath(pathArg)
	if err != nil {
		fail("%v", err)
	}
	results := walk(root, segs)
	if len(results) == 0 {
		fail("path not found: %s", pathArg)
	}

	if *keys {
		for _, r := range results {
			switch v := r.(type) {
			case map[string]any:
				for _, k := range sortedKeys(v) {
					fmt.Println(k)
				}
			case []any:
				for i := range v {
					fmt.Println(i)
				}
			default:
				fail("cannot list keys of a %s (path %s)", typeName(r), pathArg)
			}
		}
		return
	}

	for _, r := range results {
		switch {
		case *raw:
			fmt.Println(rawString(r))
		case len(results) == 1 && !*compact:
			out, err := json.MarshalIndent(r, "", "  ")
			if err != nil {
				fail("encode: %v", err)
			}
			fmt.Println(string(out))
		default:
			out, err := json.Marshal(r)
			if err != nil {
				fail("encode: %v", err)
			}
			fmt.Println(string(out))
		}
	}
}

func fail(format string, args ...any) {
	fmt.Fprintf(os.Stderr, "jsonq: "+format+"\n", args...)
	os.Exit(1)
}

func parsePath(p string) ([]seg, error) {
	p = strings.TrimSpace(p)
	p = strings.TrimPrefix(p, ".")
	if p == "" || p == "." {
		return nil, nil
	}
	var segs []seg
	i := 0
	for i < len(p) {
		switch p[i] {
		case '.':
			i++
		case '[':
			end := strings.IndexByte(p[i:], ']')
			if end < 0 {
				return nil, fmt.Errorf("unclosed [ in path %q", p)
			}
			inner := strings.TrimSpace(p[i+1 : i+end])
			if inner == "*" {
				segs = append(segs, seg{kind: wild})
			} else {
				n, err := strconv.Atoi(inner)
				if err != nil {
					return nil, fmt.Errorf("bad index %q in path", inner)
				}
				segs = append(segs, seg{kind: index, index: n})
			}
			i += end + 1
		default:
			start := i
			for i < len(p) && p[i] != '.' && p[i] != '[' {
				i++
			}
			name := p[start:i]
			if name == "" {
				return nil, fmt.Errorf("bad path near %q", p[start:])
			}
			if name == "*" {
				segs = append(segs, seg{kind: wild})
			} else {
				segs = append(segs, seg{kind: field, name: name})
			}
		}
	}
	return segs, nil
}

func walk(root any, segs []seg) []any {
	cur := []any{root}
	for _, s := range segs {
		var next []any
		for _, item := range cur {
			switch s.kind {
			case field:
				if m, ok := item.(map[string]any); ok {
					if v, ok := m[s.name]; ok {
						next = append(next, v)
					}
				}
			case index:
				if arr, ok := item.([]any); ok {
					idx := s.index
					if idx < 0 {
						idx = len(arr) + idx
					}
					if idx >= 0 && idx < len(arr) {
						next = append(next, arr[idx])
					}
				}
			case wild:
				switch t := item.(type) {
				case []any:
					next = append(next, t...)
				case map[string]any:
					for _, k := range sortedKeys(t) {
						next = append(next, t[k])
					}
				}
			}
		}
		cur = next
		if len(cur) == 0 {
			return nil
		}
	}
	return cur
}

func sortedKeys(m map[string]any) []string {
	keys := make([]string, 0, len(m))
	for k := range m {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	return keys
}

func rawString(v any) string {
	switch t := v.(type) {
	case string:
		return t
	case json.Number:
		return t.String()
	case nil:
		return "null"
	case bool:
		return strconv.FormatBool(t)
	default:
		out, err := json.Marshal(t)
		if err != nil {
			return fmt.Sprintf("%v", t)
		}
		return string(out)
	}
}

func typeName(v any) string {
	switch v.(type) {
	case map[string]any:
		return "object"
	case []any:
		return "array"
	case string:
		return "string"
	case json.Number:
		return "number"
	case bool:
		return "boolean"
	case nil:
		return "null"
	}
	return "value"
}

// arHelp is the Arabic half of --help; the English block and the flag list follow it.
const arHelp = `jsonq — سؤال سريع في JSON

بيقرا JSON من ملف أو stdin ويطلع الجزء اللي إنت عايزه.
الصيغة: .name و .a.b و [0] و [-1] و [*] و .users[*].name و .a.*.b

الاستخدام:
  jsonq [flags] <path> [file]

أمثلة:
  jsonq .name data.json
  curl -s https://api.example.com/users | jsonq '.users[*].email' --raw
  jsonq --keys .config settings.json
  jsonq '.items[0]' cart.json

الخيارات:
  --keys           يطلع أسماء المفاتيح بدل القيمة
  --raw            نصوص وأرقام من غير علامات JSON
  --compact        سطر واحد
  --version        يطبع الإصدار ويخرج
`
