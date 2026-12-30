from typing import Any

from ancestree.domain.person import DateQualifier, Gender, PartialDate
from ancestree.services.rules import Facts, life_notices, parent_child_notices


def person(
    name: str, gender: Gender = Gender.MALE, born: int | None = None, died: int | None = None
) -> Facts:
    return Facts(
        name=name,
        gender=gender,
        birth=PartialDate(year=born) if born else None,
        death=PartialDate(year=died) if died else None,
    )


def codes(parent: Facts, child: Facts, *, blood: bool = True) -> list[str]:
    return [notice.code for notice in parent_child_notices(parent, child, blood=blood)]


def test_a_plausible_link_raises_nothing() -> None:
    assert (
        codes(person("Hassan bin Ismail", born=1938), person("Aminah binti Hassan", born=1962))
        == []
    )


def test_the_patronymic_ignores_titles_like_haji() -> None:
    father = person("Haji Yusof bin Kassim")
    assert codes(father, person("Abdul Halim bin Haji Yusof")) == []
    assert codes(father, person("Ali bin Yusof")) == []


def test_a_patronymic_naming_someone_else_is_flagged() -> None:
    assert codes(person("Rosli bin Hamid"), person("Ali bin Daud")) == ["patronymic_mismatch"]


def test_only_a_biological_father_is_checked_against_the_name() -> None:
    mother = person("Hadiah binti Saleh", Gender.FEMALE)
    assert codes(mother, person("Abdul Halim bin Haji Yusof")) == []
    assert codes(person("Rosli bin Hamid"), person("Lina binti Zakaria"), blood=False) == []


def test_unlikely_ages_are_flagged() -> None:
    assert codes(person("A", born=1958), person("B", born=1965)) == ["parent_too_young"]
    assert codes(person("A", born=1990), person("B", born=1965)) == ["parent_younger"]


def test_a_father_may_die_before_his_child_is_born_but_a_mother_cannot() -> None:
    child = person("C", born=1950)
    assert codes(person("Father", born=1920, died=1949), child) == []
    assert codes(person("Father", born=1920, died=1948), child) == ["born_after_parent_died"]
    mother = person("Mother", Gender.FEMALE, born=1920, died=1949)
    assert codes(mother, child) == ["born_after_parent_died"]


def test_dying_before_being_born_is_flagged() -> None:
    assert [n.code for n in life_notices(person("X", born=1950, died=1940))] == ["died_before_born"]


def dated(
    name: str, born: dict[str, Any] | None = None, died: dict[str, Any] | None = None
) -> Facts:
    return Facts(
        name=name,
        gender=Gender.FEMALE,
        birth=PartialDate.model_validate(born) if born else None,
        death=PartialDate.model_validate(died) if died else None,
    )


def test_a_date_that_isnt_sure_is_only_flagged_where_it_cant_be_true() -> None:
    before, after, about = DateQualifier.BEFORE, DateQualifier.AFTER, DateQualifier.ABOUT
    # Born before 1900 and died in 1890; born about 1950 and died in 1947: both can be true.
    assert life_notices(dated("X", {"year": 1900, "qualifier": before}, {"year": 1890})) == []
    assert life_notices(dated("X", {"year": 1950, "qualifier": about}, {"year": 1947})) == []
    [notice] = life_notices(dated("X", {"year": 1950, "qualifier": about}, {"year": 1940}))
    assert notice.code == "died_before_born"

    # Born before 1950, a mother in 1945; dead after 1950, a mother in 1960.
    old = dated("M", {"year": 1950, "qualifier": before})
    assert codes(old, dated("C", {"year": 1945})) == []
    lived = dated("M", {"year": 1925}, {"year": 1950, "qualifier": after})
    assert codes(lived, dated("C", {"year": 1960})) == []
    # Born after 1950, a mother in 1955: at most four.
    young = dated("M", {"year": 1951, "qualifier": after})
    [notice] = parent_child_notices(young, dated("C", {"year": 1955}), blood=True)
    assert notice.message == "M would have been 4 at most when C was born."


def test_days_and_months_are_compared_too() -> None:
    [notice] = life_notices(
        dated("X", {"year": 1950, "month": 6, "day": 2}, {"year": 1950, "month": 3})
    )
    assert notice.code == "died_before_born"
    mother = dated("M", {"year": 1920}, {"year": 1950, "month": 1, "day": 4})
    assert codes(mother, dated("C", {"year": 1950, "month": 9})) == ["born_after_parent_died"]


def test_born_in_the_same_year_isnt_said_to_be_after() -> None:
    [notice] = parent_child_notices(
        dated("M", {"year": 1950}), dated("C", {"year": 1950}), blood=True
    )
    assert notice.code == "parent_too_young"
    assert notice.message == "M would have been less than a year old when C was born."
