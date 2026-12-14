#!/usr/bin/env bash
# Teste de fumaça: carrega a extensão num GNOME Shell sem tela (headless),
# usa um Docker simulado e confere painel, ação com confirmação, alerta,
# preferências e o encerramento do coletor. Capturas vão para smoke-output/.
#
# Precisa de: gnome-shell (45+), gnome-shell-extension-prefs, dbus, python3-psutil, curl.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
UUID="process-watcher@p3dru.github.io"
OUT="${PW_SMOKE_OUT:-$ROOT/smoke-output}"
WORK="$(mktemp -d)"
LOG="$OUT/gnome-shell.log"
mkdir -p "$OUT"; rm -f "$OUT"/*.png "$LOG"

export LANG=C.UTF-8 LC_ALL=C.UTF-8
export HOME="$WORK/home" XDG_RUNTIME_DIR="$WORK/run" PW_SMOKE_OUT="$OUT" PW_DOCKER_SOCK="$WORK/docker.sock"
# Tudo isolado dentro do HOME temporário (a CI define XDG_CONFIG_HOME globalmente).
export XDG_CONFIG_HOME="$HOME/.config" XDG_DATA_HOME="$HOME/.local/share" \
       XDG_CACHE_HOME="$HOME/.cache" XDG_STATE_HOME="$HOME/.local/state"
# Configurações em arquivo, gravadas de forma síncrona: o GNOME Shell lê a lista
# de extensões já pronta ao iniciar. Com o dconf, a gravação podia chegar depois
# da inicialização, e o GNOME deixava a extensão parada em INITIALIZED.
export GSETTINGS_BACKEND=keyfile
mkdir -p "$HOME/.local/share/gnome-shell/extensions" && mkdir -m 700 -p "$XDG_RUNTIME_DIR"
EXT="$HOME/.local/share/gnome-shell/extensions"
cp -r "$ROOT/extension" "$EXT/$UUID"
glib-compile-schemas "$EXT/$UUID/schemas"
cp -r "$ROOT/tests/shell/harness@process-watcher.test" "$EXT/"

# O GNOME Shell precisa do barramento de sistema (em CI ele já existe).
# Confere se ele responde de fato: um socket sobrando de um daemon morto não serve.
if ! gdbus call --system --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
     --method org.freedesktop.DBus.GetId >/dev/null 2>&1; then
  [[ $EUID -eq 0 ]] && SUDO="" || SUDO="sudo -n"
  $SUDO rm -f /run/dbus/system_bus_socket /run/dbus/pid
  $SUDO mkdir -p /run/dbus && $SUDO dbus-daemon --system --fork \
    || { echo "Sem barramento D-Bus de sistema e sem como iniciar um."; exit 1; }
fi

/usr/bin/python3 "$ROOT/tests/python/fake_docker.py" "$PW_DOCKER_SOCK" >/dev/null & FAKE=$!
# Agentes de IA de mentira: logs do Claude Code e do Codex, um Orca e uma sessão "claude".
/usr/bin/python3 "$ROOT/tests/shell/fake_agents.py" "$HOME" "$WORK"
export PW_ORCA_BIN="$WORK/orca"
(cd "$HOME" && exec "$WORK/bin/claude" 300) & AGENT=$!
trap 'kill $FAKE $AGENT 2>/dev/null; rm -rf "$WORK"' EXIT

dbus-run-session -- bash -c '
  gsettings set org.gnome.shell disable-user-extensions false
  gsettings set org.gnome.shell enabled-extensions "[\"'"$UUID"'\", \"harness@process-watcher.test\"]"
  gsettings set org.gnome.desktop.interface color-scheme prefer-dark
  gsettings set org.gnome.desktop.interface icon-theme Adwaita
  export GSETTINGS_SCHEMA_DIR="'"$EXT/$UUID"'/schemas"
  gsettings set org.gnome.shell.extensions.process-watcher interval-docker 2
  gsettings set org.gnome.shell.extensions.process-watcher alert-cooldown 30
  unset GSETTINGS_SCHEMA_DIR
  if ! grep -q "'"$UUID"'" "$XDG_CONFIG_HOME/glib-2.0/settings/keyfile"; then
    echo "configuração não foi gravada antes de iniciar o GNOME Shell" >&2; exit 1
  fi
  gnome-shell --headless --virtual-monitor 1280x900 --wayland --no-x11 >"'"$LOG"'" 2>&1 & GS=$!
  for i in $(seq 1 110); do grep -q "PW-SMOKE done" "'"$LOG"'" 2>/dev/null && break; sleep 1; done
  pgrep -fc "^/usr/bin/python3 .*/collector/daemon[.]py" > "'"$WORK"'/daemons-on"
  gsettings get org.gnome.shell enabled-extensions > "'"$WORK"'/enabled-list"
  gsettings set org.gnome.shell enabled-extensions "[\"harness@process-watcher.test\"]"
  sleep 3
  pgrep -fc "^/usr/bin/python3 .*/collector/daemon[.]py" > "'"$WORK"'/daemons-off"
  kill $GS; wait $GS 2>/dev/null
' 2>/dev/null

# ------------------------------------------------------------- conferência
fail=0
check() { if eval "$2"; then echo "  ok    $1"; else echo "  FALHA $1"; fail=1; fi; }
echo "Teste de fumaça (log: $LOG)"
check "indicador na barra"            'grep -q "PW-SMOKE indicator present" "$LOG"'
check "coletor rodando"               '[[ "$(cat $WORK/daemons-on 2>/dev/null)" -ge 1 ]]'
check "ação confirmada parou o b2"    'grep -q "PW-SMOKE b2-after exited" "$LOG"'
check "queda do c3 detectada"         'grep -q "PW-SMOKE c3-after exited" "$LOG"'
check "alerta de contêiner parado"    'grep -q "PW-SMOKE notifications .*Contêiner parou: redis" "$LOG"'
check "sem alerta para parada manual" '! grep -q "Contêiner parou: api-disasterscan" "$LOG"'
check "sem erros de JS da extensão"   '! grep -E "JS ERROR|\[process-watcher\]|ext-error|had error" "$LOG" | grep -qiv "harness"'
check "botões de ação visíveis"       'grep -qE "PW-SMOKE action-button-width ([1-9][0-9])" "$LOG"'
check "capturas salvas"               '[[ $(ls "$OUT"/*.png 2>/dev/null | wc -l) -ge 9 ]]'
check "agentes de IA lidos"            'grep -qE "PW-SMOKE agents claude-block=[1-9][0-9]* codex-5h=42 orca=ok/3 sessions=[1-9]" "$LOG"'
check "modo de edição abriu"          'grep -q "PW-SMOKE edit-bar true" "$LOG"'
check "card escondido e reordenado"   'grep -q "PW-SMOKE layout ports-visible=false order=system,agents,procs" "$LOG"'
check "tema claro aplicado"           'grep -q "PW-SMOKE light true" "$LOG"'
check "busca de processo"             'grep -qE "PW-SMOKE search [1-9][0-9]* encontrados" "$LOG"'
check "coletor encerrou ao desativar" '[[ "$(cat $WORK/daemons-off 2>/dev/null)" == "0" ]]'
if (( fail )); then
  # Na CI o log completo fica no artefato; aqui vai o essencial direto na saída.
  echo
  echo "---- diagnóstico (gnome-shell.log) ----"
  grep -nE "PW-SMOKE|process-watcher|JS ERROR|JS WARNING|Gjs-CRITICAL|had error|Extension|extension" "$LOG" \
    | grep -vE "extensions.gnome.org" | head -80
  echo "---- extensões ativas: $(cat "$WORK/enabled-list" 2>/dev/null)"
  echo "---- pasta de extensões:"; ls -la "$EXT" "$EXT/$UUID" 2>&1 | head -30
  echo "---- últimas linhas ----"
  tail -25 "$LOG"
fi
exit $fail
