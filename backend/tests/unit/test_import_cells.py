"""Reading one spreadsheet cell for an import."""

import pytest

from ancestree.domain.person import DateQualifier, Gender, PartialDate, Place
from ancestree.domain.relationship import SpouseStatus
from ancestree.importing.cells import (
    CellError,
    Mention,
    link_kind,
    read_date,
    read_gender,
    read_living,
    read_location,
    read_mentions,
    read_place,
    read_remove,
    read_text,
    spouse_status,
    written_date,
)
from tests.unit.export_family import KINDS


@pytest.mark.parametrize(
    ("text", "gender"),
    [
        ("Male", Gender.MALE),
        (" m ", Gender.MALE),
        ("Lelaki", Gender.MALE),
        ("L", Gender.MALE),
        ("female", Gender.FEMALE),
        ("Perempuan", Gender.FEMALE),
        ("P", Gender.FEMALE),
        ("", Gender.UNKNOWN),
    ],
)
def test_genders_in_english_or_malay(text: str, gender: Gender) -> None:
    assert read_gender(text) == gender


def test_a_gender_that_isnt_one_is_left_out() -> None:
    with pytest.raises(CellError, match="Male or Female"):
        read_gender("x")


def test_living_is_yes_no_or_worked_out() -> None:
    assert read_living("yes") is True
    assert read_living("Tidak") is False
    assert read_living("") is None
    with pytest.raises(CellError):
        read_living("maybe")


def test_remove_takes_someone_out_only_where_it_says_so() -> None:
    assert [read_remove(said) for said in ("yes", "X", "Buang")] == [True] * 3
    assert [read_remove(said) for said in ("", "no", "Tidak", "0")] == [False] * 4
    with pytest.raises(CellError):
        read_remove("maybe")


def test_dates_are_read_as_the_app_reads_typed_dates() -> None:
    assert read_date("14/3/1938") == PartialDate(year=1938, month=3, day=14)
    assert read_date("sekitar 1950") == PartialDate(year=1950, qualifier=DateQualifier.ABOUT)
    assert read_date("") is None


def test_a_date_that_isnt_one_keeps_what_was_written() -> None:
    with pytest.raises(CellError, match="February 1950 has no day 31"):
        read_date("31/2/1950")
    kept = written_date("  31/2/1950 ")
    assert kept == PartialDate(original_text="31/2/1950")
    assert kept.year is None


@pytest.mark.parametrize(
    ("text", "place"),
    [
        ("Kota Bharu, Kelantan", Place(town="Kota Bharu", state="Kelantan")),
        # As the spreadsheet export writes it.
        ("Kota Bharu, Kelantan, Malaysia", Place(town="Kota Bharu", state="Kelantan")),
        ("Kelantan", Place(state="Kelantan")),
        ("Georgetown, Penang", Place(town="Georgetown", state="Pulau Pinang")),
        ("Setapak, Kuala Lumpur", Place(town="Setapak", state="W.P. Kuala Lumpur")),
        ("Muar", Place(town="Muar")),
        ("Jakarta, Indonesia", Place(town="Jakarta", country="Indonesia")),
        (
            "Medan, Sumatera Utara, Indonesia",
            Place(town="Medan", state="Sumatera Utara", country="Indonesia"),
        ),
        ("Singapore", Place(country="Singapore")),
        (
            "Kg. Parit Empat, Mukim Lima, Johor",
            Place(town="Kg. Parit Empat, Mukim Lima", state="Johor"),
        ),
    ],
)
def test_places_read_town_state_and_country(text: str, place: Place) -> None:
    assert read_place(text) == place


@pytest.mark.parametrize(
    ("text", "place"),
    [
        # The review's #9: Gombak was taken for a country, and Pattani put in Malaysia.
        ("Taman Melati, Gombak", Place(town="Taman Melati, Gombak")),
        ("Pattani", Place(town="Pattani", country="Thailand")),
        # Each part by what the gazetteer has it as: a town, a state or a country.
        ("Hat Yai, Songkhla", Place(town="Hat Yai", state="Songkhla", country="Thailand")),
        ("Thailand", Place(country="Thailand")),
        ("Kuantan", Place(town="Kuantan")),  # a town in Malaysia stays in Malaysia
        ("Kampung Tiada Nama, Bukit Entah", Place(town="Kampung Tiada Nama, Bukit Entah")),
    ],
)
def test_places_are_read_against_the_gazetteer(text: str, place: Place) -> None:
    assert read_place(text) == place


@pytest.mark.parametrize(
    ("text", "place"),
    [
        # The review's #9, by the user's answer of 19 Nov 2026: Melaka the town
        # became the state alone. A state written alone is the state; for these four, whose
        # main town shares its name, that town too.
        ("Melaka", Place(town="Melaka", state="Melaka")),
        ("Melaka, Malaysia", Place(town="Melaka", state="Melaka")),
        ("Malacca", Place(town="Melaka", state="Melaka")),
        ("Kuala Lumpur", Place(town="Kuala Lumpur", state="W.P. Kuala Lumpur")),
        ("Putrajaya", Place(town="Putrajaya", state="W.P. Putrajaya")),
        ("Labuan", Place(town="Labuan", state="W.P. Labuan")),
        ("Johor", Place(state="Johor")),  # a state, though GeoNames has Johor Bahru so too
        ("Setapak, Kuala Lumpur", Place(town="Setapak", state="W.P. Kuala Lumpur")),
    ],
)
def test_a_state_written_alone_is_the_state_and_some_their_town_too(
    text: str, place: Place
) -> None:
    assert read_place(text) == place


def test_an_empty_place_is_none() -> None:
    assert read_place(" , ") is None
    assert read_place("Malaysia") is None


def test_text_keeps_the_forms_limits() -> None:
    assert read_text("  Tok   Ismail ", "nickname") == "Tok Ismail"
    assert read_text("Line one\nLine two", "notes", lines=True) == "Line one\nLine two"
    with pytest.raises(CellError, match="100 characters"):
        read_text("x" * 101, "nickname")


def test_people_are_listed_with_what_kind_of_link_in_brackets() -> None:
    assert read_mentions("Ismail bin Abu (father); Fatimah binti Daud (mother)") == [
        Mention("Ismail bin Abu", "father"),
        Mention("Fatimah binti Daud", "mother"),
    ]
    assert read_mentions("P1, P2 (adoptive)\nP3") == [
        Mention("P1"),
        Mention("P2", "adoptive"),
        Mention("P3"),
    ]
    assert read_mentions("  ;  ") == []


@pytest.mark.parametrize(
    ("label", "kind"),
    [
        (None, "biological"),
        ("father", "biological"),  # the export's own words
        ("Mother", "biological"),
        ("birth", "biological"),
        ("ayah", "biological"),
        ("adoptive", "adoptive"),
        ("adoptive parent", "adoptive"),
        ("guardian", "guardian"),
    ],
)
def test_a_parents_label_names_a_kind(label: str | None, kind: str) -> None:
    assert link_kind(label, KINDS, "parent") == kind


def test_a_childs_label_names_a_kind_from_the_child_side() -> None:
    assert link_kind("adopted child", KINDS, "child") == "adoptive"
    assert link_kind("son", KINDS, "child") == "biological"
    assert link_kind("ward", KINDS, "child") == "guardian"


def test_a_label_that_isnt_a_kind_is_left_out() -> None:
    with pytest.raises(CellError, match="isn't a kind of parent"):
        link_kind("step-father", KINDS, "parent")


def test_a_spouses_label_says_married_divorced_or_widowed() -> None:
    assert spouse_status(None) is SpouseStatus.MARRIED
    assert spouse_status("wife") is SpouseStatus.MARRIED
    assert spouse_status("former wife") is SpouseStatus.DIVORCED
    assert spouse_status("Bekas suami") is SpouseStatus.DIVORCED
    assert spouse_status("widowed") is SpouseStatus.WIDOWED
    with pytest.raises(CellError, match="former"):
        spouse_status("second")


@pytest.mark.parametrize(
    ("written", "where"),
    [
        ("3.139003, 101.686855", (3.139003, 101.686855)),  # Google Maps
        ("3.139003,101.686855", (3.139003, 101.686855)),
        ("  3.139003 ,  101.686855 ", (3.139003, 101.686855)),
        ("3.13900° N, 101.68686° E", (3.139, 101.68686)),  # Apple Maps
        ("33.8688° S, 151.2093° E", (-33.8688, 151.2093)),
        ("-37.8136, 144.9631", (-37.8136, 144.9631)),
        ("3°08'20.4\"N 101°41'12.7\"E", (3.139, 101.686861)),  # degrees, minutes, seconds
        (
            "3°08\N{PRIME}20.4\N{DOUBLE PRIME}N 101°41\N{PRIME}12.7\N{DOUBLE PRIME}E",
            (3.139, 101.686861),
        ),
    ],
)
def test_a_location_is_read_as_a_phones_map_gives_it(
    written: str, where: tuple[float, float]
) -> None:
    """Where they live: the latitude, then the longitude."""
    assert read_location(written) == where


@pytest.mark.parametrize("written", ["Kajang", "3.1", "95, 101", "3.1, 181", "N 3, E 101"])
def test_what_isnt_a_location_is_said(written: str) -> None:
    with pytest.raises(CellError):
        read_location(written)
