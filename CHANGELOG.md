# Changelog

O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o projeto usa [versionamento semântico](https://semver.org/lang/pt-BR/).

## [Não lançado]

### Adicionado
- **Aviso de versão nova:** o coletor faz `git fetch` na pasta de onde a extensão foi instalada (um minuto depois do login e a cada 6 horas) e avisa com notificação e um aviso no painel quando o GitHub tem commits novos. O botão **Atualizar** faz `git pull --ff-only` e reinstala. Funciona com repositório privado; pasta, intervalo e liga/desliga nas preferências.
- **Auto-instalação para quem desenvolve:** `bash .githooks/setup` liga hooks do git que reinstalam a extensão a cada commit, pull, troca de branch ou rebase que mude `extension/`.
- O `install.sh` grava de qual pasta a extensão foi instalada (`.origem`).
- **Antigravity no card de agentes:** cota de 5 horas e da semana de cada grupo de modelos (Gemini; Claude e GPT), lida com `agy usage --json` a cada 3 minutos. Processos `agy` aparecem em "Rodando agora".
- **Card "Conversas ativas":** conversas das últimas 2 horas numa aba por IA (Claude, Codex, Gemini), com título, último pedido, pasta, modelo e se o programa ainda está aberto. O Gemini junta Gemini CLI e Antigravity (`agy conversations list`).
- **Abas no painel:** Processos (Sistema e Processos), IA (Agentes de IA e Conversas ativas) e Contêineres e portas. Só a aba aberta é desenhada.
- **Limites do plano do Claude Code e do Codex**, com os mesmos números do `/usage` e do `/status`: o Claude pela consulta que o `/usage` faz (`api.anthropic.com/api/oauth/usage`, com o login do Claude Code), o Codex pelo `codex app-server` (`account/rateLimits/read`). Janela de 5 h, semana e limites por modelo, a cada 3 minutos. Os tokens dos logs ficam como referência.
- **Docker em outros lugares:** o socket é procurado como o comando `docker` faz (`DOCKER_HOST`, contexto atual do Docker Desktop, rootless, Podman).

### Corrigido
- **CTR:** contava só os 10 contêineres da lista; agora conta todos os que estão rodando.
- **RAM:** o valor em GB ("usada") deixava buffers e cache de fora e não batia com o percentual ao lado; agora é total menos disponível, como o Monitor do Sistema.
- **CPU dos processos e contêineres:** era por núcleo (podia passar de 100%); agora é a fatia da máquina inteira, como a CPU da barra.
- **Tokens do Claude Code:** uma resposta com vários blocos (raciocínio, texto, ferramenta) vira várias linhas no log, e só a última tem a saída completa; o coletor contava a primeira e ficava abaixo do real. Agora conta o uso final de cada resposta, ignora mensagens `<synthetic>` e os totais incluem o cache, como o `/cost` e o `ccusage` (a parte de entrada/saída aparece numa linha à parte).

## [0.3.0] - 2026-12-14

### Adicionado
- **Tema do sistema:** o painel acompanha o modo claro ou escuro do GNOME (ou fica fixo em claro ou escuro) e usa a cor de destaque do sistema nos anéis, no gráfico e nos botões. Lê `accent-color` no GNOME 47+ e o nome do tema Yaru no Ubuntu 24.04.
- **Engrenagem automática:** a cor da engrenagem segue a cor de destaque (nova opção padrão).
- **Card "Agentes de IA":** janela de 5 horas, uso de hoje e dos últimos 7 dias do Claude Code (lido dos logs locais); limites de 5 horas e da semana do Codex; sessões de agentes rodando (claude, codex, gemini, cursor-agent, aider, opencode, goose, amp); agentes abertos no Orca (`orca agent list --json`), com estado e última resposta.
- **IA na barra:** número de sessões de agentes rodando.
- **Processos:** até 20 na lista (padrão 5), ordenar por CPU ou memória, busca por nome ou PID (procura em todos os processos, não só nos mais pesados) e **Forçar** (SIGKILL) no diálogo ou com Shift+clique no X.
- **Modo de edição** (lápis no painel): liga e desliga itens da barra, escolhe tema, cor de destaque, engrenagem e quantidade de processos, e reordena ou esconde cada card, vendo o resultado na hora.
- Painel com rolagem quando não cabe na tela.
- Coletor: comando `procs` (busca) e `force` no `kill`; leitura de agentes numa thread à parte para não atrasar CPU e memória.
- Documentação completa em `docs/DOCUMENTACAO.md`.

### Mudado
- O SIGTERM agora espera até 3 s e avisa se o processo ignorou o pedido.
- O rótulo das legendas da barra usa opacidade em vez de branco fixo, para funcionar em barra clara.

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
