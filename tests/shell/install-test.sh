#!/usr/bin/env bash
# Testa o install.sh numa sessão isolada (HOME temporário + D-Bus próprio):
# instala, reinstala e remove, conferindo que as outras extensões não são tocadas.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
TMPHOME="$(mktemp -d)"
trap 'rm -rf "$TMPHOME"' EXIT
export HOME="$TMPHOME" LANG=C.UTF-8
# Isola as configurações (a CI define XDG_CONFIG_HOME globalmente, o que faria
# este teste mexer nas configurações compartilhadas com os outros passos).
export XDG_CONFIG_HOME="$HOME/.config" XDG_DATA_HOME="$HOME/.local/share" \
       XDG_CACHE_HOME="$HOME/.cache" XDG_STATE_HOME="$HOME/.local/state"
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
  "$ROOT/install.sh" >$HOME/install.log 2>&1;            check "instalação termina sem erro" "[[ $? -eq 0 ]]"
  check "arquivos copiados"           "[[ -f $DEST/extension.js && -f $DEST/collector/daemon.py ]]"
  check "schema compilado"            "[[ -f $DEST/schemas/gschemas.compiled ]]"
  check "ativada na lista"            "list | grep -q $UUID"
  check "outras extensões mantidas"   "list | grep -q ding@rastersoft.com && list | grep -q ubuntu-dock@ubuntu.com"
  "$ROOT/install.sh" >$HOME/install2.log 2>&1;           check "reinstalação funciona"      "[[ $? -eq 0 ]] && grep -q atualizada $HOME/install2.log"
  check "sem duplicar na lista"       "[[ \$(list | grep -o $UUID | wc -l) -eq 1 ]]"
  "$ROOT/install.sh" --remove >$HOME/remove.log 2>&1;    check "remoção termina sem erro"   "[[ $? -eq 0 ]]"
  check "arquivos removidos"          "[[ ! -e $DEST ]]"
  check "lista volta ao que era"      "[[ \"\$(list)\" == \"$before\" ]]"
  check "não fica em disabled-extensions" "! gsettings get org.gnome.shell disabled-extensions | grep -q $UUID"
  # reinstalar depois de remover: o GNOME não pode ficar com a extensão desativada
  gsettings set org.gnome.shell disabled-extensions "[\"$UUID\"]"   # como deixa um "disable" feito pelo GNOME
  "$ROOT/install.sh" >$HOME/install3.log 2>&1;           check "reinstalar depois de remover" "[[ $? -eq 0 ]]"
  check "reativada na lista"          "list | grep -q $UUID"
  check "tirada de disabled-extensions" "! gsettings get org.gnome.shell disabled-extensions | grep -q $UUID"
  "$ROOT/install.sh" --remove >/dev/null 2>&1
  exit $fail
' 2>/dev/null
