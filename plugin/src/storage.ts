import { App, Notice, TFile, normalizePath } from "obsidian";
import {
  ArtMapSettings,
  CrawlDataset,
  ExhibitionRecord,
  UserState,
  VenueInfo,
} from "./types";

function emptyUserState(): UserState {
  return {
    version: 1,
    updated_at: new Date().toISOString(),
    clipped: {},
    muted: {},
    notes: {},
  };
}

function sanitizeFileName(raw: string): string {
  return raw
    .replace(/[\\/:*?"<>|#^\[\]]+/g, "_")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 72);
}

export class ArtMapStorage {
  constructor(
    private app: App,
    private getSettings: () => ArtMapSettings
  ) {}

  private get dataDir(): string {
    const raw = this.getSettings().dataDir.trim() || ".artmap";
    return normalizePath(raw);
  }

  get exhibitionsPath(): string {
    return normalizePath(`${this.dataDir}/exhibitions.json`);
  }

  get userStatePath(): string {
    return normalizePath(`${this.dataDir}/user_state.json`);
  }

  get localPmtilesPath(): string {
    return normalizePath(`${this.dataDir}/kanto.pmtiles`);
  }

  async hasLocalPmtiles(): Promise<boolean> {
    return this.app.vault.adapter.exists(this.localPmtilesPath);
  }

  /**
   * Return absolute filesystem path on Desktop (FileSystemAdapter) for zero-RAM pread(),
   * or null on Mobile (CapacitorAdapter) where readBinary() is used instead.
   */
  getDesktopAbsolutePmtilesPath(): string | null {
    const adapter = this.app.vault.adapter as unknown as {
      getBasePath?: () => string;
    };
    if (typeof adapter.getBasePath === "function") {
      const base = adapter.getBasePath().replace(/\/+$/, "");
      return `${base}/${this.localPmtilesPath}`;
    }
    return null;
  }

  async readLocalPmtilesBinary(): Promise<ArrayBuffer> {
    return this.app.vault.adapter.readBinary(this.localPmtilesPath);
  }

  getThumbUrl(relPath: string | null): string | null {
    if (!relPath) return null;
    const fullPath = normalizePath(`${this.dataDir}/${relPath}`);
    return this.app.vault.adapter.getResourcePath(fullPath);
  }

  async loadDataset(): Promise<CrawlDataset | null> {
    const adapter = this.app.vault.adapter;
    const path = this.exhibitionsPath;
    if (!(await adapter.exists(path))) {
      return null;
    }
    const raw = await adapter.read(path);
    const parsed = JSON.parse(raw) as CrawlDataset;
    return {
      version: parsed.version ?? 1,
      generated_at: parsed.generated_at ?? "",
      venues: Array.isArray(parsed.venues) ? parsed.venues : [],
      exhibitions: Array.isArray(parsed.exhibitions) ? parsed.exhibitions : [],
      venue_status: parsed.venue_status ?? {},
    };
  }

  async loadUserState(): Promise<UserState> {
    const adapter = this.app.vault.adapter;
    const path = this.userStatePath;
    if (!(await adapter.exists(path))) {
      return emptyUserState();
    }
    try {
      const raw = await adapter.read(path);
      const parsed = JSON.parse(raw) as Partial<UserState>;
      return {
        version: 1,
        updated_at: parsed.updated_at ?? new Date().toISOString(),
        clipped: parsed.clipped ?? {},
        muted: parsed.muted ?? {},
        notes: parsed.notes ?? {},
      };
    } catch (err) {
      console.warn("[ArtMap] Failed to parse user_state.json, resetting:", err);
      return emptyUserState();
    }
  }

  async saveUserState(state: UserState): Promise<void> {
    const adapter = this.app.vault.adapter;
    if (!(await adapter.exists(this.dataDir))) {
      await adapter.mkdir(this.dataDir);
    }
    state.updated_at = new Date().toISOString();
    await adapter.write(this.userStatePath, JSON.stringify(state, null, 2));
  }

  async toggleClip(state: UserState, exhibitionId: string): Promise<boolean> {
    let nowClipped: boolean;
    if (state.clipped[exhibitionId]) {
      delete state.clipped[exhibitionId];
      nowClipped = false;
    } else {
      state.clipped[exhibitionId] = { clipped_at: new Date().toISOString() };
      delete state.muted[exhibitionId];
      nowClipped = true;
    }
    await this.saveUserState(state);
    return nowClipped;
  }

  async toggleMute(state: UserState, exhibitionId: string): Promise<boolean> {
    let nowMuted: boolean;
    if (state.muted[exhibitionId]) {
      delete state.muted[exhibitionId];
      nowMuted = false;
    } else {
      state.muted[exhibitionId] = { muted_at: new Date().toISOString() };
      nowMuted = true;
    }
    await this.saveUserState(state);
    return nowMuted;
  }

  hasExistingNote(state: UserState, exhibitionId: string): boolean {
    const recorded = state.notes[exhibitionId];
    if (!recorded) return false;
    const af = this.app.vault.getAbstractFileByPath(normalizePath(recorded));
    return af instanceof TFile;
  }

  async openOrCreateNote(
    state: UserState,
    ex: ExhibitionRecord,
    venue: VenueInfo | undefined
  ): Promise<void> {
    const existingPath = state.notes[ex.id];
    if (existingPath) {
      const af = this.app.vault.getAbstractFileByPath(normalizePath(existingPath));
      if (af instanceof TFile) {
        await this.app.workspace.getLeaf("tab").openFile(af);
        return;
      }
    }

    const notesDir = normalizePath(this.getSettings().notesDir.trim() || "Exhibitions");
    if (!(await this.app.vault.adapter.exists(notesDir))) {
      await this.app.vault.createFolder(notesDir);
    }

    const prefix = ex.start_date ? ex.start_date.slice(0, 7) + "_" : "";
    const venueLabel = sanitizeFileName(venue?.short_name || venue?.name || ex.venue_id);
    const titleLabel = sanitizeFileName(ex.title);
    const notePath = normalizePath(`${notesDir}/${prefix}${venueLabel}_${titleLabel}.md`);

    let targetFile = this.app.vault.getAbstractFileByPath(notePath);
    if (!(targetFile instanceof TFile)) {
      const yamlTitle = ex.title.replace(/"/g, '\\"');
      const venueName = (venue?.name ?? ex.venue_id).replace(/"/g, '\\"');
      const areaName = (venue?.area ?? "").replace(/"/g, '\\"');
      const coordsBlock = venue
        ? `coordinates:\n  - ${venue.lat}\n  - ${venue.lng}\n`
        : "";

      const content = [
        "---",
        `title: "${yamlTitle}"`,
        `venue: "${venueName}"`,
        `area: "${areaName}"`,
        `start_date: ${ex.start_date ?? ""}`,
        `end_date: ${ex.end_date ?? ""}`,
        `url: "${ex.url}"`,
        coordsBlock.trimEnd(),
        "tags:",
        "  - exhibition",
        `exhibition_id: "${ex.id}"`,
        "visited_date: ",
        "---",
        "",
        `# ${ex.title}`,
        "",
        `- **会場**: ${venue?.name ?? ex.venue_id}${venue?.address ? `（${venue.address}）` : ""}`,
        `- **会期**: ${ex.date_text || `${ex.start_date ?? ""} 〜 ${ex.end_date ?? ""}`}`,
        `- **公式サイト**: ${ex.url}`,
        ex.flyer_url ? `- **チラシ / 画像元**: ${ex.flyer_url}` : null,
        "",
        "## 鑑賞メモ",
        "",
        "",
      ]
        .filter((line) => line !== null)
        .join("\n");

      targetFile = await this.app.vault.create(notePath, content);
      new Notice(`鑑賞ノートを作成しました: ${notePath}`);
    }

    state.notes[ex.id] = notePath;
    await this.saveUserState(state);

    if (targetFile instanceof TFile) {
      await this.app.workspace.getLeaf("tab").openFile(targetFile);
    }
  }
}
