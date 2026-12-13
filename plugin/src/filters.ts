import {
  ExhibitionRecord,
  FilterPreset,
  ScheduleStatus,
  SortMode,
  UserState,
  VenueInfo,
} from "./types";

export interface ComputedSchedule {
  status: ScheduleStatus;
  badgeText: string;
  daysUntilEnd: number | null;
  daysUntilStart: number | null;
}

export function getLocalTodayIso(now: Date = new Date()): string {
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function parseIsoToUtcMs(iso: string): number | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if (!m) return null;
  return Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
}

export function diffDays(fromIso: string, toIso: string): number | null {
  const a = parseIsoToUtcMs(fromIso);
  const b = parseIsoToUtcMs(toIso);
  if (a === null || b === null) return null;
  return Math.round((b - a) / 86400000);
}

export function formatShortDateRange(ex: ExhibitionRecord): string {
  const fmt = (iso: string | null, omitYearIfSame?: string | null): string => {
    if (!iso) return "";
    const parts = iso.split("-");
    if (parts.length !== 3) return iso;
    const y = parts[0];
    const m = Number(parts[1]);
    const d = Number(parts[2]);
    if (omitYearIfSame && omitYearIfSame.startsWith(y + "-")) {
      return `${m}/${d}`;
    }
    return `${y}/${m}/${d}`;
  };

  if (ex.start_date && ex.end_date) {
    return `${fmt(ex.start_date)} – ${fmt(ex.end_date, ex.start_date)}`;
  }
  if (ex.start_date) {
    return `${fmt(ex.start_date)} –`;
  }
  if (ex.end_date) {
    return `– ${fmt(ex.end_date)}`;
  }
  return ex.date_text || "会期情報なし";
}

export function computeSchedule(
  ex: ExhibitionRecord,
  todayIso: string,
  endingSoonDays: number = 14
): ComputedSchedule {
  const sd = ex.start_date;
  const ed = ex.end_date;

  if (ed) {
    const untilEnd = diffDays(todayIso, ed);
    if (untilEnd !== null && untilEnd < 0) {
      return {
        status: "ended",
        badgeText: "終了",
        daysUntilEnd: untilEnd,
        daysUntilStart: sd ? diffDays(todayIso, sd) : null,
      };
    }
  }

  if (sd) {
    const untilStart = diffDays(todayIso, sd);
    if (untilStart !== null && untilStart > 0) {
      const [, m, d] = sd.split("-");
      return {
        status: "upcoming",
        badgeText: `${Number(m)}/${Number(d)}開幕`,
        daysUntilEnd: ed ? diffDays(todayIso, ed) : null,
        daysUntilStart: untilStart,
      };
    }
  }

  if (ed) {
    const untilEnd = diffDays(todayIso, ed);
    if (untilEnd !== null && untilEnd <= endingSoonDays) {
      return {
        status: "ending_soon",
        badgeText: untilEnd === 0 ? "本日終了" : `残り${untilEnd}日`,
        daysUntilEnd: untilEnd,
        daysUntilStart: sd ? diffDays(todayIso, sd) : null,
      };
    }
    return {
      status: "ongoing",
      badgeText: "開催中",
      daysUntilEnd: untilEnd,
      daysUntilStart: sd ? diffDays(todayIso, sd) : null,
    };
  }

  if (sd) {
    return {
      status: "ongoing",
      badgeText: "開催中",
      daysUntilEnd: null,
      daysUntilStart: diffDays(todayIso, sd),
    };
  }

  return {
    status: "unknown",
    badgeText: "開催情報",
    daysUntilEnd: null,
    daysUntilStart: null,
  };
}

export function getUpcomingWeekendRange(todayIso: string): [string, string] {
  const ms = parseIsoToUtcMs(todayIso) ?? Date.now();
  const dt = new Date(ms);
  const dow = dt.getUTCDay(); // 0=Sun .. 6=Sat
  let satOffset: number;
  let sunOffset: number;
  if (dow === 6) {
    satOffset = 0;
    sunOffset = 1;
  } else if (dow === 0) {
    satOffset = 0;
    sunOffset = 0;
  } else {
    satOffset = 6 - dow;
    sunOffset = 7 - dow;
  }
  const fmt = (offset: number): string => {
    const t = new Date(ms + offset * 86400000);
    const y = t.getUTCFullYear();
    const m = String(t.getUTCMonth() + 1).padStart(2, "0");
    const d = String(t.getUTCDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  };
  return [fmt(satOffset), fmt(sunOffset)];
}

export function isOpenOnWeekend(ex: ExhibitionRecord, satIso: string, sunIso: string): boolean {
  const sd = ex.start_date ?? "0000-01-01";
  const ed = ex.end_date ?? "9999-12-31";
  return sd <= sunIso && ed >= satIso;
}

export interface FilterCriteria {
  preset: FilterPreset;
  area: string; // "all" or specific area
  query: string;
  sort: SortMode;
  todayIso: string;
  endingSoonDays: number;
}

export function filterAndSortExhibitions(
  exhibitions: ExhibitionRecord[],
  venuesById: Map<string, VenueInfo>,
  userState: UserState,
  criteria: FilterCriteria
): ExhibitionRecord[] {
  const q = criteria.query.trim().toLowerCase();
  const [satIso, sunIso] = getUpcomingWeekendRange(criteria.todayIso);

  const filtered = exhibitions.filter((ex) => {
    const isMuted = Boolean(userState.muted[ex.id]);
    const isClipped = Boolean(userState.clipped[ex.id]);
    const sched = computeSchedule(ex, criteria.todayIso, criteria.endingSoonDays);
    const venue = venuesById.get(ex.venue_id);

    // Muted logic: hide muted items everywhere except the explicit "muted" tab
    if (criteria.preset === "muted") {
      if (!isMuted) return false;
    } else {
      if (isMuted) return false;
    }

    // Area filter
    if (criteria.area !== "all" && venue && venue.area !== criteria.area) {
      return false;
    }

    // Text search filter
    if (q) {
      const hay = [
        ex.title,
        ex.subtitle ?? "",
        ex.category ?? "",
        venue?.name ?? "",
        venue?.short_name ?? "",
        venue?.area ?? "",
        venue?.prefecture ?? "",
      ]
        .join(" ")
        .toLowerCase();
      if (!hay.includes(q)) return false;
    }

    // Preset filter
    switch (criteria.preset) {
      case "all":
        return sched.status !== "ended";
      case "ongoing":
        return sched.status === "ongoing" || sched.status === "ending_soon" || sched.status === "unknown";
      case "weekend":
        return sched.status !== "ended" && isOpenOnWeekend(ex, satIso, sunIso);
      case "ending_soon":
        return sched.status === "ending_soon";
      case "upcoming":
        return sched.status === "upcoming";
      case "clipped":
        return isClipped;
      case "muted":
        return isMuted;
    }
  });

  filtered.sort((a, b) => {
    if (criteria.sort === "end_asc") {
      const ea = a.end_date ?? "9999-12-31";
      const eb = b.end_date ?? "9999-12-31";
      if (ea !== eb) return ea.localeCompare(eb);
      const sa = a.start_date ?? "9999-12-31";
      const sb = b.start_date ?? "9999-12-31";
      return sa.localeCompare(sb);
    }
    if (criteria.sort === "start_desc") {
      const sa = a.start_date ?? "0000-01-01";
      const sb = b.start_date ?? "0000-01-01";
      if (sa !== sb) return sb.localeCompare(sa);
      return a.title.localeCompare(b.title, "ja");
    }
    // "venue"
    const va = venuesById.get(a.venue_id);
    const vb = venuesById.get(b.venue_id);
    const areaCmp = (va?.area ?? "").localeCompare(vb?.area ?? "", "ja");
    if (areaCmp !== 0) return areaCmp;
    const nameCmp = (va?.name ?? "").localeCompare(vb?.name ?? "", "ja");
    if (nameCmp !== 0) return nameCmp;
    return (a.start_date ?? "9999-12-31").localeCompare(b.start_date ?? "9999-12-31");
  });

  return filtered;
}
