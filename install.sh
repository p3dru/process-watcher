#!/usr/bin/env bash
# Instala ou remove o Process Watcher para o seu usuário (sem sudo, exceto
# para instalar o python3-psutil se ele faltar).
#
#   ./install.sh            instala e deixa ligado a partir do próximo login
#   ./install.sh --remove   remove tudo: extensão, configurações e coletor
set -euo pipefail

UUID="process-watcher@p3dru.github.io"
SCHEMA="org.gnome.shell.extensions.process-watcher"
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions/$UUID"
SRC="$(cd "$(dirname "$0")" && pwd)/extension"

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
ok()   { printf '\033[1;32m ✓ \033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m ! \033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m ✗ \033[0m %s\n' "$*" >&2; exit 1; }

# Ajusta as listas do GNOME sem mexer nas outras extensões:
#   add    -> entra em enabled-extensions e sai de disabled-extensions
#   remove -> sai das duas
# (o GNOME põe a extensão em disabled-extensions quando ela é desativada, e essa
#  lista tem prioridade: sem limpá-la, uma reinstalação ficaria desligada)
enabled_list() {
  /usr/bin/python3 - "$1" "$UUID" <<'PY'
import ast, subprocess, sys
op, uuid = sys.argv[1:]

def get(key):
    raw = subprocess.run(["gsettings", "get", "org.gnome.shell", key],
                         capture_output=True, text=True, check=True).stdout.strip()
    raw = raw.removeprefix("@as").strip()
    return list(ast.literal_eval(raw)) if raw else []

def put(key, items):
    subprocess.run(["gsettings", "set", "org.gnome.shell", key, str(items)], check=True)

enabled, disabled = get("enabled-extensions"), get("disabled-extensions")
if uuid in disabled:
    put("disabled-extensions", [x for x in disabled if x != uuid])
if op == "add" and uuid not in enabled:
    put("enabled-extensions", enabled + [uuid])
elif op == "remove" and uuid in enabled:
    put("enabled-extensions", [x for x in enabled if x != uuid])
PY
}

remove() {
  say "Removendo o Process Watcher"
  gnome-extensions disable "$UUID" >/dev/null 2>&1 || true
  enabled_list remove && ok "tirado da lista de extensões ativas" || warn "não consegui editar a lista de extensões"
  pkill -f "$UUID/collector/daemon.py" >/dev/null 2>&1 && ok "coletor encerrado" || true
  if [[ -d "$DEST/schemas" ]]; then
    GSETTINGS_SCHEMA_DIR="$DEST/schemas" gsettings reset-recursively "$SCHEMA" 2>/dev/null \
      && ok "preferências apagadas" || true
  fi
  rm -rf "$DEST" && ok "arquivos removidos"
  echo
  echo "Pronto. Se a engrenagem ainda aparecer na barra, saia da sessão e entre de novo."
}

install() {
  say "Conferindo o sistema"
  command -v gnome-shell >/dev/null || die "GNOME Shell não encontrado."
  ver=$(gnome-shell --version | grep -oE '[0-9]+' | head -1)
  (( ver >= 45 )) || die "Precisa do GNOME 45 ou mais novo (o seu é $ver)."
  ok "GNOME $ver"
  [[ -x /usr/bin/python3 ]] || die "Python 3 do sistema não encontrado em /usr/bin/python3."
  if ! /usr/bin/python3 -c "import psutil" 2>/dev/null; then
    say "Instalando python3-psutil (vai pedir sua senha)"
    sudo apt-get install -y python3-psutil
  fi
  ok "python3-psutil"

  say "Copiando a extensão"
  upgrade=false
  [[ -d "$DEST" ]] && upgrade=true
  rm -rf "$DEST"
  mkdir -p "$DEST"
  cp -r "$SRC"/. "$DEST"/
  find "$DEST" -name __pycache__ -prune -exec rm -rf {} +
  glib-compile-schemas "$DEST/schemas"
  # de onde veio: o aviso de atualização usa esta pasta para o git fetch/pull
  dirname "$SRC" >"$DEST/.origem"
  ok "$DEST"

  say "Ativando"
  enabled_list add
  if $upgrade; then
    ok "atualizada"
    echo
    echo "   Saia da sessão e entre de novo para carregar a versão nova."
  elif gnome-extensions enable "$UUID" >/dev/null 2>&1 && \
     gnome-extensions info "$UUID" 2>/dev/null | grep -qiE "state: *(active|enabled)|estado: *(ativ)"; then
    ok "ativa agora: olhe a barra superior"
  else
    ok "vai ligar sozinha no próximo login"
    echo
    echo "   Falta só um passo: saia da sessão e entre de novo."
    echo "   (o GNOME no Wayland só carrega extensões novas no login)"
  fi

  if command -v docker >/dev/null && ! id -nG | grep -qw docker; then
    echo
    warn "Seu usuário não está no grupo docker; a parte de contêineres vai mostrar \"sem acesso\"."
    echo "   Para liberar: sudo usermod -aG docker \$USER   (e saia/entre na sessão)"
  fi
  echo
  echo "Para remover depois: ./install.sh --remove"
}

case "${1:-}" in
  --remove|--uninstall|-r) remove ;;
  ""|--install) install ;;
  -h|--help) sed -n '2,7p' "$0" | sed 's/^# \{0,1\}//' ;;
  *) die "Opção desconhecida: $1 (use --help)" ;;
esac
