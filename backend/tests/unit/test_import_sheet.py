"""Reading a spreadsheet file however Excel saved it."""

import pytest

from ancestree.exchange.spreadsheet import guard
from ancestree.importing.sheet import MAX_ROWS, READ, SheetError, read_sheet

HEADER = "ID,Full name,Gender,Born,Photo\r\n"


def test_utf8_with_or_without_a_byte_order_mark() -> None:
    text = HEADER + "P1,Hassan bin Ismail,Male,14/3/1938,yes\r\n"
    for data in (text.encode("utf-8-sig"), text.encode("utf-8")):
        sheet = read_sheet(data)
        [row] = sheet.rows
        assert row["Full name"] == "Hassan bin Ismail"
        assert row["Born"] == "14/3/1938"


def test_excels_windows_encoding_and_utf16() -> None:
    text = HEADER + "P1,Amélie binti Ahmad,Female,,\r\n"
    for data in (text.encode("cp1252"), text.encode("utf-16")):
        assert read_sheet(data).rows[0]["Full name"] == "Amélie binti Ahmad"


@pytest.mark.parametrize(
    "start",
    [b"PK\x03\x04\x14\x00\x06\x00", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"],
    ids=["xlsx", "xls"],
)
def test_a_workbook_is_called_that_with_how_to_save_it(start: bytes) -> None:
    how = r"a workbook, not a CSV file.*CSV UTF-8.*Google Sheets.*Numbers"
    with pytest.raises(SheetError, match=how):
        read_sheet(start + bytes(range(256)) * 8)


def test_semicolons_and_tabs_as_well_as_commas() -> None:
    for separator in (";", "\t"):
        text = f"Full name{separator}Parents\r\nAli bin Rosli{separator}Rosli bin Hamid, Aminah\r\n"
        [row] = read_sheet(text.encode()).rows
        assert row["Parents"] == "Rosli bin Hamid, Aminah"


def test_rows_are_numbered_as_excel_shows_them() -> None:
    text = (
        HEADER
        + "P1,Hassan bin Ismail,Male,,\r\n"
        + ",,,,\r\n"  # an empty row is passed over, but still counts
        + '"P2","Nor binti\r\nHassan",Female,,\r\n'  # a line break inside a cell
        + "P3,Aminah binti Hassan,Female,,\r\n"
    )
    rows = read_sheet(text.encode()).rows
    assert [(row.number, row["ID"]) for row in rows] == [(2, "P1"), (4, "P2"), (5, "P3")]


def test_column_names_are_matched_loosely_and_the_rest_listed() -> None:
    text = "  full   NAME ,Age,Photo,Story (words),Notes\r\nZul,45,yes,120,Hi\r\n"
    sheet = read_sheet(text.encode())
    [row] = sheet.rows
    assert row["Full name"] == "Zul"
    assert row["Notes"] == "Hi"
    assert row["Gender"] == ""  # a column the file doesn't have
    assert sheet.not_read == ["Age"]  # the export's own extra columns aren't listed


def test_of_two_columns_of_one_name_the_first_is_read_and_the_other_said() -> None:
    sheet = read_sheet(b"Full name,Born,born\r\nZul,1980,1890\r\n")
    assert [row["Born"] for row in sheet.rows] == ["1980"]
    assert sheet.not_read == ["born"]


def test_more_rows_than_one_import_takes_are_refused() -> None:
    rows = "Zul\r\n" * MAX_ROWS
    assert len(read_sheet(f"Full name\r\n{rows}".encode()).rows) == MAX_ROWS
    with pytest.raises(SheetError, match="more than 20,000 rows"):
        read_sheet(f"Full name\r\n{rows}Zul\r\n".encode())


def test_a_file_without_a_full_name_column_is_refused() -> None:
    with pytest.raises(SheetError, match="Full name"):
        read_sheet(b"Name,Born\r\nZul,1980\r\n")
    with pytest.raises(SheetError, match="empty"):
        read_sheet(b"   \r\n")


def test_a_cell_guarded_against_formulas_reads_as_written() -> None:
    assert guard("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert guard("- a note") == "'- a note"
    assert guard("Hassan") == "Hassan"
    text = f"Full name,Notes\r\nZul,{guard('=1+1')}\r\n"
    assert read_sheet(text.encode()).rows[0]["Notes"] == "=1+1"


def test_the_import_reads_the_exports_columns_but_three() -> None:
    assert "Photo" not in READ
    assert "Story (words)" not in READ
    assert "Sources" not in READ
    assert READ[:2] == ("ID", "Full name")


@pytest.mark.parametrize(
    "data",
    [
        b"\xff\xfeF\x00u",  # UTF-16, cut short in the middle of a letter
        b"\xfe\xff\xd8\x00\xd8\x00",  # and with half a character where a whole one belongs
        ("Full name,Notes\r\nHassan bin Ismail," + "x" * 200_000).encode(),
    ],
    ids=["cut short", "half a character", "a cell longer than any"],
)
def test_a_file_that_cant_be_taken_apart_is_refused_with_a_sentence(data: bytes) -> None:
    with pytest.raises(SheetError, match="can't be read"):
        read_sheet(data)


def test_excel_on_a_macs_own_encoding() -> None:
    """Its "CSV (Macintosh)" ends lines with a carriage return alone, and has its own letters."""
    text = "Full name,Notes\rAmélie binti Ahmad,Zoë at the café\r"
    [row] = read_sheet(text.encode("mac_roman")).rows
    assert (row["Full name"], row["Notes"]) == ("Amélie binti Ahmad", "Zoë at the café")


def test_a_line_a_spreadsheet_program_puts_before_the_column_names() -> None:
    """Numbers writes the table's name there, and Excel's own "sep=" says what separates."""
    rows = "Full name;Born\r\nAli bin Rosli;1950\r\n"
    for first in ("Table 1\r\n", "sep=;\r\n"):
        [row] = read_sheet((first + rows).encode()).rows
        assert (row.number, row["Full name"], row["Born"]) == (3, "Ali bin Rosli", "1950")
