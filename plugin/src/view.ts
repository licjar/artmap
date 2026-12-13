import { ItemView, Notice, WorkspaceLeaf, setIcon } from "obsidian";
import {
  computeSchedule,
  filterAndSortExhibitions,
  formatShortDateRange,
  getLocalTodayIso,
} from "./filters";
import type ArtMapPlugin from "./main";
import { ArtMapLeafletController } from "./map";
import { FlyerDetailModal } from "./modal";
import {
  CrawlDataset,
  ExhibitionRecord,
  FilterPreset,
  SortMode,
  UserState,
  VenueInfo,
  ViewMode,
} from "./types";

export const VIEW_TYPE_ARTMAP = "artmap-view";

const PRESET_DEFS: Array<{ key: FilterPreset; label: string }> = [
  { key: "all", label: "すべて" },
  { key: "ongoing", label: "開催中" },
  { key: "weekend", label: "今週末" },
  { key: "ending_soon", label: "終了間近" },
  { key: "upcoming", label: "開催予定" },
  { key: "clipped", label: "クリップ済" },
  { key: "muted", label: "非表示" },
];

export class ArtMapView extends ItemView {
  private mode: ViewMode = "grid";
  private preset: FilterPreset = "all";
  private selectedArea = "all";
  private searchQuery = "";
  private sortMode: SortMode = "end_asc";

  private dataset: CrawlDataset | null = null;
  private venuesById: Map<string, VenueInfo> = new Map();
  private userState: UserState = {
    version: 1,
    updated_at: "",
    clipped: {},
    muted: {},
    notes: {},
  };

  private toolbarEl: HTMLElement | null = null;
  private chipsRowEl: HTMLElement | null = null;
  private gridContainerEl: HTMLElement | null = null;
  private mapContainerEl: HTMLElement | null = null;
  private statusFooterEl: HTMLElement | null = null;

  private mapController: ArtMapLeafletController | null = null;

  constructor(leaf: WorkspaceLeaf, private plugin: ArtMapPlugin) {
    super(leaf);
  }

  getViewType(): string {
    return VIEW_TYPE_ARTMAP;
  }

  getDisplayText(): string {
    return "ArtMap";
  }

  getIcon(): string {
    return "palette";
  }

  async onOpen(): Promise<void> {
    this.buildShell();
    await this.reloadData();
  }

  async onClose(): Promise<void> {
    this.mapController?.destroy();
    this.mapController = null;
  }

  onResize(): void {
    if (this.mode === "map") {
      this.mapController?.invalidateSize();
    }
  }

  async switchMode(mode: ViewMode, focusVenueId?: string): Promise<void> {
    this.mode = mode;
    this.renderBody();
    if (mode === "map") {
      setTimeout(() => {
        this.mapController?.invalidateSize();
        if (focusVenueId) {
          this.mapController?.focusVenue(focusVenueId);
        }
      }, 40);
    }
  }

  async reloadData(showNotice = false): Promise<void> {
    const [dataset, userState] = await Promise.all([
      this.plugin.storage.loadDataset(),
      this.plugin.storage.loadUserState(),
    ]);
    this.dataset = dataset;
    this.userState = userState;
    this.venuesById.clear();
    if (dataset) {
      for (const v of dataset.venues) {
        this.venuesById.set(v.id, v);
      }
    }
    this.rebuildAreaSelector();
    this.renderChips();
    this.renderBody();
    if (showNotice) {
      new Notice(
        dataset
          ? `ArtMap: ${dataset.exhibitions.length}件の展覧会データを読み込みました`
          : "ArtMap: exhibitions.json がまだありません"
      );
    }
  }

  refreshFromSettings(): void {
    this.renderChips();
    this.renderBody();
  }

  private areaSelectEl: HTMLSelectElement | null = null;
  private modeGridBtn: HTMLButtonElement | null = null;
  private modeMapBtn: HTMLButtonElement | null = null;

  private buildShell(): void {
    const root = this.contentEl;
    root.empty();
    root.addClass("artmap-view-root");

    this.toolbarEl = root.createDiv({ cls: "artmap-toolbar" });
    const topBar = this.toolbarEl.createDiv({ cls: "artmap-toolbar-top" });

    // Mode toggle (Grid / Map)
    const modeGroup = topBar.createDiv({ cls: "artmap-mode-group" });
    this.modeGridBtn = modeGroup.createEl("button", {
      cls: "artmap-mode-btn is-active",
    });
    const gridIcon = this.modeGridBtn.createSpan({ cls: "artmap-btn-icon" });
    setIcon(gridIcon, "layout-grid");
    this.modeGridBtn.createSpan({ text: "チラシ一覧" });
    this.modeGridBtn.addEventListener("click", () => this.switchMode("grid"));

    this.modeMapBtn = modeGroup.createEl("button", {
      cls: "artmap-mode-btn",
    });
    const mapIcon = this.modeMapBtn.createSpan({ cls: "artmap-btn-icon" });
    setIcon(mapIcon, "map");
    this.modeMapBtn.createSpan({ text: "地図" });
    this.modeMapBtn.addEventListener("click", () => this.switchMode("map"));

    // Search input
    const searchWrap = topBar.createDiv({ cls: "artmap-search-wrap" });
    const searchIcon = searchWrap.createSpan({ cls: "artmap-search-icon" });
    setIcon(searchIcon, "search");
    const searchInput = searchWrap.createEl("input", {
      type: "search",
      placeholder: "展覧会名・館名で検索...",
      cls: "artmap-search-input",
    });
    searchInput.value = this.searchQuery;
    searchInput.addEventListener("input", () => {
      this.searchQuery = searchInput.value;
      this.renderChips();
      this.renderBody();
    });

    // Controls group (Area, Sort, Reload)
    const controlsGroup = topBar.createDiv({ cls: "artmap-controls-group" });

    this.areaSelectEl = controlsGroup.createEl("select", {
      cls: "artmap-select",
      attr: { "aria-label": "エリア絞り込み" },
    });
    this.areaSelectEl.addEventListener("change", () => {
      this.selectedArea = this.areaSelectEl?.value ?? "all";
      this.renderChips();
      this.renderBody();
      if (this.mode === "map" && this.selectedArea !== "all") {
        this.mapController?.fitActiveBounds();
      }
    });

    const sortSelect = controlsGroup.createEl("select", {
      cls: "artmap-select",
      attr: { "aria-label": "並び順" },
    });
    sortSelect.createEl("option", { value: "end_asc", text: "終了が近い順" });
    sortSelect.createEl("option", { value: "start_desc", text: "開幕が新しい順" });
    sortSelect.createEl("option", { value: "venue", text: "エリア・館名順" });
    sortSelect.value = this.sortMode;
    sortSelect.addEventListener("change", () => {
      this.sortMode = sortSelect.value as SortMode;
      this.renderBody();
    });

    const reloadBtn = controlsGroup.createEl("button", {
      cls: "artmap-icon-btn",
      attr: { "aria-label": "データを再読み込み" },
    });
    setIcon(reloadBtn, "refresh-cw");
    reloadBtn.addEventListener("click", () => this.reloadData(true));

    // Second row: Filter chips
    this.chipsRowEl = this.toolbarEl.createDiv({ cls: "artmap-chips-row" });

    // Content body containers
    const bodyWrap = root.createDiv({ cls: "artmap-body-wrap" });
    this.gridContainerEl = bodyWrap.createDiv({ cls: "artmap-grid-scroll" });
    this.mapContainerEl = bodyWrap.createDiv({ cls: "artmap-map-host is-hidden" });

    this.mapController = new ArtMapLeafletController(
      this.mapContainerEl,
      this.plugin.storage,
      () => this.userState,
      () => this.plugin.settings.endingSoonDays,
      {
        onSelectExhibition: (ex) => this.openDetailModal(ex),
        onToggleClip: async (exId) => {
          await this.plugin.storage.toggleClip(this.userState, exId);
          this.renderChips();
          this.renderBody();
        },
        onOpenNote: async (ex, venue) => {
          await this.plugin.storage.openOrCreateNote(this.userState, ex, venue);
          this.renderBody();
        },
      }
    );

    this.statusFooterEl = root.createDiv({ cls: "artmap-footer" });
  }

  private rebuildAreaSelector(): void {
    if (!this.areaSelectEl) return;
    const prev = this.selectedArea;
    this.areaSelectEl.empty();
    this.areaSelectEl.createEl("option", { value: "all", text: "全エリア" });

    if (this.dataset) {
      const areas: string[] = [];
      const seen = new Set<string>();
      for (const v of this.dataset.venues) {
        if (v.area && !seen.has(v.area)) {
          seen.add(v.area);
          areas.push(v.area);
        }
      }
      for (const area of areas) {
        this.areaSelectEl.createEl("option", { value: area, text: area });
      }
      if (!seen.has(prev)) {
        this.selectedArea = "all";
      }
    }
    this.areaSelectEl.value = this.selectedArea;
  }

  private getFilteredForPreset(preset: FilterPreset): ExhibitionRecord[] {
    if (!this.dataset) return [];
    return filterAndSortExhibitions(
      this.dataset.exhibitions,
      this.venuesById,
      this.userState,
      {
        preset,
        area: this.selectedArea,
        query: this.searchQuery,
        sort: this.sortMode,
        todayIso: getLocalTodayIso(),
        endingSoonDays: this.plugin.settings.endingSoonDays,
      }
    );
  }

  private renderChips(): void {
    if (!this.chipsRowEl) return;
    this.chipsRowEl.empty();

    for (const def of PRESET_DEFS) {
      const count = this.getFilteredForPreset(def.key).length;
      if (def.key === "muted" && count === 0 && this.preset !== "muted") {
        continue;
      }
      const chip = this.chipsRowEl.createEl("button", {
        cls: `artmap-chip ${this.preset === def.key ? "is-active" : ""}`,
      });
      chip.createSpan({ text: def.label });
      chip.createSpan({ cls: "artmap-chip-count", text: String(count) });
      chip.addEventListener("click", () => {
        this.preset = def.key;
        this.renderChips();
        this.renderBody();
      });
    }
  }

  private renderBody(): void {
    if (!this.gridContainerEl || !this.mapContainerEl) return;

    this.modeGridBtn?.toggleClass("is-active", this.mode === "grid");
    this.modeMapBtn?.toggleClass("is-active", this.mode === "map");

    this.gridContainerEl.style.setProperty(
      "--artmap-card-min",
      `${this.plugin.settings.cardMinWidth}px`
    );
    this.gridContainerEl.toggleClass(
      "fit-cover",
      this.plugin.settings.imageFit === "cover"
    );

    const activeExhibitions = this.getFilteredForPreset(this.preset);

    if (this.mode === "grid") {
      this.mapContainerEl.addClass("is-hidden");
      this.gridContainerEl.removeClass("is-hidden");
      this.renderGrid(activeExhibitions);
    } else {
      this.gridContainerEl.addClass("is-hidden");
      this.mapContainerEl.removeClass("is-hidden");
      this.mapController?.updateData(
        activeExhibitions,
        this.venuesById,
        this.plugin.settings.mapTileStyle
      );
    }

    this.renderFooter(activeExhibitions.length);
  }

  private renderGrid(exhibitions: ExhibitionRecord[]): void {
    if (!this.gridContainerEl) return;
    this.gridContainerEl.empty();

    if (!this.dataset) {
      const empty = this.gridContainerEl.createDiv({ cls: "artmap-empty-state" });
      empty.createEl("h3", { text: "展覧会データ（exhibitions.json）が見つかりません" });
      empty.createEl("p", {
        text: `Vault 内の ${this.plugin.storage.exhibitionsPath} にクローラ出力を配置してください。`,
      });
      empty.createEl("pre", {
        cls: "artmap-code-hint",
        text: "python3 -m crawler --vault /path/to/your/Vault",
      });
      return;
    }

    if (exhibitions.length === 0) {
      const empty = this.gridContainerEl.createDiv({ cls: "artmap-empty-state" });
      empty.createEl("p", { text: "条件に一致する展覧会はありません。" });
      return;
    }

    const grid = this.gridContainerEl.createDiv({ cls: "artmap-flyer-grid" });
    const todayIso = getLocalTodayIso();
    const endingDays = this.plugin.settings.endingSoonDays;

    for (const ex of exhibitions) {
      const venue = this.venuesById.get(ex.venue_id);
      const sched = computeSchedule(ex, todayIso, endingDays);
      const isClipped = Boolean(this.userState.clipped[ex.id]);
      const hasNote = this.plugin.storage.hasExistingNote(this.userState, ex.id);
      const thumbUrl = this.plugin.storage.getThumbUrl(ex.thumb_front);

      const card = grid.createDiv({
        cls: `artmap-card ${isClipped ? "is-clipped" : ""}`,
      });
      card.addEventListener("click", () => this.openDetailModal(ex));

      // Visual A4 Flyer Frame
      const frame = card.createDiv({ cls: "artmap-card-frame" });
      if (thumbUrl) {
        frame.createEl("img", {
          cls: "artmap-card-img",
          attr: {
            src: thumbUrl,
            alt: ex.title,
            loading: "lazy",
          },
        });
      } else {
        const ph = frame.createDiv({ cls: "artmap-placeholder" });
        ph.createDiv({
          cls: "artmap-placeholder-venue",
          text: venue?.short_name ?? ex.venue_id,
        });
        ph.createDiv({ cls: "artmap-placeholder-title", text: ex.title });
      }

      // Overlay top-left badges
      const overlayLeft = frame.createDiv({ cls: "artmap-card-overlay-tl" });
      overlayLeft.createSpan({
        cls: `artmap-status-badge status-${sched.status}`,
        text: sched.badgeText,
      });
      if (ex.thumb_back) {
        overlayLeft.createSpan({
          cls: "artmap-2p-badge",
          text: "表裏",
          attr: { title: "裏面チラシ画像あり" },
        });
      }

      // Overlay top-right quick clip button
      const clipOverlayBtn = frame.createEl("button", {
        cls: `artmap-card-clip-btn ${isClipped ? "is-clipped" : ""}`,
        attr: { "aria-label": isClipped ? "クリップ解除" : "クリップ保存" },
      });
      setIcon(clipOverlayBtn, "bookmark");
      clipOverlayBtn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        await this.plugin.storage.toggleClip(this.userState, ex.id);
        this.renderChips();
        this.renderBody();
      });

      // Card Footer Info
      const meta = card.createDiv({ cls: "artmap-card-meta" });

      const venueLine = meta.createDiv({ cls: "artmap-card-venue-line" });
      venueLine.createSpan({
        cls: "artmap-card-venue",
        text: venue?.short_name || venue?.name || ex.venue_id,
      });
      if (venue?.area) {
        venueLine.createSpan({ cls: "artmap-card-area", text: venue.area });
      }

      meta.createDiv({ cls: "artmap-card-title", text: ex.title });

      const bottomRow = meta.createDiv({ cls: "artmap-card-bottom-row" });
      bottomRow.createSpan({
        cls: "artmap-card-date",
        text: formatShortDateRange(ex),
      });

      const quickLinks = bottomRow.createDiv({ cls: "artmap-card-quick-actions" });

      const noteBtn = quickLinks.createEl("button", {
        cls: `artmap-mini-btn ${hasNote ? "has-note" : ""}`,
        attr: { "aria-label": hasNote ? "鑑賞ノートを開く" : "鑑賞ノートを作成" },
      });
      setIcon(noteBtn, hasNote ? "file-check" : "file-plus");
      noteBtn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        await this.plugin.storage.openOrCreateNote(this.userState, ex, venue);
        this.renderBody();
      });

      const extLink = quickLinks.createEl("a", {
        cls: "artmap-mini-btn",
        attr: {
          href: ex.url,
          target: "_blank",
          rel: "noopener noreferrer",
          "aria-label": "公式サイトを開く",
        },
      });
      setIcon(extLink, "external-link");
      extLink.addEventListener("click", (ev) => ev.stopPropagation());
    }
  }

  private renderFooter(shownCount: number): void {
    if (!this.statusFooterEl) return;
    this.statusFooterEl.empty();

    if (!this.dataset) {
      this.statusFooterEl.setText("データ未取得");
      return;
    }

    const activeVenueCount = new Set(
      this.getFilteredForPreset(this.preset).map((e) => e.venue_id)
    ).size;
    const genText = this.dataset.generated_at
      ? `最終更新: ${this.dataset.generated_at.replace("T", " ").slice(0, 16)}`
      : "";

    this.statusFooterEl.setText(
      `表示中: ${shownCount}件（${activeVenueCount}館） / 全${this.dataset.exhibitions.length}件${
        genText ? "  |  " + genText : ""
      }`
    );
  }

  private openDetailModal(ex: ExhibitionRecord): void {
    const venue = this.venuesById.get(ex.venue_id);
    const modal = new FlyerDetailModal(
      this.app,
      ex,
      venue,
      this.plugin.storage,
      this.userState,
      this.plugin.settings.endingSoonDays,
      {
        onStateChanged: () => {
          this.renderChips();
          this.renderBody();
        },
        onShowOnMap: (venueId) => {
          void this.switchMode("map", venueId);
        },
      }
    );
    modal.open();
  }
}
