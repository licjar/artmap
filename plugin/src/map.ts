import * as L from "leaflet";
import { PMTiles, RangeResponse, Source } from "pmtiles";
import { leafletLayer } from "protomaps-leaflet";
import { setIcon } from "obsidian";
import { computeSchedule, formatShortDateRange, getLocalTodayIso } from "./filters";
import { ArtMapStorage } from "./storage";
import {
  ExhibitionRecord,
  MapTileStyle,
  UserState,
  VenueInfo,
} from "./types";

// protomaps-leaflet references global `L` (L.GridLayer / L.DomUtil) inside its GridLayer subclass
(globalThis as unknown as { L: typeof L }).L = L;

export interface MapCallbacks {
  onSelectExhibition: (ex: ExhibitionRecord) => void;
  onToggleClip: (exId: string) => Promise<void>;
  onOpenNote: (ex: ExhibitionRecord, venue: VenueInfo) => Promise<void>;
}

/**
 * Desktop random-access file source using Node `fs.promises.open` (`pread` semantics, 0 MB heap overhead).
 */
class DesktopFileSource implements Source {
  private handlePromise: Promise<any> | null = null;

  constructor(private absPath: string, private fsp: any) {}

  getKey(): string {
    return `file://${this.absPath}`;
  }

  private getHandle(): Promise<any> {
    if (!this.handlePromise) {
      const p: Promise<any> = this.fsp.open(this.absPath, "r");
      this.handlePromise = p;
      return p;
    }
    return this.handlePromise;
  }

  async getBytes(offset: number, length: number): Promise<RangeResponse> {
    const handle = await this.getHandle();
    const buf = new Uint8Array(length);
    const { bytesRead } = await handle.read(buf, 0, length, offset);
    return {
      data: buf.buffer.slice(buf.byteOffset, buf.byteOffset + bytesRead),
    };
  }

  async close(): Promise<void> {
    if (this.handlePromise) {
      const pending = this.handlePromise;
      this.handlePromise = null;
      try {
        const h = await pending;
        await h.close();
      } catch {
        // ignore close errors
      }
    }
  }
}

/**
 * Cross-platform in-memory ArrayBuffer source for Mobile Capacitor WebViews (100% offline, no HTTP Range needed).
 */
class MemoryBufferSource implements Source {
  constructor(private key: string, private buffer: ArrayBuffer) {}

  getKey(): string {
    return this.key;
  }

  async getBytes(offset: number, length: number): Promise<RangeResponse> {
    return {
      data: this.buffer.slice(offset, offset + length),
    };
  }
}

// Default center: Central Tokyo showing Ueno, Roppongi, Marunouchi, Shibuya
const DEFAULT_CENTER: L.LatLngTuple = [35.6812, 139.7528];
const DEFAULT_ZOOM = 12;

function resolveProtomapsFlavor(style: MapTileStyle): string {
  if (style === "local-light") return "light";
  if (style === "local-dark") return "dark";
  if (style === "local-grayscale") return "grayscale";
  return document.body.classList.contains("theme-dark") ? "dark" : "light";
}

export class ArtMapLeafletController {
  private map: L.Map | null = null;
  private baseLayer: L.Layer | null = null;
  private markersLayer: L.LayerGroup | null = null;
  private resizeObserver: ResizeObserver | null = null;

  private pmtilesInstance: PMTiles | null = null;
  private pmtilesMaxZoom: number = 13;
  private pmtilesPathKey: string = "";
  private desktopFileSource: DesktopFileSource | null = null;
  private activeLayerKey: string = "";
  private baseLayerGeneration = 0;

  private mapCanvasEl: HTMLElement | null = null;
  private drawerEl: HTMLElement | null = null;

  private selectedVenueId: string | null = null;
  private currentExhibitions: ExhibitionRecord[] = [];
  private venuesById: Map<string, VenueInfo> = new Map();

  constructor(
    private rootEl: HTMLElement,
    private storage: ArtMapStorage,
    private getUserState: () => UserState,
    private getEndingSoonDays: () => number,
    private callbacks: MapCallbacks
  ) {}

  mount(tileStyle: MapTileStyle): void {
    if (this.map) return;

    this.rootEl.empty();
    this.rootEl.addClass("artmap-map-wrapper");

    this.mapCanvasEl = this.rootEl.createDiv({ cls: "artmap-map-canvas" });
    this.drawerEl = this.rootEl.createDiv({ cls: "artmap-map-drawer is-hidden" });

    this.map = L.map(this.mapCanvasEl, {
      center: DEFAULT_CENTER,
      zoom: DEFAULT_ZOOM,
      maxZoom: 18,
      zoomControl: true,
      attributionControl: true,
    });

    this.markersLayer = L.layerGroup().addTo(this.map);
    void this.applyBaseLayer(tileStyle);

    this.map.on("click", () => {
      if (this.selectedVenueId) {
        this.selectedVenueId = null;
        this.renderMarkers();
        this.renderDrawer();
      }
    });

    this.resizeObserver = new ResizeObserver(() => {
      if (this.map) {
        this.map.invalidateSize({ animate: false });
      }
    });
    this.resizeObserver.observe(this.rootEl);

    setTimeout(() => {
      this.map?.invalidateSize({ animate: false });
    }, 60);
  }

  private async ensurePmtiles(): Promise<PMTiles | null> {
    const vaultRelPath = this.storage.localPmtilesPath;
    if (this.pmtilesInstance && this.pmtilesPathKey === vaultRelPath) {
      return this.pmtilesInstance;
    }

    if (!(await this.storage.hasLocalPmtiles())) {
      return null;
    }

    await this.desktopFileSource?.close();
    this.desktopFileSource = null;

    const absPath = this.storage.getDesktopAbsolutePmtilesPath();
    const dynReq = (window as unknown as { require?: (id: string) => any }).require;
    let source: Source;

    if (absPath && typeof dynReq === "function") {
      const fsp = dynReq("fs")?.promises;
      if (fsp && typeof fsp.open === "function") {
        this.desktopFileSource = new DesktopFileSource(absPath, fsp);
        source = this.desktopFileSource;
      } else {
        const bin = await this.storage.readLocalPmtilesBinary();
        source = new MemoryBufferSource(vaultRelPath, bin);
      }
    } else {
      const bin = await this.storage.readLocalPmtilesBinary();
      source = new MemoryBufferSource(vaultRelPath, bin);
    }

    const pmtiles = new PMTiles(source);
    const header = await pmtiles.getHeader();
    this.pmtilesInstance = pmtiles;
    this.pmtilesMaxZoom = header.maxZoom || 13;
    this.pmtilesPathKey = vaultRelPath;
    return pmtiles;
  }

  async applyBaseLayer(style: MapTileStyle): Promise<void> {
    if (!this.map) return;

    const gen = ++this.baseLayerGeneration;
    const wantsLocal = style !== "osm";
    let pmtiles: PMTiles | null = null;

    if (wantsLocal) {
      try {
        pmtiles = await this.ensurePmtiles();
      } catch (err) {
        console.warn("[ArtMap] Failed to load local kanto.pmtiles, falling back to OSM:", err);
        pmtiles = null;
      }
    }

    if (gen !== this.baseLayerGeneration || !this.map) return;

    if (pmtiles && wantsLocal) {
      const flavor = resolveProtomapsFlavor(style);
      const nextKey = `pmtiles:${this.pmtilesPathKey}:${flavor}:${this.pmtilesMaxZoom}`;
      if (this.baseLayer && this.activeLayerKey === nextKey) return;

      if (this.baseLayer) {
        this.baseLayer.remove();
      }
      const vectorLayer = leafletLayer({
        url: pmtiles,
        flavor,
        lang: "ja",
        maxDataZoom: this.pmtilesMaxZoom,
        maxZoom: 18,
        attribution:
          '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> (Offline PMTiles)',
      }) as unknown as L.Layer;

      vectorLayer.addTo(this.map);
      this.baseLayer = vectorLayer;
      this.activeLayerKey = nextKey;
      return;
    }

    // Fallback: Direct OpenStreetMap raster tiles (no API key required)
    const nextKey = "osm-online";
    if (this.baseLayer && this.activeLayerKey === nextKey) return;

    if (this.baseLayer) {
      this.baseLayer.remove();
    }
    this.baseLayer = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      maxZoom: 19,
    }).addTo(this.map);
    this.activeLayerKey = nextKey;
  }

  invalidateSize(): void {
    this.map?.invalidateSize({ animate: false });
  }

  updateData(
    exhibitions: ExhibitionRecord[],
    venuesById: Map<string, VenueInfo>,
    tileStyle: MapTileStyle
  ): void {
    this.currentExhibitions = exhibitions;
    this.venuesById = venuesById;
    if (!this.map) {
      this.mount(tileStyle);
    } else {
      void this.applyBaseLayer(tileStyle);
    }
    this.renderMarkers();
    this.renderDrawer();
  }

  focusVenue(venueId: string): void {
    const venue = this.venuesById.get(venueId);
    if (!venue || !this.map) return;
    this.selectedVenueId = venueId;
    this.map.setView([venue.lat, venue.lng], Math.max(this.map.getZoom(), 14), {
      animate: true,
    });
    this.renderMarkers();
    this.renderDrawer();
  }

  fitActiveBounds(): void {
    if (!this.map) return;
    const coords: L.LatLngTuple[] = [];
    const activeVenueIds = new Set(this.currentExhibitions.map((e) => e.venue_id));
    for (const vid of activeVenueIds) {
      const v = this.venuesById.get(vid);
      if (v) coords.push([v.lat, v.lng]);
    }
    if (coords.length > 1) {
      this.map.fitBounds(L.latLngBounds(coords), { padding: [36, 36], maxZoom: 14 });
    } else if (coords.length === 1) {
      this.map.setView(coords[0], 14);
    }
  }

  private groupByVenue(): Map<string, ExhibitionRecord[]> {
    const grouped = new Map<string, ExhibitionRecord[]>();
    for (const ex of this.currentExhibitions) {
      const list = grouped.get(ex.venue_id);
      if (list) list.push(ex);
      else grouped.set(ex.venue_id, [ex]);
    }
    return grouped;
  }

  private renderMarkers(): void {
    if (!this.map || !this.markersLayer) return;
    this.markersLayer.clearLayers();

    const grouped = this.groupByVenue();
    const userState = this.getUserState();
    const todayIso = getLocalTodayIso();
    const endingDays = this.getEndingSoonDays();

    for (const [venueId, list] of grouped.entries()) {
      const venue = this.venuesById.get(venueId);
      if (!venue) continue;

      const hasClipped = list.some((e) => Boolean(userState.clipped[e.id]));
      const hasEndingSoon = list.some(
        (e) => computeSchedule(e, todayIso, endingDays).status === "ending_soon"
      );
      const isSelected = this.selectedVenueId === venueId;

      const cls = [
        "artmap-pin",
        hasClipped ? "has-clipped" : "",
        hasEndingSoon ? "has-ending-soon" : "",
        isSelected ? "is-selected" : "",
      ]
        .filter(Boolean)
        .join(" ");

      const safeLabel = (venue.short_name || venue.name)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;");

      const html = `<div class="${cls}">
        <span class="artmap-pin-label">${safeLabel}</span>
        <span class="artmap-pin-badge">${list.length}</span>
      </div>`;

      const icon = L.divIcon({
        className: "artmap-pin-wrapper",
        html,
        iconSize: undefined,
      });

      const marker = L.marker([venue.lat, venue.lng], {
        icon,
        zIndexOffset: isSelected ? 1000 : hasClipped ? 400 : 0,
      });

      marker.on("click", (ev) => {
        L.DomEvent.stopPropagation(ev);
        this.selectedVenueId = venueId;
        this.map?.panTo([venue.lat, venue.lng], { animate: true });
        this.renderMarkers();
        this.renderDrawer();
      });

      marker.addTo(this.markersLayer);
    }
  }

  private renderDrawer(): void {
    if (!this.drawerEl) return;
    this.drawerEl.empty();

    if (!this.selectedVenueId) {
      this.drawerEl.addClass("is-hidden");
      return;
    }

    const venue = this.venuesById.get(this.selectedVenueId);
    const list = this.currentExhibitions.filter((e) => e.venue_id === this.selectedVenueId);

    if (!venue || list.length === 0) {
      this.drawerEl.addClass("is-hidden");
      return;
    }

    this.drawerEl.removeClass("is-hidden");

    const header = this.drawerEl.createDiv({ cls: "artmap-drawer-header" });
    const titleBox = header.createDiv({ cls: "artmap-drawer-title-box" });
    const titleLine = titleBox.createDiv({ cls: "artmap-drawer-venue-line" });
    titleLine.createSpan({ cls: "artmap-drawer-venue-name", text: venue.name });
    titleLine.createSpan({ cls: "artmap-drawer-venue-count", text: `${list.length}件` });
    titleBox.createDiv({
      cls: "artmap-drawer-venue-addr",
      text: `${venue.area} ・ ${venue.address}`,
    });

    const headerActions = header.createDiv({ cls: "artmap-drawer-header-actions" });
    const siteLink = headerActions.createEl("a", {
      cls: "artmap-icon-btn",
      attr: {
        href: venue.site_url,
        target: "_blank",
        rel: "noopener noreferrer",
        "aria-label": "館の公式サイトを開く",
      },
    });
    setIcon(siteLink, "external-link");

    const closeBtn = headerActions.createEl("button", {
      cls: "artmap-icon-btn",
      attr: { "aria-label": "閉じる" },
    });
    setIcon(closeBtn, "x");
    closeBtn.addEventListener("click", () => {
      this.selectedVenueId = null;
      this.renderMarkers();
      this.renderDrawer();
    });

    const cardsRow = this.drawerEl.createDiv({ cls: "artmap-drawer-cards" });
    const userState = this.getUserState();
    const todayIso = getLocalTodayIso();
    const endingDays = this.getEndingSoonDays();

    for (const ex of list) {
      const sched = computeSchedule(ex, todayIso, endingDays);
      const isClipped = Boolean(userState.clipped[ex.id]);
      const hasNote = this.storage.hasExistingNote(userState, ex.id);
      const thumbUrl = this.storage.getThumbUrl(ex.thumb_front);

      const card = cardsRow.createDiv({ cls: "artmap-drawer-card" });
      card.addEventListener("click", () => this.callbacks.onSelectExhibition(ex));

      const thumbWrap = card.createDiv({ cls: "artmap-drawer-thumb" });
      if (thumbUrl) {
        thumbWrap.createEl("img", {
          attr: { src: thumbUrl, alt: ex.title, loading: "lazy" },
        });
      } else {
        thumbWrap.createDiv({ cls: "artmap-placeholder-mini", text: venue.short_name });
      }

      const body = card.createDiv({ cls: "artmap-drawer-card-body" });
      const topBadges = body.createDiv({ cls: "artmap-drawer-badges" });
      topBadges.createSpan({
        cls: `artmap-status-badge status-${sched.status}`,
        text: sched.badgeText,
      });
      if (ex.thumb_back) {
        topBadges.createSpan({ cls: "artmap-2p-badge", text: "表裏" });
      }

      body.createDiv({ cls: "artmap-drawer-card-title", text: ex.title });
      body.createDiv({
        cls: "artmap-drawer-card-date",
        text: formatShortDateRange(ex),
      });

      const miniActions = body.createDiv({ cls: "artmap-drawer-card-actions" });

      const clipBtn = miniActions.createEl("button", {
        cls: `artmap-icon-btn ${isClipped ? "is-clipped" : ""}`,
        attr: { "aria-label": "クリップ切替" },
      });
      setIcon(clipBtn, "bookmark");
      clipBtn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        await this.callbacks.onToggleClip(ex.id);
      });

      const noteBtn = miniActions.createEl("button", {
        cls: `artmap-icon-btn ${hasNote ? "has-note" : ""}`,
        attr: { "aria-label": hasNote ? "鑑賞ノートを開く" : "鑑賞ノートを作成" },
      });
      setIcon(noteBtn, hasNote ? "file-check" : "file-plus");
      noteBtn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        await this.callbacks.onOpenNote(ex, venue);
      });

      const linkBtn = miniActions.createEl("a", {
        cls: "artmap-icon-btn",
        attr: {
          href: ex.url,
          target: "_blank",
          rel: "noopener noreferrer",
          "aria-label": "公式ページを開く",
        },
      });
      setIcon(linkBtn, "external-link");
      linkBtn.addEventListener("click", (ev) => ev.stopPropagation());
    }
  }

  destroy(): void {
    if (this.resizeObserver) {
      this.resizeObserver.disconnect();
      this.resizeObserver = null;
    }
    if (this.map) {
      this.map.remove();
      this.map = null;
    }
    void this.desktopFileSource?.close();
    this.desktopFileSource = null;
    this.pmtilesInstance = null;
    this.baseLayer = null;
    this.markersLayer = null;
  }
}
