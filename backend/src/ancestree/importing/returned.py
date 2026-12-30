"""What a relative's computer sends back: a three-way
comparison, first made for the copy to edit, which it outlived.

Pure: the family their changes were made on, what they sent, the tree now and your answers in;
the changes to review, and how to carry out each, out. Nothing here writes: every change is
carried out later through the app's own rules (services/returns.py).

- The family their changes were made on is the keeper's own record of it, never what was
  sent: the family folder's record as it was then (familyfolder/computers.py).
- What only they changed is offered, ticked. What the tree has changed too since, and
  differently, is a clash: the tree's stays unless you tick theirs. Whatever takes something
  out waits for its own tick.
- Someone new who looks like someone already in the tree is asked about, as a spreadsheet's
  rows are (importing/matching.py).
"""

import dataclasses
from collections import defaultdict
from collections.abc import Collection, Container, Mapping
from dataclasses import dataclass
from itertools import pairwise
from os.path import commonprefix
from typing import Any, Literal
from uuid import UUID

from pydantic import ValidationError

from ancestree.domain.biography import Said
from ancestree.domain.imports import (
    ImportChange,
    ImportLeftOut,
    ImportOption,
    ImportQuestion,
    ImportSecondLook,
)
from ancestree.domain.person import Gender, PartialDate, Place, death_places
from ancestree.domain.relationship import BIOLOGICAL, RelationshipKind, SpouseStatus
from ancestree.domain.requests import PersonInput
from ancestree.exchange.returned import Returned, ReturnedPerson
from ancestree.exchange.spreadsheet import VERSIONED, shown
from ancestree.importing.matching import Tree, dates_agree, name_key, skeleton
from ancestree.media.photos import Crop
from ancestree.repo.mapping import date_from_props, date_props, place_from, place_props
from ancestree.services.biography import join_said, join_sources, split_said, split_sources
from ancestree.storage.biography import pictures_in

type Props = dict[str, Any]

# "birth_date" -> "Born"; and where someone with no place of their own lives.
_DETAILS = {name: label for label, name in VERSIONED} | {"lives_with": "Lives with"}
_SINCE_ADDRESSES = {"lives_with"}  # what a computer before 0.8.0 doesn't say
_MOST_OPTIONS = 8  # people offered for a look-alike, as for a spreadsheet's rows
_SKELETON_AT_LEAST = 6
_SPOUSE_WORDS = {
    SpouseStatus.MARRIED: "married to {}",
    SpouseStatus.DIVORCED: "formerly married to {}",
    SpouseStatus.WIDOWED: "married to {} (widowed)",
}
_EXCERPT = 160  # characters of a story shown in the review
_BEFORE = 40  # of them, those before where a changed one parts from the tree's
_LAST = 10_000  # where someone with no birth order goes
# What people say about someone, as much as a sending brings, as the app takes it written
# here (0.8.0): each piece's words and who wrote them, and the pieces about one person.
_SAID_WORDS, _SAID_WRITER, _SAID_MOST = 20_000, 200, 500


# --- What goes in ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Base:
    """The family their changes were made on, from the keeper's own record: everyone, every
    link and the stories; and how their people are known here."""

    people: dict[str, Props]  # records by id (exchange/records.py)
    links: dict[str, Props]  # {id, type, source, target, kind, status, order} by id
    stories: dict[str, Props]  # {story, sources} by person
    ids: dict[str, str]  # their person id -> the tree's, where the two differ


@dataclass(frozen=True)
class TreeNow:
    """The tree as it is: everyone's properties (unknown parents too), every link, the kinds,
    and the stories of those whose story they may have changed (asked_stories)."""

    people: dict[str, Props]
    links: list[Props]  # {id, type ("parent" or "spouse"), source, target, kind, status}
    kinds: dict[str, RelationshipKind]
    stories: dict[str, str | None]


def asked_stories(base: Base, returned: Returned) -> set[str]:
    """Whose stories to read from the tree: those they may have changed, by tree id."""
    people = returned.stories.keys() | base.stories.keys()
    return {base.ids.get(pid, pid) for pid in people}


# --- What comes out ----------------------------------------------------------------------------


@dataclass(frozen=True)
class AddPerson:
    person: str  # their id in the tree to be: the one they have there
    props: Props  # all a new person holds


@dataclass(frozen=True)
class SetDetail:
    person: str
    field: str  # as in PersonInput
    props: Props  # the properties that hold it, as they'll be
    # The tree's, when compared: if they've changed since, they stay.
    was: Props = dataclasses.field(default_factory=dict, compare=False)


@dataclass(frozen=True)
class AddLink:
    type: Literal["parent", "spouse"]
    a: str  # the parent, or a spouse
    b: str  # the child, or the other spouse
    kind: str
    status: SpouseStatus
    link: str  # their id for it, kept when it's free
    order: int | None = None  # a marriage's place among theirs, as they sent it


@dataclass(frozen=True)
class Siblings:
    """Brothers and sisters joined under an unknown parent, as they did."""

    placeholder: str  # their id for the unknown parent, kept when it's free
    children: tuple[str, ...]
    links: tuple[str, ...]  # their ids for the links, in the same order


@dataclass(frozen=True)
class FillIn:
    placeholder: str  # the unknown parent, in the tree
    parent: str  # who fills them in
    children: tuple[str, ...]  # as they had them


@dataclass(frozen=True)
class Remove:
    person: str


@dataclass(frozen=True)
class Unlink:
    link: str  # in the tree


@dataclass(frozen=True)
class Relink:
    link: str  # in the tree
    kind: str | None  # a parent link's new kind; None: as it is
    status: SpouseStatus | None  # a marriage's new status; None: as it is
    swap: bool  # the parent becomes the child
    # The tree's kind and status when compared: if either has changed since, it stays.
    was: tuple[str | None, str | None] | None = dataclasses.field(default=None, compare=False)


@dataclass(frozen=True)
class Order:
    parents: frozenset[str]  # the birth parents they share, in the tree
    children: tuple[str, ...]  # eldest first


@dataclass(frozen=True)
class Story:
    person: str
    text: str  # biography.md as it'll be; "" takes the story out
    was: str | None  # the tree's biography.md when compared: if it's changed since, it stays
    pictures: dict[str, str]  # new pictures it shows: their name in the story -> the address


@dataclass(frozen=True)
class Words:
    """What someone says about a person, as it'll be: written, changed, or taken back."""

    person: str
    said_id: str
    said: Said | None  # None takes them back, or out
    was: Said | None  # as the tree had them when compared: if they've changed since, they stay


@dataclass(frozen=True)
class Sender:
    """The computer the changes came from: whose words among what people say are its
    own, to change or take back; and whether its words are all that's taken, as a viewer's."""

    device: str
    name: str
    words_only: bool = False


@dataclass(frozen=True)
class Photo:
    person: str
    display: str | None  # the photo, as a data: address; None takes the photo out
    crop: Crop | None
    avatar: str | None  # their small one, by its address: shown in the review
    version: int | None  # the tree's photo_version when compared: if it's changed since, stays


type Operation = (
    AddPerson | SetDetail | AddLink | Siblings | FillIn | Remove | Unlink | Relink | Order
    | Story | Words | Photo
)  # fmt: skip


@dataclass
class ReturnedPlan:
    changes: list[ImportChange]
    questions: list[ImportQuestion]
    left_out: list[ImportLeftOut]
    second_look: list[ImportSecondLook]
    operations: dict[str, Operation]  # by change id
    ids: dict[str, str]  # their person id -> the tree's, where the two differ

    def carried_out(self, chosen: Collection[str] | None) -> set[str]:
        """The changes that happen when these are ticked (None: those ticked to begin with):
        each needs what it needs, and goes when something it needs is removed."""
        ticked = {c.id for c in self.changes if (c.ticked if chosen is None else c.id in chosen)}
        return {
            c.id
            for c in self.changes
            if c.id in ticked
            and all(need in ticked for need in c.needs)
            and not any(block in ticked for block in c.blocked_by)
        }

    def reached(self, done: Container[str]) -> tuple[set[str], set[str]]:
        """The people and links these changes touch, for the Undo step."""
        people: set[str] = set()
        links: set[str] = set()
        for change_id, operation in self.operations.items():
            if change_id not in done:
                continue
            match operation:
                case SetDetail(person=person):
                    people.add(person)
                case AddLink(a=a, b=b):
                    people |= {a, b}
                case Siblings(children=children):
                    people |= set(children)
                case FillIn(placeholder=placeholder, parent=parent, children=children):
                    people |= {placeholder, parent, *children}
                case Unlink(link=link) | Relink(link=link):
                    links.add(link)
                case Order(parents=parents, children=children):
                    people |= set(parents) | set(children)
                case _:
                    pass
        return people, links


# --- Details -----------------------------------------------------------------------------------


def _detail(props: Mapping[str, Any], name: str) -> object:
    """One detail as the app holds it: a PartialDate, a Place, a Gender, text or yes/no. An
    empty one is None. Raises ValueError for a date that isn't one."""
    if name in ("birth_date", "death_date"):
        return date_from_props(name.removesuffix("_date"), props)
    if name in ("birth_place", "death_place", "residence"):
        place = place_from(
            "residence" if name == "residence" else name.removesuffix("_place"), props
        )
        return None if place is None or place.is_empty else place
    if name == "gender":
        return Gender(props.get("gender") or Gender.UNKNOWN)
    if name == "living":
        return props.get("living")
    value = props.get(name)
    if not isinstance(value, str):
        return None
    return " ".join(value.split()) if name == "full_name" else value.strip() or None


def _detail_or_none(props: Mapping[str, Any], name: str) -> object:
    try:
        return _detail(props, name)
    except ValueError:
        return None


def _empty(value: object) -> bool:
    return value is None or value == "" or value == Gender.UNKNOWN


def _said(value: object) -> str:
    """A detail as the review shows it, as an import does; a place with its address and
    postcode first, so a change to them shows."""
    if not isinstance(value, Place):
        return shown(value)
    house = value.address or ""
    if value.postcode and value.postcode not in house:
        house = f"{house} {value.postcode}".strip()
    return ", ".join(part for part in (house, shown(value)) if part)


def _as_before(value: object) -> object:
    """A detail as a computer before 0.8.0 holds it: a place by its town, state and
    country alone."""
    if not isinstance(value, Place):
        return value
    place = Place(town=value.town, state=value.state, country=value.country)
    return None if place.is_empty else place


def detail_props(name: str, value: Any) -> Props:
    """A detail as the properties that hold it; an empty one clears them."""
    if name in ("birth_date", "death_date"):
        return date_props(name.removesuffix("_date"), value)
    if name in ("birth_place", "death_place"):
        return place_props(name.removesuffix("_place"), value)
    if name == "residence":
        return place_props("residence", value)
    if name == "gender":
        return {"gender": Gender(value or Gender.UNKNOWN).value}
    return {name: value}


def new_person_props(data: PersonInput) -> Props:
    """All a new person holds, from the details they sent, as the app's own create makes it."""
    props: Props = {
        "full_name": data.full_name,
        "nickname": data.nickname,
        "title": data.title,
        "name_jawi": data.name_jawi,
        "gender": data.gender.value,
        "burial_place": data.burial_place,
        "living": data.living,
        "lives_with": data.lives_with,
        "occupation": data.occupation,
        "notes": data.notes,
        "placeholder": False,
        "has_photo": False,
        "photo_version": 0,
    }
    props |= date_props("birth", data.birth_date)
    props |= place_props("birth", data.birth_place)
    props |= date_props("death", data.death_date)
    props |= place_props("death", data.death_place)
    props |= place_props("residence", data.residence)
    return props


# --- Stories -----------------------------------------------------------------------------------


def _story_text(story: Mapping[str, Any] | None) -> str:
    """A story as biography.md holds it, whichever side it's from: "" for none."""
    if not story:
        return ""
    return join_sources(str(story.get("story") or ""), list(story.get("sources") or []))


def _file_text(text: str | None) -> str:
    """The tree's biography.md, written the way the app writes it, to compare like with like."""
    if not text:
        return ""
    story, sources = split_sources(text)
    return join_sources(story, sources)


def without_said(text: str) -> tuple[str, list[Said]]:
    """A story as biography.md holds it, and what people say about them apart: each
    piece of words is compared on its own, by whose it is."""
    story, sources = split_sources(text)
    story, said = split_said(story)
    return join_sources(story, sources), said


def with_said(text: str, said: list[Said]) -> str:
    """A story without what people say about them, with it put back."""
    story, sources = split_sources(text)
    return join_sources(join_said(story, said), sources)


def _excerpt(text: str, other: str = "") -> str:
    """Some of a story for the review: its start; or, of one changed from `other`, from just
    before where they part, or a change further on would seem none at all."""
    flat, against = (" ".join(split_sources(each)[0].split()) for each in (text, other))
    if flat == against:  # their Sources alone
        flat, against = " ".join(text.split()), " ".join(other.split())
    apart = len(commonprefix([flat, against]))
    start = flat.rfind(" ", 0, apart - _BEFORE) + 1 if apart > _EXCERPT // 2 else 0
    some = flat[start : start + _EXCERPT - 1].rstrip() if len(flat) - start > _EXCERPT else None
    return ("…" if start else "") + (f"{some}…" if some else flat[start:])


def _whole(text: str) -> str:
    """The whole of a text the review shows only some of, for the keeper to read before it comes
    in; "" for one it shows all of."""
    return text.strip() if len(" ".join(text.split())) > _EXCERPT else ""


def _ranked(orders: list[Any]) -> bool:
    """Birth orders all recorded, each after the one before."""
    return all(order is not None for order in orders) and all(a < b for a, b in pairwise(orders))


def _in_order(people: Mapping[str, Props], them: list[str]) -> list[str]:
    """Brothers and sisters by the birth order they have there; those without it last."""
    return sorted(them, key=lambda pid: ((people.get(pid) or {}).get("birth_order") or _LAST, pid))


def _names(names: list[str]) -> str:
    if len(names) <= 2:
        return " and ".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


# --- The comparison ----------------------------------------------------------------------------


_TAKEN_OUT = "Taken out of the tree since, so what was changed about them is left out."


class _Planner:
    def __init__(
        self,
        base: Base,
        returned: Returned,
        tree: TreeNow,
        answers: Mapping[str, str],
        sender: Sender | None = None,
    ) -> None:
        self.base = base
        self.tree = tree
        self.returned = returned = self._as_they_are(returned)
        self.sender = sender
        self.answers = answers
        self.ids = dict(base.ids)
        self.changes: list[ImportChange] = []
        self.questions: list[ImportQuestion] = []
        self.left_out: list[ImportLeftOut] = []
        # Their links, the same shape as the base's: {id, type, source, target, kind, status}
        self.links: dict[str, Props] = {}
        for lid, sent in returned.links.items():
            both = (str(sent.source), str(sent.target))
            if all(end in returned.people for end in both):
                self.links[lid] = sent.model_dump(mode="json")
            else:  # the app never sends one
                who = next((end for end in both if end in returned.people), None)
                self.leave_out(
                    self.name(who) if who else "A link", "", "Linked to someone who wasn't sent."
                )
        self.second_look: list[ImportSecondLook] = []
        self.operations: dict[str, Operation] = {}
        self.look = Tree(list(tree.people.values()), tree.links, tree.kinds)
        self.new: set[str] = set()  # their ids of people they add
        self.removing: set[str] = set()  # their ids of people they take out
        self.values: dict[str, dict[str, object]] = {}  # each returned person's details, read
        self.parent_links: dict[tuple[str, str], Props] = {}
        self.spouse_links: dict[frozenset[str], Props] = {}
        for link in tree.links:
            ends = (str(link["source"]), str(link["target"]))
            if link["type"] == "parent":
                self.parent_links[ends] = link
            else:
                self.spouse_links[frozenset(ends)] = link

    # --- Who is who ---

    def _as_they_are(self, returned: Returned) -> Returned:
        """What was sent, with nobody real in the tree, or as their changes started, called an
        unknown parent: the app never does, and what's changed about one isn't looked at."""

        def real(pid: str) -> bool:
            known = self.tree.people.get(self.base.ids.get(pid, pid)) or self.base.people.get(pid)
            return known is not None and not known.get("placeholder")

        shammed = {
            pid: person.model_copy(update={"placeholder": False})
            for pid, person in returned.people.items()
            if person.placeholder and real(pid)
        }
        return (
            dataclasses.replace(returned, people=returned.people | shammed) if shammed else returned
        )

    def tid(self, pid: str) -> str:
        """Someone of theirs, by their id in the tree."""
        return self.ids.get(pid, pid)

    def name(self, pid: str) -> str:
        """Their name in the tree, whatever they were called there: a change to it is a line of
        its own, and no other line can say it's about someone else. Someone the tree doesn't
        have, as sent; or as their changes started."""
        if (props := self.tree.people.get(self.tid(pid))) is not None:
            return str(props["full_name"])
        if (person := self.returned.people.get(pid)) is not None:
            return "an unknown parent" if person.placeholder else person.full_name
        record = self.base.people.get(pid)
        return str(record["full_name"]) if record is not None else "someone"

    def gender(self, pid: str) -> Gender:
        if (person := self.returned.people.get(pid)) is not None:
            return person.gender
        props = self.tree.people.get(self.tid(pid)) or {}
        return Gender(props.get("gender") or Gender.UNKNOWN)

    def _eldest_first(self, pid: str) -> tuple[int, int, str]:
        person = self.returned.people.get(pid)
        if person is None:
            return (_LAST, _LAST, self.name(pid))
        return (person.birth_year or _LAST, person.birth_order or _LAST, person.full_name)

    def in_tree(self, pid: str) -> Props | None:
        return self.tree.people.get(self.tid(pid))

    def both(self, whose: str, what: str) -> bool:
        """Whether the computer says the keeper changed this too, before it took the keeper's
        in beneath its own: a clash, though what it's compared with holds the keeper's."""
        return f"{whose}:{what}" in self.returned.clashes

    def add(self, change: ImportChange, operation: Operation) -> None:
        self.changes.append(change)
        self.operations[change.id] = operation

    def leave_out(self, who: str, what: str, why: str) -> None:
        self.left_out.append(ImportLeftOut(row=None, column=who, written=what, why=why))

    def needs_of(self, *people: str) -> list[str]:
        return [f"add:{pid}" for pid in dict.fromkeys(people) if pid in self.new]

    def blocked_of(self, *people: str) -> list[str]:
        return [f"remove:{pid}" for pid in dict.fromkeys(people) if pid in self.removing]

    # --- People ---

    def _read(self, person: ReturnedPerson) -> None:
        """Their details as the app would take them; what it can't is left out."""
        props = person.model_dump(mode="json")
        values: dict[str, object] = {}
        for name, label in _DETAILS.items():
            if name == "death_place" and not death_places():
                # Unshown, so not brought in unseen: from a computer before 0.8.2,
                # left out, as your answer of 15 Oct 2026 has it.
                continue
            try:
                values[name] = _detail(props, name)
            except ValueError:
                self.leave_out(
                    person.full_name,
                    label,
                    f"The {label.lower()} sent for them isn't one the app can read.",
                )
        try:
            PersonInput.model_validate({k: v for k, v in values.items() if v is not None})
        except ValidationError as error:
            for problem in error.errors():
                name = str(problem["loc"][0]) if problem["loc"] else ""
                if name in values:
                    self.leave_out(person.full_name, _DETAILS[name], f"Not kept: {problem['msg']}.")
                    del values[name]
        self.values[str(person.id)] = values

    def _look_alike(self, pid: str) -> str | None:
        """Someone new they sent may be someone already in the tree: ask, as an import does.
        Their id in the tree when you say they are, else None."""
        person = self.returned.people[pid]
        key = name_key(person.full_name)
        birth = self.values[pid].get("birth_date")
        born = birth if isinstance(birth, PartialDate) else None
        look = self.look
        exact = [p for p in look.by_key.get(key, []) if dates_agree(look.born[p], born)]
        near: list[str] = []
        if len(bones := skeleton(key)) >= _SKELETON_AT_LEAST:
            near = [
                p
                for p in look.by_skeleton.get(bones, [])
                if p not in exact and dates_agree(look.born[p], born)
            ]
        candidates = (exact + near)[:_MOST_OPTIONS]
        if not candidates:
            return None
        year = born.year if born is not None else None

        def born_in(p: str) -> int | None:
            date = look.born[p]
            return date.year if date is not None else None

        default = (
            f"person:{exact[0]}"
            if len(exact) == 1 and year and born_in(exact[0]) == year
            else "new"
        )
        options = [
            ImportOption(
                id=f"person:{p}",
                label=f"The same person: {look.name(p)}",
                detail=look.describe(p) or None,
            )
            for p in candidates
        ] + [ImportOption(id="new", label="Someone new")]
        qid = f"same:{pid}"
        chosen = self.answers.get(qid)
        answer = chosen if chosen in {option.id for option in options} else default
        alike = " or ".join(
            f"{look.name(p)} (b. {born_in(p)})" if born_in(p) else look.name(p)
            for p in candidates[:3]
        )
        self.questions.append(
            ImportQuestion(
                id=qid,
                row=None,
                column="Someone new",
                written=person.full_name + (f", b. {year}" if year else ""),
                kind="same_person",
                text=f"Looks like {alike}, already in the tree.",
                options=options,
                answer=answer,
            )
        )
        return answer.removeprefix("person:") if answer.startswith("person:") else None

    def _details(self, pid: str, now: Props, then: Props | None) -> None:
        """What they changed about someone in the tree, detail by detail. `then` is them as
        their changes started; None when they didn't start with them, so it can't say what they
        changed: then what they say differently waits for your tick, and blanks say nothing."""
        tid = self.tid(pid)
        values = self.values[pid]
        older = not self.returned.addresses  # a computer before 0.8.0
        for detail, label in _DETAILS.items():
            if detail not in values:
                continue  # it couldn't be read: left out
            if older and detail in _SINCE_ADDRESSES:
                continue  # it doesn't say
            after = values[detail]
            tree = _detail_or_none(now, detail)
            before = _detail_or_none(then, detail) if then is not None else None
            # From a computer before 0.8.0, a place is compared as it holds it: by its town,
            # state and country. What it doesn't say isn't taken away.
            sent, held, was = (after, tree, before)
            if older:
                sent, held, was = _as_before(after), _as_before(tree), _as_before(before)
                if isinstance(after, Place) and (tree is None or isinstance(tree, Place)):
                    after = after.over(tree)
            if then is not None and sent == was:
                continue  # unchanged there
            if then is None and _empty(sent):
                continue  # a blank in someone it didn't start with says nothing
            if sent == held:
                continue  # the tree says so already
            if detail == "living" and after is None:
                continue  # worked out from the dates
            known = then is not None
            clash = known and (held != was or self.both(pid, detail))
            props = detail_props(detail, after)
            self.add(
                ImportChange(
                    id=f"set:{tid}:{detail}",
                    kind="set",
                    row=None,
                    person=UUID(tid),
                    name=str(now["full_name"]),
                    column=label,
                    before=_said(tree),
                    after=_said(after),
                    clash=clash,
                    unsure=not known,
                    ticked=known and not clash,
                ),
                SetDetail(tid, detail, props, {key: now.get(key) for key in props}),
            )

    def _new_person(self, pid: str) -> None:
        values = self.values[pid]
        try:
            data = PersonInput.model_validate({k: v for k, v in values.items() if v is not None})
        except ValidationError:
            self.leave_out(self.name(pid), "", "Their name can't be read, so they're left out.")
            return
        self.new.add(pid)
        about = [
            f"b. {data.birth_date.year}" if data.birth_date and data.birth_date.year else "",
            shown(data.birth_place),
            # The rest of what they hold, all of it: it comes in with them.
            *(
                f"{label}: {said}"
                for name, label in _DETAILS.items()
                if name not in ("full_name", "gender", "birth_date", "birth_place")
                and (said := _said(values.get(name)))
            ),
        ]
        self.add(
            ImportChange(
                id=f"add:{pid}",
                kind="add_person",
                row=None,
                name=data.full_name,
                detail=" · ".join(part for part in about if part) or None,
                ticked=True,
            ),
            AddPerson(pid, props={"id": pid, **new_person_props(data)}),
        )

    def _people(self) -> None:
        base, returned = self.base, self.returned
        for person in returned.people.values():
            if not person.placeholder:
                self._read(person)
        for pid in sorted(returned.people.keys() - base.people.keys()):
            if returned.people[pid].placeholder:
                continue  # an unknown parent comes with the links it stands for (_siblings)
            if self.in_tree(pid) is None and (same := self._look_alike(pid)) is not None:
                self.ids[pid] = same
            now = self.in_tree(pid)
            if now is None:
                self._new_person(pid)
            elif not now.get("placeholder"):
                # Someone their changes didn't start with, but the tree has.
                self._details(pid, now, None)
        for pid in sorted(returned.people.keys() & base.people.keys()):
            if returned.people[pid].placeholder:
                continue
            now = self.in_tree(pid)
            if now is not None:
                self._details(pid, now, base.people[pid])
            elif (
                any(
                    self.values[pid].get(d) != _detail_or_none(base.people[pid], d)
                    for d in self.values[pid]
                )
                or self._story_changed(pid)
                or self._photo_versions(pid)[0] != self._photo_versions(pid)[1]
            ):
                self.leave_out(self.name(pid), "", _TAKEN_OUT)
        for pid in sorted(base.people.keys() - returned.people.keys()):
            if base.people[pid].get("placeholder"):
                continue  # an unknown parent goes with its links, or is filled in
            now = self.in_tree(pid)
            if now is None:
                continue  # gone from both
            self.removing.add(pid)
            tid = self.tid(pid)
            self.add(
                ImportChange(
                    id=f"remove:{pid}",
                    kind="remove_person",
                    row=None,
                    person=UUID(tid),
                    name=str(now["full_name"]),
                    detail=(self.look.describe(tid) or None) if tid in self.look.props else None,
                    removes=True,
                    ticked=False,
                ),
                Remove(tid),
            )

    # --- Links ---

    def _words(self, link_type: str, a: str, b: str, kind: str, status: SpouseStatus) -> str:
        """ "father of Siti", "married to Ali": from the first person's side."""
        other = self.name(b)
        if link_type == "spouse":
            return _SPOUSE_WORDS[status].format(other)
        definition = self.tree.kinds.get(kind)
        label = definition.parent_label.for_gender(self.gender(a)) if definition else "parent"
        return f"{label} of {other}"

    def _kind_label(self, kind: str | None) -> str:
        definition = self.tree.kinds.get(kind or BIOLOGICAL)
        return definition.label.lower() if definition else str(kind)

    def _tree_link(self, link_type: str, a: str, b: str) -> Props | None:
        if link_type == "parent":
            return self.parent_links.get((self.tid(a), self.tid(b)))
        return self.spouse_links.get(frozenset((self.tid(a), self.tid(b))))

    @staticmethod
    def _by_parent(links: Mapping[str, Props]) -> dict[str, list[Props]]:
        """Each parent's links to their children."""
        found: dict[str, list[Props]] = defaultdict(list)
        for link in links.values():
            if link["type"] == "parent":
                found[str(link["source"])].append(link)
        return found

    def _fill_ins(self) -> set[str]:
        """Unknown parents they filled in: gone from theirs, with a new parent standing where
        they stood for each of their children. Returns the links that stand for it."""
        base, returned = self.base, self.returned
        started = self._by_parent(base.links)
        # The parent links they made, by parent and by child, each in the order of their ids.
        made_new = {lid: self.links[lid] for lid in sorted(self.links.keys() - base.links.keys())}
        by_parent = self._by_parent(made_new)
        by_child: dict[str, list[Props]] = defaultdict(list)
        for link in made_new.values():
            if link["type"] == "parent":
                by_child[str(link["target"])].append(link)
        used: set[str] = set()
        for placeholder in sorted(base.people.keys() - returned.people.keys()):
            if not base.people[placeholder].get("placeholder"):
                continue
            theirs = started.get(placeholder, [])
            children = [str(link["target"]) for link in theirs if link["target"] in returned.people]
            if not children:
                continue
            found: tuple[str, list[str]] | None = None
            for link in by_child.get(children[0], []):
                parent = str(link["source"])
                if returned.people[parent].placeholder:
                    continue
                made = [
                    str(other["id"])
                    for other in by_parent[parent]
                    if str(other["target"]) in children
                ]
                if {str(self.links[other]["target"]) for other in made} == set(children):
                    found = (parent, made)
                    break
            if found is None:
                continue
            parent, made = found
            used |= {str(link["id"]) for link in theirs} | set(made)
            who = _names([self.name(child) for child in children])
            now = self.in_tree(placeholder)
            if now is None or not now.get("placeholder"):
                self.leave_out(
                    self.name(parent),
                    "",
                    f"The unknown parent of {who} was filled in with them, but has been "
                    "filled in or taken out in the tree since.",
                )
                continue
            self.add(
                ImportChange(
                    id=f"fill:{placeholder}",
                    kind="fill_in",
                    row=None,
                    person=UUID(self.tid(placeholder)),
                    name=self.name(parent),
                    detail=f"fills in the unknown parent of {who}",
                    needs=self.needs_of(parent, *children),
                    blocked_by=self.blocked_of(parent),
                    ticked=True,
                ),
                FillIn(
                    self.tid(placeholder),
                    self.tid(parent),
                    tuple(self.tid(child) for child in children),
                ),
            )
        return used

    def _siblings(self) -> set[str]:
        """Brothers and sisters they joined under an unknown parent of their own. Returns
        the links that stand for it."""
        base, returned = self.base, self.returned
        used: set[str] = set()
        theirs = self._by_parent(self.links)
        for placeholder in sorted(returned.people.keys() - base.people.keys()):
            if not returned.people[placeholder].placeholder:
                continue
            links = sorted(
                theirs.get(placeholder, []),
                key=lambda link: self._eldest_first(str(link["target"])),
            )
            used |= {str(link["id"]) for link in links}
            children = [str(link["target"]) for link in links]
            if len(children) < 2:
                continue
            genders = {self.gender(child) for child in children}
            one = genders.pop() if len(genders) == 1 else None
            what = {Gender.MALE: "brothers", Gender.FEMALE: "sisters"}.get(
                one or Gender.UNKNOWN, "brothers and sisters"
            )
            self.add(
                ImportChange(
                    id=f"siblings:{placeholder}",
                    kind="add_link",
                    row=None,
                    name=_names([self.name(child) for child in children]),
                    detail=f"{what}, their parents not known yet",
                    needs=self.needs_of(*children),
                    blocked_by=self.blocked_of(*children),
                    ticked=True,
                ),
                Siblings(
                    placeholder,
                    tuple(self.tid(child) for child in children),
                    tuple(str(link["id"]) for link in links),
                ),
            )
        return used

    def _links(self) -> None:
        base, returned = self.base, self.returned
        used = self._fill_ins() | self._siblings()
        gone = {
            pid
            for pid in base.people.keys() - returned.people.keys()
            if not base.people[pid].get("placeholder")
        }
        for lid in sorted(self.links.keys() | base.links.keys()):
            if lid in used:
                continue
            now, then = self.links.get(lid), base.links.get(lid)
            if now is not None and then is None:
                self._new_link(lid, now)
            elif now is None and then is not None:
                if {str(then["source"]), str(then["target"])} & gone:
                    continue  # goes with the person taken out
                self._gone_link(lid, then)
            elif now is not None and then is not None:
                self._changed_link(lid, now, then)

    def _new_link(self, lid: str, link: Props) -> None:
        a, b = str(link["source"]), str(link["target"])
        if self._tree_link(link["type"], a, b) is not None:
            return  # linked in the tree already
        kind = link.get("kind") or BIOLOGICAL
        status = SpouseStatus(link.get("status") or SpouseStatus.MARRIED)
        if link["type"] == "parent" and kind not in self.tree.kinds:
            self.leave_out(
                self.name(a),
                "",
                f"Linked to {self.name(b)} as '{kind}', a kind the app doesn't have here, so "
                "the link is left out.",
            )
            return
        kind = kind if link["type"] == "parent" else ""
        clash = self.both(lid, "link")  # changed there, and taken out here
        self.add(
            ImportChange(
                id=f"link:{lid}",
                kind="add_link",
                row=None,
                name=self.name(a),
                detail=self._words(link["type"], a, b, kind, status),
                clash=clash,
                needs=self.needs_of(a, b),
                blocked_by=self.blocked_of(a, b),
                ticked=not clash,
            ),
            AddLink(link["type"], self.tid(a), self.tid(b), kind, status, lid, link.get("order")),
        )

    def _gone_link(self, lid: str, then: Props) -> None:
        a, b = str(then["source"]), str(then["target"])
        now = self._tree_link(str(then["type"]), a, b)
        if now is None:
            return  # gone from the tree already
        words = self._words(
            str(then["type"]),
            a,
            b,
            str(then.get("kind") or BIOLOGICAL),
            SpouseStatus(then.get("status") or SpouseStatus.MARRIED),
        )
        self.add(
            ImportChange(
                id=f"unlink:{lid}",
                kind="remove_link",
                row=None,
                name=self.name(a),
                detail=f"no longer {words}",
                removes=True,
                ticked=False,
            ),
            Unlink(str(now["id"])),
        )

    def _changed_link(self, lid: str, link: Props, then: Props) -> None:
        a, b = str(link["source"]), str(link["target"])
        was_a, was_b = str(then["source"]), str(then["target"])
        swap = link["type"] == "parent" and (a, b) == (was_b, was_a)
        if (a, b) != (was_a, was_b) and not swap:
            return  # a link is never moved to other people
        kind, was_kind = link.get("kind") or BIOLOGICAL, then.get("kind") or BIOLOGICAL
        status = SpouseStatus(link.get("status") or SpouseStatus.MARRIED)
        was_status = SpouseStatus(then.get("status") or SpouseStatus.MARRIED)
        if not swap and kind == was_kind and status == was_status:
            return
        now = self._tree_link(str(then["type"]), was_a, was_b)
        pair = f"{self.name(a)} and {self.name(b)}"
        if now is None:
            if swap and self._tree_link("parent", a, b) is not None:
                return  # turned round in the tree already
            self.leave_out(pair, "", "Their link was changed, but it's no longer in the tree.")
            return
        compared = (now.get("kind"), now.get("status"))
        if swap:
            label = self._kind_label(kind)
            self.add(
                ImportChange(
                    id=f"relink:{lid}",
                    kind="change_link",
                    row=None,
                    name=pair,
                    column="Which is the parent",
                    before=f"{self.name(b)} is the parent ({label})",
                    after=f"{self.name(a)} is the parent ({label})",
                    ticked=True,
                ),
                Relink(str(now["id"]), None, None, swap=True, was=compared),
            )
        elif link["type"] == "parent":
            tree_kind = now.get("kind") or BIOLOGICAL
            if kind == tree_kind:
                return
            if kind not in self.tree.kinds:
                self.leave_out(pair, "", f"'{kind}' isn't a kind the app has, so it's left out.")
                return
            clash = tree_kind != was_kind or self.both(lid, "link")
            self.add(
                ImportChange(
                    id=f"relink:{lid}",
                    kind="change_link",
                    row=None,
                    name=pair,
                    column="Kind of link",
                    before=self._kind_label(tree_kind),
                    after=self._kind_label(kind),
                    clash=clash,
                    ticked=not clash,
                ),
                Relink(str(now["id"]), kind, None, swap=False, was=compared),
            )
        else:
            tree_status = SpouseStatus(now.get("status") or SpouseStatus.MARRIED)
            if status == tree_status:
                return
            clash = tree_status != was_status or self.both(lid, "link")
            self.add(
                ImportChange(
                    id=f"relink:{lid}",
                    kind="change_link",
                    row=None,
                    name=pair,
                    column="Marriage",
                    before=tree_status.value,
                    after=status.value,
                    clash=clash,
                    ticked=not clash,
                ),
                Relink(str(now["id"]), None, status, swap=False, was=compared),
            )

    # --- Birth order ---

    def _blood_parents(self) -> dict[str, frozenset[str]]:
        """Each child's birth parents, as they have them."""
        found: dict[str, set[str]] = defaultdict(set)
        for link in self.links.values():
            if link["type"] != "parent":
                continue
            definition = self.tree.kinds.get(link.get("kind") or BIOLOGICAL)
            if definition is not None and definition.blood:
                found[str(link["target"])].add(str(link["source"]))
        return {child: frozenset(parents) for child, parents in found.items()}

    def _orders(self) -> None:
        """Brothers and sisters put in a new birth order: a change for each family."""
        base, returned = self.base, self.returned
        families: dict[frozenset[str], list[str]] = defaultdict(list)  # everyone's children
        changed: set[frozenset[str]] = set()  # those with someone in a new place
        blood = self._blood_parents()
        for pid, person in returned.people.items():
            parents = blood.get(pid)
            if person.placeholder or not parents:
                continue
            families[parents].append(pid)
            before = (base.people.get(pid) or {}).get("birth_order")
            if person.birth_order is not None and person.birth_order != before:
                changed.add(parents)
        for parents in sorted(changed, key=sorted):
            children = sorted(
                families[parents],
                key=lambda pid: (returned.people[pid].birth_order or _LAST, self.name(pid)),
            )
            if len(children) < 2:
                continue
            in_tree = [pid for pid in children if self.in_tree(pid) is not None]
            now = {pid: (self.in_tree(pid) or {}).get("birth_order") for pid in in_tree}
            if len(in_tree) == len(children) and _ranked([now[pid] for pid in children]):
                continue  # the tree records this order already
            then = {
                pid: base.people[pid].get("birth_order") for pid in in_tree if pid in base.people
            }
            clash = any(
                now[pid] != order or self.both(pid, "birth_order") for pid, order in then.items()
            )
            tree_order = _in_order({pid: self.in_tree(pid) or {} for pid in in_tree}, in_tree)
            real = sorted(
                (p for p in parents if not returned.people[p].placeholder),
                key=lambda p: (self.gender(p) != Gender.MALE, self.name(p)),
            )
            whose = " & ".join(self.name(p) for p in real) or "an unknown parent"
            self.add(
                ImportChange(
                    id=f"order:{'+'.join(sorted(parents))}",
                    kind="order",
                    row=None,
                    name=f"The children of {whose}",
                    column="Birth order",
                    before=", ".join(self.name(pid) for pid in tree_order),
                    after=", ".join(self.name(pid) for pid in children),
                    clash=clash,
                    needs=self.needs_of(*children),
                    ticked=not clash,
                ),
                Order(
                    frozenset(self.tid(p) for p in parents),
                    tuple(self.tid(pid) for pid in children),
                ),
            )

    # --- Stories and photos ---

    def _story_sent(self, pid: str) -> str:
        story = self.returned.stories.get(pid)
        return _story_text(story.model_dump() if story is not None else None)

    def _story_changed(self, pid: str) -> bool:
        return self._story_sent(pid) != _story_text(self.base.stories.get(pid))

    def _photo_versions(self, pid: str) -> tuple[int | None, int | None]:
        """Someone's photo as the computer sent it, and as it started: None for no photo."""
        person, then = self.returned.people[pid], self.base.people.get(pid) or {}
        return (
            person.photo_version if person.has_photo else None,
            then.get("photo_version") if then.get("has_photo") else None,
        )

    def _stories(self, *, words_only: bool = False) -> None:
        """Each story changed, apart from what people say about them, which is compared a
        piece of words at a time; from a viewer, only that."""
        base, returned = self.base, self.returned
        for pid in sorted(returned.stories.keys() | base.stories.keys()):
            if not self._story_changed(pid) or pid not in returned.people:
                continue  # unchanged, or goes with the person taken out
            sent = self._story_sent(pid)
            before = _story_text(base.stories.get(pid))
            tid = self.tid(pid)
            if pid not in self.new and tid not in self.tree.people:
                if words_only:
                    self.leave_out(self.name(pid), "", _TAKEN_OUT)
                continue  # taken out of the tree since: said so with their details
            was = self.tree.stories.get(tid)
            text, said = without_said(sent)
            then, said_then = without_said(before)
            tree, said_tree = without_said(_file_text(was))
            self._said(pid, tid, said_then, said, said_tree)
            if words_only or text == then or tree == text:
                continue
            clash = pid not in self.new and (tree != then or self.both(pid, "story"))
            pictures = {}
            for picture in sorted(set(pictures_in(text)) - set(pictures_in(then))):
                address = f"/api/persons/{pid}/media/{picture}"
                if returned.picture(address) is None:
                    self.second_look.append(
                        ImportSecondLook(
                            row=None,
                            message=f"A picture in {self.name(pid)}'s story wasn't sent, so "
                            "the story comes in without it.",
                        )
                    )
                else:
                    pictures[picture] = address
            what = "written" if not tree else ("taken out" if not text else "changed")
            self.add(
                ImportChange(
                    id=f"story:{pid}",
                    kind="story",
                    row=None,
                    person=UUID(tid),
                    name=self.name(pid),
                    column="Life story",
                    before=_excerpt(tree, text) if tree else "",
                    after=_excerpt(text, tree) if text else "",
                    whole=_whole(text),
                    detail=what,
                    clash=clash,
                    removes=not text,
                    needs=self.needs_of(pid),
                    ticked=not clash and bool(text),
                ),
                Story(tid, text, was, pictures),
            )

    def _said(
        self, pid: str, tid: str, then: list[Said], sent: list[Said], tree: list[Said]
    ) -> None:
        """What people say about them, as the computer sent it: each piece of words it
        wrote, changed or took back, if they're its own, written on it. Anyone else's words
        it changed are left out: only their own computer, or the keeper, may."""
        before = {said.id: said for said in then}
        after = {said.id: said for said in sent}
        now = {said.id: said for said in tree}
        sender = self.sender
        for count, said_id in enumerate(
            [*after, *(said_id for said_id in before if said_id not in after)]
        ):
            old, new = before.get(said_id), after.get(said_id)
            if old == new:
                continue
            words = new or old
            if words is None:
                continue
            if new is not None and (
                count >= _SAID_MOST or len(new.text) > _SAID_WORDS or len(new.writer) > _SAID_WRITER
            ):
                self.left_out.append(
                    ImportLeftOut(
                        row=None,
                        column=self.name(pid),
                        written=f"What {new.writer[:_EXCERPT] or 'someone'} says about them",
                        why="Those words are longer than the app takes, or more than it takes "
                        "about one person.",
                    )
                )
                continue
            own = (
                sender is not None
                and words.device == sender.device
                and (old is None or new is None or old.device == new.device)
            )
            if not own:
                self.left_out.append(
                    ImportLeftOut(
                        row=None,
                        column=self.name(pid),
                        written=f"What {words.writer[:_EXCERPT] or 'someone'} says about them",
                        why="Those words were written on another computer: only it can change "
                        "them or take them back.",
                    )
                )
                continue
            current = now.get(said_id)
            if (old is None and current is not None) or (new is None and current is None):
                continue  # here already, or gone already
            clash = old is not None and current != old  # changed or taken out here since
            what = "written" if old is None else ("taken back" if new is None else "changed")
            self.add(
                ImportChange(
                    id=f"said:{pid}:{said_id}",
                    kind="said",
                    row=None,
                    person=UUID(tid),
                    name=self.name(pid),
                    column="What people say",
                    before=_excerpt(old.text, new.text if new else "") if old else "",
                    after=_excerpt(new.text, old.text if old else "") if new else "",
                    whole=_whole(new.text) if new else "",
                    detail=what,
                    by=words.writer,
                    clash=clash,
                    needs=self.needs_of(pid),
                    ticked=not clash,
                ),
                Words(tid, said_id, new, current),
            )

    def _photos(self) -> None:
        returned = self.returned
        for pid in sorted(returned.people):
            person = returned.people[pid]
            if person.placeholder:
                continue
            now_version, then_version = self._photo_versions(pid)
            both = self.both(pid, "photo")
            if now_version == then_version and not both:
                continue
            tid = self.tid(pid)
            if pid not in self.new and tid not in self.tree.people:
                continue  # taken out of the tree since: said so with their details
            tree = self.tree.people.get(tid) or {}
            tree_version = tree.get("photo_version") if tree.get("has_photo") else None
            clash = pid not in self.new and (tree_version != then_version or both)
            chosen = returned.photos.get(pid)
            if person.has_photo and chosen is not None:
                self.add(
                    ImportChange(
                        id=f"photo:{pid}",
                        kind="photo",
                        row=None,
                        person=UUID(tid),
                        name=self.name(pid),
                        column="Photo",
                        detail="replaced" if tree_version is not None else "added",
                        clash=clash,
                        needs=self.needs_of(pid),
                        ticked=not clash,
                    ),
                    Photo(
                        tid,
                        chosen.display,
                        chosen.crop,
                        f"/api/persons/{pid}/photo/avatar?size=128",
                        tree_version,
                    ),
                )
            elif not person.has_photo and then_version is not None and tree_version is not None:
                self.add(
                    ImportChange(
                        id=f"photo:{pid}",
                        kind="photo",
                        row=None,
                        person=UUID(tid),
                        name=self.name(pid),
                        column="Photo",
                        detail="taken out",
                        clash=clash,
                        removes=True,
                        ticked=False,
                    ),
                    Photo(tid, None, None, None, tree_version),
                )

    def plan(self) -> ReturnedPlan:
        sender = self.sender
        if sender is not None and sender.words_only:
            # A viewer's computer: its words alone are looked at. Anything else it sent
            # is said to be left out, unlooked at.
            self._stories(words_only=True)
            unasked = _Planner(
                self.base, self.returned, self.tree, {}, Sender(sender.device, sender.name)
            ).plan()
            others = [c for c in unasked.changes if c.kind != "said"] + unasked.questions
            if others:
                self.left_out.append(
                    ImportLeftOut(
                        row=None,
                        column=sender.name,
                        written=f"{len(others)} other changes",
                        why="A viewer's computer sends only its words about people, so the "
                        "rest isn't taken.",
                    )
                )
        else:
            self._people()
            self._links()
            self._orders()
            self._stories()
            self._photos()
        return ReturnedPlan(
            changes=self.changes,
            questions=self.questions,
            left_out=self.left_out,
            second_look=self.second_look,
            operations=self.operations,
            ids={pid: tid for pid, tid in self.ids.items() if pid != tid},
        )


def plan_returned(
    base: Base,
    returned: Returned,
    tree: TreeNow,
    answers: Mapping[str, str],
    sender: Sender | None = None,
) -> ReturnedPlan:
    return _Planner(base, returned, tree, answers, sender).plan()
