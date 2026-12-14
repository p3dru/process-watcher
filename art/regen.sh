#!/usr/bin/env bash
# Regenera as engrenagens da extensão com o Sculta, a partir de cog.sculta.
# Precisa de: node 18+ e imagemagick (sudo apt install imagemagick).
#
#   ./art/regen.sh                 usa o sculta-3d do npm (baixado só para isto)
#   SCULTA_DIR=~/sculta ./art/regen.sh   usa um clone local do repositório do Sculta
#
# Saída: extension/assets/cog/<cor>/bar-0..8.png (barra) e header.png (painel).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="$HERE/../extension/assets/cog"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

if [[ -z "${SCULTA_DIR:-}" ]]; then
  echo "==> Baixando sculta-3d do npm"
  (cd "$TMP" && npm init -y >/dev/null && npm install --silent sculta-3d@^0.4 >/dev/null)
  SCULTA_DIR="$TMP/node_modules/sculta-3d"
fi
LIB="$SCULTA_DIR/lib/edge.mjs"
WASM="$SCULTA_DIR/wasm/sculta.wasm"

# nome da cor -> RGB (0–1). Para mudar uma cor, edite aqui e rode de novo.
declare -A COLORS=(
  [light]="0.93, 0.94, 0.96"
  [blue]="0.21, 0.52, 0.89"
  [green]="0.20, 0.82, 0.48"
  [orange]="1.00, 0.47, 0.00"
)

for name in "${!COLORS[@]}"; do
  echo "==> $name"
  raw="$TMP/raw-$name"
  node "$HERE/gen.mjs" "$LIB" "$WASM" "$HERE/cog.sculta" "$raw" "${COLORS[$name]}" cog 256 >/dev/null
  node "$HERE/gen.mjs" "$LIB" "$WASM" "$HERE/cog.sculta" "$raw" "${COLORS[$name]}" big 384 >/dev/null
  # Uma caixa de recorte só para todos os quadros, para a engrenagem não "pular".
  box=$(for i in $(seq 0 8); do
    convert "$raw/cog-$i.png" -alpha extract -threshold 1% -format "%@\n" info:
  done | python3 -c "
import re, sys
b = [tuple(map(int, re.match(r'(\d+)x(\d+)\+(\d+)\+(\d+)', l).groups())) for l in sys.stdin if l.strip()]
x0 = min(x for w, h, x, y in b) - 2; y0 = min(y for w, h, x, y in b) - 2
x1 = max(x + w for w, h, x, y in b) + 2; y1 = max(y + h for w, h, x, y in b) + 2
print(f'{x1-x0}x{y1-y0}+{x0}+{y0}')")
  mkdir -p "$OUT/$name"
  for i in $(seq 0 8); do
    convert "$raw/cog-$i.png" -crop "$box" +repage -filter Lanczos -resize x32 -strip "$OUT/$name/bar-$i.png"
  done
  convert "$raw/big-0.png" -trim +repage -filter Lanczos -resize 96x96 \
    -gravity center -background none -extent 96x96 -strip "$OUT/$name/header.png"
done
echo "Pronto: $OUT"
