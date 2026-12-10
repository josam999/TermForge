#!/usr/bin/env bash
# Term Forge installer — Termux friendly.
# Copies the Python tools into $PREFIX/bin (Termux) or ~/.local/bin (Linux),
# makes them executable, and runs the Go half's installer when it is there.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)

if [ -n "${PREFIX:-}" ] && [ -d "${PREFIX}/bin" ]; then
  BIN="${PREFIX}/bin"
  WHERE="Termux (\$PREFIX/bin)"
else
  BIN="${HOME}/.local/bin"
  WHERE="~/.local/bin"
fi

mkdir -p "$BIN"

count=0
for file in "$HERE"/python/*/*.py; do
  [ -f "$file" ] || continue
  name=$(basename "$file" .py)
  target="$BIN/$name"
  cp "$file" "$target"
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
      printf '# Term Forge\nexport PATH="%s:$PATH"\n' "$BIN" >> "${HOME}/.bashrc"
      added=" ${HOME}/.bashrc (new)"
    fi
    echo "زوّدت $BIN على PATH في:$added"
    echo "Added $BIN to PATH in:$added"
    echo "شغّل: export PATH=\"$BIN:\$PATH\"   |   run: export PATH=\"$BIN:\$PATH\""
    ;;
esac

if [ -f "$HERE/go/install-go.sh" ]; then
  echo ""
  echo "بشغّل نصف Go / running the Go half..."
  sh "$HERE/go/install-go.sh" || echo "نصف Go فشل، نصّب بايثون تمام / Go half failed, Python tools are installed"
else
  echo ""
  echo "go/install-go.sh لسه مش موجود، كمّلت بأدوات بايثون."
  echo "go/install-go.sh is not in this checkout yet, carried on with the Python tools."
fi

echo ""
echo "جرّب: csv_clean --help   |   try: csv_clean --help"
echo "اختبار كامل: python3 \"$HERE/python/selftest.py\"   |   full test: python3 python/selftest.py"
