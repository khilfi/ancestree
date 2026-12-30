"""Spreadsheets as people fill them in, and as their programs save them:
what's written where there's nothing to say, what a program lost on the way, lists as they're
typed, and what an import can't do, said rather than passed over."""

import csv
import io
import time
import unicodedata
from collections.abc import Mapping, Sequence

import pytest

from ancestree.domain.relationship import SpouseStatus
from ancestree.exchange.spreadsheet import ENCODING, write_people_csv
from ancestree.importing.matching import SheetPlan, Tree, plan_sheet
from ancestree.importing.sheet import read_sheet
from tests.unit.export_family import KINDS, sample_family
from tests.unit.test_import_matching import edited, planned, tree_of

EMPTY = Tree([], [], KINDS)


def saved(rows: Sequence[Mapping[str, str]], encoding: str = ENCODING) -> bytes:
    """The rows as a spreadsheet program saves them; what the encoding can't hold is a "?"."""
    columns = list(dict.fromkeys(["Full name", *(column for row in rows for column in row)]))
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, columns, restval="")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode(encoding, "replace")


def by_hand(*rows: Mapping[str, str], encoding: str = ENCODING) -> SheetPlan:
    return plan_sheet(read_sheet(saved(rows, encoding)), EMPTY, {})


def people(plan: SheetPlan) -> list[str]:
    return [person.data.full_name for person in plan.people]


def links(plan: SheetPlan) -> set[tuple[str, str, str]]:
    name = {person.key: person.data.full_name for person in plan.people}
    return {(link.type, name[link.a[1]], name[link.b[1]]) for link in plan.links}


# --- Where there's nothing to say ---


@pytest.mark.parametrize("died", ["-", "--", "N/A", "tiada", "masih hidup", "Alive"])
def test_a_dash_or_alive_under_died_is_no_death(died: str) -> None:
    plan = by_hand({"Full name": "Aida binti Contoh", "Born": "1990", "Died": died})
    assert plan.people[0].data.death_date is None
    assert plan.people[0].data.living in (None, True)
    assert plan.left_out == []


def test_a_name_nobody_can_see_is_no_name() -> None:
    plan = by_hand({"Full name": "Aida binti Contoh", "Parents": "\u200b"}, {"Full name": "\u200b"})
    assert people(plan) == ["Aida binti Contoh"]
    assert [item.why for item in plan.left_out] == ["No full name, so the row is skipped."]


@pytest.mark.parametrize("died", ["?", "tidak diketahui", "masa perang"])
def test_a_death_with_no_date_that_can_be_read_says_they_count_as_dead(died: str) -> None:
    plan = by_hand({"Full name": "Tok Awang", "Died": died})
    death = plan.people[0].data.death_date
    assert death is not None
    assert death.original_text == died
    assert "They count as having died." in plan.left_out[0].why


@pytest.mark.parametrize(
    ("written", "living"),
    [("masih hidup", True), ("Alive", True), ("Arwah", False), ("meninggal dunia", False)],
)
def test_living_is_read_as_people_say_it(written: str, living: bool) -> None:
    plan = by_hand({"Full name": "Aida binti Contoh", "Living": written})
    assert plan.people[0].data.living is living
    assert plan.left_out == []


def test_a_word_for_no_one_is_no_new_person() -> None:
    plan = by_hand(
        {"Full name": "Budi", "Parents": "-", "Spouses": "belum kahwin", "Children": "tiada"},
        {"Full name": "Dara", "Parents": "Tidak diketahui; ?", "Spouses": "N/A", "Nickname": "-"},
    )
    assert people(plan) == ["Budi", "Dara"]
    assert (plan.links, plan.questions, plan.left_out) == ([], [], [])
    assert plan.people[1].data.nickname is None


def test_what_an_export_has_is_as_it_was_in_the_tree() -> None:
    family, ids = sample_family()
    hassan = family.members[ids["Hassan"]]
    dashed = hassan.person.model_copy(update={"nickname": "-"})
    family.members[ids["Hassan"]] = type(hassan)(dashed, hassan.added)
    data = write_people_csv(family).encode(ENCODING)
    assert planned(family, data).changes == []  # and a dash isn't a nickname taken away


# --- What a program lost as it saved the file ---


def test_letters_excels_plain_csv_cant_hold_are_said_to_be_lost() -> None:
    plan = by_hand(
        {"Full name": "Hassan bin Contoh", "Name in Jawi": "حسن بن چونتوه", "Parents": "陳大文"},
        {"Full name": "陳美玲", "Born": "1951"},
        encoding="cp1252",
    )
    assert people(plan) == ["Hassan bin Contoh"]
    assert plan.people[0].data.name_jawi is None
    assert [(item.row, item.column) for item in plan.left_out] == [
        (2, "Name in Jawi"),
        (2, "Parents"),
        (3, "Full name"),
    ]
    assert all("CSV UTF-8" in item.why for item in plan.left_out)


def test_question_marks_never_take_the_place_of_a_jawi_name() -> None:
    family, _ = sample_family()
    export = write_people_csv(family).encode("cp1252", "replace")
    plan = planned(family, export)
    assert plan.changes == []
    assert [(item.column, item.why.rsplit(". ", 1)[-1]) for item in plan.left_out] == [
        ("Name in Jawi", "Hassan bin Ismail's stays as it is.")
    ]


@pytest.mark.parametrize("error", ["########", "#REF!", "#N/A", "#NAME?"])
def test_a_formulas_error_is_not_a_date_or_a_person(error: str) -> None:
    plan = by_hand({"Full name": "Aida", "Born": error, "Died": error, "Parents": error})
    assert people(plan) == ["Aida"]
    data = plan.people[0].data
    assert (data.birth_date, data.death_date) == (None, None)
    assert [item.column for item in plan.left_out] == ["Born", "Died", "Parents"]


# --- Lists as they're typed ---


def test_a_numbered_list_of_children_is_those_children() -> None:
    children = "1. Ali bin Hassan\n2) Siti binti Hassan\n- Mina\n• Joyah"
    plan = by_hand(
        {"Full name": "Hassan", "Children": children},
        *({"Full name": name} for name in ("Ali bin Hassan", "Siti binti Hassan", "Mina", "Joyah")),
    )
    assert people(plan) == ["Hassan", "Ali bin Hassan", "Siti binti Hassan", "Mina", "Joyah"]
    assert len(plan.links) == 4


def test_a_name_with_a_comma_or_brackets_in_it_stays_whole() -> None:
    plan = by_hand(
        {"Full name": "Tan, Ah Kow"},
        {"Full name": "Karim (Tok Kerim)", "Parents": "Omar"},
        {"Full name": "Tan Mei", "Parents": "Tan, Ah Kow (father); Karim (Tok Kerim) (adoptive)"},
        {"Full name": "Omar", "Children": "Karim (Tok Kerim), Tan Bee"},
    )
    assert people(plan) == ["Tan, Ah Kow", "Karim (Tok Kerim)", "Tan Mei", "Omar", "Tan Bee"]
    assert {link.kind for link in plan.links if link.row == 4} == {"biological", "adoptive"}


@pytest.mark.parametrize(
    "written",
    [
        "Arwah Ali bin Hassan",
        "Allahyarham Haji Ali bin Hassan",
        "Tn. Hj. Ali b. Hassan",
        "Ali bin Haji Hassan",
        "Ali @ Leman bin Hassan",
        "Ali bin Hassan @ Leman",
    ],
)
def test_a_title_or_another_name_makes_no_one_someone_else(written: str) -> None:
    plan = by_hand(
        {"Full name": "Ali bin Hassan", "Children": "Budi"},
        {"Full name": "Budi", "Parents": written},
    )
    assert people(plan) == ["Ali bin Hassan", "Budi"]
    assert len(plan.links) == 1


def test_the_one_whose_name_is_written_just_so_is_meant() -> None:
    plan = by_hand(
        {"Full name": "Haji Ali bin Hassan"},
        {"Full name": "Ali bin Hassan"},
        {"Full name": "Budi", "Parents": "Ali bin Hassan"},
        {"Full name": "Dara", "Parents": "Haji Ali bin Hassan"},
    )
    assert plan.questions == []
    assert links(plan) == {
        ("parent", "Ali bin Hassan", "Budi"),
        ("parent", "Haji Ali bin Hassan", "Dara"),
    }


def test_a_name_much_like_one_here_is_asked_about_once() -> None:
    rows = [
        {"Full name": "Muhammad Ali bin Hassan"},
        {"Full name": "Budi", "Parents": "Mohd Ali bin Hasan"},
        {"Full name": "Dara", "Parents": "Mohd. Ali bin Hasan"},
    ]
    plan = by_hand(*rows)
    (question,) = plan.questions
    assert "Written much like Muhammad Ali bin Hassan" in question.text
    assert (question.answer, len(plan.people)) == ("new", 4)  # as before it was asked
    sheet = read_sheet(saved(rows))
    same = plan_sheet(sheet, EMPTY, {question.id: "row:2"})
    assert links(same) == {
        ("parent", "Muhammad Ali bin Hassan", "Budi"),
        ("parent", "Muhammad Ali bin Hassan", "Dara"),
    }
    out = plan_sheet(sheet, EMPTY, {question.id: "out"})
    assert (out.links, len(out.chosen_out)) == ([], 2)


def test_arwah_before_a_name_says_they_died() -> None:
    plan = by_hand(
        {"Full name": "Arwah Hassan bin Contoh"},
        {"Full name": "Arwah Minah", "Living": "yes"},
        {"Full name": "Arwah", "Parents": "Allahyarham Tok Awang"},
    )
    assert [person.data.living for person in plan.people] == [False, True, None, False]


def test_chinese_commas_separate_people_too() -> None:
    plan = by_hand(
        {"Full name": "陳美玲", "Parents": "陳大文、林秀英", "Children": "李一，李二；李三"}  # noqa: RUF001
    )
    assert people(plan) == ["陳美玲", "陳大文", "林秀英", "李一", "李二", "李三"]


def test_a_word_in_brackets_about_the_person_isnt_one_about_the_link() -> None:
    plan = by_hand(
        {
            "Full name": "Hassan",
            "Children": "Ali (1975); Abu (arwah); Siti (P)",
            "Spouses": "Minah (isteri kedua); Joyah (bekas isteri)",
        }
    )
    assert plan.left_out == []
    assert links(plan) == {
        ("parent", "Hassan", "Ali"),
        ("parent", "Hassan", "Abu"),
        ("parent", "Hassan", "Siti"),
        ("spouse", "Hassan", "Minah"),
        ("spouse", "Hassan", "Joyah"),
    }
    assert [link.status for link in plan.links[:2]] == [SpouseStatus.MARRIED, SpouseStatus.DIVORCED]


def test_marks_that_cant_be_seen_make_no_one_someone_else() -> None:
    plan = by_hand(
        {"Full name": "Hassan\u00a0bin Contoh"},
        {"Full name": "Ali", "Parents": "\u200eHassan bin Contoh\u200f"},
        {"Full name": unicodedata.normalize("NFD", "Renée"), "Children": "Ali"},
        {"Full name": "Abu", "Parents": "Renée"},
    )
    assert len(plan.people) == 4
    assert len(plan.links) == 3


# --- Said, and not passed over ---


def test_a_link_the_file_has_another_way_is_said_to_stay() -> None:
    family, _ = sample_family()
    data = edited(
        family,
        {
            ("Hassan bin Ismail", "Spouses"): "Mariam binti Salleh (former wife)",
            ("Mariam binti Salleh", "Spouses"): "Hassan bin Ismail (former husband)",
            ("Yusof bin Hassan", "Parents"): "Hassan bin Ismail (adoptive parent)",
        },
    )
    plan = planned(family, data)
    assert plan.changes == []
    assert [(item.column, item.written) for item in plan.left_out] == [
        ("Spouses", "Mariam binti Salleh (former wife)"),
        ("Parents", "Hassan bin Ismail (adoptive parent)"),
    ]
    assert all("an import doesn't change a link" in item.why for item in plan.left_out)


def test_a_couple_said_to_be_married_and_divorced_is_for_a_second_look() -> None:
    plan = by_hand(
        {"Full name": "Mat", "Spouses": "Ros (bekas isteri)"},
        {"Full name": "Ros", "Spouses": "Mat (suami)"},
    )
    assert plan.links[0].status is SpouseStatus.DIVORCED
    assert "don't agree on whether Ros and Mat are still married" in plan.second_look[0].message


def test_a_row_copied_with_its_id_says_who_isnt_brought_in() -> None:
    family, ids = sample_family()
    data = edited(family, more=({"ID": ids["Yusof"], "Full name": "Zul bin Hassan"},))
    plan = planned(family, data)
    assert "If Zul bin Hassan is someone else, empty the ID" in plan.second_look[0].message


def test_a_date_with_its_month_first_has_the_others_looked_at() -> None:
    plan = by_hand(
        {"Full name": "Ali", "Born": "3/15/1950"},
        {"Full name": "Abu", "Born": "3/12/1950"},
        {"Full name": "Siti", "Born": "5/5/1950", "Died": "25/1/2010"},
    )
    (look,) = plan.second_look
    assert (look.row, "is 3 December 1950" in look.message) == (2, True)
    assert look.message.endswith("look at row 3.")


def test_a_date_excel_turned_round_writing_the_year_first_waits_for_a_tick() -> None:
    """An export opened where Excel writes the year first, as in Canada or Sweden: it takes the
    export's 12/3/1938 for 3 December, and saves 1938-12-03. Every such date came in, ticked."""
    family, _ = sample_family()  # Hassan's is 12/3/1938

    def born(written: str) -> list[tuple[str | None, bool, str | None]]:
        changes = planned(family, edited(family, {("Hassan bin Ismail", "Born"): written})).changes
        return [(change.after, change.ticked, change.detail) for change in changes]

    [(after, ticked, detail)] = born("1938-12-03")
    assert (after, ticked) == ("3/12/1938", False)
    assert "turned its day and month round" in (detail or "")
    assert born("1938-03-12") == []  # the same day, whichever way it's written
    assert born("1938-04-12") == [("12/4/1938", True, None)]  # another day: put right
    assert born("3/12/1938") == [("3/12/1938", True, None)]  # by hand, the day first as here


def test_rows_of_one_name_and_year_are_for_a_second_look() -> None:
    """Deleting one, as it said before, would have lost the links its row gave."""
    siti = {"Full name": "Siti binti Ali", "Born": "1950"}
    (look,) = by_hand(siti, siti).second_look
    assert look.message == (
        "Rows 2 and 3 are both Siti binti Ali, born 1950: they're added as different people. If "
        "they're one person, use Same person as… on one of them after the import."
    )
    (look,) = by_hand(siti, siti, siti).second_look
    assert look.message.startswith("Rows 2, 3 and 4 are all Siti binti Ali, born 1950:")


def test_a_year_of_the_islamic_calendar_is_for_a_second_look() -> None:
    plan = by_hand(
        {"Full name": "Tok Awang", "Born": "1345"}, {"Full name": "Puyang", "Born": "1650"}
    )
    (look,) = plan.second_look
    assert (look.row, look.message.rsplit(" ", 1)[-1]) == (2, "1927.")


@pytest.mark.parametrize("shown", ["12/03/38", "3/12/38", "12.3.38"])
def test_a_day_as_libreoffice_shows_it_is_no_change(shown: str) -> None:
    family, _ = sample_family()
    plan = planned(family, edited(family, {("Hassan bin Ismail", "Born"): shown}))
    assert (plan.changes, plan.left_out) == ([], [])
    for other in ("13/03/38", "12/03/39"):  # another day, or the same one a year later
        plan = planned(family, edited(family, {("Hassan bin Ismail", "Born"): other}))
        assert [(change.after, change.ticked) for change in plan.changes] == [(other, False)]


def test_a_month_as_excel_shows_it_is_no_change() -> None:
    family, _ = sample_family()
    as_excel = {
        ("Mariam binti Salleh", "Born"): "Mar-40",
        ("Hassan bin Ismail", "Born"): "12-Mar-38",
    }
    plan = planned(family, edited(family, as_excel))
    assert (plan.changes, plan.left_out) == ([], [])
    other = planned(family, edited(family, {("Mariam binti Salleh", "Born"): "Apr-40"}))
    assert [(change.after, change.ticked) for change in other.changes] == [("Apr-40", False)]


def test_those_linked_to_no_one_are_said_as_a_merged_cell_leaves_them() -> None:
    plan = by_hand(
        {"Full name": "Hassan"},
        {"Full name": "Ali", "Parents": "Hassan"},
        {"Full name": "Abu"},
        {"Full name": "Siti"},
    )
    (look,) = plan.second_look
    assert look.message.startswith("2 people (rows 4 and 5) will be linked to no one.")
    # A list of names alone, with no links at all, has nothing to be said of it.
    assert by_hand({"Full name": "Ali"}, {"Full name": "Abu"}).second_look == []


def test_three_thousand_rows_are_planned_in_moments() -> None:
    rows = [
        {"Full name": f"Orang{i} bin Contoh{i}", "Spouses": f"Isteri{i} binti Lain{i}"}
        for i in range(3000)
    ]
    sheet = read_sheet(saved(rows))
    started = time.perf_counter()
    plan = plan_sheet(sheet, EMPTY, {})
    took = time.perf_counter() - started
    assert len(plan.people) == 6000
    assert took < 8  # 1 s on a quiet computer; looking through everyone for each name took 30


def test_a_family_as_the_tree_has_it_changes_nothing() -> None:
    family, _ = sample_family()
    plan = plan_sheet(read_sheet(write_people_csv(family).encode(ENCODING)), tree_of(family), {})
    assert (plan.changes, plan.left_out, plan.second_look) == ([], [], [])
