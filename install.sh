#!/usr/bin/env bash
# Term Forge installer — Termux friendly.
# Two ways to run it:
#   from a clone:      bash install.sh
#   straight from the web:  curl -fsSL https://raw.githubusercontent.com/josam999/TermForge/main/install.sh | bash
# Copies the Python tools into $PREFIX/bin on Termux (or ~/.local/bin elsewhere),
# makes sure that folder is on PATH, then installs the Go binaries.
set -eu

REPO="${TF_REPO:-https://raw.githubusercontent.com/josam999/TermForge/main}"

PY_TOOLS="
data/csv_clean
data/csv_query
data/xlsx2csv
data/xlsx_write
data/json_csv
files/tidy_folder
files/dupes
files/backup
files/bulk_replace
files/hash_check
files/photos_sort
text/text_stats
text/pdf_text
security/secrets_scan
"

HERE=$(cd "$(dirname "$0")" 2>/dev/null && pwd || pwd)

if [ -n "${PREFIX:-}" ] && [ -d "${PREFIX}/bin" ]; then
  BIN="${PREFIX}/bin"
  WHERE="Termux (\$PREFIX/bin)"
else
  BIN="${HOME}/.local/bin"
  WHERE="~/.local/bin"
fi
mkdir -p "$BIN"

if command -v curl >/dev/null 2>&1; then
  dl() { curl -fsSL "$1" -o "$2"; }
elif command -v wget >/dev/null 2>&1; then
  dl() { wget -qO "$2" "$1"; }
else
  echo "محتاج curl أو wget / need curl or wget" >&2
  exit 1
fi

count=0
for rel in $PY_TOOLS; do
  name=$(basename "$rel")
  src="$HERE/python/$rel.py"
  target="$BIN/$name"
  if [ -f "$src" ]; then
    cp "$src" "$target"
  else
    dl "$REPO/python/$rel.py" "$target"
  fi
  if [ "$(head -c 2 "$target")" != "#!" ]; then
    printf '#!/usr/bin/env python3\n' > "$target.new"
    cat "$target" >> "$target.new"
    mv "$target.new" "$target"
  fi
  chmod 755 "$target"
  count=$((count + 1))
done

echo "Term Forge: نسخت $count أداة بايثون إلى $BIN ($WHERE)"
echo "Term Forge: copied $count Python tools to $BIN ($WHERE)"

case ":${PATH}:" in
  *":$BIN:"*)
    ;;
  *)
    added=""
    for rc in "${HOME}/.bashrc" "${HOME}/.profile"; do
      if [ -f "$rc" ] && ! grep -qF "$BIN" "$rc" 2>/dev/null; then
        printf '\n# Term Forge\nexport PATH="%s:$PATH"\n' "$BIN" >> "$rc"
        added="$added $rc"
      fi
    done
    if [ -z "$added" ]; then
      printf '\n# Term Forge\nexport PATH="%s:$PATH"\n' "$BIN" >> "${HOME}/.bashrc"
      added=" ${HOME}/.bashrc (new)"
    fi
    echo "زوّدت $BIN على PATH في:$added"
    echo "Added $BIN to PATH in:$added"
    echo "شغّل: export PATH=\"$BIN:\$PATH\"   |   run: export PATH=\"$BIN:\$PATH\""
    ;;
esac

export TF_REPO="$REPO"
if [ -f "$HERE/go/install-go.sh" ]; then
  echo ""
  echo "بشغّل نصف Go / running the Go half..."
  sh "$HERE/go/install-go.sh" || echo "نصف Go فشل، نصّب بايثون تمام / Go half failed, Python tools are installed"
else
  tmp="${TMPDIR:-/tmp}/termforge-install-go.$$"
  if dl "$REPO/go/install-go.sh" "$tmp"; then
    echo ""
    echo "بشغّل نصف Go / running the Go half..."
    sh "$tmp" || echo "نصف Go فشل، نصّب بايثون تمام / Go half failed, Python tools are installed"
    rm -f "$tmp"
  else
    echo "مقدرتش أنزّل نصف Go / could not fetch the Go half" >&2
  fi
fi

echo ""
echo "جرّب: csv_clean --help   |   try: csv_clean --help"
echo "اللي اتظبط: $BIN   |   installed into: $BIN"
