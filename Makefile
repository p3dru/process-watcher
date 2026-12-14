UUID      := process-watcher@p3dru.github.io
EXT_DIR   := extension
DIST      := dist
ZIP       := $(DIST)/$(UUID).shell-extension.zip
INSTALL   := $(HOME)/.local/share/gnome-shell/extensions/$(UUID)
PY        ?= /usr/bin/python3

.PHONY: help test lint lint-py lint-js schemas pack install uninstall enable smoke art clean

help:            ## mostra os comandos
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*##/\t/'

test:            ## testes do coletor (pytest)
	$(PY) -m pytest

lint: lint-py lint-js  ## ruff + eslint

lint-py:
	ruff check . && ruff format --check .

lint-js:
	npx eslint extension tests/shell

schemas:         ## valida o schema de configurações
	glib-compile-schemas --strict --dry-run $(EXT_DIR)/schemas

pack: schemas    ## gera o .zip instalável (formato do extensions.gnome.org)
	@mkdir -p $(DIST)
	@rm -f $(ZIP)
	@$(PY) -c "import os, sys, zipfile; \
	src, out = sys.argv[1:]; \
	z = zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED); \
	[z.write(os.path.join(d, f), os.path.relpath(os.path.join(d, f), src)) \
	 for d, _, fs in os.walk(src) if '__pycache__' not in d \
	 for f in fs if not f.endswith(('.pyc', 'gschemas.compiled'))]; \
	z.close()" $(EXT_DIR) $(ZIP)
	@echo "pacote: $(ZIP)"

install: pack    ## instala para o seu usuário
	gnome-extensions install --force $(ZIP)
	glib-compile-schemas $(INSTALL)/schemas
	@echo
	@echo "Instalada. No Wayland, saia da sessão e entre de novo; depois rode: make enable"

enable:          ## ativa a extensão (depois do novo login)
	gnome-extensions enable $(UUID)
	@gnome-extensions info $(UUID) | grep -iE "state|estado"

uninstall:       ## desativa e remove
	-gnome-extensions disable $(UUID)
	rm -rf $(INSTALL)
	-pkill -f "$(UUID)/collector/daemon.py"

smoke:           ## roda a extensão num GNOME Shell sem tela e tira capturas
	tests/shell/smoke.sh

art:             ## regenera as engrenagens com o Sculta
	art/regen.sh

clean:
	rm -rf $(DIST) $(EXT_DIR)/schemas/gschemas.compiled
	find . -name __pycache__ -prune -exec rm -rf {} +
