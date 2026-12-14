#!/usr/bin/env bash
# Testa o install.sh numa sessão isolada (HOME temporário + D-Bus próprio):
# instala, reinstala e remove, conferindo que as outras extensões não são tocadas.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
TMPHOME="$(mktemp -d)"
trap 'rm -rf "$TMPHOME"' EXIT
export HOME="$TMPHOME" XDG_DATA_HOME="" LANG=C.UTF-8
UUID="process-watcher@p3dru.github.io"
DEST="$HOME/.local/share/gnome-shell/extensions/$UUID"

dbus-run-session -- bash -c '
  ROOT="'"$ROOT"'"; UUID="'"$UUID"'"; DEST="'"$DEST"'"
  fail=0
  check() { if eval "$2"; then echo "  ok    $1"; else echo "  FALHA $1"; fail=1; fi; }
  list() { gsettings get org.gnome.shell enabled-extensions; }
  gsettings set org.gnome.shell enabled-extensions "[\"ding@rastersoft.com\", \"ubuntu-dock@ubuntu.com\"]"
  before="$(list)"
  echo "Teste do instalador"
  "$ROOT/install.sh" >/tmp/pw-install.log 2>&1;            check "instalação termina sem erro" "[[ $? -eq 0 ]]"
  check "arquivos copiados"           "[[ -f $DEST/extension.js && -f $DEST/collector/daemon.py ]]"
  check "schema compilado"            "[[ -f $DEST/schemas/gschemas.compiled ]]"
  check "ativada na lista"            "list | grep -q $UUID"
  check "outras extensões mantidas"   "list | grep -q ding@rastersoft.com && list | grep -q ubuntu-dock@ubuntu.com"
  "$ROOT/install.sh" >/tmp/pw-install2.log 2>&1;           check "reinstalação funciona"      "[[ $? -eq 0 ]] && grep -q atualizada /tmp/pw-install2.log"
  check "sem duplicar na lista"       "[[ \$(list | grep -o $UUID | wc -l) -eq 1 ]]"
  "$ROOT/install.sh" --remove >/tmp/pw-remove.log 2>&1;    check "remoção termina sem erro"   "[[ $? -eq 0 ]]"
  check "arquivos removidos"          "[[ ! -e $DEST ]]"
  check "lista volta ao que era"      "[[ \"\$(list)\" == \"$before\" ]]"
  exit $fail
' 2>/dev/null
