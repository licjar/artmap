VAULT ?= $(ARTMAP_VAULT_DIR)
RESOLVED_VAULT := $(patsubst ~/%,$(HOME)/%,$(VAULT))
DATA_SUBDIR ?= .artmap
CONFIG_DIR ?= .obsidian
MAP_MAXZOOM ?= 13

.PHONY: help build-plugin crawl fetch-map test deploy-plugin deploy

help:
	@echo "Targets:"
	@echo "  make build-plugin               Build Obsidian plugin into dist/artmap/"
	@echo "  make test                       Run Python unit tests (pytest) and TS typecheck"
	@echo "  make crawl [VAULT=/path/vault]  Crawl all Kanto museums & generate WebP flyers"
	@echo "  make fetch-map [VAULT=...]      Extract offline Kanto OSM vector map (kanto.pmtiles; MAP_MAXZOOM=13|14)"
	@echo "  make deploy-plugin VAULT=...    Copy built plugin to <VAULT>/.obsidian/plugins/artmap/"
	@echo "  make deploy VAULT=...           Deploy plugin + fetch offline Kanto map (if missing) + crawl"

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

fetch-map:
	@if [ -n "$(RESOLVED_VAULT)" ]; then \
		python3 -m crawler.map_extract --vault "$(RESOLVED_VAULT)" --data-subdir "$(DATA_SUBDIR)" --max-zoom "$(MAP_MAXZOOM)"; \
	else \
		python3 -m crawler.map_extract --output-dir dev-vault/$(DATA_SUBDIR) --max-zoom "$(MAP_MAXZOOM)"; \
	fi

deploy-plugin: build-plugin
	@if [ -z "$(RESOLVED_VAULT)" ]; then \
		echo "Error: specify VAULT=/path/to/your/ObsidianVault (or export ARTMAP_VAULT_DIR)"; \
		exit 1; \
	fi
	mkdir -p "$(RESOLVED_VAULT)/$(CONFIG_DIR)/plugins/artmap"
	cp dist/artmap/manifest.json dist/artmap/main.js dist/artmap/styles.css "$(RESOLVED_VAULT)/$(CONFIG_DIR)/plugins/artmap/"
	@echo "Deployed plugin to $(RESOLVED_VAULT)/$(CONFIG_DIR)/plugins/artmap/"

deploy: deploy-plugin
	@if [ ! -f "$(RESOLVED_VAULT)/$(DATA_SUBDIR)/kanto.pmtiles" ]; then \
		$(MAKE) fetch-map VAULT="$(RESOLVED_VAULT)" DATA_SUBDIR="$(DATA_SUBDIR)" MAP_MAXZOOM="$(MAP_MAXZOOM)"; \
	fi
	$(MAKE) crawl VAULT="$(RESOLVED_VAULT)" DATA_SUBDIR="$(DATA_SUBDIR)"
