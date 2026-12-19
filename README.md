# Process Watcher

Extensão do GNOME Shell que mostra **CPU, memória, processos, portas abertas, contêineres Docker e agentes de IA** (Claude Code, Codex, Antigravity, Orca) na barra superior, com histórico, alertas, ações rápidas e um painel que você monta do seu jeito.

![Barra superior](docs/barra.png)

<p>
  <img src="docs/painel.png" width="400" alt="Painel no tema escuro">
  <img src="docs/tema-claro.png" width="400" alt="Painel no tema claro, com o card de agentes de IA">
</p>

- **Barra:** engrenagem 3D, CPU, RAM, contêineres Docker rodando (**CTR**) e sessões de agentes de IA rodando (**IA**). A engrenagem gira mais rápido quando a CPU sobe.
- **Painel:** anéis de CPU, memória e temperatura (ou carga, sem sensor), gráfico dos últimos minutos, processos, agentes de IA, portas (pública ou local) e contêineres.
- **Tema do sistema:** segue o modo claro ou escuro e a cor de destaque do GNOME (ou do Yaru, no Ubuntu).
- **Processos:** ordene por CPU ou memória, busque por nome ou PID e encerre com o **X** (Shift+clique ou o botão **Forçar** do diálogo mandam SIGKILL).
- **Abas:** Processos, IA e Contêineres e portas, para não rolar uma tela só.
- **Agentes de IA:** limites do plano do Claude Code, do Codex e do Antigravity (os mesmos números do `/usage`, do `/status` e do `agy usage`), tokens do dia, conversas ativas de cada IA em abas (Claude, Codex, Gemini), sessões rodando e agentes do [Orca](https://orca.dev) com estado e última resposta.
- **Personalizar (lápis no painel):** escolha o que vai na barra, o tema, a engrenagem e quantos processos mostrar, e reordene ou esconda cada card vendo o resultado na hora.
- **Ações rápidas:** encerrar processo, iniciar, parar e reiniciar contêiner, e copiar porta. Todas pedem confirmação, que você pode desligar.
- **Alertas:** CPU ou RAM alta por um tempo, porta pública nova e contêiner que parou sozinho.
- **Atualização pelo painel:** avisa quando o GitHub tem uma versão nova e o botão **Atualizar** faz o `git pull` e reinstala.

<p>
  <img src="docs/personalizar.png" width="400" alt="Modo de edição">
  <img src="docs/busca.png" width="400" alt="Busca de processos">
</p>

A documentação completa (cada tela, cada opção, de onde vem cada número e os limites) está em [docs/DOCUMENTACAO.md](docs/DOCUMENTACAO.md).

<img src="docs/confirmacao.png" width="420" alt="Confirmação"> <img src="docs/alerta.png" width="420" alt="Alerta">

Funciona no GNOME 45 a 50 (Ubuntu 24.04 em diante).

## Instalar

São 3 passos. Precisa do Ubuntu 24.04 ou mais novo (GNOME 45 a 50).

**1. Baixe o projeto**

```bash
git clone https://github.com/p3dru/process-watcher
cd process-watcher
```

Sem git, use **Code → Download ZIP** nesta página, descompacte, abra um terminal dentro da pasta e, no passo 2, use `bash install.sh`.

**2. Rode o instalador**

```bash
./install.sh
```

Ele confere o sistema, instala o `python3-psutil` se faltar (pedindo sua senha), copia a extensão e a deixa marcada para ligar sozinha.

**3. Saia da sessão e entre de novo**

O GNOME só carrega extensões novas no login. Ao voltar, a engrenagem com CPU, RAM, CTR e IA aparece no canto direito da barra.

> **Docker:** para ver e controlar contêineres, seu usuário precisa estar no grupo `docker`:
> `sudo usermod -aG docker $USER` e saia e entre na sessão. O instalador avisa se faltar.

**Para atualizar,** clique em **Atualizar** quando o painel avisar que há versão nova: ele faz o `git pull` na pasta de onde você instalou e reinstala. Depois, saia e entre na sessão. À mão: `git pull`, `./install.sh` e novo login. Detalhes na [documentação](docs/DOCUMENTACAO.md#61-atualizações-da-extensão).

**Para não precisar rodar o instalador a cada mudança,** ligue uma vez a auto-instalação:

```bash
bash .githooks/setup
```

A partir daí, todo `git commit`, `git pull`, troca de branch ou rebase que mudar algo em `extension/` reinstala a extensão sozinho e mostra uma notificação. Se nada em `extension/` mudou, ele não faz nada. Ainda é preciso sair e entrar na sessão para o GNOME carregar o código novo: no Wayland não dá para recarregar uma extensão sem novo login. Para testar antes disso, use `make smoke`. Para desligar: `bash .githooks/setup --off`.

## Desinstalar

Dentro da pasta do projeto, rode:

```bash
./install.sh --remove
```

Isso remove a extensão, apaga as preferências dela, encerra o coletor e a tira da lista de extensões ativas, sem mexer nas outras. Se a engrenagem ainda aparecer na barra, saia e entre na sessão.

<details>
<summary>Apagou a pasta do projeto? Remova à mão</summary>

```bash
gnome-extensions disable process-watcher@p3dru.github.io
rm -rf ~/.local/share/gnome-shell/extensions/process-watcher@p3dru.github.io
pkill -f process-watcher@p3dru.github.io/collector/daemon.py
```

Depois confira se ela saiu da lista de extensões ativas:

```bash
gsettings get org.gnome.shell enabled-extensions
```

Se `process-watcher@p3dru.github.io` ainda aparecer, rode `gsettings set` com a mesma lista sem ele.
</details>

<details>
<summary>Não funcionou? Diagnóstico rápido</summary>

```bash
gnome-extensions info process-watcher@p3dru.github.io | grep -iE "state|estado"
pgrep -af collector/daemon.py
journalctl -b 0 -o cat _COMM=gnome-shell | grep -i process-watcher | tail -20
```

| Estado | O que fazer |
|---|---|
| `ACTIVE` / `ATIVO`, e aparece uma linha com `daemon.py` | está funcionando |
| `INITIALIZED`, ou "doesn't exist" | falta sair e entrar na sessão |
| `ERROR` | o motivo está no `journalctl`: abra uma issue com essa saída |
| ⚠ na barra | o coletor não sobe: `sudo apt install python3-psutil` |
</details>

## Como funciona

```
GNOME Shell                                processo separado
┌──────────────────────────┐   stdin (JSON)  ┌───────────────────────────┐
│ extension.js             │ ──────────────▶ │ collector/daemon.py       │
│  barra + painel + alertas│                 │  psutil: CPU, RAM, portas │
│  lib/daemon.js (E/S async)│ ◀────────────── │  API do Docker (socket)   │
└──────────────────────────┘  stdout (JSON)  └───────────────────────────┘
```

- **A coleta roda fora do GNOME Shell.** Uma leitura lenta (o Docker demorando a responder, por exemplo) nunca trava a barra.
- **Uma linha JSON por leitura.** A extensão só lê essas linhas, sem bloquear, e redesenha o painel apenas enquanto ele está aberto.
- **O coletor não fica órfão.** Ao desativar a extensão, ou se o Shell cair, o stdin fecha e o coletor termina sozinho. Se ele morrer, a extensão o reinicia.
- **Ações:**
  - Encerrar processo só vale para processos do seu usuário, e o coletor confere se o nome ainda bate com o PID antes de agir.
  - Contêiner só aceita `start`, `stop` e `restart`.
- **Agentes de IA:** sem chave de API. Os limites do plano vêm do servidor de cada IA, no máximo a cada 3 minutos: a consulta do `/usage` com o login do Claude Code, o `codex app-server` e o `agy usage`. Os logs do Claude Code e do Codex são lidos de forma incremental, e o `orca` só é chamado se estiver instalado. A leitura roda numa thread à parte e só fica ligada se o card ou o item IA da barra estiverem visíveis.

| Comando (stdin) | Efeito |
|---|---|
| `{"cmd":"config","intervals":{"sys":2,"ports":5,"docker":5,"agents":10},"agents":true}` | muda os intervalos e liga a leitura de agentes |
| `{"cmd":"docker","req":1,"action":"restart","id":"…"}` | ação no contêiner |
| `{"cmd":"kill","req":2,"pid":123,"name":"python3"}` | SIGTERM, conferindo o nome (`"force":true` para SIGKILL) |
| `{"cmd":"procs","query":"firefox"}` | inclui na lista os processos com esse nome ou PID |

### Consumo

Medido num GNOME Shell 46: o coletor gasta cerca de **0,4% de um núcleo e 20 MB**, e o Shell inteiro, com a extensão, fica em 0,1 a 0,2%. Os intervalos são configuráveis nas preferências.

## Ícones feitos com o Sculta

A engrenagem é um modelo 3D escrito em [Sculta](https://github.com/wrong-nebula/sculta) ([`art/cog.sculta`](art/cog.sculta)). O `art/gen.mjs` renderiza 9 quadros girando de 5° em 5°, com fundo transparente. Como são 8 dentes, a cada 45° a engrenagem fica igual de novo, então 9 quadros fecham o ciclo. O `art/regen.sh` gera as 4 cores em `extension/assets/cog/`.

![Engrenagens](docs/engrenagens.png)

```bash
make art          # precisa de node 18+ e imagemagick
```

O Sculta só roda na hora de gerar as imagens. Com a extensão em uso, ele não roda e não pesa nada.

## Desenvolvimento

```bash
npm ci            # ESLint
make lint         # ESLint + Ruff
make test         # pytest do coletor (usa um Docker simulado)
make test-install # testa o install.sh numa sessão isolada
make smoke        # sobe um GNOME Shell sem tela, testa e salva capturas em smoke-output/
make pack         # gera dist/process-watcher@p3dru.github.io.shell-extension.zip
```

O `make smoke` precisa de `gnome-shell`, `gnome-shell-extension-prefs` e `librsvg2-common`. Ele confere:
- o indicador na barra;
- o coletor rodando;
- uma ação confirmada pelo diálogo;
- o alerta de contêiner que caiu, e que uma parada manual não gera alerta;
- os botões de ação visíveis;
- o card de agentes de IA (com logs falsos do Claude Code e do Codex, um Orca falso e um agy falso);
- o modo de edição, esconder e reordenar cards, o tema claro e a busca de processos;
- a ausência de erros de JS;
- o encerramento do coletor ao desativar.

A CI roda tudo isso em cada push. Em tags `v*`, ela publica o `.zip` como release.

Para testar mudanças sem sair da sessão:
- GNOME 46: `dbus-run-session -- gnome-shell --nested --wayland`
- GNOME 49 ou mais novo: `dbus-run-session -- gnome-shell --devkit`

Logs: `journalctl -f -o cat /usr/bin/gnome-shell | grep -i process-watcher`

### Estrutura

```
extension/            o que vai para o GNOME (pasta da extensão)
  extension.js        indicador, painel e ações
  prefs.js            preferências (libadwaita)
  lib/                anéis, gráfico, tema, card de agentes, alertas, notificações, cliente do coletor
  collector/          coletor em Python (psutil, API do Docker, logs de agentes de IA, Orca)
  schemas/            configurações (GSettings)
  assets/cog/         engrenagens renderizadas com o Sculta
art/                  modelo 3D e scripts do Sculta
tests/python/         pytest + Docker simulado
tests/shell/          teste de fumaça no GNOME Shell sem tela
```

## Licença

[GPL-3.0-or-later](LICENSE).
