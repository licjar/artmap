import * as L from "leaflet";
import { setIcon } from "obsidian";
import { computeSchedule, formatShortDateRange, getLocalTodayIso } from "./filters";
import { ArtMapStorage } from "./storage";
import {
  ExhibitionRecord,
  MapTileStyle,
  UserState,
  VenueInfo,
} from "./types";

export interface MapCallbacks {
  onSelectExhibition: (ex: ExhibitionRecord) => void;
  onToggleClip: (exId: string) => Promise<void>;
  onOpenNote: (ex: ExhibitionRecord, venue: VenueInfo) => Promise<void>;
}

const TILE_CONFIGS: Record<MapTileStyle, { url: string; attribution: string; subdomains?: string }> = {
  "carto-voyager": {
    url: "https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png",
    subdomains: "abcd",
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OSM</a> &copy; CARTO',
  },
  "carto-light": {
    url: "https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png",
    subdomains: "abcd",
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OSM</a> &copy; CARTO',
  },
  osm: {
    url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  },
};

// Default center: Central Tokyo (Imperial Palace / Marunouchi) showing Ueno, Roppongi, Shibuya
const DEFAULT_CENTER: L.LatLngTuple = [35.6812, 139.7528];
const DEFAULT_ZOOM = 12;

export class ArtMapLeafletController {
  private map: L.Map | null = null;
  private tileLayer: L.TileLayer | null = null;
  private markersLayer: L.LayerGroup | null = null;
  private resizeObserver: ResizeObserver | null = null;

  private mapCanvasEl: HTMLElement | null = null;
  private drawerEl: HTMLElement | null = null;

  private selectedVenueId: string | null = null;
  private currentExhibitions: ExhibitionRecord[] = [];
  private venuesById: Map<string, VenueInfo> = new Map();
  private currentTileStyle: MapTileStyle = "carto-voyager";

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
      zoomControl: true,
      attributionControl: true,
    });

    this.setTileStyle(tileStyle);
    this.markersLayer = L.layerGroup().addTo(this.map);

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

  setTileStyle(style: MapTileStyle): void {
    if (!this.map) return;
    if (this.tileLayer && this.currentTileStyle === style) return;
    this.currentTileStyle = style;
    if (this.tileLayer) {
      this.tileLayer.remove();
    }
    const cfg = TILE_CONFIGS[style] ?? TILE_CONFIGS["carto-voyager"];
    this.tileLayer = L.tileLayer(cfg.url, {
      attribution: cfg.attribution,
      subdomains: cfg.subdomains ?? "abc",
      maxZoom: 19,
    }).addTo(this.map);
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
      this.setTileStyle(tileStyle);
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
    this.tileLayer = null;
    this.markersLayer = null;
  }
}
