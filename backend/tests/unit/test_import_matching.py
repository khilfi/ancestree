"""Who is who in an imported spreadsheet, and what it changes."""

import csv
import io
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Literal
from uuid import uuid4

from ancestree.domain.person import DateQualifier, Gender, PartialDate, Person, Place
from ancestree.domain.relationship import SpouseStatus
from ancestree.exchange.family import FamilyData
from ancestree.exchange.spreadsheet import ENCODING, write_people_csv
from ancestree.importing.matching import (
    PlannedLink,
    SheetPlan,
    Tree,
    dates_agree,
    name_key,
    plan_sheet,
    skeleton,
)
from ancestree.importing.sheet import read_sheet
from ancestree.repo.mapping import person_to_props
from tests.unit.export_family import KINDS, sample_family

HEADER = "ID,Full name,Gender,Born,Parents,Spouses,Children,Nickname"


def tree_of(family: FamilyData, since: Mapping[str, Mapping[str, object]] | None = None) -> Tree:
    """The family as the tree an import meets; `since`: details changed in the tree since the
    file was exported, by person id."""
    since = since or {}
    people = [
        person_to_props(member.person.model_copy(update=since.get(member.id, {})))
        for member in family.members.values()
    ]
    links = [
        {"type": "parent", "source": r.parent, "target": r.child, "kind": r.kind}
        for r in family.parents
    ]
    links += [
        {"type": "spouse", "source": s.a, "target": s.b, "status": s.status.value}
        for s in family.spouses
    ]
    return Tree(people, links, KINDS)


def edited(
    family: FamilyData,
    cells: Mapping[tuple[str, str], str] | None = None,
    *,
    without: tuple[str, ...] = (),
    more: tuple[Mapping[str, str], ...] = (),
) -> bytes:
    """The family's spreadsheet export, edited as in Excel: cells by (full name, column),
    columns taken out, and rows added at the end."""
    rows = list(csv.DictReader(io.StringIO(write_people_csv(family))))
    for (name, column), text in (cells or {}).items():
        next(row for row in rows if row["Full name"] == name)[column] = text
    columns = [column for column in rows[0] if column not in without]
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, columns, extrasaction="ignore")
    writer.writeheader()
    writer.writerows([*rows, *more])
    return buffer.getvalue().encode(ENCODING)


def planned(
    family: FamilyData, data: bytes, since: Mapping[str, Mapping[str, object]] | None = None
) -> SheetPlan:
    return plan_sheet(read_sheet(data), tree_of(family, since), {})


def sample_tree() -> tuple[Tree, dict[str, str]]:
    """The export tests' family as the tree an import meets; everyone's id by first name.
    Its ids are new each time, so build it once per test."""
    family, ids = sample_family()
    return tree_of(family), ids


EMPTY = Tree([], [], KINDS)


def plan(*rows: str, tree: Tree = EMPTY, answers: Mapping[str, str] | None = None) -> SheetPlan:
    text = "\r\n".join([HEADER, *rows]) + "\r\n"
    return plan_sheet(read_sheet(text.encode()), tree, answers or {})


def ends(link: PlannedLink) -> tuple[str, str, str]:
    return link.type, link.a[1], link.b[1]


def test_names_compare_without_titles_or_the_spelling_of_bin() -> None:
    assert name_key("Haji  Hassan b. Ismail") == "hassan bin ismail"
    assert name_key("Aminah bte Hassan") == "aminah binti hassan"
    assert skeleton(name_key("Hassan bin Ismail")) == skeleton(name_key("Hasan bin Ismael"))
    assert skeleton(name_key("Ali")) == "al"  # too short to go by


def test_birth_dates_agree_unless_they_cant_be_the_same() -> None:
    assert dates_agree(
        PartialDate(year=1950, qualifier=DateQualifier.ABOUT), PartialDate(year=1953)
    )
    assert not dates_agree(PartialDate(year=1950), PartialDate(year=1960))
    assert dates_agree(None, PartialDate(year=1960))
    assert dates_agree(
        PartialDate(year=1940, qualifier=DateQualifier.BEFORE), PartialDate(year=1935)
    )


def test_new_people_are_linked_among_themselves() -> None:
    result = plan(
        "P1,Ahmad bin Ali,Male,1950,,Zainab binti Omar,,",
        "P2,Zainab binti Omar,Female,1952,,,,",
        "P3,Hafiz bin Ahmad,Male,1975,P1; P2,,,",
    )
    assert [person.key for person in result.people] == ["row:2", "row:3", "row:4"]
    assert sorted(ends(link) for link in result.links) == [
        ("parent", "row:2", "row:4"),
        ("parent", "row:3", "row:4"),
        ("spouse", "row:2", "row:3"),
    ]
    assert result.questions == []
    assert result.left_out == []


def test_a_name_that_matches_nobody_becomes_someone_new() -> None:
    result = plan(
        "P1,Hafiz bin Ahmad,Male,1975,Ahmad bin Ali,,,",
        "P2,Salmah binti Ahmad,Female,1977,Ahmad Bin Ali,,,",
    )
    named = [person for person in result.people if person.row is None]
    assert [(p.data.full_name, p.named_in) for p in named] == [("Ahmad bin Ali", [2, 3])]
    assert {ends(link) for link in result.links} == {
        ("parent", "named:ahmad bin ali", "row:2"),
        ("parent", "named:ahmad bin ali", "row:3"),
    }


def test_names_in_the_tree_are_found_and_linked() -> None:
    tree, ids = sample_tree()
    result = plan(",Danial bin Yusof,Male,1990,Yusof bin Hassan,,,", tree=tree)
    assert [ends(link) for link in result.links] == [("parent", ids["Yusof"], "row:2")]


def test_an_id_from_the_tree_is_that_person() -> None:
    tree, ids = sample_tree()
    hassan = ids["Hassan"]
    result = plan(
        # Hassan's own row: the parents it lists are there already, as is his nickname. The
        # file has no Version, so it doesn't say which of the rest it changed.
        f"{hassan},Hassan bin Ismail,x,1939,Ismail bin Abu (father),,P9,Acan",
        "P9,Adam bin Hassan,Male,1975,,,,",
        tree=tree,
    )
    assert result.matched == {2: hassan}
    assert [person.key for person in result.people] == ["row:3"]
    assert [ends(link) for link in result.links] == [("parent", hassan, "row:3")]
    [gender] = result.left_out
    assert (gender.row, gender.column, gender.written) == (2, "Gender", "x")
    assert gender.why.endswith("Hassan bin Ismail's stays as it is.")
    [born, adam, link] = result.changes
    assert (born.id, born.before, born.after) == (f"set:{hassan}:birth_date", "12/3/1938", "1939")
    assert (born.unsure, born.ticked) == (True, False)  # without a Version: only by your tick
    assert (adam.id, adam.kind, adam.detail, adam.ticked) == (
        "add:row:3",
        "add_person",
        "b. 1975",
        True,
    )
    assert (link.kind, link.name, link.detail) == (
        "add_link",
        "Hassan bin Ismail",
        "father of Adam bin Hassan",
    )
    assert link.needs == ["add:row:3"]
    assert result.differences == []


def test_a_look_alike_in_the_tree_is_asked_about() -> None:
    tree, ids = sample_tree()
    hassan = ids["Hassan"]

    spelled = plan(",Hasan bin Ismail,Male,1938,,,,", tree=tree)
    [question] = spelled.questions
    assert question.id == "same:2"
    assert question.kind == "same_person"
    assert question.answer == "new"  # the names differ: someone new unless you say
    assert [o.id for o in question.options] == [f"person:{hassan}", "new"]
    assert question.options[0].detail == "b. 1938 · child of Ismail & Fatimah"
    assert [person.key for person in spelled.people] == ["row:2"]

    answered = plan(
        ",Hasan bin Ismail,Male,1938,,,,", tree=tree, answers={"same:2": f"person:{hassan}"}
    )
    assert answered.matched == {2: hassan}
    assert answered.people == []


def test_the_same_person_is_the_default_only_for_the_same_name_and_year() -> None:
    tree, ids = sample_tree()
    same = plan(",Haji Hassan b. Ismail,Male,1938,,,,", tree=tree)
    assert same.questions[0].answer == f"person:{ids['Hassan']}"
    assert same.people == []

    no_year = plan(",Hassan bin Ismail,,,,,,", tree=tree)
    assert no_year.questions[0].answer == "new"

    other_year = plan(",Hassan bin Ismail,,1970,,,,", tree=tree)  # can't be him
    assert other_year.questions == []


def namesakes(*born: int | None) -> tuple[Tree, list[str]]:
    """Men called Karim bin Ali in the tree, born in these years, or with no birth recorded."""
    people = [
        Person(
            id=uuid4(),
            full_name="Karim bin Ali",
            gender=Gender.MALE,
            birth_date=PartialDate(year=year) if year else None,
        )
        for year in born
    ]
    return Tree([person_to_props(p) for p in people], [], KINDS), [str(p.id) for p in people]


def test_which_of_two_namesakes_a_row_is_is_never_decided_for_you() -> None:
    """Cousins of one name, born in one year: taken for the first, one's details would be put
    on the other. Nor is a name alone enough, with no birth on either side."""
    tree, ids = namesakes(1940, 1940)
    asked = plan(",Karim bin Ali,Male,1940,,,,", tree=tree)
    [question] = asked.questions
    assert [o.id for o in question.options] == [*(f"person:{pid}" for pid in ids), "new"]
    assert question.answer == "new"
    assert (asked.matched, [p.key for p in asked.people]) == ({}, ["row:2"])

    undated, _ = namesakes(None)
    assert plan(",Karim bin Ali,Male,,,,,", tree=undated).questions[0].answer == "new"


def test_an_answer_that_isnt_offered_counts_for_nothing() -> None:
    """Answers are given to the file as it was previewed: the tree changed since, or another
    file chosen, one may name someone who isn't among those it could be."""
    tree, ids = sample_tree()
    row = ",Hasan bin Ismail,Male,1938,,,,"
    for answer in (f"person:{ids['Siti']}", "person:nobody", "out"):
        result = plan(row, tree=tree, answers={"same:2": answer})
        assert (result.questions[0].answer, result.matched) == ("new", {}), answer


def test_a_name_two_people_in_the_tree_share_is_a_question() -> None:
    tree, ids = namesakes(1940, 1960)
    row = ",Faizal bin Karim,Male,1985,Karim bin Ali,,,"
    asked = plan(row, tree=tree)
    [question] = asked.questions
    assert [o.id for o in question.options] == [*(f"person:{pid}" for pid in ids), "new", "out"]
    assert (question.answer, asked.links) == ("out", [])  # nobody's father by a guess
    assert [p.data.full_name for p in asked.people] == ["Faizal bin Karim"]

    answered = plan(row, tree=tree, answers={question.id: f"person:{ids[1]}"})
    assert [ends(link) for link in answered.links] == [("parent", ids[1], "row:2")]


def test_a_name_in_the_file_is_the_one_in_the_file() -> None:
    """Someone new with the name of someone in the tree: his children in the file are his."""
    tree, _ = namesakes(1900)
    result = plan(
        ",Karim bin Ali,Male,1960,,,,",
        ",Faizal bin Karim,Male,1985,Karim bin Ali,,,",
        tree=tree,
    )
    assert result.questions == []
    assert [ends(link) for link in result.links] == [("parent", "row:2", "row:3")]


def test_an_unknown_parent_in_the_tree_is_nobody_a_file_names() -> None:
    """They stand for someone nobody knows: a child given one by that name would become a brother
    of whoever's they are."""
    tree, _ = namesakes(1940)
    unknown = {**next(iter(tree.props.values())), "full_name": "Unknown parent"}
    held = Tree([{**unknown, "placeholder": True}], [], KINDS)

    result = plan(",Zul,Male,1970,Unknown parent,,,", tree=held)

    assert [ends(link) for link in result.links] == [("parent", "named:unknown parent", "row:2")]


def test_an_id_of_no_one_here_is_said_and_adds_someone_new() -> None:
    """Another family's file, or someone removed since: said, as its row comes in all the same."""
    result = plan(f"{uuid4()},Karim bin Ali,Male,1940,,,,")
    assert [person.data.full_name for person in result.people] == ["Karim bin Ali"]
    [look] = result.second_look
    assert "isn't anyone in the tree now" in look.message


def test_a_name_several_rows_share_is_a_question() -> None:
    rows = (
        "P1,Karim bin Ali,Male,1940,,,,",
        "P2,Karim bin Ali,Male,1960,,,,",
        "P3,Faizal bin Karim,Male,1985,Karim bin Ali,,,",
    )
    asked = plan(*rows)
    question = next(q for q in asked.questions if q.id == "who:4:Parents:0")
    assert [o.id for o in question.options] == ["row:2", "row:3", "out"]
    assert question.answer == "out"
    assert asked.links == []
    assert [item.written for item in asked.chosen_out] == ["Karim bin Ali"]

    answered = plan(*rows, answers={"who:4:Parents:0": "row:3"})
    assert [ends(link) for link in answered.links] == [("parent", "row:3", "row:4")]


def test_only_part_of_a_name_is_a_question() -> None:
    tree, ids = sample_tree()
    asked = plan(",Adam bin Hassan,Male,1975,Hassan,,,", tree=tree)
    [question] = asked.questions
    assert question.text == "Only part of a name: did you mean Hassan bin Ismail?"
    assert [o.id for o in question.options] == [f"person:{ids['Hassan']}", "new", "out"]
    assert asked.links == []

    new = plan(",Adam bin Hassan,Male,1975,Hassan,,,", tree=tree, answers={question.id: "new"})
    assert [p.data.full_name for p in new.people] == ["Adam bin Hassan", "Hassan"]


def test_what_cant_be_read_is_left_out_and_the_rest_comes_in() -> None:
    result = plan(
        "P1,Hafiz bin Ahmad,x,31/2/1950,Ahmad bin Ali (step-father); Zainab binti Omar,,,",
        ",,Male,1950,,,,",
    )
    assert [(i.row, i.column, i.written) for i in result.left_out] == [
        (2, "Gender", "x"),
        (2, "Born", "31/2/1950"),
        (2, "Parents", "Ahmad bin Ali (step-father)"),
        (3, "Full name", ""),
    ]
    hafiz = result.people[0].data
    assert hafiz.birth_date == PartialDate(original_text="31/2/1950")  # for What's missing
    assert result.people[0].view().born is None  # the preview doesn't pass it off as a date
    assert [p.data.full_name for p in result.people] == ["Hafiz bin Ahmad", "Zainab binti Omar"]


def test_a_link_given_twice_is_made_once_and_a_kind_in_brackets_wins() -> None:
    result = plan(
        "P1,Ahmad bin Ali,Male,1950,,,P2 (adopted child),",
        "P2,Hafiz bin Ahmad,Male,1975,P1,,,",
    )
    [link] = result.links
    assert (link.a[1], link.b[1], link.kind) == ("row:2", "row:3", "adoptive")


def test_a_divorce_one_of_a_couples_rows_says_wins() -> None:
    """Hers says "(former)", his only names her: they come in divorced, whichever is first."""
    his = "P1,Ahmad bin Ali,Male,1950,,P2,,"
    hers = "P2,Zainab binti Omar,Female,1952,,P1 (former),,"
    for rows in ((his, hers), (hers, his)):
        result = plan(*rows)
        assert [link.status for link in result.links] == [SpouseStatus.DIVORCED]
        assert result.second_look == []


def test_someone_as_their_own_parent_is_left_out() -> None:
    result = plan("P1,Ahmad bin Ali,Male,1950,P1,,,")
    assert result.links == []
    assert result.left_out[0].why == "Someone can't be their own parent."
    married = plan("P1,Ahmad bin Ali,Male,1950,,P1,,")
    assert (married.links, married.left_out[0].why) == (
        [],
        "Someone can't be married to themselves.",
    )


def test_an_id_used_twice_is_found_only_the_first_time() -> None:
    result = plan(
        "P1,Ahmad bin Ali,Male,1950,,,,",
        "P1,Hafiz bin Ahmad,Male,1975,,,,",
        "P3,Adam bin Hafiz,Male,2000,P1,,,",
    )
    assert (result.left_out[0].row, result.left_out[0].column) == (3, "ID")
    assert [ends(link) for link in result.links] == [("parent", "row:2", "row:4")]


def test_an_exported_spreadsheet_brings_in_nobody_twice_and_changes_nothing() -> None:
    family, _ = sample_family()
    data = write_people_csv(family).encode(ENCODING)

    result = plan_sheet(read_sheet(data), tree_of(family), {})

    assert result.people == []
    assert result.links == []
    assert result.questions == []
    assert result.left_out == []  # Siti's "in the war" is hers already
    assert len(result.matched) == result.rows == 12
    assert result.differences == []
    assert result.changes == []


# --- What an exported file changes ---


def test_a_detail_changed_in_the_file_is_offered_and_ticked() -> None:
    family, ids = sample_family()
    data = edited(family, {("Hassan bin Ismail", "Occupation"): "Teacher"})

    [change] = planned(family, data).changes

    assert change.id == f"set:{ids['Hassan']}:occupation"
    assert (change.kind, change.column, change.before, change.after) == (
        "set",
        "Occupation",
        "Station master",
        "Teacher",
    )
    assert (change.ticked, change.clash, change.unsure) == (True, False, False)


def test_a_place_changed_in_the_file_keeps_its_address_in_the_same_town() -> None:
    """A spreadsheet says a place by its town, state and country: a place it doesn't
    change keeps its address; one put right in the same town keeps it too; another town is a
    move, and drops it."""
    family, ids = sample_family()
    home = Place(town="Kajang", address="No. 12, Jalan Melati 3", postcode="43000")
    member = family.members[ids["Hassan"]]
    family.members[ids["Hassan"]] = replace(
        member, person=member.person.model_copy(update={"residence": home})
    )
    assert planned(family, edited(family)).changes == []

    put_right = planned(
        family, edited(family, {("Hassan bin Ismail", "Lives in"): "Kajang, Selangor"})
    )
    [change] = put_right.changes
    assert change.after == "Kajang, Selangor"
    [kept] = put_right.sets
    assert (kept.props["residence_state"], kept.props["residence_address"]) == (
        "Selangor",
        "No. 12, Jalan Melati 3",
    )
    moved = planned(family, edited(family, {("Hassan bin Ismail", "Lives in"): "Semenyih"}))
    [gone] = moved.sets
    assert (gone.props["residence_town"], gone.props["residence_address"]) == ("Semenyih", None)


def test_a_detail_changed_in_the_tree_since_stays_and_is_listed_as_newer() -> None:
    family, ids = sample_family()
    data = write_people_csv(family).encode(ENCODING)
    since = {ids["Hassan"]: {"occupation": "Teacher"}}

    result = planned(family, data, since)

    assert result.changes == []
    [newer] = result.differences
    assert (newer.column, newer.written, newer.in_tree) == (
        "Occupation",
        "Station master",
        "Teacher",
    )


def test_a_detail_changed_in_both_is_a_clash_that_waits_for_a_tick() -> None:
    family, ids = sample_family()
    data = edited(family, {("Hassan bin Ismail", "Occupation"): "Teacher"})

    [clash] = planned(family, data, {ids["Hassan"]: {"occupation": "Clerk"}}).changes
    assert (clash.before, clash.after, clash.clash, clash.ticked) == (
        "Clerk",
        "Teacher",
        True,
        False,
    )

    alike = planned(family, data, {ids["Hassan"]: {"occupation": "Teacher"}})
    assert alike.changes == []  # both changed it the same way


def test_a_cell_emptied_in_the_file_clears_the_detail() -> None:
    family, _ = sample_family()
    data = edited(family, {("Hassan bin Ismail", "Nickname"): ""})

    [change] = planned(family, data).changes

    assert (change.column, change.before, change.after, change.ticked) == (
        "Nickname",
        "Acan",
        "",
        True,
    )


def test_a_column_taken_out_of_the_file_says_nothing() -> None:
    family, _ = sample_family()
    data = edited(family, without=("Nickname", "Occupation", "Notes"))

    assert planned(family, data).changes == []


def test_what_excel_rewrites_is_the_same_value() -> None:
    family, _ = sample_family()
    data = edited(
        family,
        {
            ("Hassan bin Ismail", "Born"): "12/03/1938",
            ("Hassan bin Ismail", "Birthplace"): "Kota Bharu,  Kelantan",
            ("Hassan bin Ismail", "Title"): "HAJI",
        },
    )

    assert planned(family, data).changes == []


def test_what_excel_rewrites_never_takes_the_place_of_whats_newer_in_the_tree() -> None:
    """His birth was put right in the tree since the export; the file's, with the zero Excel
    put in it, is the old one still: the tree's stays, with nothing to tick."""
    family, ids = sample_family()
    data = edited(family, {("Hassan bin Ismail", "Born"): "12/03/1938"})

    result = planned(family, data, {ids["Hassan"]: {"birth_date": PartialDate(year=1937)}})

    assert result.changes == []
    [newer] = result.differences
    assert (newer.column, newer.written, newer.in_tree) == ("Born", "12/3/1938", "1937")


def test_a_detail_that_cant_be_read_stays_as_it_is() -> None:
    family, _ = sample_family()
    data = edited(family, {("Hassan bin Ismail", "Gender"): "x"})

    result = planned(family, data)

    assert result.changes == []
    [gender] = result.left_out
    assert (gender.column, gender.written) == ("Gender", "x")


def test_a_date_that_cant_be_read_is_offered_as_written_and_waits() -> None:
    family, _ = sample_family()
    data = edited(family, {("Hassan bin Ismail", "Born"): "31/2/1938"})

    [change] = planned(family, data).changes

    assert (change.before, change.after, change.ticked) == ("12/3/1938", "31/2/1938", False)
    assert change.detail is not None
    assert change.detail.endswith("Kept as written, to pick the date later.")


def test_without_a_version_what_differs_waits_and_an_empty_cell_says_nothing() -> None:
    family, ids = sample_family()
    data = edited(
        family,
        {
            ("Hassan bin Ismail", "Version"): "",
            ("Hassan bin Ismail", "Nickname"): "",
            ("Hassan bin Ismail", "Occupation"): "Teacher",
        },
    )

    [change] = planned(family, data).changes

    assert change.id == f"set:{ids['Hassan']}:occupation"
    assert (change.unsure, change.ticked) == (True, False)


def test_remove_marks_someone_to_take_out_and_only_your_tick_does() -> None:
    family, ids = sample_family()
    latif = ids["Latif"]
    data = edited(
        family,
        {("Latif bin Omar", "Remove"): "yes", ("Latif bin Omar", "Occupation"): "Driver"},
        more=({"Full name": "Aishah binti Latif", "Parents": latif},),
    )

    result = planned(family, data)

    added, link, removal = result.changes  # Latif's other cells are passed over
    assert (removal.id, removal.kind, removal.ticked) == (f"remove:{latif}", "remove_person", False)
    assert removal.detail == "parent of Nor"
    assert link.blocked_by == [f"remove:{latif}"]
    everything = [change.id for change in result.changes]
    # No link to someone taken out.
    assert result.carried_out(everything) == {added.id, removal.id}
    assert result.carried_out(None) == {added.id, link.id}
    assert result.reached({added.id, link.id}) == {latif}


def test_no_link_is_made_to_or_for_someone_taken_out() -> None:
    """Whichever end of it they are; and the row of someone marked Remove is passed over: a wife
    it names isn't added."""
    family, ids = sample_family()
    latif = ids["Latif"]
    data = edited(
        family,
        {("Latif bin Omar", "Remove"): "yes", ("Latif bin Omar", "Spouses"): "Kamariah"},
        more=(
            {"Full name": "Aishah binti Latif", "Parents": latif},
            {"Full name": "Omar bin Yusof", "Children": latif},
            {"Full name": "Zaleha binti Musa", "Spouses": latif},
        ),
    )

    result = planned(family, data)

    assert [change.name for change in result.changes if change.kind == "add_person"] == [
        "Aishah binti Latif",
        "Omar bin Yusof",
        "Zaleha binti Musa",
    ]
    links = {change.id for change in result.changes if change.kind == "add_link"}
    assert len(links) == 3
    assert not result.carried_out([change.id for change in result.changes]) & links
    assert links <= result.carried_out(None)  # not taken out, they're made


def test_everyone_an_import_changes_is_reached() -> None:
    """Whom Undo looks at before and after, and whose folder is written again: those whose
    details change, and both ends of each link."""
    family, ids = sample_family()
    data = edited(
        family,
        {
            ("Hassan bin Ismail", "Occupation"): "Teacher",
            ("Latif bin Omar", "Parents"): "Siti binti Ali",
        },
    )

    result = planned(family, data)

    detail, link = result.changes
    assert result.reached({detail.id}) == {ids["Hassan"]}
    assert result.reached({link.id}) == {ids["Siti"], ids["Latif"]}


def test_of_two_rows_of_one_person_only_the_firsts_details_are_read() -> None:
    family, ids = sample_family()
    data = edited(
        family,
        {("Hassan bin Ismail", "Occupation"): "Teacher"},
        more=({"ID": ids["Hassan"], "Full name": "Hassan bin Ismail", "Occupation": "Clerk"},),
    )

    result = planned(family, data)

    assert [change.after for change in result.changes] == ["Teacher"]
    [look] = result.second_look
    assert "only row" in look.message


def test_remove_on_someone_new_skips_the_row_and_its_links() -> None:
    marked = plan_sheet(
        read_sheet(
            b"ID,Full name,Parents,Remove\r\n"
            b"P1,Ahmad bin Ali,,yes\r\n"
            b"P2,Hafiz bin Ahmad,P1; Ahmad bin Ali,\r\n"
        ),
        EMPTY,
        {},
    )
    assert [person.key for person in marked.people] == ["row:3"]
    assert marked.links == []
    assert [(item.row, item.column) for item in marked.left_out] == [
        (2, "Remove"),
        (3, "Parents"),
        (3, "Parents"),
    ]


def test_a_link_needs_the_new_people_it_joins() -> None:
    result = plan(
        "P1,Ahmad bin Ali,Male,1950,,Zainab binti Omar,,",
        "P2,Zainab binti Omar,Female,1952,,,,",
    )
    [ahmad, zainab, marriage] = result.changes
    assert sorted(marriage.needs) == [ahmad.id, zainab.id]
    assert result.carried_out([marriage.id, ahmad.id]) == {ahmad.id}


def test_a_version_ancestree_didnt_write_is_a_second_look() -> None:
    family, _ = sample_family()
    data = edited(family, {("Hassan bin Ismail", "Version"): "v1.nonsense"})

    [look] = planned(family, data).second_look

    assert "Version isn't one AncesTree wrote" in look.message


# --- Where they live, to the district and the spot ---


def with_houses(rows: Sequence[Mapping[str, str]]) -> bytes:
    """A spreadsheet of these rows, their columns as written."""
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode(ENCODING)


def test_a_postcode_excel_took_the_leading_zero_from_is_no_change() -> None:
    # The review's #16: Excel reads 01000 as the number 1000, and that was offered
    # as a change.
    family, ids = sample_family()
    home = Place(town="Kangar", state="Perlis", address="No. 3, Jalan Kenari 1", postcode="01000")
    member = family.members[ids["Hassan"]]
    family.members[ids["Hassan"]] = replace(
        member, person=member.person.model_copy(update={"residence": home})
    )
    rows = list(csv.DictReader(io.StringIO(write_people_csv(family, addresses=True))))
    hassan = next(row for row in rows if row["Full name"] == "Hassan bin Ismail")
    assert hassan["Postcode"] == "01000"

    hassan["Postcode"] = "1000"
    assert planned(family, with_houses(rows)).changes == []

    for other in ("02000", "2000"):  # a postcode changed is still a change
        hassan["Postcode"] = other
        [change] = planned(family, with_houses(rows)).changes
        assert (change.column, change.before, change.after) == ("Postcode", "01000", other)


def test_a_location_puts_someone_new_on_the_map_by_hand() -> None:
    """As a phone's map gives it: a pin, where the import doesn't look for one."""
    data = with_houses(
        [
            {
                "Full name": "Aina binti Karim",
                "Lives in": "Kajang, Selangor",
                "Address": "No. 8, Jalan Kenari 2",
                "District": "Hulu Langat",
                "Location": "2.9927, 101.7909",
            },
            {"Full name": "Siti binti Karim", "Lives in": "Kajang", "Location": "Kajang"},
        ]
    )

    result = plan_sheet(read_sheet(data), EMPTY, {})

    aina, siti = (person.data.residence for person in result.people)
    assert aina is not None
    assert (aina.town, aina.address, aina.district) == (
        "Kajang",
        "No. 8, Jalan Kenari 2",
        "Hulu Langat",
    )
    assert (aina.lat, aina.lon, aina.exact) == (2.9927, 101.7909, "hand")
    assert siti is not None
    assert (siti.town, siti.lat) == ("Kajang", None)
    [left_out] = result.left_out
    assert (left_out.row, left_out.column, left_out.written) == (3, "Location", "Kajang")
    assert "phone's map" in left_out.why


def test_a_location_for_someone_in_the_tree_waits_for_a_tick() -> None:
    """Placed by hand once ticked; their address put right beside it doesn't take it away."""
    family, ids = sample_family()
    home = Place(town="Kajang", address="No. 12, Jalan Melati 3", postcode="43000")
    member = family.members[ids["Hassan"]]
    family.members[ids["Hassan"]] = replace(
        member, person=member.person.model_copy(update={"residence": home})
    )
    rows = list(csv.DictReader(io.StringIO(write_people_csv(family, addresses=True))))
    hassan = next(row for row in rows if row["Full name"] == "Hassan bin Ismail")
    assert (hassan["District"], hassan["Location"]) == ("", "")  # not put there by hand
    hassan["Location"] = "3°08'20.4\"N 101°41'12.7\"E"
    hassan["Address"] = "No. 14, Jalan Melati 3"

    result = planned(family, with_houses(rows))

    changes = {change.column: change for change in result.changes}
    assert changes.keys() == {"Location", "Address"}
    located = changes["Location"]
    assert (located.before, located.after, located.ticked) == ("", "3.139, 101.686861", False)
    sets = {each.id: each.props for each in result.sets}
    assert sets[f"set:{ids['Hassan']}:residence_location"] == {
        "residence_lat": 3.139,
        "residence_lon": 101.686861,
        "residence_exact": "hand",
    }
    assert sets[f"set:{ids['Hassan']}:residence_address"] == {
        "residence_address": "No. 14, Jalan Melati 3"
    }  # its location isn't cleared: the Location puts it there


def at_home(exact: Literal["hand", "town"]) -> tuple[FamilyData, str, list[dict[str, str]]]:
    """Hassan's house on the map, by hand or at his town, and the export with addresses."""
    family, ids = sample_family()
    home = Place(
        town="Kajang",
        address="No. 12, Jalan Melati 3",
        postcode="43000",
        lat=2.9927,
        lon=101.7909,
        exact=exact,
    )
    member = family.members[ids["Hassan"]]
    family.members[ids["Hassan"]] = replace(
        member, person=member.person.model_copy(update={"residence": home})
    )
    rows = list(csv.DictReader(io.StringIO(write_people_csv(family, addresses=True))))
    return family, ids["Hassan"], rows


def test_a_house_as_the_export_has_it_changes_nothing() -> None:
    """Nor does an address emptied: an empty cell says nothing of where they live."""
    for exact in ("hand", "town"):
        family, _, rows = at_home(exact)
        assert planned(family, with_houses(rows)).changes == [], exact
        hassan = next(row for row in rows if row["Full name"] == "Hassan bin Ismail")
        assert (hassan["Location"] != "") == (exact == "hand")
        hassan |= {"Address": "", "Postcode": "", "Location": ""}
        assert planned(family, with_houses(rows)).changes == [], exact


def test_an_address_written_otherwise_waits_and_a_pin_put_by_hand_stays() -> None:
    """No Version says which side changed an address, so it's never ticked to begin with. Taken,
    it's looked for on the map again, but for a pin put there by hand."""
    again = {"residence_lat": None, "residence_lon": None, "residence_exact": None}
    looked_for: list[tuple[Literal["hand", "town"], dict[str, None]]] = [
        ("hand", {}),
        ("town", again),
    ]
    for exact, pin in looked_for:
        family, pid, rows = at_home(exact)
        hassan = next(row for row in rows if row["Full name"] == "Hassan bin Ismail")
        hassan |= {"Address": "No. 14, Jalan Melati 3", "Location": ""}

        result = planned(family, with_houses(rows))

        [change] = result.changes
        assert (change.id, change.unsure, change.ticked) == (
            f"set:{pid}:residence_address",
            True,
            False,
        )
        [change_to] = result.sets
        assert change_to.props == {"residence_address": "No. 14, Jalan Melati 3", **pin}, exact


def test_an_address_longer_than_the_app_keeps_is_never_offered() -> None:
    family, _, rows = at_home("town")
    hassan = next(row for row in rows if row["Full name"] == "Hassan bin Ismail")
    hassan["Address"] = "No. 14, " + "Jalan Melati " * 30

    result = planned(family, with_houses(rows))

    assert result.changes == []


def test_two_people_joined_by_and_are_two() -> None:
    """As anyone writes a couple: never someone new called "Ali & Siti"."""
    for joined in (
        "Hassan bin Ismail & Aminah binti Yusof",
        "Hassan bin Ismail and Aminah binti Yusof",
        "Hassan bin Ismail dan Aminah binti Yusof",
        "Hassan bin Ismail / Aminah binti Yusof",
        "Hassan bin Ismail&Aminah binti Yusof",
    ):
        result = plan(f",Zaid bin Hassan,Male,1975,{joined},,,")
        assert [person.data.full_name for person in result.people] == [
            "Zaid bin Hassan",
            "Hassan bin Ismail",
            "Aminah binti Yusof",
        ], joined
    # A word in brackets after them is both's.
    adopted = plan(",Zaid,Male,1975,Hassan bin Ismail & Aminah binti Yusof (adoptive),,,")
    assert [link.kind for link in adopted.links] == ["adoptive", "adoptive"]
    # "a/l" and "s/o" are parts of a name; and someone whose name has the word stays whole.
    assert [p.data.full_name for p in plan(",Kumar,Male,1975,Raju a/l Muthu,,,").people] == [
        "Kumar",
        "Raju a/l Muthu",
    ]
    whole = plan(",Dan and Co,,,,,,", ",Zaid,Male,1975,Dan and Co,,,")
    assert [person.data.full_name for person in whole.people] == ["Dan and Co", "Zaid"]


def test_a_date_still_to_come_is_for_a_second_look() -> None:
    """Excel makes a typed 12/3/28 into 12/3/2028: a grandfather born a century late."""
    result = plan(",Awang bin Ali,Male,12/3/2098,,,,", ",Yam binti Ali,Female,12/3/1928,,,,")
    [look] = result.second_look
    assert look.row == 2
    assert "12/3/2098 is still to come" in look.message
    assert "1998" in look.message
