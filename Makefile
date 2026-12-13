VAULT ?= $(ARTMAP_VAULT_DIR)
RESOLVED_VAULT := $(patsubst ~/%,$(HOME)/%,$(VAULT))
DATA_SUBDIR ?= .artmap
CONFIG_DIR ?= .obsidian

.PHONY: help build-plugin crawl test deploy-plugin deploy

help:
	@echo "Targets:"
	@echo "  make build-plugin               Build Obsidian plugin into dist/artmap/"
	@echo "  make test                       Run Python unit tests (pytest) and TS typecheck"
	@echo "  make crawl [VAULT=/path/vault]  Crawl all Kanto museums & generate WebP flyers"
	@echo "  make deploy-plugin VAULT=...    Copy built plugin to <VAULT>/.obsidian/plugins/artmap/"
	@echo "  make deploy VAULT=...           Build & deploy plugin + run crawler into <VAULT>/.artmap/"

build-plugin:
	pnpm --dir plugin run build

test:
	pytest -q
	pnpm --dir plugin run build

crawl:
	@if [ -n "$(RESOLVED_VAULT)" ]; then \
		python3 -m crawler --vault "$(RESOLVED_VAULT)" --data-subdir "$(DATA_SUBDIR)" --prune-thumbs; \
	else \
		python3 -m crawler --output-dir dev-vault/$(DATA_SUBDIR) --prune-thumbs; \
	fi

deploy-plugin: build-plugin
	@if [ -z "$(RESOLVED_VAULT)" ]; then \
		echo "Error: specify VAULT=/path/to/your/ObsidianVault (or export ARTMAP_VAULT_DIR)"; \
		exit 1; \
	fi
	mkdir -p "$(RESOLVED_VAULT)/$(CONFIG_DIR)/plugins/artmap"
	cp dist/artmap/manifest.json dist/artmap/main.js dist/artmap/styles.css "$(RESOLVED_VAULT)/$(CONFIG_DIR)/plugins/artmap/"
	@echo "Deployed plugin to $(RESOLVED_VAULT)/$(CONFIG_DIR)/plugins/artmap/"

deploy: deploy-plugin crawl
