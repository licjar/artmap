export interface VenueInfo {
  id: string;
  name: string;
  short_name: string;
  area: string;
  prefecture: string;
  lat: number;
  lng: number;
  address: string;
  site_url: string;
}

export type ImageSourceType = "pdf" | "image" | "ogp" | "none";

export interface ExhibitionRecord {
  id: string;
  venue_id: string;
  title: string;
  subtitle: string | null;
  start_date: string | null; // YYYY-MM-DD
  end_date: string | null;   // YYYY-MM-DD
  date_text: string | null;
  url: string;
  flyer_url: string | null;
  image_source_type: ImageSourceType;
  thumb_front: string | null; // relative to dataDir, e.g. "thumbs/tnm-xxx_p1.webp"
  thumb_back: string | null;  // relative to dataDir, e.g. "thumbs/tnm-xxx_p2.webp"
  aspect_ratio: number | null;
  category: string | null;
  fetched_at: string;
}

export interface VenueCrawlStatus {
  ok: boolean;
  count: number;
  checked_at: string;
  warning?: string | null;
  preserved_previous?: boolean;
}

export interface CrawlDataset {
  version: number;
  generated_at: string;
  venues: VenueInfo[];
  exhibitions: ExhibitionRecord[];
  venue_status?: Record<string, VenueCrawlStatus>;
}

export interface UserState {
  version: number;
  updated_at: string;
  clipped: Record<string, { clipped_at: string }>;
  muted: Record<string, { muted_at: string }>;
  notes: Record<string, string>; // exhibition_id -> vault-relative markdown path
}

export type ViewMode = "grid" | "map";

export type FilterPreset =
  | "all"
  | "ongoing"
  | "weekend"
  | "ending_soon"
  | "upcoming"
  | "clipped"
  | "muted";

export type SortMode = "end_asc" | "start_desc" | "venue";

export type ScheduleStatus =
  | "ending_soon"
  | "ongoing"
  | "upcoming"
  | "ended"
  | "unknown";

export type MapTileStyle =
  | "local-auto"
  | "local-light"
  | "local-dark"
  | "local-grayscale"
  | "osm";

export interface ArtMapSettings {
  dataDir: string;
  notesDir: string;
  mapTileStyle: MapTileStyle;
  imageFit: "contain" | "cover";
  cardMinWidth: number;
  endingSoonDays: number;
}

export const DEFAULT_SETTINGS: ArtMapSettings = {
  dataDir: ".artmap",
  notesDir: "Exhibitions",
  mapTileStyle: "local-auto",
  imageFit: "contain",
  cardMinWidth: 175,
  endingSoonDays: 14,
};
