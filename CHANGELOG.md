# Changelog

O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o projeto usa [versionamento semântico](https://semver.org/lang/pt-BR/).

## [0.2.0] - 2026-12-14

Primeira versão como repositório.

### Adicionado
- `install.sh`: instala com um comando e deixa a extensão ligada no próximo login. `./install.sh --remove` desfaz tudo (extensão, preferências, coletor e entrada na lista de extensões ativas, sem tocar nas outras).
- Teste automático do instalador (`make test-install`), também na CI.
- README com instalação em 3 passos, desinstalação e diagnóstico rápido.
- **Preferências** (libadwaita): o que mostrar na barra, cor da engrenagem, intervalos de atualização, tamanho do histórico, alertas e ações.
- **Ações rápidas** com confirmação: encerrar processo próprio (SIGTERM, conferindo o nome para não acertar um PID reaproveitado), iniciar, parar e reiniciar contêiner, e copiar porta.
- **Histórico**: gráfico de CPU e RAM dos últimos minutos.
- **Alertas**: CPU ou RAM acima do limite por um tempo, porta pública nova e contêiner que parou sozinho. Paradas feitas pelo usuário não geram alerta, e alertas iguais respeitam um intervalo mínimo.
- Engrenagem em 4 cores (claro, azul, verde, laranja), renderizada com o Sculta.
- Coletor com protocolo de comandos pelo stdin (`config`, `docker`, `kill`).
- Testes do coletor (pytest), lint (ESLint, Ruff), teste de fumaça num GNOME Shell sem tela, CI no GitHub Actions e pacote `.zip`.

### Corrigido
- Reinstalar depois de desinstalar deixava a extensão desligada: o GNOME guarda a extensão em `disabled-extensions` ao desativá-la, e essa lista tem prioridade. O `install.sh` agora limpa as duas listas.

### Mudado
- Novo UUID: `process-watcher@p3dru.github.io` (antes `monitor@p3dru.dev`).

## [0.1.0] - 2026-12-14

- Protótipo "Monitor": barra com CPU, RAM e contêineres, painel com anéis, processos, portas e Docker, e coletor em processo separado.
