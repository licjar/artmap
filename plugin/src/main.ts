import { Plugin, WorkspaceLeaf } from "obsidian";
import { ArtMapSettingTab } from "./settings";
import { ArtMapStorage } from "./storage";
import { ArtMapSettings, DEFAULT_SETTINGS, ViewMode } from "./types";
import { ArtMapView, VIEW_TYPE_ARTMAP } from "./view";

export default class ArtMapPlugin extends Plugin {
  settings: ArtMapSettings = DEFAULT_SETTINGS;
  storage!: ArtMapStorage;

  async onload(): Promise<void> {
    await this.loadSettings();
    this.storage = new ArtMapStorage(this.app, () => this.settings);

    this.registerView(VIEW_TYPE_ARTMAP, (leaf) => new ArtMapView(leaf, this));

    this.addRibbonIcon("palette", "ArtMap (展覧会チラシ・地図)", () => {
      void this.activateView("grid");
    });

    this.addCommand({
      id: "open-artmap-grid",
      name: "チラシ一覧を開く",
      callback: () => {
        void this.activateView("grid");
      },
    });

    this.addCommand({
      id: "open-artmap-map",
      name: "地図モードを開く",
      callback: () => {
        void this.activateView("map");
      },
    });

    this.addCommand({
      id: "reload-artmap-data",
      name: "展覧会データを再読み込み",
      callback: () => {
        for (const leaf of this.app.workspace.getLeavesOfType(VIEW_TYPE_ARTMAP)) {
          if (leaf.view instanceof ArtMapView) {
            void leaf.view.reloadData(true);
          }
        }
      },
    });

    this.addSettingTab(new ArtMapSettingTab(this.app, this));

    this.registerEvent(
      this.app.workspace.on("css-change", () => {
        if (this.settings.mapTileStyle === "local-auto") {
          this.refreshOpenViews();
        }
      })
    );
  }

  onunload(): void {}

  async activateView(mode: ViewMode = "grid"): Promise<void> {
    const { workspace } = this.app;
    let leaf: WorkspaceLeaf | null = null;
    const existing = workspace.getLeavesOfType(VIEW_TYPE_ARTMAP);

    if (existing.length > 0) {
      leaf = existing[0];
    } else {
      leaf = workspace.getLeaf("tab");
      await leaf.setViewState({ type: VIEW_TYPE_ARTMAP, active: true });
    }

    workspace.revealLeaf(leaf);
    if (leaf.view instanceof ArtMapView) {
      await leaf.view.switchMode(mode);
    }
  }

  refreshOpenViews(): void {
    for (const leaf of this.app.workspace.getLeavesOfType(VIEW_TYPE_ARTMAP)) {
      if (leaf.view instanceof ArtMapView) {
        leaf.view.refreshFromSettings();
      }
    }
  }

  async loadSettings(): Promise<void> {
    const raw = await this.loadData();
    this.settings = Object.assign({}, DEFAULT_SETTINGS, raw);
    // Migrate deprecated CARTO tile options (which now require an API key under non-HTTP Referer)
    const validStyles = new Set([
      "local-auto",
      "local-light",
      "local-dark",
      "local-grayscale",
      "osm",
    ]);
    if (!validStyles.has(this.settings.mapTileStyle)) {
      this.settings.mapTileStyle = "local-auto";
    }
  }

  async saveSettings(): Promise<void> {
    await this.saveData(this.settings);
  }
}
