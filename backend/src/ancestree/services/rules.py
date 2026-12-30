"""Things worth a second look, reported as notices; the change is still saved.

A date that isn't sure ("about", "before", "after", "between", or a year alone) is flagged only
where no day it could be would do: its days are as the birth order has them (birth_order.py)."""

import re
from dataclasses import dataclass

from ancestree.domain.person import DateQualifier, Gender, PartialDate
from ancestree.domain.views import Notice
from ancestree.lineage.birth_order import birth_span, compare_births

_PATRONYMIC = re.compile(r"\s(?:bin|binti|bte?\.?|b\.)\s+(?P<father>.+)$", re.IGNORECASE)
# Earned or courtesy titles that come and go in a name over a lifetime.
_TITLES = {"haji", "hj", "hajah", "hjh", "dato", "datuk", "datin", "tan", "sri", "tun", "dr"}


@dataclass(frozen=True)
class Facts:
    name: str
    gender: Gender
    birth: PartialDate | None
    death: PartialDate | None


def life_notices(person: Facts) -> list[Notice]:
    if (compare_births(person.birth, person.death) or 0) > 0:
        return [Notice(code="died_before_born", message=f"{person.name} died before being born.")]
    return []


def parent_child_notices(parent: Facts, child: Facts, *, blood: bool) -> list[Notice]:
    notices = []
    parent_born, child_born = birth_span(parent.birth), birth_span(child.birth)
    if parent_born is not None and child_born is not None:
        most = child_born[1][0] - parent_born[0][0]  # the oldest they could have been
        if (compare_births(parent.birth, child.birth) or 0) > 0:
            notices.append(
                Notice(
                    code="parent_younger",
                    message=f"{parent.name} is recorded as born after {child.name}.",
                )
            )
        elif most < 12:
            sure = _exact(parent.birth) and _exact(child.birth)
            age = (
                "less than a year old"
                if most == 0
                else f"about {most}"
                if sure
                else f"{most} at most"
            )
            notices.append(
                Notice(
                    code="parent_too_young",
                    message=f"{parent.name} would have been {age} when {child.name} was born.",
                )
            )
    parent_died = birth_span(parent.death)
    if parent_died is not None and child_born is not None:
        # A father may die before his child is born; a mother cannot.
        after = (
            child_born[0][0] > parent_died[1][0] + 1
            if parent.gender is Gender.MALE
            else child_born[0] > parent_died[1]
        )
        if after:
            notices.append(
                Notice(
                    code="born_after_parent_died",
                    message=f"{child.name} is recorded as born after {parent.name} died.",
                )
            )
    if blood and parent.gender is Gender.MALE:
        notices.extend(_patronymic_notices(parent.name, child.name))
    return notices


def _exact(date: PartialDate | None) -> bool:
    return date is not None and date.qualifier is DateQualifier.EXACT


def _patronymic_notices(father: str, child: str) -> list[Notice]:
    """Malay names carry the father's name: "Aminah binti Hassan" is Hassan's daughter."""
    match = _PATRONYMIC.search(child)
    if not match:
        return []
    fathers_part = _PATRONYMIC.split(father, maxsplit=1)[0]
    if _name_words(match["father"]) == _name_words(fathers_part):
        return []
    return [
        Notice(
            code="patronymic_mismatch",
            message=(
                f"{child}'s name says the father is {match['father'].strip()}, "
                f"but {father} is being linked as the father."
            ),
        )
    ]


def _name_words(name: str) -> list[str]:
    words = re.findall(r"[\w']+", name.casefold())
    return [word.rstrip("'") for word in words if word.rstrip("'.") not in _TITLES]
