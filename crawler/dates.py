from __future__ import annotations

from datetime import date
import re
import unicodedata

_MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

# Matches weekday annotations like (火), （土曜日）, （火・祝）, [Sat], （月・休）, Sun., etc.
_WEEKDAY_RE = re.compile(
    r"[\(\（\[\【]\s*(?:[月火水木金土日曜祝休振替・,\s/]+|"
    r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\.?(?:[\s,/・]+(?:Holiday|Hol\.?))?)\s*[\)\）\]\】]",
    re.IGNORECASE,
)

_REIWA_RE = re.compile(r"令和\s*(元|\d+)\s*年")
_REIWA_SHORT_RE = re.compile(r"\bR(\d{1,2})\s*[\./年]")

# Single Japanese/numeric date token: optional year + month + day
_DATE_TOKEN_JP = (
    r"(?:(?P<{prefix}_y>20\d{{2}})\s*(?:年|[\./\-])\s*)?"
    r"(?P<{prefix}_m>1[0-2]|0?[1-9])\s*(?:月|[\./\-])\s*"
    r"(?P<{prefix}_d>3[01]|[12]\d|0?[1-9])\s*日?"
)

_RANGE_SEP = r"\s*(?:[〜～~—–―－\-─━ー]|から|to)\s*"

_JP_RANGE_RE = re.compile(
    _DATE_TOKEN_JP.format(prefix="s") + _RANGE_SEP + _DATE_TOKEN_JP.format(prefix="e"),
    re.IGNORECASE,
)

# English format e.g. "Oct. 14, 2026 - Dec. 20, 2026" or "October 14 – December 20, 2026"
_EN_MONTHS = "|".join(sorted(_MONTH_MAP.keys(), key=len, reverse=True))
_EN_RANGE_RE = re.compile(
    rf"(?P<s_mon>{_EN_MONTHS})\.?\s+(?P<s_d>\d{{1,2}})(?:,\s*(?P<s_y>20\d{{2}}))?"
    rf"{_RANGE_SEP}"
    rf"(?:(?P<e_mon>{_EN_MONTHS})\.?\s+)?(?P<e_d>\d{{1,2}})(?:,\s*(?P<e_y>20\d{{2}}))?",
    re.IGNORECASE,
)

# Open-ended start date e.g. "2026年10月14日〜" or single date "2026年10月14日"
_SINGLE_JP_RE = re.compile(
    r"(?P<y>20\d{2})\s*(?:年|[\./\-])\s*(?P<m>1[0-2]|0?[1-9])\s*(?:月|[\./\-])\s*(?P<d>3[01]|[12]\d|0?[1-9])\s*日?"
)


def normalize_date_text(text: str) -> str:
    """Normalize full-width characters, whitespace, and Reiwa era years."""
    s = unicodedata.normalize("NFKC", text)
    s = re.sub(r"\s+", " ", s).strip()

    def _repl_reiwa(m: re.Match[str]) -> str:
        val = m.group(1)
        year = 2019 if val == "元" else 2018 + int(val)
        return f"{year}年"

    s = _REIWA_RE.sub(_repl_reiwa, s)
    s = _REIWA_SHORT_RE.sub(lambda m: f"{2018 + int(m.group(1))}.", s)
    return s


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def parse_date_range(
    raw_text: str | None,
    reference_date: date | None = None,
) -> tuple[str | None, str | None, str | None]:
    """Parse an exhibition schedule string into (start_iso, end_iso, cleaned_display_text).

    Handles omitted end years, year rollover (e.g. Nov -> Feb), Reiwa years,
    weekday annotations, and English month ranges.
    """
    if not raw_text:
        return None, None, None

    ref = reference_date or date.today()
    cleaned_display = normalize_date_text(raw_text)
    stripped = _WEEKDAY_RE.sub(" ", cleaned_display)
    # Also remove trailing English weekdays like "Wed." after dates
    stripped = re.sub(
        r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)(?:day)?\.?\b",
        " ",
        stripped,
        flags=re.IGNORECASE,
    )
    stripped = re.sub(r"\s+", " ", stripped).strip()

    # Check if a leading year appears right before the matched range (e.g. "2026年 10/14 - 12/20")
    leading_year_match = re.search(r"(20\d{2})\s*年?", stripped)
    context_year = int(leading_year_match.group(1)) if leading_year_match else None

    m = _JP_RANGE_RE.search(stripped)
    if m:
        s_y_raw, s_m, s_d = m.group("s_y"), int(m.group("s_m")), int(m.group("s_d"))
        e_y_raw, e_m, e_d = m.group("e_y"), int(m.group("e_m")), int(m.group("e_d"))

        if s_y_raw:
            s_y = int(s_y_raw)
        elif context_year and stripped.find(str(context_year)) < m.start():
            s_y = context_year
        else:
            # Infer year relative to reference_date
            s_y = ref.year
            # If reference is Nov/Dec and start month is Jan-Apr without year, likely next year
            if ref.month >= 10 and s_m <= 4:
                s_y = ref.year + 1
            elif ref.month <= 2 and s_m >= 10:
                s_y = ref.year - 1

        if e_y_raw:
            e_y = int(e_y_raw)
        else:
            e_y = s_y
            if (e_m, e_d) < (s_m, s_d):
                e_y = s_y + 1

        sd = _safe_date(s_y, s_m, s_d)
        ed = _safe_date(e_y, e_m, e_d)
        if sd and ed:
            return sd.isoformat(), ed.isoformat(), cleaned_display

    # Try same-month abbreviated range like "2026年10月14日〜25日"
    same_month_re = re.compile(
        r"(?:(?P<y>20\d{2})\s*(?:年|[\./\-])\s*)?"
        r"(?P<m>1[0-2]|0?[1-9])\s*(?:月|[\./\-])\s*"
        r"(?P<s_d>3[01]|[12]\d|0?[1-9])\s*日?"
        + _RANGE_SEP
        + r"(?P<e_d>3[01]|[12]\d|0?[1-9])\s*日"
    )
    m_same = same_month_re.search(stripped)
    if m_same:
        s_y = int(m_same.group("y")) if m_same.group("y") else (context_year or ref.year)
        mo = int(m_same.group("m"))
        sd = _safe_date(s_y, mo, int(m_same.group("s_d")))
        ed = _safe_date(s_y, mo, int(m_same.group("e_d")))
        if sd and ed and ed >= sd:
            return sd.isoformat(), ed.isoformat(), cleaned_display

    # Try English range
    m_en = _EN_RANGE_RE.search(stripped)
    if m_en:
        s_m = _MONTH_MAP[m_en.group("s_mon").lower().rstrip(".")]
        s_d = int(m_en.group("s_d"))
        e_mon_raw = m_en.group("e_mon")
        e_m = _MONTH_MAP[e_mon_raw.lower().rstrip(".")] if e_mon_raw else s_m
        e_d = int(m_en.group("e_d"))
        e_y = int(m_en.group("e_y")) if m_en.group("e_y") else (context_year or ref.year)
        if m_en.group("s_y"):
            s_y = int(m_en.group("s_y"))
        else:
            s_y = e_y - 1 if (s_m, s_d) > (e_m, e_d) else e_y

        sd = _safe_date(s_y, s_m, s_d)
        ed = _safe_date(e_y, e_m, e_d)
        if sd and ed:
            return sd.isoformat(), ed.isoformat(), cleaned_display

    # Fallback: open-ended start date e.g. "2026年10月14日〜"
    m_single = _SINGLE_JP_RE.search(stripped)
    if m_single:
        sd = _safe_date(int(m_single.group("y")), int(m_single.group("m")), int(m_single.group("d")))
        if sd:
            return sd.isoformat(), None, cleaned_display

    return None, None, cleaned_display
