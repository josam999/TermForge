#!/bin/sh
# Term Forge installer: fetches the prebuilt Go binaries for this machine.
# Works in Termux on Android and on any plain Linux box. No Go toolchain needed.
set -eu

REPO="${TF_REPO:-https://raw.githubusercontent.com/josam999/TermForge/main}"
TOOLS="fileserve netcheck fetch uptime speedtest lanmap httptime qr jsonq syncdirs"

case "$(uname -m)" in
  aarch64|arm64) ARCH=arm64 ;;
  x86_64|amd64)  ARCH=amd64 ;;
  *)
    echo "install-go.sh: unsupported architecture $(uname -m) (only arm64 and amd64 are built)" >&2
    exit 1
    ;;
esac

if [ -n "${PREFIX:-}" ] && [ -d "${PREFIX}/bin" ]; then
  DEST="${PREFIX}/bin"
else
  DEST="${HOME}/.local/bin"
fi
mkdir -p "$DEST"

if command -v curl >/dev/null 2>&1; then
  download() { curl -fsSL "$1" -o "$2"; }
elif command -v wget >/dev/null 2>&1; then
  download() { wget -qO "$2" "$1"; }
else
  echo "install-go.sh: need curl or wget" >&2
  exit 1
fi

wanted="${*:-$TOOLS}"
for tool in $wanted; do
  case " $TOOLS " in
    *" $tool "*) ;;
    *) echo "install-go.sh: unknown tool '$tool' (known: $TOOLS)" >&2; exit 1 ;;
  esac
  echo "installing $tool for linux-$ARCH"
  download "$REPO/bin/linux-$ARCH/$tool" "$DEST/.$tool.part"
  chmod +x "$DEST/.$tool.part"
  mv "$DEST/.$tool.part" "$DEST/$tool"
done

echo
echo "installed into $DEST"
case ":${PATH}:" in
  *":$DEST:"*) ;;
  *) echo "note: $DEST is not on PATH yet. Add it with:  export PATH=\"$DEST:\$PATH\"" ;;
esac
echo
echo "checking that every tool starts:"
for tool in $wanted; do
  printf '  %-10s ' "$tool"
  "$DEST/$tool" --version
done
echo
echo "done. Try:  qr https://example.com"
