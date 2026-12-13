import { App, Modal, setIcon } from "obsidian";
import { computeSchedule, formatShortDateRange, getLocalTodayIso } from "./filters";
import { ArtMapStorage } from "./storage";
import { ExhibitionRecord, UserState, VenueInfo } from "./types";

export interface FlyerModalCallbacks {
  onStateChanged: () => void;
  onShowOnMap: (venueId: string) => void;
}

export class FlyerDetailModal extends Modal {
  private side: "front" | "back" = "front";
  private zoomed = false;
  private keyHandler: ((e: KeyboardEvent) => void) | null = null;

  constructor(
    app: App,
    private ex: ExhibitionRecord,
    private venue: VenueInfo | undefined,
    private storage: ArtMapStorage,
    private userState: UserState,
    private endingSoonDays: number,
    private callbacks: FlyerModalCallbacks
  ) {
    super(app);
  }

  onOpen(): void {
    this.modalEl.addClass("artmap-detail-modal");
    this.render();

    this.keyHandler = (e: KeyboardEvent) => {
      if (this.ex.thumb_back && (e.key === "f" || e.key === "ArrowLeft" || e.key === "ArrowRight")) {
        e.preventDefault();
        this.side = this.side === "front" ? "back" : "front";
        this.zoomed = false;
        this.render();
      }
    };
    window.addEventListener("keydown", this.keyHandler);
  }

  onClose(): void {
    if (this.keyHandler) {
      window.removeEventListener("keydown", this.keyHandler);
      this.keyHandler = null;
    }
    this.contentEl.empty();
  }

  private render(): void {
    const { contentEl } = this;
    contentEl.empty();

    const todayIso = getLocalTodayIso();
    const sched = computeSchedule(this.ex, todayIso, this.endingSoonDays);
    const isClipped = Boolean(this.userState.clipped[this.ex.id]);
    const isMuted = Boolean(this.userState.muted[this.ex.id]);
    const hasNote = this.storage.hasExistingNote(this.userState, this.ex.id);

    const layout = contentEl.createDiv({ cls: "artmap-modal-layout" });

    // Left / Top: Flyer preview pane
    const mediaCol = layout.createDiv({ cls: "artmap-modal-media-col" });

    if (this.ex.thumb_back) {
      const sideBar = mediaCol.createDiv({ cls: "artmap-side-switcher" });
      const frontBtn = sideBar.createEl("button", {
        text: "表面 (1/2)",
        cls: `artmap-side-btn ${this.side === "front" ? "is-active" : ""}`,
      });
      frontBtn.addEventListener("click", () => {
        if (this.side !== "front") {
          this.side = "front";
          this.zoomed = false;
          this.render();
        }
      });

      const backBtn = sideBar.createEl("button", {
        text: "裏面 (2/2)",
        cls: `artmap-side-btn ${this.side === "back" ? "is-active" : ""}`,
      });
      backBtn.addEventListener("click", () => {
        if (this.side !== "back") {
          this.side = "back";
          this.zoomed = false;
          this.render();
        }
      });

      const zoomBtn = sideBar.createEl("button", {
        text: this.zoomed ? "縮小" : "拡大",
        cls: `artmap-side-btn artmap-zoom-btn ${this.zoomed ? "is-active" : ""}`,
      });
      zoomBtn.addEventListener("click", () => {
        this.zoomed = !this.zoomed;
        this.render();
      });
    } else if (this.ex.thumb_front) {
      const sideBar = mediaCol.createDiv({ cls: "artmap-side-switcher" });
      const zoomBtn = sideBar.createEl("button", {
        text: this.zoomed ? "全体表示に戻す" : "画像を拡大表示",
        cls: `artmap-side-btn artmap-zoom-btn ${this.zoomed ? "is-active" : ""}`,
      });
      zoomBtn.addEventListener("click", () => {
        this.zoomed = !this.zoomed;
        this.render();
      });
    }

    const activeRel =
      this.side === "back" && this.ex.thumb_back ? this.ex.thumb_back : this.ex.thumb_front;
    const imgUrl = this.storage.getThumbUrl(activeRel);

    const stage = mediaCol.createDiv({
      cls: `artmap-modal-stage ${this.zoomed ? "is-zoomed" : ""}`,
    });

    if (imgUrl) {
      const img = stage.createEl("img", {
        cls: "artmap-modal-img",
        attr: {
          src: imgUrl,
          alt: this.ex.title,
        },
      });
      img.addEventListener("click", () => {
        this.zoomed = !this.zoomed;
        this.render();
      });
    } else {
      const placeholder = stage.createDiv({ cls: "artmap-placeholder is-large" });
      placeholder.createDiv({
        cls: "artmap-placeholder-venue",
        text: this.venue?.name ?? this.ex.venue_id,
      });
      placeholder.createDiv({ cls: "artmap-placeholder-title", text: this.ex.title });
    }

    // Right / Bottom: Exhibition metadata & actions
    const infoCol = layout.createDiv({ cls: "artmap-modal-info-col" });

    const badgesRow = infoCol.createDiv({ cls: "artmap-modal-badges" });
    badgesRow.createSpan({
      cls: `artmap-status-badge status-${sched.status}`,
      text: sched.badgeText,
    });
    if (this.ex.category) {
      badgesRow.createSpan({
        cls: "artmap-category-badge",
        text: this.ex.category,
      });
    }
    if (this.ex.image_source_type === "pdf") {
      badgesRow.createSpan({
        cls: "artmap-source-badge",
        text: this.ex.thumb_back ? "チラシPDF (表裏)" : "チラシPDF",
      });
    }

    infoCol.createEl("h2", { cls: "artmap-modal-title", text: this.ex.title });
    if (this.ex.subtitle) {
      infoCol.createDiv({ cls: "artmap-modal-subtitle", text: this.ex.subtitle });
    }

    const metaList = infoCol.createDiv({ cls: "artmap-modal-meta" });

    // Schedule row
    const dateRow = metaList.createDiv({ cls: "artmap-meta-row" });
    dateRow.createSpan({ cls: "artmap-meta-label", text: "会期" });
    const dateVal = dateRow.createDiv({ cls: "artmap-meta-value" });
    dateVal.createDiv({ text: this.ex.date_text || formatShortDateRange(this.ex) });
    if (this.ex.start_date || this.ex.end_date) {
      dateVal.createDiv({
        cls: "artmap-meta-sub",
        text: `${this.ex.start_date ?? "?"} 〜 ${this.ex.end_date ?? "?"}`,
      });
    }

    // Venue row
    const venueRow = metaList.createDiv({ cls: "artmap-meta-row" });
    venueRow.createSpan({ cls: "artmap-meta-label", text: "会場" });
    const venueVal = venueRow.createDiv({ cls: "artmap-meta-value" });
    venueVal.createDiv({
      cls: "artmap-meta-venue-name",
      text: this.venue ? `${this.venue.name}（${this.venue.area}）` : this.ex.venue_id,
    });
    if (this.venue?.address) {
      venueVal.createDiv({ cls: "artmap-meta-sub", text: this.venue.address });
    }

    // Action buttons
    const actions = infoCol.createDiv({ cls: "artmap-modal-actions" });

    // Primary: Official URL
    const officialBtn = actions.createEl("a", {
      cls: "artmap-btn artmap-btn-primary",
      attr: {
        href: this.ex.url,
        target: "_blank",
        rel: "noopener noreferrer",
      },
    });
    const extIcon = officialBtn.createSpan({ cls: "artmap-btn-icon" });
    setIcon(extIcon, "external-link");
    officialBtn.createSpan({ text: "公式サイトを開く" });

    // Original flyer PDF link if available
    if (this.ex.flyer_url && this.ex.image_source_type === "pdf") {
      const pdfBtn = actions.createEl("a", {
        cls: "artmap-btn",
        attr: {
          href: this.ex.flyer_url,
          target: "_blank",
          rel: "noopener noreferrer",
        },
      });
      const pdfIcon = pdfBtn.createSpan({ cls: "artmap-btn-icon" });
      setIcon(pdfIcon, "file-text");
      pdfBtn.createSpan({ text: "元のチラシPDFを開く" });
    }

    // Clip toggle
    const clipBtn = actions.createEl("button", {
      cls: `artmap-btn ${isClipped ? "is-clipped" : ""}`,
    });
    const clipIcon = clipBtn.createSpan({ cls: "artmap-btn-icon" });
    setIcon(clipIcon, "bookmark");
    clipBtn.createSpan({ text: isClipped ? "クリップ中（解除）" : "クリップに保存" });
    clipBtn.addEventListener("click", async () => {
      await this.storage.toggleClip(this.userState, this.ex.id);
      this.callbacks.onStateChanged();
      this.render();
    });

    // Create / Open Markdown Note
    const noteBtn = actions.createEl("button", { cls: "artmap-btn" });
    const noteIcon = noteBtn.createSpan({ cls: "artmap-btn-icon" });
    setIcon(noteIcon, hasNote ? "file-check" : "file-plus");
    noteBtn.createSpan({ text: hasNote ? "鑑賞ノートを開く" : "鑑賞ノートを作成" });
    noteBtn.addEventListener("click", async () => {
      await this.storage.openOrCreateNote(this.userState, this.ex, this.venue);
      this.callbacks.onStateChanged();
      this.close();
    });

    // Show on Map
    if (this.venue) {
      const mapBtn = actions.createEl("button", { cls: "artmap-btn" });
      const mapIcon = mapBtn.createSpan({ cls: "artmap-btn-icon" });
      setIcon(mapIcon, "map-pin");
      mapBtn.createSpan({ text: "この館を地図で見る" });
      mapBtn.addEventListener("click", () => {
        this.close();
        this.callbacks.onShowOnMap(this.ex.venue_id);
      });
    }

    // Mute toggle
    const muteBtn = actions.createEl("button", {
      cls: `artmap-btn artmap-btn-subtle ${isMuted ? "is-muted" : ""}`,
    });
    const muteIcon = muteBtn.createSpan({ cls: "artmap-btn-icon" });
    setIcon(muteIcon, isMuted ? "eye" : "eye-off");
    muteBtn.createSpan({ text: isMuted ? "非表示を解除" : "一覧から非表示にする" });
    muteBtn.addEventListener("click", async () => {
      await this.storage.toggleMute(this.userState, this.ex.id);
      this.callbacks.onStateChanged();
      this.render();
    });
  }
}
