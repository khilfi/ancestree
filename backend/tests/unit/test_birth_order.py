from itertools import combinations, permutations
from random import Random

from hypothesis import given
from hypothesis import strategies as st

from ancestree.domain.person import DateQualifier, Gender, PartialDate
from ancestree.lineage.birth_order import (
    Sibling,
    compare_births,
    compare_siblings,
    order_siblings,
    position_label,
)

M, F, U = Gender.MALE, Gender.FEMALE, Gender.UNKNOWN


def sib(
    name: str, gender: Gender = M, born: PartialDate | None = None, order: int | None = None
) -> Sibling:
    return Sibling(id=name, gender=gender, birth_date=born, birth_order=order, tiebreak=name)


def year(y: int, m: int | None = None, d: int | None = None) -> PartialDate:
    return PartialDate(year=y, month=m, day=d)


def ids(siblings: list[Sibling]) -> list[str]:
    return [s.id for s in siblings]


def test_birth_dates_decide_the_order() -> None:
    ordered, decided = order_siblings(
        [sib("c", born=year(1968)), sib("a", born=year(1962)), sib("b", born=year(1965))]
    )

    assert ids(ordered) == ["a", "b", "c"]
    assert decided


def test_dates_only_decide_at_the_precision_both_have() -> None:
    ordered, decided = order_siblings([sib("x", born=year(1950, 3)), sib("y", born=year(1950))])

    assert set(ids(ordered)) == {"x", "y"}
    assert not decided  # "1950" vs "March 1950" can't tell who came first


def test_a_complete_manual_order_wins_even_over_dates() -> None:
    ordered, decided = order_siblings(
        [sib("a", born=year(1962), order=2), sib("b", born=year(1965), order=1)]
    )

    assert ids(ordered) == ["b", "a"]
    assert decided


def test_twins_are_told_apart_by_manual_order() -> None:
    same_day = year(1970, 5, 5)
    ordered, decided = order_siblings(
        [sib("aina", F, same_day, order=2), sib("aida", F, same_day, order=1)]
    )

    assert ids(ordered) == ["aida", "aina"]
    assert decided


def test_undated_siblings_come_after_dated_ones_and_leave_the_order_open() -> None:
    ordered, decided = order_siblings([sib("undated"), sib("dated", born=year(1950))])

    assert ids(ordered) == ["dated", "undated"]
    assert not decided


def test_comparing_two_siblings_agrees_with_the_family_order() -> None:
    a, b = sib("a", born=year(1962), order=2), sib("b", born=year(1965), order=1)
    c = sib("c", born=year(1968))

    assert (compare_siblings(a, b, [a, b]) or 0) > 0  # a complete manual order wins: b is elder
    assert (compare_siblings(a, b, [a, b, c]) or 0) > 0  # and still does with c added
    assert compare_siblings(sib("x"), sib("y"), [sib("x"), sib("y")]) is None


def rough(qualifier: DateQualifier, y: int, to: int | None = None) -> PartialDate:
    return PartialDate(year=y, qualifier=qualifier, year_to=to)


ABOUT, BEFORE, AFTER, BETWEEN = (
    DateQualifier.ABOUT,
    DateQualifier.BEFORE,
    DateQualifier.AFTER,
    DateQualifier.BETWEEN,
)


def test_about_before_and_between_are_uncertain_where_they_overlap() -> None:
    # The review's own cases (#6): both said as certain before, both the wrong way.
    assert compare_births(rough(BEFORE, 1960), year(1955)) is None
    assert compare_births(rough(BETWEEN, 1950, 1960), year(1955)) is None
    assert compare_births(rough(ABOUT, 1950), year(1953)) is None
    assert compare_births(rough(AFTER, 1950), year(1955)) is None
    assert compare_births(rough(ABOUT, 1950), rough(ABOUT, 1958)) is None


def test_about_before_and_between_still_decide_where_they_dont_overlap() -> None:
    assert (compare_births(rough(BEFORE, 1950), year(1955)) or 0) < 0
    assert (compare_births(rough(BETWEEN, 1950, 1955), year(1960)) or 0) < 0
    assert (compare_births(rough(AFTER, 1960), year(1955)) or 0) > 0
    assert (compare_births(rough(ABOUT, 1950), year(1960)) or 0) < 0  # five years either side
    assert (compare_births(year(1950, 3, 12), year(1950, 3, 13)) or 0) < 0
    assert compare_births(year(1950, 3), year(1950, 3, 13)) is None


def test_a_hand_set_order_stays_when_a_child_is_added() -> None:
    # Set by hand against the dates, as when a date looks wrong; then a child is added.
    a, b = sib("a", born=year(1962), order=2), sib("b", born=year(1965), order=1)

    ordered, decided = order_siblings([a, b, sib("undated")])
    assert ids(ordered) == ["b", "a", "undated"]  # last, with no date
    assert not decided  # where the new one comes isn't known

    ordered, _ = order_siblings([a, b, sib("youngest", born=year(1970))])
    assert ids(ordered) == ["b", "a", "youngest"]

    ordered, _ = order_siblings([a, b, sib("eldest", born=year(1955))])
    assert ids(ordered) == ["eldest", "b", "a"]  # by its date, the rest as they were


def test_a_child_added_among_a_hand_set_order_takes_its_place_by_its_date() -> None:
    first, second, third = (
        sib("first", born=year(1960), order=1),
        sib("second", born=year(1965), order=2),
        sib("third", born=year(1970), order=3),
    )
    new = sib("new", born=year(1967))

    ordered, decided = order_siblings([third, new, first, second])
    assert ids(ordered) == ["first", "second", "new", "third"]
    assert decided
    family = [first, second, third, new]
    assert (compare_siblings(new, second, family) or 0) > 0  # younger than second
    assert (compare_siblings(new, third, family) or 0) < 0  # elder than third
    # Where a hand-set order and a date disagree, the new one's place among them isn't known.
    early = sib("early", born=year(1962))
    against = [sib("x", born=year(1964), order=1), sib("y", born=year(1960), order=2), early]
    ordered, _ = order_siblings(against)
    assert ids(ordered) == ["x", "y", "early"]
    assert compare_siblings(early, against[0], against) is None


def test_a_year_alone_never_puts_the_younger_of_two_first() -> None:
    # The year alone comes after June and before January by the tiebreak, whatever's known.
    june, alone = sib("a", born=year(1950, 6)), sib("b", born=year(1950))
    january = sib("c", born=year(1950, 1))

    for given_in in permutations([june, alone, january]):
        ordered, decided = order_siblings(given_in)
        assert ids(ordered) == ["b", "c", "a"]
        assert not decided


DATES = st.one_of(
    st.none(),
    st.builds(year, st.integers(1950, 1953), st.sampled_from([None, 1, 6])),
    st.builds(year, st.integers(1950, 1953), st.just(6), st.integers(1, 3)),
    st.builds(rough, st.sampled_from([ABOUT, BEFORE, AFTER]), st.integers(1945, 1960)),
    st.builds(lambda y, n: rough(BETWEEN, y, y + n), st.integers(1948, 1953), st.integers(0, 4)),
)


@st.composite
def families(draw: st.DrawFn, places: st.SearchStrategy[int | None]) -> list[Sibling]:
    """Brothers and sisters, some of them added at the same moment, as an import adds them."""
    return [
        Sibling(str(n), M, draw(DATES), draw(places), tiebreak=draw(st.sampled_from("abc")))
        for n in range(draw(st.integers(1, 7)))
    ]


BY_DATES = families(st.none())
SOME_BY_HAND = families(st.one_of(st.none(), st.integers(1, 4)))


@given(st.one_of(BY_DATES, SOME_BY_HAND), st.randoms(use_true_random=False))
def test_one_order_whatever_order_they_come_in(family: list[Sibling], rng: Random) -> None:
    """A database hands them back in any order, and a restore changes it."""
    shuffled = rng.sample(family, len(family))

    assert order_siblings(shuffled) == order_siblings(family)


@given(BY_DATES)
def test_everyone_known_to_be_older_comes_first(family: list[Sibling]) -> None:
    ordered, decided = order_siblings(family)

    known = [compare_births(a.birth_date, b.birth_date) for a, b in combinations(ordered, 2)]
    assert all(order is None or order < 0 for order in known)
    assert decided == (None not in known)
    undated = [s.birth_date is None for s in ordered]
    assert undated == sorted(undated)  # those with no date last


@given(SOME_BY_HAND)
def test_who_is_older_agrees_with_the_order_shown(family: list[Sibling]) -> None:
    ordered, _ = order_siblings(family)

    by_hand = [s.birth_order for s in ordered if s.birth_order is not None]
    assert by_hand == sorted(by_hand)
    for a, b in combinations(ordered, 2):
        assert (compare_siblings(a, b, family) or -1) < 0


def test_positions_count_sons_among_sons_and_daughters_among_daughters() -> None:
    family = [sib("hassan", M), sib("nor", F), sib("karim", M), sib("zul", M), sib("aminah", F)]

    assert position_label(family, "hassan") == "eldest son"
    assert position_label(family, "karim") == "second son"
    assert position_label(family, "zul") == "youngest son"
    assert position_label(family, "nor") == "elder daughter"
    assert position_label(family, "aminah") == "younger daughter"


def test_only_children_and_unknown_genders() -> None:
    assert position_label([sib("siti", F)], "siti") == "only child"
    assert position_label([sib("siti", F), sib("hafiz", M)], "siti") == "only daughter"
    assert position_label([sib("a", U), sib("b", M), sib("c", U)], "c") == "youngest child"
    # With a sister or brother of unknown gender, sons can't be counted among sons.
    assert position_label([sib("hassan", M), sib("x", U), sib("zul", M)], "hassan") == (
        "eldest child"
    )
    assert position_label([sib("hassan", M), sib("x", U)], "hassan") == "elder child"
