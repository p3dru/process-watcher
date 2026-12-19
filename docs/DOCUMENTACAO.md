# Process Watcher · documentação completa

Versão 0.3.0. Extensão do GNOME Shell (45 a 50) que mostra o estado da máquina na barra superior e num painel que abre ao clicar nela.

Este documento cobre o que cada parte mostra, de onde vem cada número, cada opção, como as peças conversam e o que ainda não é possível. Para instalar, veja o [README](../README.md).

---

## 1. Visão geral

| Onde | O que mostra |
|---|---|
| **Barra superior** | engrenagem 3D, CPU, RAM, CTR (contêineres rodando) e IA (sessões de agentes rodando) |
| **Painel** (clique na barra) | três abas: Processos (Sistema e Processos), IA (Agentes de IA e Conversas ativas) e Contêineres e portas |
| **Modo de edição** (lápis no painel) | liga e desliga itens da barra, tema, engrenagem, quantidade de processos, ordem e visibilidade dos cards |
| **Preferências** (engrenagem no painel) | tudo do modo de edição e mais: intervalos, alertas, ações |
| **Notificações** | CPU ou RAM alta por um tempo, porta pública nova, contêiner que parou sozinho, ação que falhou |

![Painel](painel.png)

---

## 2. Barra superior

![Barra](barra.png)

| Item | Significado | De onde vem |
|---|---|---|
| Engrenagem | gira a cada leitura; 1 a 3 quadros por vez, mais rápido com a CPU alta | 8 quadros PNG renderizados com o Sculta (`art/`) |
| **CPU** | uso total de CPU, em % | `psutil.cpu_percent()` |
| **RAM** | memória usada, em %: total menos a disponível (a mesma conta do Monitor do Sistema) | `psutil.virtual_memory()` |
| **CTR** | número de **contêineres Docker rodando** (todos, não só os 10 da lista) | API do Docker pelo socket, procurado como o comando `docker` faz: `DOCKER_HOST`, o contexto atual (`docker context use`, como o do Docker Desktop), `/var/run/docker.sock`, `$XDG_RUNTIME_DIR/docker.sock` (rootless), `~/.docker/desktop/docker.sock` e o socket do Podman. Mostra `–` sem Docker ou sem permissão |
| **IA** | número de **sessões de agentes de IA rodando** (processos `claude`, `codex`, etc. do seu usuário, uma por pasta) | lista de processos. Mostra `–` se o card de agentes e o item IA estiverem desligados |
| ⚠ | o coletor não conseguiu subir | quase sempre falta o `python3-psutil` |

Cada item pode ser ligado ou desligado no modo de edição ou nas preferências.

---

## 3. Painel

O painel tem um cabeçalho fixo (ícone, "Sistema", tempo ligado, número de processos e carga, e os botões de lápis e de preferências), uma linha de **abas** e, embaixo, os cards da aba aberta. Se não couberem na tela, os cards rolam.

| Aba | Cards |
|---|---|
| **Processos** (abre nela) | Sistema (anéis e gráfico) e Processos |
| **IA** | Agentes de IA e Conversas ativas |
| **Contêineres e portas** | Contêineres e Portas abertas |

Só a aba aberta é desenhada; as outras são desenhadas ao trocar. No modo de edição, subir e descer mudam a ordem dentro da aba.

Quando o GitHub tem uma versão nova, aparece um aviso logo abaixo do cabeçalho, com o botão **Atualizar** (veja a [seção 6.1](#61-atualizações-da-extensão)).

### 3.1 Sistema

- **Anéis:** CPU, memória e temperatura. Sem sensor de temperatura (`coretemp`, `k10temp`, `zenpower`, `acpitz`, `thinkpad`), o terceiro anel vira **Carga** (load average de 1 minuto dividido pelo número de núcleos).
- Cores dos anéis: normal até 64%, amarelo de 65% a 84%, vermelho a partir de 85%. Com "Usar a cor de destaque" ligado, o normal é a cor de destaque do sistema.
- **Gráfico:** CPU e RAM dos últimos minutos (1 a 15, padrão 3).

### 3.2 Processos

![Busca](busca.png)

| Parte | Como funciona |
|---|---|
| Botões **CPU** / **RAM** | ordenam a lista. Com RAM, a barrinha mostra a fatia da memória total |
| CPU de cada processo | fatia da máquina inteira (0 a 100%), como o Monitor do Sistema e a barra. Antes era por núcleo e um processo podia passar de 100% |
| Lupa | abre a busca. Busca por parte do nome ou pelo PID exato, em **todos** os processos (o coletor inclui os que batem, até 50). Esc limpa |
| Quantidade | 3 a 20 (padrão 5), no modo de edição ou nas preferências |
| **X** | encerra o processo. Só aparece nos processos do seu usuário |

**Encerrar um processo:**

1. Clique no **X**. Com a confirmação ligada, aparece um diálogo com **Cancelar**, **Forçar** e **Encerrar**.
2. **Encerrar** manda SIGTERM, o pedido educado para o programa fechar. O coletor espera até 3 segundos. Se o processo continuar vivo, chega uma notificação dizendo para usar Forçar.
3. **Forçar** manda SIGKILL: o processo morre na hora, sem salvar nada.
4. **Shift+clique** no X vai direto para o Forçar (com confirmação, se ela estiver ligada).

Proteções: só processos do seu usuário; o coletor confere se o nome ainda bate com o PID (evita acertar um PID reaproveitado); o próprio coletor e o GNOME Shell que o iniciou não podem ser encerrados por aqui.

### 3.3 Agentes de IA

![Tema claro com o card de agentes](tema-claro.png)

Os **limites do plano** (o percentual de cada janela) só existem no servidor, então vêm da mesma fonte que cada programa usa: o `/usage` do Claude Code, o `/status` do Codex (`codex app-server`) e o `agy usage`. Cada uma é consultada no máximo a cada 3 minutos; se falhar, fica a última leitura boa, com a hora dela. Os tokens vêm dos logs locais. Nenhuma chave de API é usada: só o login que cada programa já tem.

#### Claude Code

| Linha | Significado |
|---|---|
| **Janela de 5 h**, **Semana**, **Semana · modelo** | percentual usado de cada limite do plano e quando renova, os mesmos números do `/usage` |
| **Janela de 5 h** em tokens | só quando o percentual não está disponível (sem login de assinatura, por exemplo): tokens usados na janela atual, cache incluído |
| tokens hoje · 7 dias · respostas | tokens de hoje (desde meia-noite, hora local), dos últimos 7 dias e respostas de hoje, cache incluído |
| hoje: entrada/saída + cache | o total de hoje separado em entrada + saída e cache |
| modelos | os modelos mais usados hoje |

- **Limites do plano:** `GET https://api.anthropic.com/api/oauth/usage`, a consulta que o `/usage` do Claude Code faz, com o login do Claude Code (`~/.claude/.credentials.json`, só o token de acesso). O token é lido do arquivo a cada consulta e só vai para a Anthropic; nada é gravado. Com o login vencido, o card pede para abrir o Claude Code (ele renova sozinho). Esse endpoint não é documentado: se mudar, o card volta para a janela em tokens.
- **Tokens:** `~/.claude/projects/<projeto>/<sessão>.jsonl` (também `$CLAUDE_CONFIG_DIR` e `~/.config/claude`). Cada resposta do Claude grava ali o uso de tokens.
- **Janela de 5 horas:** calculada como o Claude faz: começa na hora cheia da primeira mensagem depois de um intervalo e dura 5 horas.
- **Cache:** os totais incluem os tokens de cache (leitura e criação), como o `/cost` do Claude Code e o `ccusage`. A linha de baixo mostra quanto disso é entrada + saída.
- **Uma resposta, várias linhas:** o Claude Code grava uma linha por bloco da resposta (raciocínio, texto, ferramenta), com o mesmo id; as primeiras trazem a saída parcial do streaming. Cada resposta conta uma vez, com o maior valor visto. Mensagens `<synthetic>` (geradas pelo próprio Claude Code, sem API) ficam de fora.
- **Leitura incremental:** só o que foi acrescentado desde a última leitura; arquivos sem mudança há mais de 7 dias são ignorados.
- **Tokens × limite:** o limite do plano não é contado em tokens fixos (varia com o modelo e com o plano), por isso o percentual vem do servidor e os tokens ficam só como referência.

#### Codex

| Linha | Significado |
|---|---|
| **Janela de 5 h** e **Semana** | percentual usado de cada limite do plano e quando renova, os mesmos números do `/status` |
| outros limites | limites extras da conta (de um modelo específico, por exemplo), com o nome dele |
| tokens hoje · 7 dias | tokens usados |

- **Limites do plano:** `codex app-server` (o servidor JSON-RPC que vem no próprio `codex`), método `account/rateLimits/read`. O Codex pergunta ao servidor com o login dele.
- **Se o app-server falhar** (Codex antigo, sem login), o card usa o percentual da **última resposta** gravada nos logs e avisa. Esse número só muda quando você usa o Codex, por isso podia ficar diferente do `/status`.
- **Tokens:** `~/.codex/sessions/AAAA/MM/DD/rollout-*.jsonl` (ou `$CODEX_HOME`), eventos `token_count`.

#### Antigravity

| Linha | Significado |
|---|---|
| nome do grupo | o grupo de modelos que divide a cota (por exemplo Gemini, ou Claude and GPT) |
| **Janela de 5 h** e **Semana** | percentual usado de cada cota do grupo e quando renova |

- **Fonte:** `agy usage --json` (agy 1.5.22 ou mais novo), só se o comando `agy` existir (ou `$PW_AGY_BIN`). O agy pergunta aos servidores do Google com o login dele; o widget não guarda nem lê esse login.
- **Frequência:** a consulta leva uns segundos e vai à rede, então roda no máximo a cada 3 minutos. Se falhar (sem rede, login vencido), o card continua mostrando a última leitura boa, com a hora dela.
- **Modelos:** os nomes dos grupos vêm do próprio Google. A tela de modelos do agy às vezes mostra nomes desatualizados; o `agy usage` é o que reflete a cota de verdade. Se aparecer "agy antigo", rode `agy update`.

#### Rodando agora

Processos do seu usuário com nome `claude`, `codex`, `agy`, `gemini`, `cursor-agent`, `aider`, `opencode`, `goose` ou `amp`, um por pasta de trabalho, com CPU e há quanto tempo estão abertos. O ponto fica verde quando o agente está usando CPU (trabalhando).

#### Orca

[Orca](https://orca.dev) é o ambiente para rodar vários agentes em paralelo, cada um no seu worktree. O coletor chama `orca agent list --json` (só se o comando `orca` existir) e mostra:

| Estado | Ponto | Significado |
|---|---|---|
| trabalhando | verde | o agente está no meio de um turno |
| esperando você | amarelo | pediu uma resposta ou aprovação |
| bloqueado | vermelho | travou em algo |
| concluído | cinza | terminou o último turno |

Cada linha mostra o título (ou o worktree), o agente e o worktree, e embaixo a última resposta (menos nos concluídos). Mostra até 6 agentes, os que estão trabalhando primeiro. Com o Orca fechado, aparece "Orca fechado.".

Limites: só agentes desta máquina (o Orca lista outros hosts à parte); um agente de terminal só aparece depois de se reportar ao Orca pela primeira vez.

### 3.4 Conversas ativas

Conversas que mudaram nas **últimas 2 horas**, separadas em três abas: **Claude**, **Codex** e **Gemini** (Gemini CLI e Antigravity juntos). Cada aba mostra no rótulo quantas conversas tem, e o cabeçalho do card soma as abertas e o total.

| Parte da linha | Significado |
|---|---|
| ponto | verde: mudou nos últimos 2 minutos (provavelmente respondendo); amarelo: programa aberto; cinza: parada |
| título | o resumo que o agente grava, ou o primeiro pedido da conversa |
| **aberta** / **fechada** | se o programa daquela IA está rodando na mesma pasta (no Antigravity, o estado `active` do agy) |
| embaixo | origem (no Gemini), pasta, modelo e número de pedidos; depois o último pedido |

Mostra até 8 conversas por aba, as abertas primeiro e depois as mais recentes.

- **Claude Code:** `~/.claude/projects/<projeto>/<sessão>.jsonl`, lido de forma incremental. Subagentes (subpastas da sessão) não viram conversas à parte. Textos que o próprio Claude Code injeta (comandos `/`, contexto interno, resultados de ferramenta) não contam como pedido.
- **Codex:** `~/.codex/sessions/AAAA/MM/DD/rollout-*.jsonl`; a pasta vem do `session_meta` e os pedidos dos eventos `user_message`.
- **Gemini CLI:** `~/.gemini/tmp/<projeto>/chats/session-*.json`; a pasta vem do `.project_root` ao lado.
- **Antigravity:** `~/.gemini/antigravity-cli/conversations/<id>.db`. O banco é protobuf sem schema público, então a hora vem do arquivo, e o título e o estado vêm de `agy conversations list` (no máximo uma vez por minuto). Sem o agy no PATH, as conversas aparecem sem título.

### 3.5 Portas abertas

Portas TCP em escuta e UDP sem destino. **Pública** (amarelo) escuta em todos os endereços e pode ser acessada de fora; **local** só em 127.0.0.1 ou ::1. O botão copia `localhost:PORTA` (local) ou o número (pública). Mostra até 6 portas.

### 3.6 Contêineres

Até 10 contêineres, rodando primeiro, com CPU e memória (amostradas a cada 2× o intervalo do Docker, no mínimo 10 s). A CPU é a fatia da máquina inteira (0 a 100%), como na lista de processos; o `docker stats` mostra por núcleo e pode passar de 100%. Botões: reiniciar e parar (rodando) ou iniciar (parado). Uma parada feita por você não gera alerta de "contêiner parou".

---

## 4. Tema do sistema

| Opção | Efeito |
|---|---|
| **Tema: Do sistema** (padrão) | painel escuro quando o GNOME está em modo escuro (`color-scheme = prefer-dark` ou tema GTK terminado em `-dark`), claro nos outros casos. Muda na hora, sem reiniciar |
| **Claro** / **Escuro** | fixa o tema do painel |
| **Cor de destaque** (ligado por padrão) | anéis, linha de CPU do gráfico e botões marcados usam a cor de destaque |
| **Engrenagem: Automática** (padrão) | escolhe entre as 4 engrenagens (clara, azul, verde, laranja) a mais próxima da cor de destaque |

De onde vem a cor de destaque:

1. GNOME 47 ou mais novo: chave `org.gnome.desktop.interface accent-color` (azul, verde-azulado, verde, amarelo, laranja, vermelho, rosa, roxo, ardósia).
2. Ubuntu 24.04 (GNOME 46): o nome do tema Yaru (`Yaru-blue`, `Yaru-sage-dark`, …; `Yaru` sozinho é o laranja).
3. Sem nenhum dos dois: azul do GNOME.

A barra superior em si é desenhada pelo GNOME; os rótulos CPU/RAM/CTR/IA usam opacidade para funcionar em barra clara ou escura.

![Modo de edição](personalizar.png)

---

## 5. Personalizar (modo de edição)

Clique no **lápis** no canto do painel. O painel continua mostrando os dados reais e ganha:

| Controle | Efeito |
|---|---|
| **Barra:** CPU, RAM, CTR, IA | liga e desliga cada item da barra |
| **Tema:** Do sistema, Claro, Escuro · Cor de destaque | como na seção 4 |
| **Engrenagem:** Automática, Clara, Azul, Verde, Laranja | cor da engrenagem |
| **Processos:** − N + | quantos processos mostrar (3 a 20) |
| **↑ ↓** em cada card | muda a ordem |
| **olho** em cada card | esconde ou mostra. Escondido, o card fica apagado no modo de edição e some fora dele |
| **Mais opções** | abre as preferências |
| **Concluir** | sai do modo de edição (fechar o painel também sai) |

Tudo é salvo na hora (GSettings) e vale para as próximas sessões. Esconder o card de agentes **e** o item IA desliga a leitura de agentes no coletor.

---

## 6. Preferências

![Preferências](preferencias.png)

**Geral**

| Grupo | Opções |
|---|---|
| Barra superior | mostrar CPU, memória, contêineres (CTR), sessões de IA (IA); cor da engrenagem |
| Aparência | tema do painel; usar a cor de destaque |
| Painel | mostrar cada card; processos na lista; ordenar processos por |
| Atualização | intervalos de CPU/memória/processos (1–10 s), portas (2–60 s), Docker (2–60 s), agentes de IA (5–120 s); histórico do gráfico (1–15 min) |
| Ações rápidas | mostrar ações; pedir confirmação |

| Atualizações da extensão | avisar sobre versão nova; pasta do repositório; checar a cada N horas |

**Alertas:** ligar alertas; limites de CPU e memória (%); tempo acima do limite; porta pública nova; contêiner que parou; intervalo mínimo entre alertas iguais.

Todas as chaves (para `gsettings` ou `dconf`) estão em `extension/schemas/org.gnome.shell.extensions.process-watcher.gschema.xml`. Exemplo:

```bash
gsettings --schemadir ~/.local/share/gnome-shell/extensions/process-watcher@p3dru.github.io/schemas \
  set org.gnome.shell.extensions.process-watcher procs-count 10
```

| Chave | Tipo | Padrão |
|---|---|---|
| `show-cpu`, `show-ram`, `show-containers`, `show-agents` | booleano | `true` |
| `cog-color` | `auto`, `light`, `blue`, `green`, `orange` | `auto` |
| `theme` | `auto`, `dark`, `light` | `auto` |
| `use-accent` | booleano | `true` |
| `cards-order` | lista | `['system', 'procs', 'agents', 'chats', 'ports', 'containers']` |
| `cards-hidden` | lista | `[]` |
| `procs-count` | 3 a 20 | 5 |
| `procs-sort` | `cpu`, `mem` | `cpu` |
| `interval-sys`, `interval-ports`, `interval-docker`, `interval-agents` | segundos | 2, 5, 5, 10 |
| `history-minutes` | 1 a 15 | 3 |
| `alerts-enabled`, `alert-new-port`, `alert-container-down` | booleano | `true` |
| `alert-cpu`, `alert-ram` | % | 90 |
| `alert-sustain` | segundos | 20 |
| `alert-cooldown` | segundos | 300 |
| `actions-enabled`, `confirm-actions` | booleano | `true` |
| `update-check` | booleano | `true` |
| `update-repo` | caminho | vazio (a pasta de onde o `install.sh` rodou) |
| `update-check-hours` | 1 a 168 | 6 |

### 6.1 Atualizações da extensão

![Aviso de versão nova](atualizacao.png)

O coletor faz `git fetch` na pasta do repositório (a de onde você rodou o `install.sh`, gravada em `~/.local/share/gnome-shell/extensions/process-watcher@p3dru.github.io/.origem`) um minuto depois do login e, depois, a cada 6 horas. Se o branch que você acompanha no GitHub (normalmente `origin/main`) tem commits que a sua pasta não tem:

1. aparece uma notificação "Process Watcher X.Y.Z disponível", uma vez por versão;
2. o painel mostra o aviso com o número de commits e a mensagem do último;
3. **Atualizar** pede confirmação, faz `git pull --ff-only` na pasta e reinstala a extensão (pelo `.githooks/auto-install`, ou pelo `install.sh` se ele não existir);
4. o aviso muda para "Atualizado" e chega uma notificação pedindo para sair e entrar na sessão, que é o que carrega o código novo no Wayland.

Por que `git` e não a API do GitHub: funciona com repositório privado, usa as mesmas credenciais do seu `git pull` e não tem limite de chamadas. O git roda sem pedir nada (sem senha, sem pergunta de chave SSH); se precisar de interação, ou se estiver sem rede, a checagem só falha em silêncio e tenta de novo na próxima vez.

O botão não mexe em trabalho seu: se a sua pasta tem commits que não estão no GitHub, ou mudanças não salvas em arquivos que a atualização altera, ele recusa e diz o motivo. Commits locais à frente do GitHub não contam como atualização.

Para desligar: Preferências → Atualizações da extensão, ou `update-check false`.

---

## 7. Arquitetura

```
GNOME Shell (extension.js)                     processo separado (collector/daemon.py)
┌────────────────────────────────┐  stdin JSON  ┌──────────────────────────────────────┐
│ barra + painel + modo de edição│ ───────────▶ │ thread principal: CPU, RAM, processos│
│ lib/theme.js   tema e destaque │              │   portas, Docker (socket)            │
│ lib/agents-view.js card de IA  │ ◀─────────── │ thread "agentes": logs do Claude e   │
│ lib/daemon.js  E/S assíncrona  │  stdout JSON │   do Codex, processos, `orca`        │
└────────────────────────────────┘              └──────────────────────────────────────┘
```

- **Nada bloqueia o GNOME Shell.** A coleta roda fora dele; a extensão só lê linhas JSON sem bloquear e redesenha o painel apenas quando ele está aberto.
- **Cada fonte tem seu intervalo.** CPU/processos a cada 2 s, portas e Docker a cada 5 s, estatísticas dos contêineres a cada 10 s, agentes a cada 10 s.
- **Agentes numa thread à parte.** Ler logs grandes ou esperar o `orca` (até 4 s) e o `agy usage` (alguns segundos, a cada 3 min) não atrasa a leitura de CPU. Só roda se o card ou o item IA estiverem visíveis.
- **O coletor não fica órfão.** Se a extensão for desativada ou o Shell cair, o stdin fecha e o coletor sai. Se o coletor morrer, a extensão o reinicia em 5 s.

### Protocolo

| Saída (stdout) | |
|---|---|
| `{"type":"snapshot","sys":{…},"procs":[…],"ports":[…],"docker":{…},"docker_usage":{…},"agents":{…},"self":{…}}` | a cada leitura |
| `{"type":"result","req":N,"ok":true,"message":"ok"}` | resposta de uma ação |

| Entrada (stdin) | |
|---|---|
| `{"cmd":"config","intervals":{"sys":2,"ports":5,"docker":5,"dstats":10,"agents":10},"agents":true}` | intervalos e leitura de agentes |
| `{"cmd":"procs","query":"firefox"}` | busca de processos |
| `{"cmd":"kill","req":N,"pid":123,"name":"python3","force":false}` | encerrar (SIGTERM ou SIGKILL) |
| `{"cmd":"docker","req":N,"action":"start|stop|restart","id":"…"}` | ação em contêiner |
| `{"cmd":"config",…,"updates":{"on":true,"repo":"","hours":6}}` | aviso de versão nova |
| `{"cmd":"update-check"}` | checa agora |
| `{"cmd":"update-apply","req":N}` | `git pull` + reinstala |

`update` no snapshot (só com o aviso ligado e depois da primeira checagem): `{"status":"ok","available":true,"behind":2,"ahead":0,"branch":"origin/main","local":"abc1234","remote":"…","subject":"…","version":"0.4.0","repo":"…","checked":0}`, `{"status":"error","message":"…"}` ou `{"status":"installed"}`.

`agents` no snapshot:

```json
{
  "claude": {"today": 0, "today_io": 0, "today_cache": 0, "week": 0, "week_io": 0, "msgs_today": 0, "models": [],
             "block": {"start": 0, "end": 0, "tokens": 0, "tokens_io": 0, "msgs": 0}},
  "codex": {"today": 0, "week": 0,
            "limits": {"plan": "plus", "primary": {"used": 42.0, "minutes": 300, "resets_at": 0},
                       "secondary": {"used": 13.0, "minutes": 10080, "resets_at": 0}}},
  "agy": {"status": "ok", "t": 0, "stale": "…só quando a última consulta falhou",
          "groups": [{"name": "Gemini", "windows": [{"window": "5h", "label": "Janela de 5 h", "used": 40.0,
                                                    "resets_at": 0, "disabled": false}]}]},
  "sessions": [{"pid": 1, "name": "claude", "agent": "Claude Code", "cwd": "/home/…", "started": 0, "cpu": 0.0, "mem": 0}],
  "orca": {"status": "ok", "total": 3, "working": 1,
           "agents": [{"id": "…", "agent": "claude", "kind": "chat", "state": "working", "workspace": "…",
                       "repo": "…", "title": "…", "last": "…", "updated": 0}]},
  "chats": {"window": 7200,
            "claude": {"total": 1, "open": 1,
                       "items": [{"id": "…", "title": "…", "last": "…", "cwd": "/home/…", "model": "…",
                                  "prompts": 3, "updated": 0, "open": true}]},
            "codex": {"total": 0, "open": 0, "items": []},
            "gemini": {"total": 0, "open": 0, "items": []}}
}
```

Cada parte vale `null` quando a ferramenta não está instalada ou não tem dados. Em `chats`, as conversas do Gemini trazem também `source` (`Gemini CLI` ou `Antigravity`).

### Arquivos

| Arquivo | Papel |
|---|---|
| `extension/extension.js` | indicador, painel, modo de edição e ações |
| `extension/prefs.js` | preferências (libadwaita) |
| `extension/lib/theme.js` | lê claro/escuro e cor de destaque do sistema |
| `extension/lib/agents-view.js` | desenha o card de agentes |
| `extension/lib/chats-view.js` | desenha o card de conversas ativas (abas por IA) |
| `extension/lib/ui.js` | rótulos, botões, chips, barrinhas |
| `extension/lib/format.js` | cores (paleta clara e escura) e formatação |
| `extension/lib/ring.js`, `sparkline.js` | anéis e gráfico (Cairo) |
| `extension/lib/daemon.js` | cliente do coletor |
| `extension/lib/alerts.js`, `notify.js`, `confirm.js` | alertas, notificações, diálogo |
| `extension/collector/collector.py` | sistema, processos, portas, Docker, thread de coleta |
| `extension/collector/agents.py` | Claude Code, Codex, Antigravity, sessões e Orca |
| `extension/collector/chats.py` | conversas ativas do Claude Code, Codex, Gemini CLI e Antigravity |
| `extension/collector/updates.py` | aviso de versão nova (`git fetch`) e atualização (`git pull` + instalação) |
| `extension/collector/daemon.py` | protocolo stdin/stdout |

---

## 8. Consumo

O coletor gasta cerca de 0,4% de um núcleo e 20 MB (medido no GNOME 46). A leitura de agentes acrescenta pouco depois da primeira passada: a primeira lê os logs dos últimos 7 dias inteiros, as seguintes só o que mudou. Com muitos logs de Claude Code, a primeira leitura pode levar alguns segundos, sem travar nada.

Para gastar menos: aumente os intervalos, ou esconda o card de agentes e o item IA.

---

## 9. Segurança e privacidade

- Nenhum dado sai da máquina. Os acessos à rede são o `git fetch` do aviso de versão nova, na pasta do repositório, com as suas credenciais do git (desligue em Preferências se preferir), e as consultas de limite do plano: `api.anthropic.com/api/oauth/usage` com o login do Claude Code, `codex app-server` e `agy usage` (estes dois feitos pelo próprio programa). Elas só rodam com o card de agentes, o de conversas ou o item IA visível, no máximo a cada 3 minutos. O Docker é um socket local e o Orca é um comando local.
- Os logs de IA são só lidos, nunca alterados. A última resposta de um agente do Orca e o último pedido de cada conversa ativa aparecem no painel: lembre disso ao compartilhar a tela (ou esconda os cards no modo de edição).
- Ações (encerrar processo, contêineres) só acontecem quando você clica, pedem confirmação por padrão e são limitadas ao seu usuário.

---

## 10. Testes

| Comando | O que confere |
|---|---|
| `make test` | pytest do coletor: sistema, processos (busca, SIGTERM ignorado, SIGKILL), portas, Docker simulado, protocolo, agentes (logs falsos do Claude e do Codex, Orca falso, sessões) |
| `make lint` | ESLint e Ruff |
| `make test-install` | instalar, reinstalar e remover numa sessão isolada |
| `make smoke` | GNOME Shell sem tela: barra, painel, ação com confirmação, alerta, preferências, card de agentes, modo de edição, esconder e reordenar cards, tema claro, busca e encerramento do coletor. Salva 9 capturas em `smoke-output/` |

---

## 11. Perguntas e limites conhecidos

**O que é CTR?** Contêineres Docker rodando. **IA** é o número de sessões de agentes de IA rodando.

**Por que o card do Claude não mostra "faltam X%"?** O Claude Code não grava o percentual do limite do plano nos logs, e a única forma de obter isso é uma API interna e não documentada. O card mostra o uso real da janela de 5 horas e do dia, que é o que dá para medir com segurança.

**E o custo em dólares?** Não é mostrado: os preços mudam e, nos planos por assinatura, o custo não depende dos tokens.

**Funciona com o Claude Desktop ou o Claude.ai?** Não: só o Claude Code grava esses logs na máquina.

**O Orca está aberto mas aparece "Orca fechado".** O comando `orca` precisa estar no PATH do GNOME Shell (normalmente `/usr/local/bin` ou `~/.local/bin`). Teste com `orca agent list --json` no terminal.

**Mudei o tema e o painel não mudou.** Feche e abra o painel. Se continuar, confira `gsettings get org.gnome.desktop.interface color-scheme`.

**Ideias para depois:** disco e rede nos anéis, GPU (uso e VRAM), encerrar o processo dono de uma porta, logs de contêiner, mandar mensagem para um agente do Orca direto do painel (`orca agent send`), ordem dos cards também nas preferências.
