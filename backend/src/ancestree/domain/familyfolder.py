"""The family folder, as the app shows it."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
]
Role = Literal["keeper", "trusted", "contributor", "viewer", "removed"]
Choosable = Literal["trusted", "contributor", "viewer"]
# What stood in the last round's way, as a code. A list the pages' types are made from, so one
# they look for that's never said, or one renamed here alone, fails the checks.
Trouble = Literal[
    "",  # nothing did
    "offline",
    "certificate",  # Google reached, but not its certificate checked (0.8.6)
    "signed_out",
    "project",  # the family's Google project has gone, or no longer has this client
    "lost",  # the family folder gone from Drive
    "foreign",  # a family folder made through another Google project
    "problem",  # anything else: `problem` says what
    # And though the round went through:
    "files",  # photos or stories lost here, whose copies aren't here
    "behind",  # a relative's computer that the family's record went on without
]


class FolderMember(BaseModel):
    """A computer in the family."""

    device: str
    name: str  # as its owner named it, such as "Salmah's laptop"
    role: Role
    email: str  # the Google account it signed in with; empty if not known yet
    you: bool  # this computer
    # The keeper's view: another of the keeper's own computers, on its Google account;
    # and allowed to invite and let in for it.
    own: bool = False
    helps: bool = False


class FolderAsking(BaseModel):
    """A computer asking to join: its code should match the one its owner reads out."""

    device: str
    name: str
    email: str
    code: str


class FolderAnswer(BaseModel):
    """The keeper's answer to the changes this computer sent."""

    proposal: int
    left_out: list[str]  # what wasn't taken, as the keeper's review named it
    note: str  # the keeper's own words, if any


class FolderChanges(BaseModel):
    """A relative's computer with changes waiting for the keeper's review."""

    device: str
    name: str
    email: str
    role: Role
    proposal: int  # which of its proposals: the newest, standing for those before it
    sent_at: datetime
    changed: int = 0  # the people and links it changed, as it counted them
    words_only: bool = False  # a viewer's: only its words about people are taken


class RoleChanged(BaseModel):
    """The keeper gave this computer another role, until its owner has seen so."""

    role: Role
    backup: str  # the backup of what it changed and hadn't sent, if it made one


Afterwards = Literal["trusted", "contributor", "viewer", "leave"]


class OfferMade(BaseModel):
    """The keeper's offer of the family to another of its computers, while it stands."""

    device: str
    name: str  # the computer offered it, as its owner named it
    after: Afterwards  # what this computer becomes once it's taken
    made: datetime


class OfferHere(BaseModel):
    """The family offered to this computer by its keeper, to accept or turn down."""

    keeper: str  # the keeper's computer, as its owner named it
    made: datetime
    own: bool  # a computer of the keeper's own: no move in Drive, and the same recovery code


class HandedOver(BaseModel):
    """The family this computer kept, handed to another, until its owner has seen so."""

    to: str  # the new keeper's computer, as its owner named it
    role: Role  # what this computer is now


class Helped(BaseModel):
    """What the keeper's computer did with one of its own other computers' instructions."""

    action: str = ""  # "let_in" or "invited"; empty for one that couldn't be read
    name: str  # the computer it was about, or the account invited
    done: bool
    why: str = ""  # why not, in plain words
    by: str = ""  # the computer that asked: on the keeper's computer
    at: datetime | None = None


class HelpingView(BaseModel):
    """On another of the keeper's own computers, allowed to invite and let in for it."""

    keeper: str  # the keeper's computer's name
    running: bool  # it said so lately: within a quarter of an hour
    looked: datetime | None  # when it last did
    waiting: list[str] = Field(default_factory=list)  # asked to let in, not done yet
    done: list[Helped] = Field(default_factory=list)


class FamilyFolderStatus(BaseModel):
    available: bool  # this family has a Google client to sign in with (0.4.0: its own project's)
    email: str | None  # the Google account signed in, if one is
    signing_in: bool  # a sign-in is waiting for Google's answer
    setup: Literal["keeper", "member"] | None
    family: str  # the family's name; empty until known
    role: Role | Literal["waiting"] | None  # this computer's, once it has asked or started
    code: str | None  # while waiting to be let in: the code to read to the keeper
    members: list[FolderMember] = Field(default_factory=list)
    asking: list[FolderAsking] = Field(default_factory=list)  # the keeper's to answer
    last_sync: datetime | None
    received: datetime | None  # when the family last arrived here, on a relative's
    problem: str  # what's in the way, in plain words; empty if nothing
    recovery_code: str | None  # the keeper's, once, just after the family is started
    # A relative's: the people and links it changed that wait for the keeper, when it
    # last sent them, and the keeper's answers not yet seen here.
    pending: int = 0
    sent_at: datetime | None = None
    answers: list[FolderAnswer] = Field(default_factory=list)
    changes: list[FolderChanges] = Field(default_factory=list)  # the keeper's to review
    # 0.3.1: this computer's part can't be opened here (kept by another Windows user, or on
    # another computer); another computer keeps the family now, so this keeper's stopped; and
    # whether this computer may leave its family folder.
    broken: bool = False
    replaced: bool = False
    may_leave: bool = False
    # 0.4.0: the family's own Google project, by name; whether it came with a keeper's
    # invitation; and whether an invitation is waiting for this computer to ask to join.
    project: str = ""
    project_invited: bool = False
    invited: bool = False
    # 0.4.0: a round under way; when the last was tried, through or not; and, on the keeper's
    # computer, when a change was last published.
    syncing: bool = False
    tried: datetime | None = None
    through: bool = False  # the last round went through: `problem`, if any, is only a note
    trouble: Trouble = ""  # what stood in its way, or, though it went through, what's missing
    # 0.4.0: the last round found the family folder gone from Drive; the keeper is moving it
    # to another Google account or project; and the old one is still in Drive after a move.
    lost: bool = False
    moving: bool = False
    old_folder_left: bool = False
    published: datetime | None = None
    role_changed: RoleChanged | None = None  # a relative's
    offer_made: OfferMade | None = None  # the keeper's
    offer_here: OfferHere | None = None  # a relative's
    handed: HandedOver | None = None  # the old keeper's, as a relative
    helping: HelpingView | None = None  # another of the keeper's own, allowed to help
    # The keeper's, brought back by its recovery code or taken over, or whose database was lost:
    # the family is still to arrive here, and takes the place of what's here when it does.
    coming_back: bool = False
    helped: list[Helped] = Field(default_factory=list)  # the keeper's, newest first
    # The keeper's: when a trusted computer's changes last came in by themselves, since
    # AncesTree started. What's shown is out of date then.
    came_in: datetime | None = None


class SignInStarted(BaseModel):
    url: str  # Google's page, to open in the browser


class SharedFolder(BaseModel):
    """A family folder someone has shared with this Google account."""

    id: str
    owner: str  # the keeper's Google account


class StartFamily(BaseModel):
    family: Name  # "Keluarga Contoh": never written in the clear
    computer: Name  # this computer, as the family will see it
    # 0.4.0: start it although this Google account's Drive holds another family's folder.
    another: bool = False


class JoinFamily(BaseModel):
    folder: str | None = None  # none: the family the invitation names (0.4.0)
    computer: Name


class ProjectFile(BaseModel):
    """The family's own Google project (0.4.0): the file Google's console gives for its client
    of the Desktop app type, as text."""

    client: Annotated[str, StringConstraints(max_length=20_000)]
    # The keeper moving the family folder into this other project: the rebuild follows.
    moving: bool = False


class InvitationText(BaseModel):
    """A keeper's invitation, pasted on a relative's computer (0.4.0)."""

    invitation: Annotated[str, StringConstraints(max_length=10_000)]
    # Moving a computer already in the family to the project it names, once shown (0.4.2).
    confirm: bool = False


class InvitationMade(BaseModel):
    """The family's invitation, for its keeper to send (0.4.0)."""

    invitation: str
    project: str


class Admit(BaseModel):
    device: str
    role: Choosable


class ChangeRole(BaseModel):
    """Another role for a computer let in already."""

    device: str
    role: Choosable


class OfferFamily(BaseModel):
    """The family offered to another of its computers, and what this one becomes."""

    device: str
    after: Afterwards = "trusted"


class OneComputer(BaseModel):
    device: str


class Helper(BaseModel):
    """Another of the keeper's own computers allowed to invite and let in for it, or not."""

    device: str
    allowed: bool


class Invite(BaseModel):
    email: Email


class Recover(BaseModel):
    folder: str | None = None  # none: the one family folder in this account's Drive
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=60)]


Answers = dict[Annotated[str, StringConstraints(max_length=100)], str]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class ReviewChanges(BaseModel):
    """The keeper's answers to the look-alike questions, so far."""

    answers: Answers = Field(default_factory=dict, max_length=10_000)


class BringIn(BaseModel):
    """Bring in what's ticked of a computer's changes, with a note for what isn't."""

    proposal: int
    answers: Answers = Field(default_factory=dict, max_length=10_000)
    chosen: list[Annotated[str, StringConstraints(max_length=100)]] | None = Field(
        default=None, max_length=100_000
    )
    note: Note = ""
    sending: Annotated[str, StringConstraints(max_length=64)] = ""  # the one reviewed, as it said


class TurnDown(BaseModel):
    """Take none of a computer's changes, with a note to say why."""

    proposal: int
    note: Note = ""
