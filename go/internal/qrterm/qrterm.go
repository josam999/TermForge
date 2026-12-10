// Package qrterm renders QR codes into a terminal using ANSI half blocks.
package qrterm

import (
	"fmt"
	"io"
	"strings"

	"rsc.io/qr"
)

// Options controls how a QR code is drawn.
type Options struct {
	Level  qr.Level // error correction level
	Quiet  int      // quiet zone in modules, on every side
	Invert bool     // draw light modules dark and dark modules light
	Plain  bool     // no ANSI escapes: use block characters only
}

// Render encodes text and writes the QR code to w.
func Render(w io.Writer, text string, o Options) error {
	if strings.TrimSpace(text) == "" {
		return fmt.Errorf("nothing to encode: input is empty")
	}
	code, err := qr.Encode(text, o.Level)
	if err != nil {
		return fmt.Errorf("encode: %w", err)
	}
	quiet := o.Quiet
	if quiet < 0 {
		quiet = 0
	}
	size := code.Size + quiet*2

	dark := func(x, y int) bool {
		x -= quiet
		y -= quiet
		if x < 0 || y < 0 || x >= code.Size || y >= code.Size {
			return false
		}
		return code.Black(x, y) != o.Invert
	}

	if o.Plain {
		var b strings.Builder
		for y := 0; y < size; y++ {
			b.Reset()
			for x := 0; x < size; x++ {
				if dark(x, y) {
					b.WriteString("\u2588\u2588")
				} else {
					b.WriteString("  ")
				}
			}
			b.WriteByte('\n')
			if _, err := io.WriteString(w, b.String()); err != nil {
				return err
			}
		}
		return nil
	}

	// Two module rows per character cell, using the upper half block: the
	// foreground color is the top module and the background the bottom one.
	const (
		fgDark  = "\x1b[30m"
		fgLight = "\x1b[97m"
		bgDark  = "\x1b[40m"
		bgLight = "\x1b[107m"
		reset   = "\x1b[0m"
	)
	var b strings.Builder
	curFG, curBG := "", ""
	for y := 0; y < size; y += 2 {
		b.Reset()
		for x := 0; x < size; x++ {
			top, bottom := dark(x, y), false
			if y+1 < size {
				bottom = dark(x, y+1)
			}
			fg, bg := fgLight, bgLight
			if top {
				fg = fgDark
			}
			if bottom {
				bg = bgDark
			}
			if fg != curFG {
				b.WriteString(fg)
				curFG = fg
			}
			if bg != curBG {
				b.WriteString(bg)
				curBG = bg
			}
			b.WriteString("\u2580")
		}
		b.WriteString(reset)
		curFG, curBG = "", ""
		b.WriteByte('\n')
		if _, err := io.WriteString(w, b.String()); err != nil {
			return err
		}
	}
	return nil
}
