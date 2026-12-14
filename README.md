# Process Watcher

Extensão do GNOME Shell que mostra **CPU, memória, processos, portas abertas e contêineres Docker** na barra superior, com histórico, alertas e ações rápidas.

![Barra superior](docs/barra.png)

<p>
  <img src="docs/painel.png" width="420" alt="Painel">
  <img src="docs/preferencias.png" width="380" alt="Preferências">
</p>

- **Barra:** engrenagem 3D, CPU, RAM e contêineres rodando (CTR). A engrenagem gira mais rápido quando a CPU sobe.
- **Painel:** anéis de CPU, memória e temperatura (ou carga, sem sensor), gráfico dos últimos minutos, processos, portas (pública ou local) e contêineres.
- **Ações rápidas:** encerrar processo, iniciar, parar e reiniciar contêiner, e copiar porta. Todas pedem confirmação, que você pode desligar.
- **Alertas:** CPU ou RAM alta por um tempo, porta pública nova e contêiner que parou sozinho.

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

O GNOME só carrega extensões novas no login. Ao voltar, a engrenagem com CPU, RAM e CTR aparece no canto direito da barra.

> **Docker:** para ver e controlar contêineres, seu usuário precisa estar no grupo `docker`:
> `sudo usermod -aG docker $USER` e saia e entre na sessão. O instalador avisa se faltar.

**Para atualizar,** baixe a versão nova (`git pull`), rode `./install.sh` de novo e saia e entre na sessão.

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

| Comando (stdin) | Efeito |
|---|---|
| `{"cmd":"config","intervals":{"sys":2,"ports":5,"docker":5}}` | muda os intervalos |
| `{"cmd":"docker","req":1,"action":"restart","id":"…"}` | ação no contêiner |
| `{"cmd":"kill","req":2,"pid":123,"name":"python3"}` | SIGTERM, conferindo o nome |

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
  lib/                anéis, gráfico, alertas, notificações, cliente do coletor
  collector/          coletor em Python (psutil + API do Docker)
  schemas/            configurações (GSettings)
  assets/cog/         engrenagens renderizadas com o Sculta
art/                  modelo 3D e scripts do Sculta
tests/python/         pytest + Docker simulado
tests/shell/          teste de fumaça no GNOME Shell sem tela
```

## Licença

[GPL-3.0-or-later](LICENSE).
