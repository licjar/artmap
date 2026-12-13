from __future__ import annotations

from datetime import date
from pathlib import Path

from PIL import Image

from crawler.dates import parse_date_range
from crawler.http_client import HttpClient
from crawler.media import convert_image_bytes_to_thumb, convert_pdf_bytes_to_thumbs
from crawler.models import ExhibitionRecord, RawExhibition, Venue
from crawler.parsers import get_all_parsers
from crawler.parsers.base import VenueParser, find_flyer_pdf_url, make_soup
from crawler.pipeline import crawl_single_venue
from crawler.venues import VENUES


def test_parse_date_range_japanese_standard():
    sd, ed, _ = parse_date_range("2026年10月14日（水）～12月20日（日）", reference_date=date(2026, 12, 13))
    assert sd == "2026-10-14"
    assert ed == "2026-12-20"


def test_parse_date_range_year_rollover():
    sd, ed, _ = parse_date_range("2026年11月14日[土] - 2月23日[火・祝]", reference_date=date(2026, 12, 13))
    assert sd == "2026-11-14"
    assert ed == "2027-02-23"


def test_parse_date_range_reiwa_and_fullwidth():
    sd, ed, _ = parse_date_range("令和８年１０月３日（土）〜令和９年１月１７日（日）", reference_date=date(2026, 12, 13))
    assert sd == "2026-10-03"
    assert ed == "2027-01-17"


def test_parse_date_range_english():
    sd, ed, _ = parse_date_range("Oct. 10, 2026 – Jan. 24, 2027", reference_date=date(2026, 12, 13))
    assert sd == "2026-10-10"
    assert ed == "2027-01-24"


def test_find_flyer_pdf_rejects_catalog_and_accepts_flyer():
    html = """
    <html><body>
      <p><a href="/files/exh_2026_list.pdf">出品目録（PDF）</a></p>
      <p><a href="/files/press_release.pdf">プレスリリース</a></p>
      <div class="dl">
        <span>展覧会チラシ</span>
        <a href="/files/2026_autumn_doc.pdf">PDFダウンロード (2.1MB)</a>
      </div>
    </body></html>
    """
    soup = make_soup(html)
    url = find_flyer_pdf_url(soup, "https://example.museum/exhibition/123/")
    assert url == "https://example.museum/files/2026_autumn_doc.pdf"


def test_two_page_pdf_and_image_conversion(tmp_path: Path):
    # Generate a 2-page PDF via Pillow and verify pdftoppm + WebP front & back rendering
    p1 = Image.new("RGB", (600, 848), (220, 40, 60))
    p2 = Image.new("RGB", (600, 848), (40, 90, 200))
    pdf_file = tmp_path / "sample_flyer.pdf"
    p1.save(pdf_file, "PDF", resolution=100.0, save_all=True, append_images=[p2])

    thumbs_dir = tmp_path / "thumbs"
    front_rel, back_rel, aspect = convert_pdf_bytes_to_thumbs(
        pdf_file.read_bytes(),
        "test-exh",
        thumbs_dir,
    )
    assert front_rel == "thumbs/test-exh_p1.webp"
    assert back_rel == "thumbs/test-exh_p2.webp"
    assert 0.68 <= aspect <= 0.73
    assert (tmp_path / front_rel).exists()
    assert (tmp_path / back_rel).exists()

    # Verify raster image fallback
    img_file = tmp_path / "poster.png"
    p1.save(img_file, "PNG")
    img_rel, img_aspect = convert_image_bytes_to_thumb(img_file.read_bytes(), "test-img", thumbs_dir)
    assert img_rel == "thumbs/test-img_p1.webp"
    assert 0.68 <= img_aspect <= 0.73


class _BrokenZeroParser(VenueParser):
    venue_id = "dummy"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        return [], "<html><body>site redesigned</body></html>"


def test_pipeline_preserves_previous_records_and_saves_fixture_on_zero_items(tmp_path: Path):
    venue = Venue(
        id="dummy",
        name="ダミー美術館",
        short_name="ダミー美",
        area="上野・東東京",
        prefecture="東京都",
        lat=35.7,
        lng=139.7,
        address="東京都...",
        site_url="https://example.com/",
        list_url="https://example.com/exh/",
    )
    prev = [
        ExhibitionRecord(
            id="dummy-123",
            venue_id="dummy",
            title="開催中の特別展",
            url="https://example.com/exh/123",
            start_date="2026-11-01",
            end_date="2027-01-31",
        )
    ]
    thumbs_dir = tmp_path / ".artmap" / "thumbs"
    fixtures_dir = tmp_path / "fixtures"

    recs, status = crawl_single_venue(
        venue=venue,
        parser=_BrokenZeroParser(),
        client=HttpClient(),
        thumbs_dir=thumbs_dir,
        fixtures_dir=fixtures_dir,
        previous_records=prev,
        today=date(2026, 12, 13),
        skip_media=True,
    )

    assert not status.ok
    assert status.preserved_previous is True
    assert len(recs) == 1
    assert recs[0].id == "dummy-123"
    assert status.fixture_path is not None
    assert (fixtures_dir / "dummy" / "latest.html").exists()


def test_all_venues_have_registered_parser():
    parsers = get_all_parsers()
    missing = [v.id for v in VENUES if v.id not in parsers]
    assert not missing, f"Missing parser modules for venues: {missing}"
    assert len(VENUES) >= 30

