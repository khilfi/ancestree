"""The family folder in the app.

One for the app. It holds this computer's part in its family's folder: the Google sign-in, how
the computer takes part (as the keeper, or a relative's), the copy of the folder, and the
spike's computer (computers.py) that reads and writes it. What it keeps lives in
DATA_DIR/familyfolder/, which backups leave out: the keys there are this computer's alone.

The family folder in Drive holds the keeper's files alone, shared for relatives' accounts to
read. A relative's computer writes in a folder of its own, in its own Drive, shared for the
keeper's account to read: its join request, and later what it sends the keeper. Drive won't let
an app change who reaches a folder holding files that app may not change, so with nobody
else's files in it, the keeper's app can share the family folder and stop sharing it within
the permission D41 chose.

Once a minute while the app runs, `sync()`:

- brings down what's new in the family folder in Google Drive and, on the keeper's computer,
  in relatives' own folders;
- on the keeper's computer, puts back whatever of its own went missing, and publishes what
  changed in the family since;
- on a relative's, takes in what the keeper published and, when the family changed, restores
  it here, keeping this computer's own "Me", language and layout, and its own changes on top
  until the keeper has answered them;
- on a relative's that may send changes, sends its family when it changed since: the keeper
  reviews it, as a copy to edit's changes were reviewed;
- sends up what this computer wrote: the keeper's to the family folder, a relative's to its
  own;
- on the keeper's computer, lists the changes waiting from relatives' computers, and brings in
  a trusted computer's unless they clash, take something out or ask about a look-alike; then
  stops sharing the family folder with the accounts it removed.

What Drive can't do just then waits for the next round, with the reason in `problem`. What a
person asks for that Google, Drive or this computer can't do comes back as a plain sentence.

Only one computer keeps the family at a time. One brought back as the keeper with the recovery
code says so in the record at once; the keeper's computer it replaces sees the record move on
without it, and stops publishing (`replaced`), so the record never splits in two.

Since 0.4.0 each family signs in through its own Google project: the keeper gives AncesTree its
client's file, and relatives' computers take it from the keeper's invitation (invitations.py).
Folders in Drive carry the family's id in their names, so one Google account can keep several
families' folders, and a keeper of two never mixes their relatives' computers.

The keeper's computer holds every file of the family folder, so a family folder lost from Drive
is made again from it (`rebuild`), with the same keys and record; the same moves it to another
Google account or project. A relative's computer whose family folder has gone looks for the
same family, by its id and its keeper's signing key, among the folders shared with it, and
follows it there by itself (`_follow`).
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import errno
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from time import monotonic
from typing import Any, Literal

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from ancestree import __version__
from ancestree.domain.biography import lines_ended
from ancestree.domain.familyfolder import (
    Admit,
    BringIn,
    ChangeRole,
    FamilyFolderStatus,
    FolderAnswer,
    FolderAsking,
    FolderChanges,
    FolderMember,
    HandedOver,
    Helped,
    Helper,
    HelpingView,
    Invite,
    JoinFamily,
    OfferFamily,
    OfferHere,
    OfferMade,
    OneComputer,
    Recover,
    ReviewChanges,
    RoleChanged,
    SharedFolder,
    StartFamily,
    Trouble,
    TurnDown,
)
from ancestree.domain.imports import ChangesPreview, ImportDone
from ancestree.domain.plain import plainly
from ancestree.exchange.backup import write_archive
from ancestree.exchange.restore import RESTORING, ChangedMeanwhileError, restore_archive
from ancestree.exchange.returned import ReturnedError, sent_family
from ancestree.familyfolder.changes import (
    UnpackError,
    arranged,
    changed_by_both,
    checked,
    family_to_send,
    gone_with,
    own_changes,
    pack,
    rebased,
    records,
    still_changed,
    unpack,
    with_stories_apart,
)
from ancestree.familyfolder.computers import (
    FAMILY_FOLDER_FILES,
    HANDOVER,
    MAY_SEND,
    SENDS,
    Arrived,
    Keeper,
    Member,
    requested,
)
from ancestree.familyfolder.drive import Drive, DriveError, DriveLike, RemoteFile
from ancestree.familyfolder.entries import (
    Entries,
    build_archive,
    changes_between,
    family_entries,
    lost_files,
    own_settings,
    put_back,
    whole,
)
from ancestree.familyfolder.google import (
    CERTIFICATE,
    CertificateError,
    Client,
    ClientFileError,
    GoogleError,
    NotGoogleError,
    OfflineError,
    ProjectGoneError,
    Session,
    SignedOutError,
    SignIn,
    Tokens,
)
from ancestree.familyfolder.invitations import Invitation, InvitationError
from ancestree.familyfolder.mirror import LARGEST, Mirror
from ancestree.familyfolder.models import (
    FamilyFile,
    Helping,
    Instruction,
    Joined,
    Newcomer,
    Offer,
    Outcome,
    Source,
    TookOver,
    Waiting,
)
from ancestree.familyfolder.protect import ProtectError, read_secret, write_secret
from ancestree.familyfolder.seals import Kind, RefusedError, join_code, recovery_code, unseal
from ancestree.importing.returned import Base
from ancestree.repo.export import export_graph, last_change, made_at
from ancestree.services import returns
from ancestree.services.biography import ON_THIS_COMPUTER
from ancestree.services.biography import told as told_story
from ancestree.services.context import Context, NotFoundError, RuleError, folders_still
from ancestree.services.history import History
from ancestree.storage.biography import BIOGRAPHY, story_text
from ancestree.storage.files import as_kept, moved, read_when_free, taken_away
from ancestree.storage.settings import ask_the_family_folder, mend_settings

FOLDER_NAME = "AncesTree family"
# Since 0.4.0, "<FOLDER_NAME> (<family>)": the family's id, as its family.json has it.
FOLDER_NAMED = re.compile(re.escape(FOLDER_NAME) + r"(?: \(([0-9a-f]{16})\))?")
# Made by the keeper at the start, so no two computers ever make the same one at once.
SUBFOLDERS = ("members", "record", "snapshots", "notes", "files", "recovery")
# A relative's computer's own folder, in its own Drive: "<OWN_FOLDER> (<family>, <computer>)";
# before 0.4.0, "<OWN_FOLDER> (<computer>)".
OWN_FOLDER = f"{FOLDER_NAME} - to the keeper"
OWN_FOLDER_NAMED = re.compile(re.escape(OWN_FOLDER) + r" \((?:([0-9a-f]{16}), )?([0-9a-f]{16})\)")
# The family's own Google client (0.4.0), and an invitation waiting to be joined, in the
# family folder's part of the data folder.
CLIENT = "google-client.bin"
JOINING = "joining.json"
# On a relative's computer: what the keeper changed too since it was changed here, until the
# keeper answers (changes.py's changed_by_both).
CLASHES = "clashes.json"
RESTORING_NOW = (
    "A backup is being restored on this computer: the family goes out once it's done. If this "
    "stays, close AncesTree and open it again."
)
# What relatives' computers write, in their own folders. In each computer's copy, it sits
# beside the family folder's files, as computers.py reads it. Since 0.5.0, what a
# computer says of itself, and a new keeper's word that it took the family. Since 0.8.0,
# another of the keeper's own computers' word to let a computer in.
RELATIVES = ("join/", "inbox/", "about/", "took/", "instructions/")
# What this computer keeps of its part in the family folder, beside its setup.json: the folders,
# and the files.
PART_FOLDERS = ("folder", "computer", "received", "relatives", "sent")
PART_FILES = ("mirror.json", "named.json", "received.json", CLASHES, "recovery-code.bin")
# Another of the keeper's own computers inviting and letting in for it: how often the
# keeper's computer says it runs, in seconds; how long after, the other says it doesn't; and
# how many of the keeper's computer's answers each keeps.
LOOKS_EVERY = 300
RUNNING_WITHIN = 900
HELPED_KEPT = 10
# How often a relative's computer looks whether the family's record goes on in another folder
# than the one it reads, in seconds, and as the app starts; and how many of a folder's newest
# change sets are looked at for one of the keeper's: in the keeper's own folder, the first is.
LOOKS_AGAIN = 24 * 3600
SIGNED_AMONG = 3
# How long an offer of the family that was withdrawn can still turn out to have been taken.
WITHDRAWN_FOR = timedelta(days=7)
# The keeper's: the identity it offered to come back in under, after a handover, until
# the family is taken or the offer withdrawn; locked as the keys are.
NEWCOMER = "newcomer.bin"
NO_OFFER = "The keeper withdrew the offer, or it's been answered: nothing changed here."
# The keeper's computer whose record moved on in the family folder while its offer stood.
TAKING = (
    "The computer you offered the family to is taking it over: this one keeps nothing more, and "
    "carries on as you chose once it's done."
)
# The new keeper's computer, until its word is in the folder the old keeper's reads; and one
# whose taking over stopped before it was whole.
TELLING = (
    "This computer keeps the family now. The one that kept it before hasn't been told yet: "
    "AncesTree tries again every minute."
)
NOT_TAKEN = (
    "Taking the family over stopped before it was done, so nothing changed here. While it's still "
    "offered to you, accept it again."
)
# A computer whose taking over stopped half-way in 0.9.3 or before, which wrote the keeper's
# keys over its own first; and a part made ready that can't be put in place yet.
HALF_TAKEN = (
    "Taking the family over stopped half-way on this computer, in an earlier AncesTree, and it "
    "can't go on from there. The family is safe with its keeper: ask them to withdraw their offer, "
    "leave the family folder here, and join again with their invitation. Then they can offer "
    "it to you again."
)
UNFINISHED = (
    "AncesTree couldn't finish putting this computer's part in the family in place: another "
    "program may be using its files. It tries again every minute, and each time it starts."
)
ROLES = ("trusted", "contributor", "viewer")  # those a computer let in may have
ARRIVING = "Photos and stories are still arriving: the family comes when they have."
CHANGING = (
    "The family here was being changed just as the newest arrived: AncesTree brings that in when "
    "it tries again, within a minute."
)
# Asked just before a family that arrived takes the place of the one here: is it still as it was?
Still = Callable[[], Awaitable[bool]]
EVERY = 60.0  # seconds between syncs while the app runs
SOON = 5.0  # seconds after a change here before its round, as more changes may follow (0.4.0)
ROUNDS_ALIKE = 10  # how often the family here is read again, with nothing saved in it meanwhile
ONE_ACCOUNT = 120.0  # seconds a round gives to one account's own folders
SNAPSHOT_EVERY = 10  # change sets between snapshots of the whole family

BROKEN = (
    "This computer's part in the family folder can't be opened here: its files are damaged, or "
    "its keys were kept by another Windows user, or on another computer. Leave the family folder "
    "here, then join it again; or, as the keeper, be the keeper again with your recovery code."
)
IN_USE = (
    "Another program has this computer's part in the family folder open just now, so the family "
    "isn't keeping in step. AncesTree tries again by itself: if this stays, close AncesTree and "
    "the other program, then open AncesTree again."
)
# In setup.json's `restored`, for the family's fingerprint: its database here was lost, and made
# anew with nobody in it, and the family hasn't come back yet.
DATABASE_LOST = "lost"
MADE_ANEW = (
    "The family's database on this computer was gone, and a new one was made, so the family "
    "was brought back from the family folder, as it last went through it. Anything changed on this "
    "computer since then isn't in it. Photos and stories as they were are in the backup made just "
    "before."
)
FILES_BACK = (
    "Some photos or stories had gone from this computer, or held nothing, though nobody took them "
    "out in AncesTree: they were put back from the family folder."
)
FILES_MISSING = (
    "Some photos or stories are gone from this computer, though nobody took them out in AncesTree, "
    "and their copies aren't here to put back. Everyone else keeps theirs. If the family's folder "
    "named people was moved, put it back where it was"
)
FILES_MISSING_KEEPER = FILES_MISSING + "; or restore a backup that has them."
FILES_MISSING_RELATIVE = FILES_MISSING + ". AncesTree also looks for the copies every minute."
GAVE_WAY = (
    "Your keeper's family took the place of the one here, as you now only look at it. Anything "
    "written here while it was on its way is in the backup made just before."
)
NOT_TOLD_APART = (
    "A file AncesTree keeps for the family folder was damaged, so what was changed on this "
    "computer and not sent yet couldn't be kept on top of the family that came: it's in the "
    "backup made just before."
)
REPLACED = (
    "Another computer is the family's keeper now: the family's record has moved on without "
    "this one, as when the keeper comes back on a new computer with the recovery code. This "
    "computer no longer keeps the family folder: leave it here, and keep the family on the "
    "other computer. To keep it on this one instead, leave it here, then be the keeper again "
    "with your recovery code."
)
# On the new keeper's computer, when what the old one published at that moment stayed out.
LATE = (
    "The computer that kept the family before published something just as this one took over, "
    "and it isn't in the family: look at it there, before you leave the family folder on it."
)
# What a relative hears when what it sent couldn't be read, and was turned down.
UNREADABLE = "Everything you sent: it couldn't be read on the keeper's computer"
# The family folder gone from Drive (0.4.0): on the keeper's computer, which can make it again,
# and on a relative's, which found no moved one to follow.
LOST = (
    "The family folder can't be found in your Google Drive. If it's in Drive's bin, take it "
    "out; if it's gone, rebuild it from this computer: everyone's computers follow it."
)
LOST_RELATIVE = (
    "The family folder isn't shared with this Google account any more, and no moved one was "
    "found. If your keeper started it again, they'll send a new invitation: leave this family "
    "folder, then join with it."
)
# A relative's computer that has a change set the keeper's record no longer has.
LEFT_BEHIND = (
    "The family's record carries on from an earlier point than this computer has, most likely as "
    "your keeper came back on a new computer: nothing new reaches this one. Leave this family "
    "folder, then join it again with your keeper's invitation. The family here is backed up first."
)
FOREIGN = (
    "The family folder was made through another Google project, and this one can't change "
    "it: rebuild the family folder through this project, and relatives' computers follow it."
)
# Drive's reason when this project may read a file, through drive.readonly, but not change it.
NOT_THIS_PROJECTS = "appNotAuthorizedToFile"
OLD_FOLDER = (
    "The family's old folder is still in Google Drive, where relatives' computers keep reading "
    "it: delete it there, so they move to the new one."
)

log = logging.getLogger("uvicorn.error")


@dataclass
class Setup:
    """How this computer takes part, in DATA_DIR/familyfolder/setup.json."""

    role: Literal["keeper", "member"]
    folder: str  # the family folder's id in Google Drive
    family: str  # the family's name: the keeper's own; a relative's, once received
    computer: str  # this computer's name, as the family sees it
    account: str  # the Google account the folder was started or joined with
    snapshot: int = 0  # the keeper's newest snapshot, by change set
    restored: str = ""  # a relative's: a fingerprint of the family last restored here
    received: str = ""  # and when it was restored, as ISO 8601
    refused: list[str] = field(default_factory=list)  # the keeper's: computers turned away
    # The keeper's: accounts the folder is to stop being shared with, until Drive has done it;
    # and when each was noted, so no word of its being invited from before stops it (0.8.0);
    # since 0.8.7, the removal's place in the family's record, which orders it against
    # an invitation whatever the two computers' clocks say.
    unshare: list[str] = field(default_factory=list)
    unshare_since: dict[str, str] = field(default_factory=dict)
    unshare_at: dict[str, int] = field(default_factory=dict)
    # The keeper's: the Google account of each relative's computer, whose own folder it is.
    accounts: dict[str, str] = field(default_factory=dict)
    # A relative's: its own folder's id, in its own Drive. On a keeper that took the family over
    # (M34), the one it had as a relative, until its word is in it: the old keeper is still to
    # be told (`_tell`), and hears it there.
    own_folder: str = ""
    # A relative's: the record's change set the family here was last restored from; the
    # newest of its proposals the keeper has answered, and the newest the family here was
    # rebuilt after; the newest answer seen here; and when it last sent its changes.
    restored_seq: int = 0
    answered: int = 0
    rebuilt: int = 0
    seen: int = 0
    sent_at: str = ""
    # The keeper's: when it saw another computer keeping the family, and stopped (0.3.1).
    replaced: str = ""
    # The keeper's: recovery files locked with a code no longer in use, to take out of the
    # folder in Drive once the newest is there (0.3.1).
    retire: list[str] = field(default_factory=list)
    # The keeper's, brought back with the recovery code: until the family has arrived here
    # whole, nothing is published, or what's missing here would be taken out for everyone.
    recovering: bool = False
    # When the family was last in step, and, on the keeper's computer, when it last published
    # a change: kept across restarts (0.4.0).
    in_step: str = ""
    published: str = ""
    # The keeper's (0.4.0): the family folder it moved from, while that's still in Drive, where
    # relatives' computers would keep reading it. The old keeper's, as a relative after a
    # handover: the one it kept, until that's in Drive's bin. One it can't find is taken
    # for gone there, and not on a keeper's, whose may be another account's (`_bin_old_folder`).
    moved_from: str = ""
    # A relative's: the role it last acted on; and the role the keeper changed it to,
    # with the backup it made of what it changed and hadn't sent, if any, until its owner has
    # seen so.
    acted_on: str = ""
    role_changed: dict[str, str] = field(default_factory=dict)
    # And whether what it changed before, in that backup, has still to give way to the keeper's
    # family: until that's here, however many rounds it takes.
    gives_way: bool = False
    # The keeper's: the family offered to another of its computers, while it stands
    # ("id", "to", "after", "made"); every offer whose taking it heeds: that one, and those
    # withdrawn of late, which may have been taken just then; and when each of these was.
    offer: dict[str, str] = field(default_factory=dict)
    offers: list[str] = field(default_factory=list)
    withdrawn: dict[str, str] = field(default_factory=dict)
    # A relative's: the version it last said it runs, in its own folder; and the offer
    # its owner turned down.
    about: str = ""
    declined: str = ""
    # The old keeper's, as a relative after a handover: to whom, and as what, until its
    # owner has seen so.
    handed: dict[str, str] = field(default_factory=dict)
    # The keeper's: its own other computers allowed to invite and let in for it; the
    # number of each one's last instruction, carried out or turned down; what it did lately,
    # for its owner to see; and what it last left each, as a fingerprint and when, so it
    # writes again only when that changes, or to say it still runs.
    helpers: list[str] = field(default_factory=list)
    instructed: dict[str, int] = field(default_factory=dict)
    helped: list[dict[str, Any]] = field(default_factory=list)
    left: dict[str, list[str]] = field(default_factory=dict)
    # Another of the keeper's own computers, helping it: its last instruction's number,
    # and those to let a computer in that the keeper's computer hasn't answered yet.
    instruction: int = 0
    asked: list[dict[str, Any]] = field(default_factory=list)

    def kept(self) -> str:
        """How setup.json has it: what's needed, and whatever else holds something. An earlier
        version takes no name it doesn't know, so one added since, empty or not, kept this
        computer's part from opening there, had an older AncesTree been put back."""
        kept = {name: value for name, value in asdict(self).items() if value or name in NEEDED}
        return json.dumps(kept, indent=1)


NEEDED = ("role", "folder", "family", "computer", "account")  # all else in it starts empty


def _after_removal(setup: Setup, wanted: str, instruction: Instruction) -> bool:
    """Whether a helping computer invited an account after the keeper's computer removed
    its computer, or with no removal waiting: by their places in the family's record,
    the removal's against how far the helping computer had read it when it invited, so
    neither computer's clock decides. An instruction from a computer before 0.8.7, or a
    removal noted before it, is ordered by the clocks, as it was."""
    removal = setup.unshare_at.get(wanted)
    if removal is not None and instruction.seen:
        return instruction.seen >= removal
    return _before(setup.unshare_since.get(wanted, ""), instruction.made)


def _before(noted: str, made: str) -> bool:
    """Whether something noted at `noted` came before `made`, both as ISO 8601: nothing noted
    did; and what can't be read as a time didn't, to be safe."""
    if not noted:
        return True
    try:
        return datetime.fromisoformat(noted) <= datetime.fromisoformat(made)
    except ValueError, TypeError:  # TypeError: one with its zone, one without
        return False


def _fingerprint(entries: Entries) -> str:
    return hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()


def _counted(changes: dict[str, Any]) -> int:
    """The people and links a computer changed: a person once, however many of their files."""
    people = {key.split("/")[2] for key in changes if key.startswith("file/people/")}
    people |= {key.removeprefix("person/") for key in changes if key.startswith("person/")}
    return len(people) + sum(key.startswith("link/") for key in changes)


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _family_files(path: str) -> bool:
    """The family folder's files, in a computer's copy: all but what relatives write."""
    return not path.startswith(RELATIVES)


def _relatives_files(device: str) -> Callable[[str], bool]:
    """One relative's computer's files, in a computer's copy: its join request, what it sends
    the keeper, and since 0.5.0 what it says of itself, and its word as the new keeper;
    since 0.8.0, a computer of the keeper's own's instructions."""
    own = (f"join/{device}.req", f"about/{device}.bin", f"took/{device}.bin")
    return lambda path: (
        path in own or path.startswith((f"inbox/{device}/", f"instructions/{device}/"))
    )


class FamilyFolder:
    def __init__(
        self,
        ctx: Context,
        *,
        client: Client | None = None,
        drive: Callable[[Session], DriveLike] | None = None,
        replaced: Callable[[], None] = lambda: None,
        graph: Callable[[], Awaitable[dict[str, Any]]] | None = None,
        restore: Callable[[Path, bool, Still | None], Awaitable[object]] | None = None,
        made: Callable[[], Awaitable[datetime | None]] | None = None,
        history: History | None = None,
        on_round: Callable[[FamilyFolder], None] | None = None,
        made_up: bool = False,
    ) -> None:
        self.ctx = ctx
        self.dir = ctx.data_dir / "familyfolder"
        self.problem = ""
        # The example family: never kept in step through a family folder, so no real
        # family ever comes into one marked made up (0.8.0).
        self.made_up = made_up
        self.client = client if client is not None else self._kept_client()
        self._make_drive: Callable[[Session], DriveLike] = drive or (
            lambda session: Drive(session.access_token, spent=session.spent)
        )
        # When a received family replaces this one: Undo's history is about a family now gone.
        self._replaced = replaced
        # The family as the database holds it, and replacing it: tests stand in for both.
        self._graph = graph or (lambda: export_graph(ctx.driver, ctx.database))
        # What the last round read of it, for the next while nothing's saved in it (_family_here):
        # the last change's mark then, the family, and how many more times it may do.
        self._changed = None if graph else (lambda: last_change(ctx.driver, ctx.database))
        self._last_read: tuple[frozenset[str], dict[str, Any], int] | None = None
        # When the database was made; and whether it's known to be the one the family was in.
        self._made = made or (None if graph else (lambda: made_at(ctx.driver, ctx.database)))
        self._same_database = False
        # What happened once, for its owner to see, in nothing's way: said until AncesTree starts
        # again, not for the one round that found it. What was lost on this computer and put back,
        # what another computer published as this one took over, an offer turned down.
        self._news = ""
        self._files_missing = False  # photos or stories lost that couldn't be, in this round
        ask_the_family_folder(ctx.data_dir, self._settings_kept)
        self._restore = restore or (
            lambda archive, backup_first, still: restore_archive(
                ctx, archive, backup_first=backup_first, still=still
            )
        )
        self.history = history or History()  # the app's Undo, for relatives' changes
        # What of this computer's own changes couldn't come in with the family last taken
        # in, said with each round until the family next arrives.
        self.taken_in: list[str] = []
        # The same, of a family put in place by a round that stopped before it was done: the
        # next finds none of what went here any more, so it couldn't say it.
        self._unsaid: list[str] = []
        self.came_in: datetime | None = None  # a trusted computer's changes, by themselves
        self.arriving = ARRIVING  # why the family hasn't come in yet, when it hasn't
        self._stories_named = False  # whether the stories were read since the start (the keeper's)
        self.lock = asyncio.Lock()
        self.session: Session | None = None
        self.drive: DriveLike | None = None
        self.signing_in: SignIn | None = None
        # This computer's part, as `_load_part` finds it. In no family folder: none of the three,
        # and `broken` empty. Taking part: all three; `mirror` only while signed in to Google.
        # When it can't be opened, `broken` says why and there's no `computer`; `setup` is there
        # if it could be read. So no `setup` alone doesn't mean no family folder: ask `broken`.
        self.setup: Setup | None = None
        self.computer: Keeper | Member | None = None
        self.mirror: Mirror | None = None
        self.last_sync: datetime | None = None  # when the last round went through
        self.tried: datetime | None = None  # when the last round was tried, through or not
        self._look_again = 0.0  # when to look for a family folder that went further than ours
        self.went_through = False  # whether it went through: what `problem` says is a note
        self.lost = False  # the last round found the family folder gone from Drive (0.4.0)
        # What stood in the last round's way, as a code for the indicator at the top (0.4.0).
        self.trouble: Trouble = ""
        # What lay under it, and what engine.log last said stood in the way (0.8.6, D89).
        self._why = ""
        self._noted: tuple[str, str] = ("", "")
        self._failed = ""  # what a round last failed with, already in engine.log
        # The keeper moving the family folder to another Google account or project (0.4.0):
        # a sign-in with another account is let through, for the rebuild.
        self.moving = False
        # The sign-in the keeper is moving from, kept until the rebuild has put the old family
        # folder in Drive's bin with it: the new account, or the new project, can't.
        self._before: Session | None = None
        self.syncing = False  # a round is under way
        # Told after each round, as the desktop app's engine is: for its families' list and
        # the tooltip by the clock (0.4.0).
        self._on_round = on_round
        # A change made here, or Sync now from the icon by the clock: a round soon (0.4.0).
        self.nudged = asyncio.Event()
        self.now = False  # the round asked for is wanted at once: Sync now
        self._loop: asyncio.AbstractEventLoop | None = None
        # The family an invitation names, while this computer hasn't asked to join it yet.
        self.invited: str | None = None
        # The keeper's new recovery code, until they've kept it: shown until then, even after
        # a restart, and then never again.
        self.recovery_code: str | None = None
        self.pending = 0  # a relative's: the people and links it changed, as last counted
        self.waiting: list[FolderChanges] = []  # the keeper's: changes to review, as last read
        # Another of the keeper's own computers: what the keeper's computer left it, as
        # last read; and the computers asking to join, each (device, code, Google account).
        self.helping: Helping | None = None
        self.requests: list[tuple[str, str, str]] = []
        self.broken = ""  # why this computer's part can't be opened here, if it can't
        self._load()

    # Where things are kept

    @property
    def local(self) -> Path:
        return self.dir / "folder"  # this computer's copy of the family folder

    @property
    def data(self) -> Path:
        return self.dir / "computer"  # its keys and copy of the family, locked

    @property
    def next(self) -> Path:
        """This computer's part as it's about to be, when it starts, joins or comes back to a
        family folder, takes the family over or hands it over: made whole here first, then put
        in place (`_put_in_place`). So the app can end at any moment, and this computer is what
        it was, or what it's to be, never half of each."""
        return self.dir / "next"

    def _put_in_place(self) -> None:
        """The part made ready in `next` in place of the one here, once its setup is there, which
        is written last. Were the app to end meanwhile, it's carried on at the next start: the
        one here goes first, and the new setup comes in last. Or, for a computer that's to take
        part in none (`next/leaves`), the one here goes, and what's left of it is set aside."""
        leaves, cleared = (self.next / "leaves").is_file(), self.next / "cleared"
        if not leaves and not (self.next / "setup.json").is_file():
            if cleared.is_file():  # all of it came in already: nothing that stopped is there
                shutil.rmtree(self.next, ignore_errors=True)
            return
        if not cleared.is_file():
            for name in PART_FOLDERS:
                if (self.dir / name).exists():  # all of it, or it's said, and tried again
                    shutil.rmtree(self.dir / name)
            for name in PART_FILES:
                taken_away(self.dir / name)
            cleared.touch()
        if leaves:
            (self.dir / "setup.json").unlink(missing_ok=True)
            self._set_aside(keep_client=True)
            return
        for name in (*PART_FOLDERS, *PART_FILES, "setup.json"):
            if (self.next / name).exists():
                moved(self.next / name, self.dir / name)
        shutil.rmtree(self.next, ignore_errors=True)

    def _kept_client(self) -> Client | None:
        """The family's own Google client, kept here (0.4.0); None if there's none yet, or it
        can't be opened on this computer, which is said."""
        try:
            return Client.find(self.dir / CLIENT)
        except (ProtectError, OSError, ValueError, KeyError) as error:
            log.warning("The family's Google project kept here can't be opened: %s", error)
            self.problem = (
                "The family's Google project kept here can't be opened on this computer: give "
                "it AncesTree again."
            )
            return None

    def _load(self) -> None:
        """What this computer kept, as the app starts. What can't be opened here (kept by
        another Windows user, or on another computer) never stops the app: it's said instead,
        and the family folder waits to be left."""
        joining = self._read(self.dir / JOINING)
        if isinstance(joining, dict) and isinstance(joining.get("family"), str):
            self.invited = joining["family"]
        if self.client is not None:
            try:
                tokens = Tokens.load(self.dir / "google.bin")
            except (ProtectError, OSError, ValueError, KeyError) as error:
                log.warning("The Google sign-in kept here can't be opened: %s", error)
                tokens = None
                self.problem = (
                    "The sign-in to Google kept here can't be opened on this computer: sign in "
                    "again."
                )
            if tokens is not None:
                self._signed_in(self.client, tokens)
        self._load_part()

    def _load_part(self) -> None:
        """How this computer takes part, as it's kept here. What it was before is forgotten only
        once its new part is in place: with none, it would pass for a computer with no family
        folder, where anyone may be changed, as the family leaves for its new keeper's."""
        self.broken = ""
        # What a family being taken in as the app ended leaves (`_take_in_now`): copies of all of
        # it, every photo too. The next is made afresh, so nothing would use them again.
        shutil.rmtree(self.dir / "received", ignore_errors=True)
        try:
            self._put_in_place()
        except OSError as error:  # carried on at the next round
            log.warning("This computer's new part in the family can't be put in place: %s", error)
            self.broken = UNFINISHED
            return
        finally:
            self.setup = self.computer = self.mirror = self.recovery_code = None
        setup = self.dir / "setup.json"
        if setup.is_file():
            try:
                self.setup = Setup(**as_kept(Setup, json.loads(read_when_free(setup))))
                if self.setup.in_step:
                    self.last_sync = datetime.fromisoformat(self.setup.in_step)
                kind = Keeper if self.setup.role == "keeper" else Member
                self.computer = kind.load(self.local, self.data)
            except PermissionError as error:
                log.warning("This computer's part in the family folder is in use: %s", error)
                self.computer = None
                self.broken = IN_USE
                return
            except (ProtectError, OSError, ValueError, KeyError, TypeError) as error:
                log.warning("This computer's part in the family folder can't be opened: %s", error)
                self.computer = None
                self.broken = BROKEN
                return
            if isinstance(self.computer, Member) and self.computer.role == "keeper":
                try:
                    self._half_taken(self.setup)
                except OSError as error:  # a file in use, or no room: tried again
                    log.warning("This computer's part can't be put right just now: %s", error)
                    self.setup, self.computer, self.broken = None, None, UNFINISHED
                    return
            self._make_mirror()
            with contextlib.suppress(OSError):
                self._received()  # made again if it's damaged, before anything newer comes
            with contextlib.suppress(OSError):  # tried again at each round
                self._mend_settings(self._familys())  # before anything is saved in them here
        elif (self.data / "computer.bin").is_file():
            # Its keys without the rest: said, never taken for none, as starting or joining a
            # family folder afresh would delete them.
            log.warning("This computer's part in the family folder has lost its setup.json")
            self.broken = BROKEN
            return
        try:
            code = read_secret(self.dir / "recovery-code.bin")
        except (ProtectError, OSError) as error:
            log.warning("The recovery code kept to show can't be opened: %s", error)
            code = None
        if code is not None and isinstance(self.computer, Keeper):
            if self.computer.opened_by(code.decode()):
                self.recovery_code = code.decode()
            else:  # the app ended before it was in use: the one before it still is
                (self.dir / "recovery-code.bin").unlink(missing_ok=True)

    def _half_taken(self, setup: Setup) -> None:
        """A relative's computer that holds the keeper's keys: its taking the family over stopped
        half-way in 0.9.3 or before, which wrote them over its own first. Once its word that it
        took the family was written, the whole of it was here, and in its new folder: it goes on
        as the keeper, with a new recovery code, as nobody saw the one it made. Before that, it
        can only join again."""
        keeper = Keeper.load(self.local, self.data)
        word = keeper.own_word()
        if word is None:
            self.computer, self.broken = None, HALF_TAKEN
            return
        folder = word[1].folder
        self.setup = Setup(
            "keeper",
            folder or setup.folder,
            setup.family,
            setup.computer,
            setup.account,
            own_folder=setup.own_folder,
        )
        self.computer = keeper
        if folder and not (self.dir / "recovery-code.bin").is_file():
            self._new_code(keeper, self.setup)
        self._save_setup()
        log.warning("This computer's taking the family over, stopped half-way, is done")

    @staticmethod
    def _write_text(path: Path, text: str) -> None:
        """A file written whole: under a temporary name, then renamed, so a power cut never
        leaves half of it."""
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(path.name + ".part")
        with partial.open("w", encoding="utf-8") as written:
            written.write(text)
            written.flush()
            os.fsync(written.fileno())  # or a power cut could leave the new name on nothing
        moved(partial, path)

    def _save_setup(self) -> None:
        if self.setup is not None:
            self._write_text(self.dir / "setup.json", self.setup.kept())

    def _keep_code(self, code: str, here: Path | None = None) -> None:
        """A new recovery code, shown until the keeper has kept it, even after a restart: it's
        locked here as the keys are, and forgotten once they say so. `here`: where this
        computer's part is, if it's still being made ready (`next`)."""
        self.recovery_code = code  # shown whatever happens next: there's no other copy
        try:
            write_secret((here or self.dir) / "recovery-code.bin", code.encode())
        except (ProtectError, OSError) as error:
            log.warning("The new recovery code couldn't be kept to show after a restart: %s", error)

    def _new_code(self, keeper: Keeper, setup: Setup) -> str:
        """A new recovery code in use: kept here first, to be shown whatever happens, so none is
        ever in use that nobody has seen; and the files locked with the old one noted, to go once
        the newest is in Drive."""
        setup.retire = sorted(set(setup.retire) | set(keeper.recovery_files()))
        self._save_setup()
        code = recovery_code()
        write_secret(self.dir / "recovery-code.bin", code.encode())
        keeper.new_recovery(code)
        self.recovery_code = code
        return code

    def _signed_in(self, client: Client, tokens: Tokens) -> None:
        self.session = Session(client, tokens)
        self.drive = self._make_drive(self.session)

    def _make_mirror(self) -> None:
        if self.setup is None or self.drive is None or self.session is None:
            self.mirror = None
            return
        # Only the keeper's computer writes there: on any other, one of the keeper's own too,
        # whatever is lost or damaged here comes again, whosever account it's in.
        me = self.session.email if isinstance(self.computer, Keeper) else ""
        self.mirror = self._family_mirror(self.drive, self.setup.folder, me)

    def _family_mirror(
        self, drive: DriveLike, folder: str, me: str, here: Path | None = None
    ) -> Mirror:
        """The family folder in Drive, as this computer's copy holds it. `here`: where this
        computer's part is, if it's still being made ready (`next`)."""
        here = here or self.dir
        return Mirror(drive, folder, here / "folder", here / "mirror.json", me, _family_files)

    def _relatives_mirror(
        self, drive: DriveLike, folder: str, device: str, here: Path | None = None
    ) -> Mirror:
        """A relative's computer's own folder in Drive, as this computer's copy holds it. Its
        state is the folder's own: a computer whose family moved to another Google project
        makes a new own folder beside the old (0.4.0). `here`: as in `_family_mirror`."""
        here, me = here or self.dir, self.session.email if self.session else ""
        state = here / "relatives" / f"{device}-{folder}.json"
        return Mirror(drive, folder, here / "folder", state, me, _relatives_files(device))

    async def _take_part(self, made: Setup) -> None:
        """This computer's part in a family folder just started, joined or come back to, made
        ready in `next`: whole once its setup is there, then put in place and opened."""
        await asyncio.to_thread(self._write_text, self.next / "setup.json", made.kept())
        await asyncio.to_thread(self._load_part)
        if self.broken:  # a file in use, say: carried on at the next round
            raise RuleError("in_use", self.broken)

    def _clear_local(self) -> None:
        """A fresh start, before starting or joining a family. Nothing here holds anyone's
        keys yet: this computer takes part in no family."""
        for name in (*PART_FOLDERS, "next"):
            shutil.rmtree(self.dir / name, ignore_errors=True)
        for name in PART_FILES:
            (self.dir / name).unlink(missing_ok=True)
        self.pending, self.waiting, self.recovery_code = 0, [], None

    # Signing in to Google

    async def sign_in(self) -> str:
        """Start a sign-in: Google's page, for the browser."""
        if self.client is None:
            raise RuleError(
                "no_google_client",
                "This family has no Google project to sign in through yet. The keeper gives "
                "AncesTree the project's client file; a relative pastes the keeper's invitation.",
            )
        if self.signing_in is not None:
            self.signing_in.close()
        hint = self.setup.account if self.setup else (self.session.email if self.session else "")
        self.signing_in = SignIn(self.client, hint)
        self.problem = ""
        return self.signing_in.url

    async def _finish_sign_in(self) -> None:
        waiting = self.signing_in
        if waiting is None:
            return
        if waiting.answer is None:
            if waiting.expired:
                waiting.close()
                self.signing_in = None
                self.problem = "The sign-in to Google wasn't finished in time. Start it again."
            return
        self.signing_in = None
        client = waiting.client
        try:
            tokens = await asyncio.to_thread(waiting.finish)
            if tokens is None:
                return
        except (GoogleError, OfflineError) as error:
            self.problem = str(error)
            return
        # A sign-in not kept is forgotten, never given back to Google (0.6.0): that would end
        # the account's sign-ins on the family's other computers too (google.py).
        try:
            drive = self._make_drive(Session(client, tokens))
            tokens.email = await asyncio.to_thread(drive.account)
        except (GoogleError, OfflineError, DriveError) as error:
            self.problem = str(error)
            return
        if (
            self.setup
            and not self.moving
            and tokens.email.casefold() != self.setup.account.casefold()
        ):
            self.problem = (
                f"That was {tokens.email}. This computer's family folder is with "
                f"{self.setup.account}: sign in with that account."
            )
            return
        try:
            tokens.save(self.dir / "google.bin")
        except (ProtectError, OSError) as error:
            log.warning("The sign-in to Google couldn't be kept: %s", error)
            self.problem = (
                f"The sign-in to Google couldn't be kept on this computer: {plainly(error)}."
            )
            return
        self._signed_in(client, tokens)
        self._make_mirror()
        self.problem = self.broken

    async def sign_out(self) -> None:
        """The sign-in forgotten on this computer, never given back to Google (0.6.0)."""
        async with self.lock:
            if self.signing_in is not None:
                self.signing_in.close()
                self.signing_in = None
            (self.dir / "google.bin").unlink(missing_ok=True)
            self.session = self.drive = self.mirror = None
            self.went_through = False
            self.told()

    # The family's own Google project (0.4.0)

    async def _keep_client(self, client: Client) -> None:
        """The family's Google client, kept here. A sign-in belongs to the client it was made
        with, so one made with another is forgotten: sign in again. One the keeper is moving
        from is kept until the rebuild is done with it."""
        if client != self.client:
            if self.signing_in is not None:
                self.signing_in.close()
                self.signing_in = None
            if self.moving and self.session is not None and self._before is None:
                self._before = self.session
            (self.dir / "google.bin").unlink(missing_ok=True)
            self.session = self.drive = self.mirror = None
        try:
            await asyncio.to_thread(client.keep, self.dir / CLIENT)
        except (ProtectError, OSError) as error:
            raise RuleError(
                "cant_be_locked",
                f"The family's Google project couldn't be kept on this computer: {plainly(error)}.",
            ) from error
        self.client = client
        self.problem = self.broken

    async def use_project(self, text: str, *, moving: bool = False) -> None:
        """The family's own Google project, from the file Google's console gives for its
        client: for a computer starting a family folder, or its keeper's. A relative's
        computer takes the project from the keeper's invitation instead. Once the family folder
        is started, a client of the same project can take over (sign in again); another
        project's can't reach the folder's files."""
        async with self.lock:
            if self.broken:
                raise RuleError("cant_be_opened", self.broken)
            try:
                client = Client.from_file(text)
            except ClientFileError as error:
                raise RuleError("not_a_client_file", str(error)) from error
            setup = self.setup
            if setup is not None and setup.role == "member":
                raise RuleError(
                    "project_from_the_keeper",
                    "This computer takes the family's Google project from its keeper's "
                    "invitation: paste the newest one instead.",
                )
            client_now = self.client
            if (
                setup is not None
                and client_now is not None
                and client.number != client_now.number
                and not moving
            ):
                raise RuleError(
                    "other_project",
                    f"That client is from another Google project. The family folder was made "
                    f"through {client_now.name}, so only that project's clients can keep it.",
                )
            if moving:
                self._moving()
            await self._keep_client(client)
            # An invitation pasted before brought another project: it's set aside with it.
            self.invited = None
            (self.dir / JOINING).unlink(missing_ok=True)

    async def take_invitation(self, text: str, *, confirm: bool = False) -> None:
        """A keeper's invitation, pasted on a relative's computer: its Google project becomes
        this family's, to sign in through, and the family it names is the one to join. On a
        computer already in that family, a newer invitation brings the family's new project:
        only one signed with the family's keeper key, and once `confirm`ed, the project shown
        first (0.4.2)."""
        async with self.lock:
            self._of_your_own()
            if self.broken:
                raise RuleError("cant_be_opened", self.broken)
            try:
                invitation = Invitation.read(text)
            except InvitationError as error:
                raise RuleError("not_an_invitation", str(error)) from error
            setup, computer = self.setup, self.computer
            if setup is not None and setup.role == "keeper":
                raise RuleError(
                    "keepers_own",
                    "This computer keeps a family folder: invitations are for the relatives "
                    "you invite.",
                )
            if setup is not None and (computer is None or computer.family != invitation.family):
                raise RuleError(
                    "another_family",
                    "That invitation is to another family. To join it on this computer, add a "
                    "family for it, or leave this family folder first.",
                )
            moved = self.client is not None and self.client.number != invitation.client.number
            if setup is not None and moved and isinstance(computer, Member):
                # Anyone can make an invitation naming the family: only its keeper can send its
                # computers to sign in through another Google project, and not unasked.
                if not invitation.signed_by(computer.keeper):
                    raise RuleError(
                        "unsigned_invitation",
                        "That invitation names your family, but your keeper didn't sign it, so "
                        "this computer won't sign in through the Google project it names. Ask "
                        "your keeper for their newest invitation.",
                    )
                if not confirm:
                    project = invitation.client.project or invitation.client.number
                    raise RuleError(
                        "project_change",
                        f"Your keeper's invitation moves your family to the Google project "
                        f"{project}. Sign in through it from now on?",
                        project=project,
                    )
            await self._keep_client(invitation.client)
            if setup is not None and moved:
                # The new project's client can't write in the own folder the old one made: a
                # new one is made at the next round (0.4.0).
                setup.own_folder = ""
                self._save_setup()
            if setup is None:
                self.invited = invitation.family
                await asyncio.to_thread(
                    self._write_text, self.dir / JOINING, json.dumps({"family": invitation.family})
                )

    def invitation(self) -> Invitation:
        """The family's invitation, for its keeper to send to the relatives they invite; or, on
        another of the keeper's own computers allowed to, as the keeper's computer signed
        and left it there."""
        computer, setup = self.computer, self.setup
        helping = self.helping
        if isinstance(computer, Member) and helping is not None and helping.allowed:
            try:
                left = Invitation.read(helping.invitation)
            except InvitationError:
                left = None
            if left is None or not left.signed_by(computer.keeper):
                raise RuleError(
                    "no_invitation_yet",
                    "The keeper's computer hasn't left the invitation here yet: it does within a "
                    "minute, while it runs.",
                )
            return left
        if not isinstance(computer, Keeper) or setup is None:
            raise RuleError("not_the_keeper", "Only the family's keeper can invite.")
        if setup.replaced:
            raise RuleError("replaced", REPLACED)
        if self.client is None:
            raise RuleError("no_google_client", "Give AncesTree the family's Google project first.")
        own = Client(self.client.client_id, self.client.client_secret, self.client.project)
        # Signed with the family's keeper key (0.4.2): its computers trust no other to move them.
        return Invitation(own, computer.family).signed(computer.sign)

    def _own_account(self) -> str:
        """The Google account this computer keeps its family folder with."""
        if self.session is not None:
            return self.session.email
        return self.setup.account if self.setup else ""

    def _of_your_own(self) -> None:
        """Refused in the example family, made up: a family folder is for one's own."""
        if self.made_up:
            raise RuleError(
                "example_family",
                "This is the example family, made up to look around in. Go back to a family of "
                "your own to start or join a family folder.",
            )

    def _ready(self, *, set_up: bool) -> tuple[DriveLike, Session]:
        """Drive and the sign-in, when this computer is signed in and does (or doesn't
        yet) take part in a family folder."""
        if self.broken:
            raise RuleError("cant_be_opened", self.broken)
        if self.drive is None or self.session is None:
            raise RuleError("signed_out", "Sign in to Google first.")
        if set_up and self.setup is None:
            raise RuleError("no_family_folder", "This computer takes part in no family folder.")
        if not set_up and self.setup is not None:
            raise RuleError(
                "family_folder_set_up", "This computer already takes part in a family folder."
            )
        return self.drive, self.session

    def _keeper(self, *, offering: bool = False) -> tuple[Keeper, DriveLike, Setup]:
        """The keeper's computer, to act as the keeper: not one replaced by another, nor, unless
        `offering`, one that has offered the family to another computer, which keeps
        nothing while the offer stands."""
        drive, _ = self._ready(set_up=True)
        if not isinstance(self.computer, Keeper) or self.setup is None:
            raise RuleError("not_the_keeper", "Only the family's keeper can do that.")
        if self.setup.replaced:
            raise RuleError("replaced", REPLACED)
        if self.setup.offer and not offering:
            raise RuleError("offered", self.offered_words())
        return self.computer, drive, self.setup

    def _helper(self) -> tuple[Member, DriveLike, Setup]:
        """Another of the keeper's own computers, allowed to invite and let in for it.
        Any other computer but the keeper's is told, as before, that only the keeper can."""
        drive, _ = self._ready(set_up=True)
        member, setup, helping = self.computer, self.setup, self.helping
        if (
            not isinstance(member, Member)
            or setup is None
            or helping is None
            or not helping.allowed
            or member.role in ("waiting", "removed")
        ):
            raise RuleError("not_the_keeper", "Only the family's keeper can do that.")
        return member, drive, setup

    def _instruct(self, member: Member, setup: Setup, **what: Any) -> Instruction:
        """Its word to the keeper's computer, numbered after the last."""
        setup.instruction += 1
        instruction = Instruction(
            device=member.device,
            number=setup.instruction,
            made=datetime.now(UTC).isoformat(timespec="seconds"),
            seen=member.applied,  # how far it had read the family's record
            **what,
        )
        member.instruct(instruction)
        self._save_setup()
        return instruction

    def _own_computers(self, keeper: Keeper, setup: Setup) -> set[str]:
        """The keeper's own other computers in the family, of any kind: those on the keeper's
        Google account, whose own folders are in its Drive."""
        own = self._own_account().casefold()
        return {
            device
            for device, known in keeper.known.items()
            if device != keeper.device
            and known.role != "removed"
            and setup.accounts.get(device, "").casefold() == own
        }

    def offered_words(self) -> str:
        """What a keeper's computer says while its offer of the family stands."""
        computer, setup = self.computer, self.setup
        to = setup.offer.get("to", "") if setup else ""
        known = computer.known.get(to) if isinstance(computer, Keeper) else None
        name = known.name if known else "another computer"
        return (
            f"The family is offered to {name}: nothing is kept here until they answer, or you "
            "withdraw the offer."
        )

    @property
    def offering(self) -> bool:
        """Whether this keeper's computer has offered the family to another, and the offer
        stands: the family can't be changed here meanwhile."""
        return self.setup is not None and self.setup.role == "keeper" and bool(self.setup.offer)

    def _signed_out(self) -> None:
        """The sign-in has ended (taken back in the Google account, or expired): forgotten
        here. The family folder stays, waiting for a new one."""
        (self.dir / "google.bin").unlink(missing_ok=True)
        self.session = self.drive = self.mirror = None

    @contextlib.contextmanager
    def _plainly(self) -> Iterator[None]:
        """What Google, Drive, the family folder's files or this computer's own lock can say,
        as a plain sentence for the person who asked: never a failure without one."""
        try:
            yield
        except CertificateError as error:
            raise RuleError("certificate", CERTIFICATE) from error
        except NotGoogleError as error:
            raise RuleError("offline", str(error)) from error
        except OfflineError as error:
            raise RuleError(
                "offline", "Google Drive can't be reached: check the internet."
            ) from error
        except SignedOutError as error:
            self._signed_out()
            raise RuleError(
                "signed_out", "The sign-in to Google has ended: sign in again."
            ) from error
        except GoogleError as error:
            raise RuleError("google_said_no", str(error)) from error
        except DriveError as error:
            raise RuleError("drive_said_no", str(error)) from error
        except RefusedError as error:
            raise RuleError(
                "didnt_check_out",
                f"Something in the family folder didn't check out ({error}), so nothing here "
                "changed.",
            ) from error
        except ProtectError as error:
            raise RuleError(
                "cant_be_locked",
                f"This computer's keys couldn't be locked or opened here ({error}).",
            ) from error
        except OSError as error:
            raise RuleError(
                "not_kept_here",
                f"This computer couldn't write what it had to: {plainly(error)}. What was done "
                "stays done, and AncesTree carries on by itself once that's put right.",
            ) from error

    # What the app shows

    @property
    def editing(self) -> bool:
        """Whether everything about the family may be changed here: on the keeper's computer,
        or with no family folder. A relative's computer receives it; and one whose setup can't
        be read just now, or whose new part is still to be put in place, as when it has handed
        the family over, may be a relative's: what was changed there would go as the family
        arrives."""
        if self.setup is None:
            return self.broken not in (IN_USE, UNFINISHED)
        return self.setup.role == "keeper"

    def journaling(self) -> str | None:
        """Whom this computer's changes are journaled as: the keeper's computer by its
        name in the family, one with no family folder as itself (""). A relative's computer
        journals nothing of its own: the keeper's does, once its changes are brought in."""
        setup = self.setup  # asked on another thread, so it may go meanwhile
        if setup is None:
            return ""
        return setup.computer if setup.role == "keeper" else None

    @property
    def proposing(self) -> bool:
        """Whether this is a relative's computer that sends its changes to the keeper:
        people, links, stories and photos change here as anywhere, and wait for the keeper.
        The family's own settings stay the keeper's."""
        return isinstance(self.computer, Member) and self.computer.role in MAY_SEND

    @property
    def sending(self) -> bool:
        """Whether this is a relative's computer that sends anything to the keeper: its
        changes, or a viewer's, only its words about people, which the keeper's computer
        takes alone from it."""
        return isinstance(self.computer, Member) and self.computer.role in SENDS

    @property
    def still_to_arrive(self) -> bool:
        """Whether the family has yet to arrive on this relative's computer, let in: it takes the
        place of what's here, and what was changed meanwhile would never reach the keeper."""
        return self.sending and self.setup is not None and not self.setup.received

    def here(self) -> tuple[str | None, str]:
        """This computer, for the words written on it: as the family knows it, and its
        name there. With no family folder, none, and a plain name: never the computer's own,
        which may name its owner (0.8.0, your answer of 14 Oct 2026)."""
        if self.setup is None or self.computer is None:
            return None, ON_THIS_COMPUTER
        return self.computer.device, self.setup.computer

    def computers(self) -> dict[str, str]:
        """The family's computers, each by its name there (0.8.0): for words written on one."""
        if self.computer is None:
            return {}
        members: dict[str, Any] = self.computer.state["members"]
        return {device: str(member.get("name", "")) for device, member in members.items()}

    def _email_of(self, device: str) -> str:
        computer, setup = self.computer, self.setup
        if computer is not None and device == computer.device:
            return self.session.email if self.session else setup.account if setup else ""
        if computer is None or setup is None:
            return ""
        members: dict[str, Any] = computer.state["members"]
        if members.get(device, {}).get("role") == "keeper":
            # The keeper's, who started the folder.
            return self.mirror.owner("family.json") if self.mirror else ""
        return setup.accounts.get(device, "")  # a relative's, whose own folder it wrote in

    async def status(self) -> FamilyFolderStatus:
        await self._finish_sign_in()
        computer, setup = self.computer, self.setup
        members: list[FolderMember] = []
        asking: list[FolderAsking] = []
        code = None
        replaced = isinstance(computer, Keeper) and setup is not None and bool(setup.replaced)
        helping: HelpingView | None = None
        helped: list[Helped] = []
        if isinstance(computer, Keeper) and setup is not None:
            own = self._own_computers(computer, setup)
            for device, known in computer.known.items():
                members.append(
                    FolderMember(
                        device=device,
                        name=known.name,
                        role=known.role,
                        email=self._email_of(device),
                        you=device == computer.device,
                        own=device in own,
                        helps=device in own and device in setup.helpers,
                    )
                )
            for done in reversed(setup.helped[-HELPED_KEPT:]):
                by = computer.known.get(str(done["by"]))
                helped.append(
                    Helped(
                        action=str(done.get("action", "")),
                        name=str(done["name"]),
                        done=bool(done["done"]),
                        why=str(done["why"]),
                        by=by.name if by else "",
                        at=datetime.fromisoformat(str(done["at"])),
                    )
                )
            refused = frozenset(setup.refused)
            for ask in [] if replaced else await asyncio.to_thread(computer.asking, refused):
                asking.append(
                    FolderAsking(
                        device=ask.device,
                        name=ask.name,
                        email=self._email_of(ask.device),
                        code=ask.code,
                    )
                )
        elif isinstance(computer, Member):
            for device, info in computer.state["members"].items():
                members.append(
                    FolderMember(
                        device=device,
                        name=info["name"],
                        role=info["role"],
                        email=self._email_of(device),
                        you=device == computer.device,
                    )
                )
            if computer.role == "waiting":
                code = join_code(
                    computer.keeper,
                    computer.sign.public_key().public_bytes_raw(),
                    computer.dh.public_key().public_bytes_raw(),
                )
            left = self.helping
            if left is not None and left.allowed and setup is not None:
                # Another of the keeper's own computers, helping it.
                # Those it asked to let in already wait for the keeper's computer instead.
                asked = {str(asked.get("device", "")) for asked in setup.asked}
                for device, request_code, email in self.requests:
                    if device in asked:
                        continue
                    asking.append(
                        FolderAsking(
                            device=device,
                            name=self._asking_name(device, email),
                            email=email,
                            code=request_code,
                        )
                    )
                looked = datetime.fromisoformat(left.looked) if left.looked else None
                helping = HelpingView(
                    keeper=left.keeper,
                    running=looked is not None
                    and (datetime.now(UTC) - looked).total_seconds() < RUNNING_WITHIN,
                    looked=looked,
                    waiting=[str(asked["name"]) for asked in setup.asked],
                    done=[
                        Helped(
                            action=outcome.action,
                            name=outcome.name,
                            done=outcome.done,
                            why=outcome.why,
                        )
                        for outcome in reversed(left.done)
                    ],
                )
        answers = [
            FolderAnswer(proposal=seq, left_out=note.left_out, note=note.note)
            for seq, note in sorted(computer.answers.items())
            if setup is not None and seq > setup.seen and (note.left_out or note.note)
        ] if isinstance(computer, Member) else []  # fmt: skip
        return FamilyFolderStatus(
            available=self.client is not None,
            email=self.session.email if self.session else None,
            signing_in=self.signing_in is not None,
            setup=setup.role if setup else None,
            family=setup.family if setup else "",
            role=computer.role if computer else None,
            code=code,
            members=members,
            asking=asking,
            last_sync=self.last_sync,
            received=datetime.fromisoformat(setup.received) if setup and setup.received else None,
            came_in=self.came_in,
            problem=self.broken or self.problem or self._news,
            recovery_code=self.recovery_code,
            pending=self.pending if self.sending else 0,
            sent_at=datetime.fromisoformat(setup.sent_at) if setup and setup.sent_at else None,
            answers=answers,
            changes=list(self.waiting) if isinstance(computer, Keeper) and not replaced else [],
            broken=bool(self.broken),
            replaced=replaced,
            may_leave=self._may_leave(),
            project=self.client.name if self.client else "",
            project_invited=bool(self.client and self.client.invited),
            invited=setup is None and self.invited is not None,
            syncing=self.syncing,
            tried=self.tried,
            through=self.went_through,
            coming_back=bool(setup and setup.role == "keeper" and setup.recovering),
            trouble=self.trouble,
            lost=self.lost,
            moving=self.moving,
            old_folder_left=bool(setup and setup.role == "keeper" and setup.moved_from),
            published=(
                datetime.fromisoformat(setup.published) if setup and setup.published else None
            ),
            role_changed=(
                RoleChanged.model_validate(setup.role_changed)
                if setup and setup.role_changed
                else None
            ),
            offer_made=self._offer_made(),
            offer_here=await asyncio.to_thread(self._offered_here),
            handed=HandedOver.model_validate(setup.handed) if setup and setup.handed else None,
            helping=helping,
            helped=helped,
        )

    def _offer_made(self) -> OfferMade | None:
        """The keeper's offer of the family, while it stands."""
        computer, setup = self.computer, self.setup
        if not isinstance(computer, Keeper) or setup is None or not setup.offer:
            return None
        to = setup.offer["to"]
        return OfferMade(
            device=to,
            name=computer.known[to].name if to in computer.known else "",
            after=setup.offer["after"],  # type: ignore[arg-type]
            made=datetime.fromisoformat(setup.offer["made"]),
        )

    def _may_leave(self) -> bool:
        """Whether this computer may leave its family folder: a relative's, whenever it likes;
        the keeper's only once another computer keeps the family, or its part can't be opened
        here. Otherwise the family would stop reaching everyone. One whose new part is still to
        be put in place may be the keeper's: that's tried again."""
        setup = self.setup
        if self.broken:
            return self.broken not in (IN_USE, UNFINISHED)
        if setup is None:
            return False
        return setup.role == "member" or bool(setup.replaced)

    def recovery_seen(self) -> None:
        self.recovery_code = None
        (self.dir / "recovery-code.bin").unlink(missing_ok=True)

    def answers_seen(self) -> None:
        """The keeper's answers read, on a relative's computer: they're not shown again."""
        computer, setup = self.computer, self.setup
        if isinstance(computer, Member) and setup is not None and computer.answers:
            setup.seen = max(setup.seen, max(computer.answers))
            self._save_setup()

    def role_seen(self) -> None:
        """The note that the keeper changed this computer's role, read: not shown again;
        and the note that this computer handed the family over, as the old keeper."""
        if self.setup is not None and (self.setup.role_changed or self.setup.handed):
            self.setup.role_changed, self.setup.handed = {}, {}
            self._save_setup()

    # Starting, joining, and coming back

    async def start(self, request: StartFamily) -> str:
        """Start the family's folder, with this computer as its keeper; the recovery code. The
        folder in Drive is named with the family's id, so one Google account can keep several
        families' folders; but one already there is asked about first, as it may be this
        family's, to keep again with the recovery code."""
        async with self.lock:
            self._of_your_own()
            with self._plainly():
                drive, session = self._ready(set_up=False)
                if self.client is not None and self.client.invited:
                    raise RuleError(
                        "project_from_an_invitation",
                        "This family's Google project came with an invitation to someone "
                        "else's family. To start your own family's folder, give AncesTree your "
                        "own family's Google project first.",
                    )
                found = await self._family_folders(drive)
                if found and not request.another:
                    folders = "folder" if len(found) == 1 else "folders"
                    raise RuleError(
                        "family_folder_exists",
                        f"This Google account's Drive already holds {len(found)} AncesTree "
                        f"family {folders}. If one is this family's, be its keeper again with "
                        "your recovery code. If this is another family, start its own folder "
                        "beside it.",
                        count=len(found),
                    )
                family = secrets.token_hex(8)
                root = await asyncio.to_thread(
                    drive.create_folder, f"{FOLDER_NAME} ({family})", None
                )
                for name in SUBFOLDERS:
                    await asyncio.to_thread(drive.create_folder, name, root.id)
                self._clear_local()
                _, code = await asyncio.to_thread(
                    Keeper.start,
                    self.next / "folder",
                    self.next / "computer",
                    request.computer,
                    family,
                )
                # Shown even if Drive fails just now, and after a restart until it's kept:
                # there's no other copy of it. Kept before this computer keeps the family.
                self._keep_code(code, self.next)
                await self._take_part(
                    Setup("keeper", root.id, request.family, request.computer, session.email)
                )
                self.recovery_code = code  # even if it couldn't be kept
                self.invited = None
                (self.dir / JOINING).unlink(missing_ok=True)
            await self._in_step()
            return code

    async def shared(self) -> list[SharedFolder]:
        """Family folders shared with this Google account."""
        with self._plainly():
            drive, _ = self._ready(set_up=False)
            found: list[SharedFolder] = []
            for folder in await asyncio.to_thread(drive.shared_folders, FOLDER_NAME):
                if FOLDER_NAMED.fullmatch(folder.name) is None:
                    continue
                if await asyncio.to_thread(self._family_in, drive, folder) is not None:
                    found.append(SharedFolder(id=folder.id, owner=folder.owner))
            return found

    @staticmethod
    def _family_in(drive: DriveLike, folder: RemoteFile) -> FamilyFile | None:
        """The family a folder in Drive holds, by its family.json; None if it holds none."""
        for child in drive.children(folder.id):
            if child.name == "family.json" and not child.folder and (child.size or 0) <= LARGEST:
                try:
                    return FamilyFile.model_validate_json(drive.download(child.id))
                except ValueError:
                    return None
        return None

    async def _invited_folder(self, drive: DriveLike, email: str) -> str:
        """The family folder the pasted invitation names: shared with this account, or, for a
        computer of the keeper's own, in this account's own Drive. Of two, as when the keeper
        moved it and the old one is still there, the one whose record went furthest: nobody
        reads a request left at the other. Only folders of one keeper's key are weighed so:
        every relative knows the family's id, and can write a longer record under a key of
        their own."""
        if self.invited is None:
            raise RuleError(
                "no_invitation", "Paste the invitation your family's keeper sent you first."
            )
        folders = [
            *await asyncio.to_thread(drive.shared_folders, FOLDER_NAME),
            *await asyncio.to_thread(drive.own_folders, FOLDER_NAME, starting=True),
        ]
        found: list[tuple[str, str]] = []
        for folder in folders:
            if FOLDER_NAMED.fullmatch(folder.name) is None:
                continue
            family = await asyncio.to_thread(self._family_in, drive, folder)
            if family is not None and family.family == self.invited:
                found.append((folder.id, family.keeper_sign.casefold()))
        if found:
            sign = found[0][1]
            same = [folder for folder, signed in found if signed == sign]
            if len(same) == 1:
                return same[0]
            newest = [
                await asyncio.to_thread(self._newest_record, drive, folder, bytes.fromhex(sign))
                for folder in same
            ]
            return same[newest.index(max(newest))]
        raise RuleError(
            "not_shared_yet",
            f"The family folder isn't shared with {email} yet. Ask your family's keeper to "
            "invite this Google account, then try again.",
        )

    async def join(self, request: JoinFamily) -> None:
        """Ask to join the family in a folder shared with this account: the one the pasted
        invitation names, unless another's given. The request goes in a folder of this
        computer's own, in this account's Drive, shared with the keeper's account; a computer
        of the keeper's own, signed in with the keeper's account, keeps it in their Drive."""
        async with self.lock:
            self._of_your_own()
            with self._plainly():
                drive, session = self._ready(set_up=False)
                folder = request.folder or await self._invited_folder(drive, session.email)
                self._clear_local()
                mirror = self._family_mirror(drive, folder, session.email, self.next)
                await self._reach(mirror.pull)
                if not (self.next / "folder" / "family.json").is_file():
                    raise RuleError("not_a_family_folder", "That folder holds no AncesTree family.")
                keeper = mirror.owner("family.json")
                member, _ = await asyncio.to_thread(
                    Member.ask_to_join,
                    self.next / "folder",
                    self.next / "computer",
                    request.computer,
                )
                own = await self._reach(
                    lambda: drive.create_folder(
                        f"{OWN_FOLDER} ({member.family}, {member.device})", None
                    )
                )
                if keeper.casefold() != session.email.casefold():
                    await self._reach(lambda: drive.share(own.id, keeper))
                asking = self._relatives_mirror(drive, own.id, member.device, self.next)
                await self._reach(asking.push)
                await self._take_part(
                    Setup("member", folder, "", request.computer, session.email, own_folder=own.id)
                )
                self.invited = None
                (self.dir / JOINING).unlink(missing_ok=True)
                self.last_sync, self.problem = datetime.now(UTC), ""

    async def recover(self, request: Recover) -> None:
        """This computer as the keeper again, from the recovery code: the family comes back
        from its folder, the one in this account's Drive the code opens. It says so in the
        record at once, so the computer it replaces sees the record move on, and stops keeping
        the family."""
        async with self.lock:
            self._of_your_own()
            with self._plainly():
                drive, session = self._ready(set_up=False)
                folder = request.folder or await self._opened_by(drive, request.code)
                self._clear_local()
                # The family folder's files alone: relatives' requests and changes, gathered
                # here later beside them, are never sent up into it as the keeper's.
                mirror = self._family_mirror(drive, folder, session.email, self.next)
                await self._reach(mirror.pull)
                try:
                    keeper = await asyncio.to_thread(
                        Keeper.recover, self.next / "folder", self.next / "computer", request.code
                    )
                except (RefusedError, ValueError, OSError) as error:
                    self._clear_local()
                    raise RuleError(
                        "not_recovered",
                        "That recovery code doesn't open this family folder. Check it, and try "
                        "again.",
                    ) from error
                if await asyncio.to_thread(keeper.short):
                    self._clear_local()
                    raise RuleError(
                        "still_arriving",
                        "Part of the family folder isn't listed in Google Drive yet, as just "
                        "after a change: try again in a few minutes. Nothing changed.",
                    )
                name = keeper.state["members"].get(keeper.device, {}).get("name", "")
                family = keeper.state["people"].get("about", {}).get("name", "")
                await asyncio.to_thread(
                    keeper.publish, [Joined(device=keeper.device, name=name, role="keeper")]
                )
                made = Setup("keeper", folder, family, name, session.email, recovering=True)
                # Before the family arrives here, which can take minutes: one taken meanwhile
                # would make two keepers. What Drive can't do just now, the rounds do.
                with contextlib.suppress(DriveError):
                    await asyncio.to_thread(self._earlier_offers, mirror, made)
                await self._take_part(made)
                await self._take_in(backup_first=True)  # if a photo's still to come: next round
            await self._in_step()
        self.nudge()  # a round soon: the old computer may have published just before it heard

    async def _family_folders(self, drive: DriveLike) -> list[str]:
        """The family folders in this account's own Drive: its folders that hold a family,
        whatever they're called, as anyone may rename one in Drive."""
        found: list[str] = []
        for folder in await asyncio.to_thread(drive.own_holding, "family.json"):
            children = await asyncio.to_thread(drive.children, folder)
            if {"family.json", "recovery"} <= {child.name for child in children}:
                found.append(folder)
        return found

    async def _opened_by(self, drive: DriveLike, code: str) -> str:
        """The family folder in this account's own Drive that the recovery code opens: the one
        whose newest recovery file it unlocks."""
        found = await self._family_folders(drive)
        if not found:
            raise RuleError(
                "no_family_folder_found",
                "There's no family folder in this Google account's Drive. Sign in with the "
                "account that holds it.",
            )
        opened = [
            (await asyncio.to_thread(self._newest_record, drive, folder), folder)
            for folder in found
            if await asyncio.to_thread(self._opens, drive, folder, code)
        ]
        if opened:
            # Of two of one family, as when a move was stopped, the one that went on; of two that
            # went as far, the one everyone reads: a move shares the new one last of all.
            furthest = [folder for number, folder in opened if number == max(opened)[0]]
            if len(furthest) == 1:
                return furthest[0]
            shared = {
                folder: len(await asyncio.to_thread(drive.shared_with, folder))
                for folder in furthest
            }
            return max(furthest, key=lambda folder: (shared[folder], folder))
        raise RuleError(
            "not_recovered",
            "That recovery code doesn't open any family folder in this Google account's Drive. "
            "Check it, and try again.",
        )

    @staticmethod
    def _newest_record(drive: DriveLike, folder: str, keeper: bytes | None = None) -> int:
        """The number of the newest change set a family folder in Drive holds; 0 for none.
        `keeper`: the newest signed with this key, for a folder that may be someone else's, who
        can name a file as they like."""
        found = sorted(
            (
                (int(item.name.partition("-")[0]), item.id)
                for record in drive.children(folder)
                if record.folder and record.name == "record"
                for item in drive.children(record.id)
                if item.name.endswith(".chg")
                and item.name.partition("-")[0].isdecimal()
                and (item.size or 0) <= LARGEST
            ),
            reverse=True,
        )
        if keeper is None:
            return found[0][0] if found else 0
        for number, file in found[:SIGNED_AMONG]:
            try:
                unseal(drive.download(file), f"record/{number}", Kind.RECORD, {keeper}, None)
            except RefusedError:
                continue
            return number
        return 0

    @staticmethod
    def _opens(drive: DriveLike, folder: str, code: str) -> bool:
        """Whether the recovery code opens a family folder's newest recovery file."""
        children = {child.name: child for child in drive.children(folder)}
        family, recovery = children.get("family.json"), children.get("recovery")
        if family is None or recovery is None or not recovery.folder:
            return False
        versions = [
            (int(item.name.removesuffix(".bin")), item)
            for item in drive.children(recovery.id)
            if item.name.endswith(".bin") and item.name.removesuffix(".bin").isdigit()
        ]
        if not versions:
            return False
        version, newest = max(versions, key=lambda found: found[0])
        return Keeper.opens(drive.download(family.id), drive.download(newest.id), version, code)

    async def _reach[T](self, work: Callable[[], T]) -> T:
        """Drive's work, with its errors in plain words."""
        with self._plainly():
            return await asyncio.to_thread(work)

    # The keeper's

    async def invite(self, request: Invite) -> None:
        """Share the family folder with a relative's Google account; then the invitation is
        theirs to have. A computer of the keeper's own, with the keeper's own account, reaches
        the folder already: it needs only the invitation."""
        async with self.lock:
            with self._plainly():
                if isinstance(self.computer, Member):
                    # Another of the keeper's own computers, allowed to: its account is the
                    # keeper's, which owns the family folder. The keeper's computer hears of it,
                    # so it doesn't stop sharing with an account it removed before.
                    member, drive, setup = self._helper()
                    if request.email.casefold() == self._own_account().casefold():
                        return
                    await self._reach(lambda: drive.share(setup.folder, request.email))
                    await asyncio.to_thread(
                        self._instruct, member, setup, action="invited", email=request.email
                    )
                    self.nudge()
                    return
                _, drive, setup = self._keeper()
                if request.email.casefold() == self._own_account().casefold():
                    return
                await self._reach(lambda: drive.share(setup.folder, request.email))
                # Asked back before Drive stopped sharing with it after a removal: it stays
                # shared.
                wanted = request.email.casefold()
                setup.unshare = [email for email in setup.unshare if email.casefold() != wanted]
                setup.unshare_since.pop(wanted, None)
                setup.unshare_at.pop(wanted, None)
                self._save_setup()

    async def admit(self, request: Admit) -> None:
        """Let a computer in, with a role. One turned away isn't asking any more: it asks
        again, as a new computer, if it was turned away by mistake. On another of the keeper's
        own computers allowed to, it's asked of the keeper's computer, which lets them in
        at its next round, once it has checked the code is the one it works out itself."""
        if isinstance(self.computer, Member):
            async with self.lock:
                with self._plainly():
                    member, _, setup = self._helper()
                    found = next((r for r in self.requests if r[0] == request.device), None)
                    if found is None:
                        raise NotFoundError("That computer isn't asking to join.")
                    device, code, email = found
                    instruction = await asyncio.to_thread(
                        self._instruct,
                        member,
                        setup,
                        action="let_in",
                        joining=device,
                        code=code,
                        role=request.role,
                    )
                    name = self._asking_name(device, email)
                    setup.asked.append(
                        {"number": instruction.number, "device": device, "name": name}
                    )
                    self._save_setup()
                await self._in_step()  # up to its own folder, for the keeper's computer
            return
        async with self.lock:
            with self._plainly():
                keeper, _, setup = self._keeper()
                asks = await asyncio.to_thread(keeper.asking, frozenset(setup.refused))
                ask = next((ask for ask in asks if ask.device == request.device), None)
                if ask is None:
                    raise NotFoundError("That computer isn't asking to join.")
                await asyncio.to_thread(keeper.admit, ask, request.role)
            await self._in_step()

    async def refuse(self, request: OneComputer) -> None:
        async with self.lock:
            _, _, setup = self._keeper()
            if request.device not in setup.refused:
                setup.refused.append(request.device)
                self._save_setup()

    async def remove(self, request: OneComputer) -> None:
        """Let a computer go: it can't read what's published after, and if it was the last of
        its Google account's computers, the folder isn't shared with that account any more.
        What Drive can't do just now, the next round does."""
        async with self.lock:
            with self._plainly():
                keeper, _, setup = self._keeper()
                known = keeper.known.get(request.device)
                if known is None or request.device == keeper.device:
                    raise NotFoundError("That computer isn't in the family.")
                if known.role == "removed":
                    return
                email = self._email_of(request.device)
                others = [
                    device
                    for device, other in keeper.known.items()
                    if device not in (request.device, keeper.device)
                    and other.role != "removed"
                    and self._email_of(device).casefold() == email.casefold()
                ]
                # A computer of the keeper's own: the keeper's account keeps its folder.
                if email and not others and email.casefold() != self._own_account().casefold():
                    setup.unshare.append(email)  # noted before the removal: never forgotten
                    noted = datetime.now(UTC).isoformat(timespec="seconds")
                    setup.unshare_since[email.casefold()] = noted
                    self._save_setup()
                if request.device in setup.helpers:
                    setup.helpers.remove(request.device)  # it hears so at the next round
                    self._save_setup()
                await asyncio.to_thread(keeper.remove, request.device)
                if email.casefold() in setup.unshare_since:
                    # Its place in the record, which an invitation is ordered against.
                    setup.unshare_at[email.casefold()] = keeper.applied
                    self._save_setup()
            await self._in_step()

    async def allow_helper(self, request: Helper) -> None:
        """Let another of the keeper's own computers invite and let in for it, or no
        longer: one on the keeper's own Google account, of any kind. It hears so at its next
        round, from what this computer leaves it at this one's. Allowed for the first time
        here, as on a keeper's computer recovered or taken over, what it asked before is never
        carried out now: only what it asks from here on (0.8.0)."""
        async with self.lock:
            keeper, _, setup = self._keeper()
            if request.device not in self._own_computers(keeper, setup):
                raise RuleError(
                    "not_your_own",
                    "Only another of your own computers, on your Google account, can invite and "
                    "let in for you.",
                )
            if request.allowed and setup.recovering:
                raise RuleError(
                    "still_recovering",
                    "The family is still coming back to this computer: allow it once it has.",
                )
            setup.helpers = [device for device in setup.helpers if device != request.device]
            if request.allowed:
                setup.helpers.append(request.device)
                if request.device not in setup.instructed:
                    last = await asyncio.to_thread(keeper.last_instruction, request.device)
                    setup.instructed[request.device] = last
            self._save_setup()
        self.nudge()

    async def change_role(self, request: ChangeRole) -> None:
        """Another role for a computer let in already: it acts on it at its next round.
        Its changes waiting for review come first, so a contributor's never come in by
        themselves because it became trusted, and a viewer-to-be's are never dropped unseen.
        What it sent before it knew is taken as it was then: what this computer has from it
        until the change goes up to Drive, at the round now (computers.py, `before`)."""
        async with self.lock:
            with self._plainly():
                keeper, _, _ = self._keeper()
                known = keeper.known.get(request.device)
                if known is None or request.device == keeper.device or known.role == "removed":
                    raise NotFoundError("That computer isn't in the family.")
                if known.role == request.role:
                    return
                waiting = next(
                    (changes for changes in self.waiting if changes.device == request.device),
                    None,
                )
                if waiting is not None:
                    count = waiting.changed
                    what = f"{count} change{'' if count == 1 else 's'}" if count else "changes"
                    raise RuleError("changes_waiting", f"Review its {what} first.", count=count)
                await asyncio.to_thread(keeper.change_role, request.device, request.role)
            await self._in_step()

    # Handing over the keeper

    async def _may_offer(self, keeper: Keeper, setup: Setup, device: str) -> str:
        """What stands in the way of offering the family to `device`'s computer, in plain
        words; "" for nothing. The family is in step, so the offer carries all of it; nothing
        waits for the keeper, which the new one couldn't answer; and that computer can take
        over."""
        name = keeper.known[device].name
        if not self.went_through or self.problem:
            return "The family isn't in step just now: keep in step first, with Sync now."
        if changes_between(keeper.state["people"], await self._entries_here()):
            return "Your latest changes haven't gone out yet: try again in a minute."
        if self.mirror is not None and not await asyncio.to_thread(self._all_sent, self.mirror):
            return "Photos and stories are still going up to the family folder: try again soon."
        if self.waiting:
            return "Review the changes waiting first: the new keeper couldn't answer them."
        if await asyncio.to_thread(keeper.asking, frozenset(setup.refused)):
            return "Answer the computers asking to join first."
        about = await asyncio.to_thread(keeper.about, device)
        if about is None or about.handover < HANDOVER:
            return (
                f"{name} runs an earlier AncesTree, which can't take the family: it can once "
                "it has updated itself, within a day of being on."
            )
        return ""

    def _all_sent(self, mirror: Mirror) -> bool:
        """Whether every file of the family folder here is in Drive as it is here. Half a file,
        left as the app ended, is never sent, and stands in nothing's way."""
        for path in self.local.rglob("*"):
            relative = path.relative_to(self.local).as_posix()
            if not path.is_file() or path.name.endswith(".part") or not mirror.carries(relative):
                continue
            if not mirror.sent(relative):
                return False
        return True

    async def offer(self, request: OfferFamily) -> None:
        """Hand the family to another of its computers: the offer, locked for it alone.
        While it stands, this computer keeps nothing: it publishes nothing, reviews nothing,
        and the family can't be changed here, so two computers never keep it at once."""
        async with self.lock:
            with self._plainly():
                keeper, drive, setup = self._keeper()
                known = keeper.known.get(request.device)
                if known is None or request.device == keeper.device or known.role == "removed":
                    raise NotFoundError("That computer isn't in the family.")
                if why := await self._may_offer(keeper, setup, request.device):
                    raise RuleError("not_now", why)
                newcomer = None
                # Kept until the family is taken, even once the offer's withdrawn: taken
                # meanwhile, this computer comes back under it all the same.
                identity = await asyncio.to_thread(self._comes_back_as, setup)
                (self.dir / NEWCOMER).unlink(missing_ok=True)  # an earlier offer's, if any
                if request.after != "leave":
                    device, sign, dh = identity
                    kept = {
                        "device": device,
                        "sign": sign.private_bytes_raw().hex(),
                        "dh": dh.private_bytes_raw().hex(),
                        "role": request.after,
                    }
                    await asyncio.to_thread(
                        write_secret, self.dir / NEWCOMER, json.dumps(kept).encode()
                    )
                    newcomer = Newcomer(
                        device=device,
                        name=setup.computer,
                        role=request.after,
                        sign=sign.public_key().public_bytes_raw().hex(),
                        dh=dh.public_key().public_bytes_raw().hex(),
                    )
                own = self._own_account().casefold()
                invited = [
                    email
                    for email in await self._reach(lambda: drive.shared_with(setup.folder))
                    if email.casefold() != own and email not in setup.unshare
                ]
                offer = await asyncio.to_thread(
                    keeper.offer, request.device, newcomer, dict(setup.accounts), invited
                )
                setup.offer = {
                    "id": offer.id,
                    "to": request.device,
                    "after": request.after,
                    "made": offer.made,
                }
                setup.offers.append(offer.id)
                self._save_setup()
                self.waiting, self._news = [], ""
            await self._in_step()

    def _comes_back_as(self, setup: Setup) -> tuple[str, Ed25519PrivateKey, X25519PrivateKey]:
        """The identity this computer offers to come back in under: the one it offered last,
        while an earlier offer may still turn out to have been taken, as that new keeper let it
        in under it; otherwise a new one."""
        if setup.offers:
            with contextlib.suppress(ProtectError, OSError, ValueError, KeyError, TypeError):
                return self._identity(json.loads(read_secret(self.dir / NEWCOMER) or b""))
        return secrets.token_hex(8), Ed25519PrivateKey.generate(), X25519PrivateKey.generate()

    @staticmethod
    def _identity(kept: dict[str, str]) -> tuple[str, Ed25519PrivateKey, X25519PrivateKey]:
        """A computer's place in the family and its private keys, as NEWCOMER holds them."""
        sign = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(kept["sign"]))
        return kept["device"], sign, X25519PrivateKey.from_private_bytes(bytes.fromhex(kept["dh"]))

    async def withdraw(self) -> None:
        """The keeper's offer of the family taken back: it keeps the family as before.
        Nothing reached the record, so nothing needs putting back. Taken meanwhile, the new
        keeper's word comes all the same, and this computer stops, as a replaced keeper does."""
        async with self.lock:
            with self._plainly():
                _, _, setup = self._keeper(offering=True)
                if not setup.offer:
                    return
                mirror = self.mirror
                if mirror is not None:
                    offered = f"offers/{setup.offer['to']}.bin"
                    await self._reach(lambda: mirror.bin(offered))
                setup.offer = {}
                self._save_setup()
            await self._in_step()

    async def accept(self) -> None:
        """Take the family on the keeper's offer: this computer becomes the keeper, with
        the keeper's keys and list. What's here is backed up first. Another person's computer
        moves the family folder into its own Drive, shared with every relative's account, the
        old keeper's too, and gets a new recovery code; a computer of the keeper's own keeps the
        folder where it is, and the code its owner has. The old keeper comes back in as a
        relative, under the identity it offered, or leaves; this computer's old place as a
        relative goes.

        All of it is made ready beside this computer's own part, in `next`, the new folder in
        Drive too: until it's whole, this computer is the relative it was, the old keeper keeps
        the family, and the offer can be accepted again. Then it's put in place, and only then
        does this computer's word, in the folder that was its own, tell the old keeper
        (`_tell`), at this round or the next that can."""
        async with self.lock:
            with self._plainly():
                computer, setup, mirror = self.computer, self.setup, self.mirror
                if not isinstance(computer, Member) or setup is None or mirror is None:
                    raise RuleError("no_offer", NO_OFFER)
                drive, session = self._ready(set_up=True)
                await self._reach(mirror.pull)
                offer = await asyncio.to_thread(computer.read_offer)
                place = f"offers/{computer.device}.bin"
                if offer is None or offer.id == setup.declined or not mirror.listed(place):
                    raise RuleError("no_offer", NO_OFFER)
                graph = await self._graph()
                try:
                    await asyncio.to_thread(
                        write_archive,
                        graph,
                        self.ctx.data_dir,
                        self.ctx.backups,
                        family=self.ctx.family,
                    )
                except OSError as error:
                    raise RuleError(
                        "not_backed_up",
                        f"Nothing changed: the family here couldn't be backed up first to "
                        f"{self.ctx.backups}: {plainly(error)}.",
                    ) from error
                # The family as the record has it, before it's kept from here: whatever hadn't
                # arrived, or was lost with the database here, would be taken out for everyone.
                await self._settle_database()
                await asyncio.to_thread(computer.receive)
                self._heard_back(computer, setup)
                if not await self._take_in():
                    raise RuleError(
                        "still_arriving",
                        "The family is still arriving on this computer: accept once all of it "
                        "has. Nothing changed.",
                    )
                try:
                    await self._make_ready(computer, setup, mirror, drive, session, offer)
                except OSError as error:
                    raise RuleError(
                        "not_taken",
                        f"The family couldn't be made ready to keep here: {plainly(error)}. "
                        "Nothing changed: accept it again once that's put right.",
                    ) from error
                await asyncio.to_thread(self._load_part)
                self.waiting, self.pending = [], 0
                log.info("This computer keeps the family now: it was handed over")
            if not self.broken:
                await self._in_step()

    async def _make_ready(
        self,
        computer: Member,
        setup: Setup,
        mirror: Mirror,
        drive: DriveLike,
        session: Session,
        offer: Offer,
    ) -> None:
        """This computer's part as the keeper, in `next`: a copy of the family folder's files,
        the keeper's keys, a new recovery code, and, for another person's computer, the family
        folder in its own Drive, whole and shared. Its setup is written last: with it there,
        this computer is the keeper, whatever happens after."""
        await asyncio.to_thread(self._put_aside, drive, computer, setup, mirror)
        old_keeper = mirror.owner("family.json")
        own = old_keeper.casefold() == session.email.casefold()
        old = computer.device
        ready = self.next
        # Everyone's from here on, and the old folder goes: a copy damaged here comes again first.
        if damaged := await asyncio.to_thread(computer.damaged):
            await self._reach(partial(mirror.pull, damaged))
        await asyncio.to_thread(self._copy_family_folder, ready / "folder")
        keeper, code = await asyncio.to_thread(
            partial(
                Keeper.take_over,
                computer,
                offer,
                setup.computer,
                ready / "folder",
                ready / "computer",
                new_code=not own,
            )
        )
        accounts = dict(offer.accounts)
        accounts.pop(old, None)
        if offer.newcomer is not None and old_keeper:
            accounts[offer.newcomer.device] = old_keeper
        folder = setup.folder
        if own:
            if (self.dir / "mirror.json").is_file():  # what's known of the same folder in Drive
                await asyncio.to_thread(
                    shutil.copyfile, self.dir / "mirror.json", ready / "mirror.json"
                )
        else:
            folder = (await self._new_family_folder(drive, keeper.family, session, ready)).root
            emails = {
                email
                for device, email in accounts.items()
                if device in keeper.known and keeper.known[device].role != "removed"
            } | set(offer.invited)
            for email in sorted(emails, key=str.casefold):
                if email.casefold() != session.email.casefold():
                    await self._reach(partial(drive.share, folder, email))
        await asyncio.to_thread(keeper.adopt_folder)
        await asyncio.to_thread(keeper.write_took, old, offer.id, "" if own else folder)
        if code:
            await asyncio.to_thread(write_secret, ready / "recovery-code.bin", code.encode())
        # Withdrawn while all this went up, which can take minutes: the old keeper has gone on
        # keeping the family, and what it changed since would be lost.
        await self._reach(mirror.pull)
        if not mirror.listed(f"offers/{old}.bin"):
            await asyncio.to_thread(self._put_aside, drive, computer, setup, mirror)
            raise RuleError("no_offer", NO_OFFER)
        made = Setup(
            "keeper",
            folder,
            setup.family,
            setup.computer,
            session.email,
            accounts=accounts,
            own_folder=setup.own_folder,  # until the old keeper has been told in it
        )
        await asyncio.to_thread(self._write_text, ready / "setup.json", made.kept())

    def _copy_family_folder(self, to: Path) -> None:
        """The family folder's own files here, copied: not the offers, nor relatives' files. What
        the keeper before left its other computers comes too, for this one to tell them
        they help no more."""
        for path in sorted(self.local.rglob("*")):
            relative = path.relative_to(self.local).as_posix()
            if not path.is_file() or path.name.endswith(".part"):
                continue
            if relative.startswith((*FAMILY_FOLDER_FILES, "helping/")):
                (to / relative).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, to / relative)

    def _put_aside(self, drive: DriveLike, computer: Member, setup: Setup, mirror: Mirror) -> bool:
        """What was made ready to take the family over, and never became whole, gone: here, and
        in this account's Drive, where nobody was told of the new family folder; whether there
        was any."""
        if not self.next.exists():
            return False
        if mirror.owner("family.json").casefold() != self._own_account().casefold():
            for folder in drive.own_folders(f"{FOLDER_NAME} ({computer.family})"):
                try:
                    if folder.id != setup.folder:
                        drive.trash(folder.id)
                except DriveError as error:  # nobody reads it: left
                    log.warning("A family folder that never became whole stays: %s", error)
        shutil.rmtree(self.next, ignore_errors=True)
        return True

    async def _tell(self, mirror: Mirror, keeper: Keeper, setup: Setup) -> str:
        """This computer's word that it took the family over, put in the folder that was its own
        as a relative, which the old keeper's computer reads; and, where the family folder
        stayed, the offer taken out of it. Until it's there, the note that it isn't."""
        try:
            folder = await asyncio.to_thread(mirror.drive.get, setup.own_folder)
            named = OWN_FOLDER_NAMED.fullmatch(folder.name)  # by the relative this one was
            word = await asyncio.to_thread(keeper.own_word, named[2] if named else "")
            if word is not None:
                offered = f"offers/{word[0]}.bin"
                own = self._relatives_mirror(mirror.drive, setup.own_folder, word[0])
                await asyncio.to_thread(own.push)
                if mirror.listed(offered):
                    await asyncio.to_thread(mirror.bin, offered)
        except DriveError as error:
            log.warning("The old keeper's computer couldn't be told: %s", error)
            return TELLING
        setup.own_folder = ""
        self._save_setup()
        return ""

    async def decline(self) -> None:
        """The keeper's offer of the family turned down: said in this computer's own
        folder, so the keeper's computer keeps the family again."""
        async with self.lock:
            computer, setup = self.computer, self.setup
            if not isinstance(computer, Member) or setup is None:
                raise RuleError("no_offer", NO_OFFER)
            offer = await asyncio.to_thread(computer.read_offer)
            if offer is None:
                return
            await asyncio.to_thread(computer.write_about, __version__, offer.id)
            setup.declined, setup.about = offer.id, __version__
            self._save_setup()
            await self._in_step()

    def _offered_here(self) -> OfferHere | None:
        """The family offered to this relative's computer, unless its owner turned it down."""
        computer, setup, mirror, session = self.computer, self.setup, self.mirror, self.session
        if not isinstance(computer, Member) or setup is None or mirror is None:
            return None
        offer = computer.read_offer()
        listed = mirror.listed(f"offers/{computer.device}.bin")  # not withdrawn since
        if offer is None or offer.id == setup.declined or not listed:
            return None
        keeper: dict[str, Any] = next(
            (info for info in computer.state["members"].values() if info["role"] == "keeper"), {}
        )
        email = session.email if session else setup.account
        return OfferHere(
            keeper=str(keeper.get("name", "")),
            made=datetime.fromisoformat(offer.made),
            own=mirror.owner("family.json").casefold() == email.casefold(),
        )

    async def _taken(
        self, keeper: Keeper, setup: Setup, mirror: Mirror, *, overtaken: bool
    ) -> Literal["", "handed over", "out of reach"]:
        """Whether the computer the family was offered to has taken it, and this one keeps
        it no more. By its word, and once it's whole: the record gone on without this computer,
        in this family folder, or in the one the word names; or in another since, as when the
        new keeper moved it, or handed it on, before this computer heard. Until then nothing is
        given up here. One that leaves the family isn't shared the new folder, and goes by the
        word. "out of reach": the folder the word names isn't there for this account, as when
        the new keeper let this computer go: it keeps the family no more, and gives nothing up."""
        word = await asyncio.to_thread(keeper.taken_over, set(setup.offers))
        if word is None:
            return ""
        took = word[1]
        drive, stays = mirror.drive, (self.dir / NEWCOMER).is_file()
        here = not took.folder or took.folder == setup.folder
        if here:
            whole = overtaken
        else:
            whole = not stays or await asyncio.to_thread(self._gone_on, drive, took.folder, keeper)
        if whole or await asyncio.to_thread(self._moved_on, drive, keeper, setup):
            await self._handed_over(keeper, setup, mirror, *word)
            return "handed over"
        if not here and not await asyncio.to_thread(self._in_reach, drive, took.folder):
            log.warning("The family was taken over, in a folder this computer can't reach")
            return "out of reach"
        log.warning("The family was taken over, but its record hasn't gone on yet: waiting")
        return ""

    def _moved_on(self, drive: DriveLike, keeper: Keeper, setup: Setup) -> bool:
        """Whether the family is kept in another folder than this computer's, in this account or
        shared with it, further on by the keeper's own signature: anyone may copy the folder."""
        name = f"{FOLDER_NAME} ({keeper.family})"
        folders = [*drive.own_folders(name), *drive.shared_folders(name)]
        return any(
            folder.id != setup.folder
            and self._gone_on(drive, folder.id, keeper)
            and self._newest_record(drive, folder.id, keeper.keeper) > keeper.applied
            for folder in folders
        )

    @staticmethod
    def _in_reach(drive: DriveLike, folder: str) -> bool:
        """Whether a folder in Drive is there, for the account signed in here."""
        try:
            drive.get(folder)
        except DriveError as error:
            if error.status != 404:
                raise
            return False
        return True

    def _gone_on(self, drive: DriveLike, folder: str, keeper: Keeper) -> bool:
        """Whether a folder in Drive holds this family, by its id and its keeper's key, with a
        change set in its record that isn't in this computer's: neither written here, nor read
        before it kept the family, as when it came back with the recovery code."""
        try:
            inside = {item.name: item for item in drive.children(drive.get(folder).id)}
            family, record = inside.get("family.json"), inside.get("record")
            if family is None or record is None:
                return False
            found = FamilyFile.model_validate_json(drive.download(family.id))
            if found.family != keeper.family or found.keeper_sign != keeper.keeper.hex():
                return False
            mine = keeper.data / "published" / "record"
            others = {
                item.name
                for item in drive.children(record.id)
                if item.name.endswith(".chg") and not (mine / item.name).is_file()
            }
            return bool(others and others - keeper.record_names())
        except DriveError as error:
            if error.status != 404:
                raise
            return False
        except ValueError:
            return False

    async def _handed_over(
        self, keeper: Keeper, setup: Setup, mirror: Mirror, by: str, took: TookOver
    ) -> None:
        """The family taken by the computer it was offered to: this one keeps it no more.
        Its copy of the keeper's keys goes, as they'd be a second keeper's; once the family has
        moved to the new keeper's Drive, the old family folder goes to Drive's bin, so
        relatives' computers follow it; and this computer carries on as a relative, under the
        identity it offered, or leaves the family folder, as its owner chose. Stopped anywhere,
        the next round carries it on: what it's to be is made ready first (`next`), and names
        the old folder until that's in the bin."""
        to = keeper.known.get(by)
        name = to.name if to else ""
        moved = took.folder if took.folder != setup.folder else ""
        kept = await asyncio.to_thread(read_secret, self.dir / NEWCOMER)
        if kept is None:
            left = ""
            if moved:
                try:
                    await asyncio.to_thread(mirror.drive.trash, setup.folder)
                except DriveError as error:
                    if error.status not in (403, 404):
                        raise  # Drive's own trouble: again at the next round
                    log.warning("The old family folder couldn't go to Drive's bin: %s", error)
                    left = OLD_FOLDER if error.status == 403 else ""
            await asyncio.to_thread(shutil.rmtree, self.next, ignore_errors=True)
            await asyncio.to_thread(self._write_text, self.next / "leaves", "")
            await asyncio.to_thread(self._load_part)  # the keeper's keys go, and all it kept
            self.waiting = []
            if not self.broken:
                self.problem = left
                log.info("The family was handed over: this computer left the family folder")
            return
        identity = json.loads(kept)
        ready = self.next
        await asyncio.to_thread(shutil.rmtree, ready, ignore_errors=True)
        await asyncio.to_thread(
            Member.newcomer,
            ready / "folder",
            ready / "computer",
            keeper.family,
            keeper.keeper,
            self._identity(identity),
        )
        made = Setup(
            "member",
            took.folder or setup.folder,
            setup.family,
            setup.computer,
            setup.account,
            acted_on=identity["role"],
            handed={"to": name, "role": identity["role"]},
            moved_from=setup.folder if moved else "",
        )
        await asyncio.to_thread(self._write_text, ready / "setup.json", made.kept())
        await asyncio.to_thread(self._load_part)
        self.waiting = []
        if self.setup is None:
            return  # not in place yet: the next round's to do
        (self.dir / NEWCOMER).unlink(missing_ok=True)
        self.problem = ""  # what was said while the family was offered, or out of reach
        log.info("The family was handed over: this computer carries on as a relative")
        self.problem = await asyncio.to_thread(self._bin_old_folder, mirror.drive, self.setup)
        self.nudge()  # its first round as one soon, for the family to arrive

    def _bin_old_folder(self, drive: DriveLike, setup: Setup) -> str:
        """The family folder this computer kept, put in Drive's bin now the family has moved to
        another keeper's, so relatives' computers follow it there; until it is, the note that
        it's to be deleted. The keeper's own, rebuilt: out of reach isn't gone, as it may be
        another account's, or another project's."""
        try:
            drive.trash(setup.moved_from)
        except DriveError as error:
            if error.status != 404 or setup.role == "keeper":
                log.warning("The old family folder couldn't go to Drive's bin: %s", error)
                return OLD_FOLDER
        setup.moved_from = ""
        self._save_setup()
        return ""

    async def new_recovery_code(self) -> str:
        """A new recovery code, for one lost or seen by someone else (0.3.1): the keeper's keys
        locked with it in the newest recovery file, which a new computer opens. Once that's in
        Drive, the older files, locked with the old code, go to Drive's bin, and the old code
        opens nothing."""
        async with self.lock:
            with self._plainly():
                keeper, _, setup = self._keeper()
                code = await asyncio.to_thread(self._new_code, keeper, setup)
            await self._in_step()
            return code

    async def leave(self) -> None:
        """This computer out of its family folder (0.3.1): it keeps the family as it is, and
        can change it as its own again; it can join a family folder afresh, or start one.
        What it kept for the family folder is set aside, never deleted: its keys go with it.
        Its sign-in to Google is forgotten.
        The keeper's computer may leave only once another keeps the family, or its part can't
        be opened here: otherwise the family would stop reaching everyone."""
        async with self.lock:
            if self.broken in (IN_USE, UNFINISHED):
                raise RuleError("in_use", self.broken)
            if self.setup is None and not self.broken:
                raise RuleError("no_family_folder", "This computer takes part in no family folder.")
            if not self._may_leave():
                raise RuleError(
                    "keeper_stays",
                    "The keeper's computer can't leave the family folder: the family would stop "
                    "reaching everyone.",
                )
            if self.signing_in is not None:
                self.signing_in.close()
                self.signing_in = None
            # The keeper's own Google project stays, to keep the family again; a relative's
            # was the keeper's, and goes with the rest (0.4.0).
            keep_client = self.setup is None or self.setup.role == "keeper"
            await asyncio.to_thread(self._set_aside, keep_client)

    def _set_aside(self, keep_client: bool) -> None:
        """What this computer kept for the family folder, set aside, never deleted: it takes
        part in none now, and keeps the family as it is, its own again. `keep_client`: the
        keeper's own Google project, kept to keep a family again. The sign-in to Google alone
        is forgotten, as when signing out: nothing would use it again, or show it was there."""
        if self.dir.exists():
            stamp = datetime.now().astimezone().strftime("%Y-%m-%dT%H-%M-%S")
            aside = self.dir.with_name(f"familyfolder-left-{stamp}")
            number = 1
            while aside.exists():
                number += 1
                aside = self.dir.with_name(f"familyfolder-left-{stamp}-{number}")
            (self.dir / "google.bin").unlink(missing_ok=True)
            moved(self.dir, aside)
            if keep_client and (aside / CLIENT).is_file():
                self.dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(aside / CLIENT, self.dir / CLIENT)
        if not keep_client:
            self.client = None
        self.invited = None
        self.session = self.drive = self.mirror = None
        self.setup, self.computer = None, None
        self.recovery_code, self.broken, self.problem = None, "", ""
        self.pending, self.waiting, self.last_sync = 0, [], None
        self.moving, self._before, self.lost = False, None, False
        # Nor is anything said of it from here on, there or in the family folder joined next.
        self.trouble, self._news, self.taken_in, self.came_in = "", "", [], None
        self._unsaid = []
        self.helping, self.requests = None, []
        self.went_through, self._look_again = False, 0.0

    async def _settle_database(self) -> None:
        """A database made after the family here was last in step, asked once after each start: the
        one before was moved or deleted, or wouldn't open, and everyone gone with it would go out
        as taken out, of everyone's. The family is brought back instead, from the family folder,
        and nothing goes out until it's here. What's here meanwhile is backed up first. A backup
        the keeper restores before it's back is what they chose, and goes out instead."""
        computer, setup = self.computer, self.setup
        if self._made is None or computer is None or setup is None:
            return
        if self._same_database and setup.restored != DATABASE_LOST:
            return
        made = await self._made() if setup.in_step else None
        if setup.restored == DATABASE_LOST and made is None and isinstance(computer, Keeper):
            setup.recovering, setup.restored = False, ""
            self._save_setup()
        last = datetime.fromisoformat(setup.in_step) if setup.in_step else None  # to the second
        if made is not None and last is not None and made - last >= timedelta(seconds=1):
            familys = await asyncio.to_thread(self._familys)
            family = await self._graph()
            # Nobody of the family's in it: else it's only a clock that was put right since.
            here = {f"person/{person['id']}" for person in family["people"]}
            if here.isdisjoint(familys) and any(key.startswith("person/") for key in familys):
                log.error("The family's database is a new one: the family is brought back")
                # Even with nobody in it: photos and stories changed since may be here.
                await asyncio.to_thread(
                    write_archive,
                    family,
                    self.ctx.data_dir,
                    self.ctx.backups,
                    family=self.ctx.family,
                )
                setup.recovering, setup.restored = True, DATABASE_LOST
                self._save_setup()
        self._same_database = True

    async def _family_here(self) -> dict[str, Any]:
        """The family as the database holds it, for the family folder: read whole only when
        something was saved in it since it was last read, by this app or anything else, as
        most rounds find nothing new. Read again all the same after each start, after a round
        that failed, once another family took its place, and every ROUNDS_ALIKE looks."""
        mark = await self._changed() if self._changed is not None else frozenset[str]()
        last, self._last_read = self._last_read, None
        if last is not None and mark and last[0] == mark and last[2] > 0:
            family, more = last[1], last[2] - 1
        else:  # the mark comes first: with something saved meanwhile, it's read again
            family, more = await self._graph(), ROUNDS_ALIKE - 1
        self._last_read = (mark, family, more)
        return family

    def _familys(self) -> Entries:
        """The family as the family folder has it, as far as this computer's knows: the keeper's
        as it last published it; a relative's as it last sent it, until what the keeper made of
        that is here, or as it last arrived."""
        if isinstance(self.computer, Keeper):
            published: Entries = self.computer.state["people"]
            return published
        sent = self._last_sent(self.setup.rebuilt) if self.proposing and self.setup else None
        return sent["family"] if sent is not None else self._received() or {}

    def _settings_kept(self) -> dict[str, Any]:
        """The family's titles and places as the family folder has them, if it takes part."""
        return _settings_in(self._familys()) if self.computer is not None else {}

    def _mend_settings(self, familys: Entries) -> None:
        """The family's titles and places put back as the family folder has them, had this
        computer's settings been damaged or lost: they'd go out as taken away, from everyone's.
        Not while a restore moves them."""
        if (self.ctx.data_dir / RESTORING).exists():
            return
        if parts := _settings_in(familys):
            mend_settings(self.ctx.data_dir, parts)

    async def _entries_here(self, *, mending: bool = True) -> Entries:
        """The family here, as entries (`_look`). `mending`: photos and stories this computer
        lost, though nobody took them out, put back first from the family folder: they'd go out
        as taken out, of everyone's. Without, they're only counted as still there."""
        familys = await asyncio.to_thread(self._familys)
        entries = await self._look(familys)
        lost = await asyncio.to_thread(lost_files, familys, entries, self.ctx.data_dir)
        if not lost or not mending:
            entries.update({key: familys[key] for key in lost})
            return entries
        # Looked at again with nothing being changed: a photo being taken off has gone from its
        # folder a moment before the tree says so.
        async with self.history.lock, folders_still():
            entries = await self._look(familys)
            lost = await asyncio.to_thread(lost_files, familys, entries, self.ctx.data_dir)
            if lost:
                back = await asyncio.to_thread(
                    put_back, familys, lost, self._fetch, self.ctx.data_dir
                )
                log.warning(
                    "%d files were gone from people's folders, or held nothing, though nobody took "
                    "them out: %d put back from the family folder",
                    len(lost),
                    back,
                )
                if back:
                    self._news = self._news or FILES_BACK
                self._files_missing = back < len(lost)
                entries.update({key: familys[key] for key in lost})
        return entries

    async def _look(self, familys: Entries) -> Entries:
        """The family as this computer's database holds it, as entries, its files named as the
        family folder names them and their sealed copies kept, once (entries.py). The files are
        looked at each time: another program may have changed a story or a photo. Never while a
        backup is restored: the folders change places before the tree does."""
        computer, setup = self.computer, self.setup
        if computer is None or setup is None:
            return {}
        self._not_restoring()
        await asyncio.to_thread(self._mend_settings, familys)
        graph = await self._family_here()
        named_path = self.dir / "named.json"
        kept = self._read(named_path)  # unreadable, every file is read and named again
        publishing = isinstance(computer, Keeper)
        # The stories are read again once after each start: an earlier version named them as they
        # were saved, not as they're published now.
        again = publishing and not self._stories_named
        # One whose sealed copy is gone is sealed again: given here, nobody else has it yet.
        sealed = await asyncio.to_thread(computer.files_kept)
        named = {
            path: tuple(value)
            for path, value in (kept if isinstance(kept, dict) else {}).items()
            if isinstance(value, list)
            and value[-1] in sealed
            and not (again and path.endswith(f"/{BIOGRAPHY}"))
        }
        entries = await asyncio.to_thread(
            family_entries,
            graph,
            self.ctx.data_dir,
            setup.family,
            computer.put_file,
            named,
            publishing=publishing,
        )
        self._not_restoring()  # nor one that began meanwhile
        self._stories_named = publishing
        if {path: list(looks) for path, looks in named.items()} != kept:
            await asyncio.to_thread(self._write_text, named_path, json.dumps(named))
        return entries

    def _not_restoring(self) -> None:
        if (self.ctx.data_dir / RESTORING).exists():
            raise RuleError("restoring", RESTORING_NOW)

    async def _publish(self, source: Source | None = None) -> int:
        """Publish what changed in the family since it was last published; how many entries.
        `source`: the computer's proposal the changes came from, if they did."""
        keeper, setup = self.computer, self.setup
        if not isinstance(keeper, Keeper) or setup is None:
            return 0
        await self._settle_database()
        if setup.recovering:  # what hasn't arrived would be taken out for everyone
            raise RuleError("recovering", ARRIVING)
        entries = await self._entries_here()
        changes = changes_between(keeper.state["people"], entries)
        if not changes:
            return 0
        seq = await asyncio.to_thread(keeper.publish, list(changes), source)
        if setup.snapshot == 0 or seq - setup.snapshot >= SNAPSHOT_EVERY:
            await asyncio.to_thread(keeper.snapshot)
            setup.snapshot = seq
        setup.published = datetime.now(UTC).isoformat(timespec="seconds")
        self._save_setup()
        return len(changes)

    # A relative's

    def _fetch(self, name: str) -> bytes | None:
        """A photo or a story from its sealed copy here. One that doesn't check out, damaged on
        this computer most likely, is as one that hasn't arrived: it comes again (`pull`)."""
        computer = self.computer
        if computer is None:
            return None
        try:
            return computer.get_file(name)
        except RefusedError as error:
            relative = f"files/{name}.bin"
            if relative not in computer.suspect:  # said once: it's looked at every minute
                log.warning("A photo or a story's copy here didn't check out: %s", error)
            computer.suspect[relative] = str(error)
            return None

    def _read(self, path: Path) -> Any:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except OSError, ValueError:
            return None

    def _write(self, path: Path, value: object) -> None:
        self._write_text(path, json.dumps(value))

    def _clashes(self) -> set[str]:
        kept = self._read(self.dir / CLASHES)
        return {key for key in kept if isinstance(key, str)} if isinstance(kept, list) else set()

    def _received(self) -> Entries | None:
        """The family as it last arrived here; None before it has. PermissionError while another
        program has it: taken for none, what was changed here since would seem to be nothing.
        One damaged is made again, while the record is still where it was when it arrived."""
        path, computer, setup = self.dir / "received.json", self.computer, self.setup
        try:
            received = json.loads(read_when_free(path)) if path.exists() else None
        except ValueError:
            received = None
        if isinstance(received, dict):
            return whole(received)
        if computer is None or setup is None or not setup.restored:
            return None
        entries: Entries = computer.state["people"]
        if _fingerprint(entries) != setup.restored:
            return None
        log.warning("The family as it last arrived here couldn't be read, and is kept again")
        self._write(path, entries)
        return whole(entries)

    async def _take_in(
        self, *, backup_first: bool = False, again: bool = False, waited: bool = False
    ) -> bool:
        """Take in the family that arrived (`_take_in_now`). Something saved here meanwhile,
        while its photos are gathered, say, isn't in what takes this family's place: then
        nothing is replaced, and it's made ready again, with it."""
        self.arriving = ARRIVING
        for _ in range(3):
            try:
                return await self._take_in_now(
                    backup_first=backup_first, again=again, waited=waited
                )
            except ChangedMeanwhileError:
                log.info("The family here changed as the newest was made ready: once more")
        self.arriving = CHANGING
        return False

    async def _take_in_now(self, *, backup_first: bool, again: bool, waited: bool) -> bool:
        """Restore the family the record holds, if it changed since, or `again`; False while a
        photo or a story hasn't arrived yet. The first time, what was here is backed up first:
        a family of its own, entered before it joined, isn't in the folder. On a computer that
        sends its changes, its own changes go back on top: those since the family last
        arrived, or, once the keeper has answered what it sent, only those made since it sent
        them. On any other, where people were moved on its tree since the family last arrived
        stays (0.3.1). After the first time, this computer's Trash stays too: it never travels.
        `waited`: what's to give way (`again`) was backed up at an earlier round, and a viewer's
        words may have been written since: backed up once more, and said."""
        computer, setup = self.computer, self.setup
        if computer is None or setup is None:
            return True
        entries: Entries = computer.state["people"]
        if not entries:
            return True
        fingerprint = _fingerprint(entries)
        answered = setup.answered > setup.rebuilt
        if fingerprint == setup.restored and not answered and not again:
            if isinstance(computer, Member) and computer.applied > setup.restored_seq:
                # The family here is as the record has it now, which changed nothing in it
                # since: what this computer sends is made from here, knowing its role.
                setup.restored_seq = computer.applied
                self._save_setup()
            if setup.recovering:  # all of it is here already
                setup.recovering = False
                self._save_setup()
            return True
        entries = whole(entries)
        family, said, gone, clashes = entries, list[str](), list[str](), set[str]()
        mine: Entries | None = None
        received_path = self.dir / "received.json"
        was = self._received()
        lost = setup.restored == DATABASE_LOST
        # What takes the place of the family here (`family`), by what this computer is: the
        # keeper's family; and
        # - its database lost: what was sent and waits for an answer, on top;
        # - one that sends, its own changes on top; a viewer's words too, but not what it
        #   changed before it became one, which was backed up, and gives way (`again`);
        # - one that only looks: where people were moved on its tree;
        # - the first time, on the keeper's come back with its code, or where what arrived last
        #   can't be read: nothing more.
        if lost:
            gone = [MADE_ANEW]  # nobody took out who isn't here
            waits = self._waiting_answer() if self.sending else None
            if waits is not None and was is not None:  # but what was sent stays on top
                sent = waits["family"]
                family, untouched = self._on_top(was, sent, entries)
                clashes = changed_by_both(was, was, sent, entries)
                clashes |= still_changed(was, sent, self._clashes())
                clashes -= untouched
                gone += gone_with(was, sent, entries)
                family, said = checked(family, entries)
        elif was is not None and (self.proposing or (self.sending and not again)):
            mine = await self._entries_here()
            since, arranged_on = was, None
            if answered:
                sent = self._read(self.dir / "sent" / f"{setup.answered}.json")
                if isinstance(sent, dict):
                    since, arranged_on = sent["family"], was
            now = entries
            if not self.proposing:
                # A viewer's: its words alone, in the stories, and where people sit on its tree.
                # What it sent before it became one, and gave up, isn't something it undid since.
                now, arranged_on = arranged(entries, was, mine), None
                since = {key: value for key, value in since.items() if key.endswith(BIOGRAPHY)}
                since |= {key: value for key, value in mine.items() if not key.endswith(BIOGRAPHY)}
            family, untouched = await asyncio.to_thread(self._on_top, since, mine, now, arranged_on)
            # What the keeper changed too since: said with it when it's sent, and until it's
            # answered, or it would seem made on the keeper's, and a trusted computer's would
            # take its place unasked.
            clashes = changed_by_both(was, since, mine, entries)
            clashes |= still_changed(since, mine, self._clashes())
            clashes -= untouched
            gone = gone_with(since, mine, entries)
            # Everyone and every link this computer changed, checked first, as a restore
            # checks them: what won't come in is the keeper's, or stays out, and is said.
            family, said = checked(family, entries)
        elif was is not None and isinstance(computer, Member):
            mine = await self._entries_here()
            family = arranged(entries, was, mine)
            gone = [GAVE_WAY] if again and waited else []
        elif setup.restored and isinstance(computer, Member):
            # What arrived last can't be read any more, and a newer family has come since: what
            # was changed here can't be told from it, so it's kept in a backup, and said.
            gone = [NOT_TOLD_APART]

        # Its own settings go into the archive too, so they must be as they are now: who they are,
        # or a language, chosen while photos were fetched would be put back.
        own = await asyncio.to_thread(own_settings, self.ctx.data_dir)

        async def still() -> bool:
            self._last_read = None  # read again, not taken as read: it's about to be replaced
            return (
                await asyncio.to_thread(own_settings, self.ctx.data_dir) == own
                # As it is: nothing's put back while the folders change places.
                and await self._entries_here(mending=False) == mine
            )

        received = self.dir / "received"
        received.mkdir(parents=True, exist_ok=True)
        archive = await asyncio.to_thread(
            build_archive,
            family,
            self._fetch,
            self.ctx.data_dir,
            received,
            keep_trash=bool(setup.restored),
        )
        if archive is None:
            return False
        try:
            await self._restore(
                archive,
                backup_first or not setup.restored or bool(gone),
                still if mine is not None else None,
            )
        finally:
            archive.unlink(missing_ok=True)
            self._last_read = None
        said = list(dict.fromkeys([*self._unsaid, *gone, *said]))
        self._unsaid = said
        await asyncio.to_thread(self._write, self.dir / CLASHES, sorted(clashes))
        await asyncio.to_thread(self._write, received_path, entries)
        if was is not None:
            await asyncio.to_thread(self._sent_on, was, entries)
        self.taken_in = said
        self._files_missing = False  # what came has what it has
        if lost:
            self._news = MADE_ANEW
        for sentence in said:
            log.warning("Taking the family in: %s", sentence)
        setup.family = str(entries.get("about", {}).get("name", setup.family))
        setup.restored = fingerprint
        setup.restored_seq = computer.applied
        setup.received = datetime.now(UTC).isoformat(timespec="seconds")
        setup.rebuilt = setup.answered
        setup.recovering = setup.gives_way = False
        self._save_setup()
        self._unsaid = []
        for path in (self.dir / "sent").glob("*.json"):
            if path.stem.isdigit() and int(path.stem) <= setup.answered:
                path.unlink(missing_ok=True)  # answered: what was sent before is settled
        self._replaced()
        return True

    def _on_top(
        self, was: Entries, mine: Entries, now: Entries, arranged_on: Entries | None = None
    ) -> tuple[Entries, set[str]]:
        """The keeper's family with this computer's changes since `was` on top (changes.py's
        `rebased`), and whose life story wasn't changed here, only what people say."""
        family = rebased(was, mine, now, arranged_on=arranged_on)
        if self.computer is None:
            return family, set()
        return with_stories_apart(family, was, mine, now, self._fetch, self.computer.put_file)

    def _waiting_answer(self) -> dict[str, Any] | None:
        """What this computer last sent, while the keeper hasn't answered it."""
        return self._last_sent(self.setup.answered if self.setup is not None else 0)

    def _last_sent(self, after: int) -> dict[str, Any] | None:
        """What this computer last sent, if that was after the one so numbered."""
        numbers = [
            int(path.stem) for path in (self.dir / "sent").glob("*.json") if path.stem.isdigit()
        ]
        if max(numbers, default=0) <= after:
            return None
        sent = self._read(self.dir / "sent" / f"{max(numbers)}.json")
        return sent if isinstance(sent, dict) and isinstance(sent.get("family"), dict) else None

    def _sent_on(self, was: Entries, now: Entries) -> None:
        """What was sent and isn't answered yet, laid over the family as it has arrived since:
        once it's answered, only what was changed here after sending it stays on top, never
        what came from the keeper in between."""
        answered = self.setup.answered if self.setup is not None else 0
        for path in (self.dir / "sent").glob("*.json"):
            sent = self._read(path)
            if path.stem.isdigit() and int(path.stem) > answered and isinstance(sent, dict):
                self._write(path, {**sent, "family": self._on_top(was, sent["family"], now)[0]})

    async def _send(self) -> None:
        """Send the keeper this computer's family, if what it changed is new since it last
        sent it. Changed back as it was, it's sent once more, so the keeper's inbox
        doesn't keep what's no longer asked."""
        computer, setup = self.computer, self.setup
        if not isinstance(computer, Member) or setup is None or not self.sending:
            return
        received = self._received()
        if not received:
            return  # nothing has arrived to change yet
        family = await self._entries_here()
        mine = own_changes(received, family)
        if not self.proposing:  # a viewer's: only its words about people, in the stories
            mine = {key: value for key, value in mine.items() if key.endswith(f"/{BIOGRAPHY}")}
        self.pending = _counted(mine)
        sent_dir = self.dir / "sent"
        last = max(
            (int(path.stem) for path in sent_dir.glob("*.json") if path.stem.isdigit()), default=0
        )
        sent = self._read(sent_dir / f"{last}.json") if last else None
        # Sent already, as it is; but the keeper's computer passes by what was sent before its
        # last answer was heard here, and waits for a fresher one.
        if (
            isinstance(sent, dict)
            and sent.get("answered", 0) == setup.answered
            and sent.get("changes") == json.loads(_canonical(mine))
        ):
            return
        asked = (sent.get("changes") if isinstance(sent, dict) else None) or {}
        if not mine and not asked:
            return  # nothing changed here, and nothing waiting
        if not mine and not self.proposing and not all(key.endswith(BIOGRAPHY) for key in asked):
            return  # sent before it was a viewer, and given up here: the keeper's to look at still
        clashes = self._clashes()
        packed = await asyncio.to_thread(
            lambda: pack(family_to_send(family, received, self.ctx.data_dir, clashes))
        )
        seq = await asyncio.to_thread(
            computer.send,
            [],
            family=packed,
            answered=setup.answered,
            base=setup.restored_seq,
            changed=self.pending,
        )
        await asyncio.to_thread(
            self._write,
            sent_dir / f"{seq}.json",
            {"family": family, "changes": mine, "answered": setup.answered},
        )
        setup.sent_at = datetime.now(UTC).isoformat(timespec="seconds")
        self._save_setup()

    async def _act_on_role(self, computer: Member, setup: Setup) -> bool | None:
        """The role the keeper gave this computer, acted on once, and said here until
        its owner has seen so. One that may no longer send keeps what it changed here in a
        backup first, then takes the keeper's family as it is: whether to take it in again,
        until it has. None while that backup can't be made: nothing replaces the family here
        until it is."""
        role, before = computer.role, setup.acted_on
        if role not in ROLES:
            return False  # waiting to be let in, or removed
        if before not in ROLES or role == before:
            if before != role:  # let in, or here before 0.5.0: nothing to act on
                setup.acted_on = role
                self._save_setup()
            return setup.gives_way
        backup = ""
        if before in MAY_SEND and role not in MAY_SEND:
            received = self._received()
            if received is not None and own_changes(received, await self._entries_here()):
                graph = await self._graph()
                try:
                    made = await asyncio.to_thread(
                        write_archive,
                        graph,
                        self.ctx.data_dir,
                        self.ctx.backups,
                        family=self.ctx.family,
                    )
                except OSError as error:
                    log.warning("What was changed here couldn't be backed up just now: %s", error)
                    return None
                backup, setup.gives_way = made.path.name, True
        earlier = setup.role_changed.get("backup", "")
        setup.role_changed = {"role": role, "backup": backup or earlier}
        setup.acted_on = role
        self._save_setup()
        return setup.gives_way

    def _heard_back(self, computer: Member, setup: Setup) -> None:
        """What the keeper has answered: the newest proposal that waits no more, and every one
        before it, which it stood for. By all it ever sent, not by this round alone: were the
        app to end just as an answer came, it would never be heard, and the keeper's computer
        passes over whatever is sent without having heard it."""
        answered = max(set(range(1, computer.sent + 1)) - set(computer.waiting), default=0)
        if answered <= setup.answered:
            return
        setup.answered = answered
        for seq in [seq for seq in computer.waiting if seq <= answered]:
            computer.waiting.pop(seq)
        computer.save()
        self._save_setup()

    # The keeper's review of what relatives' computers send

    async def _gather_changes(self, keeper: Keeper, setup: Setup) -> None:
        """The changes waiting from relatives' computers: each one's newest proposal. One that
        changes nothing is answered at once; a trusted computer's comes in by itself, unless
        it clashes, takes something out or asks about a look-alike."""
        waiting: list[FolderChanges] = []
        for arrived in await asyncio.to_thread(keeper.newest):
            proposal = arrived.proposal
            if proposal.changed == 0:
                await asyncio.to_thread(keeper.answer, arrived.device, proposal.seq, [], "")
                continue
            known = keeper.known.get(arrived.device)
            if known is None:
                continue
            # Made, or standing for one made, before the computer knew it was trusted: the
            # keeper's to look at.
            trusted = known.role == "trusted" and not arrived.before_role
            if trusted and await self._trusted(keeper, setup, arrived):
                continue
            waiting.append(
                FolderChanges(
                    device=arrived.device,
                    name=arrived.name,
                    email=setup.accounts.get(arrived.device, ""),
                    role=known.role,
                    proposal=proposal.seq,
                    sent_at=datetime.fromisoformat(proposal.made),
                    changed=proposal.changed,
                    words_only=arrived.words_only,
                )
            )
        self.waiting = waiting

    async def _trusted(self, keeper: Keeper, setup: Setup, arrived: Arrived) -> bool:
        """A trusted computer's changes, in by themselves unless they clash, take something
        out or ask about a look-alike; whether they came in."""
        try:
            sent = await asyncio.to_thread(self._read_sent, keeper, setup, arrived)
            plan = await returns.plan_sent(self.ctx, sent)
            if plan.questions or any(change.clash or change.removes for change in plan.changes):
                return False  # for the keeper
            if not plan.changes:
                await self._answered(keeper, sent, returns.everything_left(plan), "")
                return True
            result = await returns.run_sent(self.ctx, self.history, sent, {}, None)
        except RuleError, RefusedError:
            return False  # for the keeper, who sees why
        except Exception:  # never let one computer's changes stop the family's keeping in step
            log.exception("A trusted computer's changes couldn't come in by themselves")
            return False
        self.came_in = datetime.now(UTC)
        await self._answered(keeper, sent, result.left_out, "")
        return True

    def _read_sent(self, keeper: Keeper, setup: Setup, arrived: Arrived) -> returns.Sent:
        """What a computer sent, read strictly, and the family it was made on, from the
        keeper's own record: what it's compared with. What can't be read, or compared, can
        still be turned down."""
        proposal = arrived.proposal
        try:
            found = unpack(proposal.family)
            sent_at = datetime.fromisoformat(proposal.made)
            returned = sent_family(found, arrived.device)
            entries: Entries = keeper.state_at(proposal.base)["people"]
            stories: dict[str, Any] = {}
            for key, value in entries.items():
                parts = key.split("/")
                if len(parts) == 4 and parts[:2] == ["file", "people"] and parts[3] == BIOGRAPHY:
                    data = keeper.get_file(value["blob"])
                    if data is not None:
                        text = lines_ended(story_text(data))  # as it's read from its file
                        stories[parts[2]] = told_story(text)  # parts and all
        except (UnpackError, ReturnedError, RefusedError, ValueError, RecursionError) as error:
            log.warning("What %s sent can't be read here: %s", arrived.name, error)
            raise RuleError(
                "unreadable_changes",
                f"What {arrived.name} sent can't be read here ({plainly(error)}). Take none "
                "of it: their computer hears so, and they can make their changes again.",
            ) from error
        people, links = records(entries)
        base = Base(people=people, links=links, stories=stories, ids={})
        return returns.Sent(
            returned=returned,
            base=base,
            device=arrived.device,
            proposal=proposal.seq,
            computer=arrived.name,
            email=setup.accounts.get(arrived.device, ""),
            sent_at=sent_at,
            packed=base64.b64decode(proposal.family),
            words_only=arrived.words_only,
            fingerprint=hashlib.sha256(proposal.model_dump_json().encode()).hexdigest(),
        )

    async def _arrived(self, keeper: Keeper, device: str, proposal: int) -> Arrived:
        """A computer's newest changes, when they're the ones the keeper is looking at."""
        arrived = next(
            (found for found in await asyncio.to_thread(keeper.newest) if found.device == device),
            None,
        )
        if arrived is None:
            raise NotFoundError("Those changes aren't waiting any more.")
        if arrived.proposal.seq != proposal:
            raise RuleError(
                "newer_changes",
                f"{arrived.name} has sent newer changes since: look at them again.",
            )
        return arrived

    async def _sent(self, device: str, proposal: int) -> returns.Sent:
        keeper, _, setup = self._keeper()
        arrived = await self._arrived(keeper, device, proposal)
        return await asyncio.to_thread(self._read_sent, keeper, setup, arrived)

    async def _answered(
        self, keeper: Keeper, sent: returns.Sent, left_out: list[str], note: str
    ) -> None:
        """Publish what came in, marked as from the computer's proposal; and answer it with a
        note when something wasn't taken, or the keeper has a word to say."""
        source = Source(device=sent.device, proposal=sent.proposal, note=bool(left_out or note))
        published = await self._publish(source)
        if left_out or note or not published:
            await asyncio.to_thread(keeper.answer, sent.device, sent.proposal, left_out, note)
        else:
            await asyncio.to_thread(keeper.settle, sent.device, sent.proposal)
        self.waiting = [changes for changes in self.waiting if changes.device != sent.device]

    async def review(self, device: str, proposal: int, request: ReviewChanges) -> ChangesPreview:
        """What a relative's computer sent, for the keeper to tick. Nothing is written."""
        with self._plainly():
            sent = await self._sent(device, proposal)
            return await returns.preview_sent(self.ctx, sent, request.answers)

    async def bring_in(self, device: str, request: BringIn) -> ImportDone:
        """Bring in what's ticked of a computer's changes (a backup first, one Undo step, Take
        back later); publish it to everyone, and answer the computer. The keeper's own changes
        not yet published go first, as the keeper's: the relative's come in a change set of
        their own, marked as theirs."""
        async with self.lock:
            with self._plainly():
                keeper, _, _ = self._keeper()
                sent = await self._sent(device, request.proposal)
                if request.sending and request.sending != sent.fingerprint:
                    raise RuleError(
                        "newer_changes",
                        f"{sent.computer} has sent something else since: nothing has come in. Look "
                        "at it again.",
                    )
                await self._publish()
                result = await returns.run_sent(
                    self.ctx, self.history, sent, request.answers, request.chosen
                )
                await self._answered(keeper, sent, result.left_out, request.note)
            await self._in_step()
            return result.done

    async def turn_down(self, device: str, request: TurnDown) -> None:
        """Take none of a computer's changes, and tell it so, with the keeper's note. Changes
        that can't be read here are turned down too: the computer hears that none was taken."""
        async with self.lock:
            with self._plainly():
                keeper, _, setup = self._keeper()
                arrived = await self._arrived(keeper, device, request.proposal)
                try:
                    sent = await asyncio.to_thread(self._read_sent, keeper, setup, arrived)
                    left = returns.everything_left(await returns.plan_sent(self.ctx, sent))
                except RuleError as error:
                    if error.code != "unreadable_changes":
                        raise
                    left = [UNREADABLE]
                await asyncio.to_thread(
                    keeper.answer, device, arrived.proposal.seq, left, request.note
                )
                self.waiting = [changes for changes in self.waiting if changes.device != device]
            await self._in_step()

    # Rebuilding the family folder, and following it (0.4.0)

    def _moving(self) -> None:
        """The keeper moving the family folder: the next sign-in may be another account's."""
        if not isinstance(self.computer, Keeper) or self.setup is None or self.setup.replaced:
            raise RuleError("not_the_keeper", "Only the family's keeper can move its folder.")
        self.moving = True

    async def move_account(self) -> str:
        """The keeper moving the family folder to another Google account: signed out here, and a
        sign-in started that may be another account's; then `rebuild`."""
        async with self.lock:
            self._moving()
            if self._before is None:
                self._before = self.session
            (self.dir / "google.bin").unlink(missing_ok=True)
            self.session = self.drive = self.mirror = None
        return await self.sign_in()

    async def _new_family_folder(
        self, drive: DriveLike, family: str, session: Session, here: Path | None = None
    ) -> Mirror:
        """A new family folder in the signed-in account's Drive, with its six folders, holding
        every file of the family folder here as it is: the same family, keys and record. Its
        copy of Drive is started afresh. The folder's own mirror. `here`: where this computer's
        part is, if it's still being made ready (`next`)."""
        here = here or self.dir
        root = await self._reach(lambda: drive.create_folder(f"{FOLDER_NAME} ({family})", None))
        for name in SUBFOLDERS:
            await self._reach(partial(drive.create_folder, name, root.id))
        (here / "mirror.json").unlink(missing_ok=True)
        mirror = Mirror(
            drive, root.id, here / "folder", here / "mirror.json", session.email, _family_files
        )
        await self._reach(mirror.pull)  # the folders just made, known
        await self._reach(mirror.push)
        return mirror

    async def rebuild(self) -> None:
        """The family folder made again in Drive, from this computer's copy: the keeper's, when
        it's lost from Drive, or to move it to the Google account signed in now, or into the
        family's new Google project. Every file goes up as it was, so the keys and the record
        stay the same; it's shared again with every relative's account, and their computers
        follow it. The old folder, if it's still there and this project made it, goes to
        Drive's bin, so they move; otherwise the keeper is asked to delete it."""
        async with self.lock:
            with self._plainly():
                keeper, drive, setup = self._keeper()
                _, session = self._ready(set_up=True)
                old = setup.folder
                if await asyncio.to_thread(self._kept_elsewhere, drive, keeper, setup):
                    self._replaced_here(setup)
                    raise RuleError("replaced", REPLACED)
                await asyncio.to_thread(self._bin_unfinished, drive, keeper.family, old)
                await asyncio.to_thread(keeper.repair)  # every file of its own, here
                mirror = await self._new_family_folder(drive, keeper.family, session)
                root = mirror.root
                own = session.email.casefold()
                emails = {
                    email
                    for device, email in setup.accounts.items()
                    if device in keeper.known and keeper.known[device].role != "removed"
                }
                with contextlib.suppress(DriveError, OfflineError):
                    # Invited, but not joined yet: still welcome.
                    emails |= set(await asyncio.to_thread(drive.shared_with, old))
                emails -= set(setup.unshare)
                for email in sorted(emails, key=str.casefold):
                    if email.casefold() != own:
                        await self._reach(partial(drive.share, root, email))
                # The new one is whole: it's this computer's from here. Then the old folder to
                # Drive's bin, by the sign-in that kept it, so relatives' computers find it gone
                # and follow; said, if it can't be, or the app ends just now.
                before = self._before
                binning = self._make_drive(before) if before is not None else drive
                same = before is None and session.email.casefold() == setup.account.casefold()
                gone = same and not await asyncio.to_thread(self._in_reach, drive, old)
                setup.folder, setup.account, setup.unshare = root, session.email, []
                setup.moved_from = "" if gone else old  # nothing to delete, were it to end now
                self._save_setup()
                try:
                    await asyncio.to_thread(binning.trash, old)
                    setup.moved_from = ""
                except DriveError as error:
                    setup.moved_from = "" if error.status == 404 and same else old
                except GoogleError, OfflineError:
                    setup.moved_from = old
                # The sign-in moved from is forgotten with `_before`, never given back (0.6.0).
                self._save_setup()
                self._before = None
                self.mirror, self.moving, self.lost = mirror, False, False
                log.info("The family folder was rebuilt: %s", "moved" if old else "made again")
            await self._in_step()

    def _bin_unfinished(self, drive: DriveLike, family: str, current: str) -> None:
        """This family's other folders in this account's Drive, left as a rebuild was stopped:
        to Drive's bin, or a relative's computer that found one would stay with it for good."""
        for folder in drive.own_folders(f"{FOLDER_NAME} ({family})"):
            if folder.id == current:
                continue
            try:
                drive.trash(folder.id)
            except DriveError as error:  # another project's, say
                log.warning("Another of the family's folders stays in Drive: %s", error)

    def _kept_elsewhere(self, drive: DriveLike, keeper: Keeper, setup: Setup) -> bool:
        """Whether another computer keeps the family, in another folder of this account's: one
        brought back with the recovery code, which then moved or rebuilt the family folder.
        Without it, this computer would only see its own folder gone, and ask to rebuild it."""
        return any(
            self._gone_on(drive, folder.id, keeper)
            for folder in drive.own_folders(f"{FOLDER_NAME} ({keeper.family})")
            if folder.id != setup.folder
        )

    async def _at_once(self, mirror: Mirror, keeper: Keeper, setup: Setup) -> bool:
        """What the computer that kept the family before published just as this one took over,
        not having heard yet: whether that's all that went on without this computer, which then
        keeps the family; the other stops by itself. Not if another has taken over since. If all
        this one has said yet is that it keeps the family, what the other published comes in,
        and it says so again after it. Otherwise the other's goes to Drive's bin, so nobody's
        computer goes on with it, and it's said; or, if that went further than this one's, the
        other hasn't stopped, and this one does."""
        found = await asyncio.to_thread(keeper.latecomers)
        if found is None:
            return False
        word, late = found
        same = not changes_between(keeper.state["people"], await self._entries_here())
        if keeper.applied == word and (setup.recovering or same):
            setup.recovering = True  # nothing goes out until what comes in now is here too
            self._save_setup()
            said = await asyncio.to_thread(keeper.say_again)
            await asyncio.to_thread(mirror.bin, said)
            await asyncio.to_thread(keeper.forget, said)
            log.warning("What the computer before this one just published came in: it stops now")
            return True
        if max(int(path.name.split("-")[0]) for path in late) > keeper.applied:
            return False
        for path in late:
            await asyncio.to_thread(mirror.bin, path.relative_to(self.local).as_posix())
        log.warning(
            "What the computer before this one published as this one took over was left out: %s",
            ", ".join(path.name for path in late),
        )
        self._news = LATE
        return True

    def _replaced_here(self, setup: Setup) -> None:
        """Another computer keeps the family now: this one writes nothing more, so the record
        never splits in two. An offer of its own stands no more: the family isn't its to give.
        Nor is this a round gone through: it was last in step while it kept the family."""
        if not setup.replaced:
            setup.replaced = datetime.now(UTC).isoformat(timespec="seconds")
            setup.offer = {}
            self._save_setup()
            log.warning("Another computer keeps the family now: this one stopped")
        self.waiting = []
        self.problem = REPLACED

    def _follow(self, *, further: bool = False) -> bool:
        """A relative's computer whose family folder has gone: the same family's folder, if its
        keeper rebuilt or moved it, found among the folders shared with this account (or in its
        own Drive, for a computer of the keeper's own) by the family's id and its keeper's
        signing key; whether this computer moved to it. Its own folder is shared with the
        account that holds the family's now. Every file there is checked as before, so a folder
        that only looks like the family's can't take it in.

        There may be several: an earlier move or handover that stopped half-way left its own, or
        a relative copied the family folder. It's the one whose record went furthest, by the
        keeper's own signature, as only the keeper's goes on; of those that went as far, the one
        in the account that held the last. `further`: only one that went further than the folder
        this computer reads now, which it may have come to by mistake."""
        computer, setup, drive, session = self.computer, self.setup, self.drive, self.session
        if not isinstance(computer, Member) or setup is None or drive is None or session is None:
            return False
        if self.mirror is not None:
            # One this computer began, taking the family over, and never finished: it's a step
            # further on than the keeper's.
            self._put_aside(drive, computer, setup, self.mirror)
        folders = [
            *drive.shared_folders(FOLDER_NAME),
            *drive.own_folders(FOLDER_NAME, starting=True),
        ]
        ours = []
        for folder in folders:
            if folder.id == setup.folder or FOLDER_NAMED.fullmatch(folder.name) is None:
                continue
            found = self._family_in(drive, folder)
            if (
                found is not None
                and found.family == computer.family
                and found.keeper_sign.casefold() == computer.keeper.hex()
            ):
                ours.append(folder)
        if not ours:
            return False
        held = self.mirror.owner("family.json").casefold() if self.mirror else ""
        newest, _, folder = max(
            (
                (
                    self._newest_record(drive, each.id, computer.keeper),
                    each.owner.casefold() == held,
                    each,
                )
                for each in ours
            ),
            key=lambda each: each[:2],
        )
        least = computer.applied if further else 0
        if further and newest > least:
            least = max(least, self._newest_record(drive, setup.folder, computer.keeper))
        if newest <= least:
            return False
        if setup.own_folder:  # deleted by its owner, it's made again once the family is followed
            self._look_for_own_folder(drive, computer, setup)
        if setup.own_folder and folder.owner.casefold() != session.email.casefold():
            drive.share(setup.own_folder, folder.owner)
        setup.folder = folder.id
        (self.dir / "mirror.json").unlink(missing_ok=True)
        self._save_setup()
        self._make_mirror()
        log.info("The family folder moved: this computer follows it")
        return True

    def _look_for_own_folder(self, drive: DriveLike, computer: Member, setup: Setup) -> None:
        """This computer's own folder, deleted, put in the bin or renamed by its owner:
        forgotten, so it's made again with all this computer wrote. One in the bin still takes
        files, and the keeper's computer finds relatives' folders by their names: nobody would
        ever read them. One renamed stays as it is, its owner's."""
        try:
            found = drive.get(setup.own_folder)
        except DriveError as error:
            if error.status != 404:
                raise
            log.warning("This computer's own folder in Drive is gone: made again")
            setup.own_folder = ""
            return
        named = OWN_FOLDER_NAMED.fullmatch(found.name)
        if named is None or named[1] not in (None, computer.family) or named[2] != computer.device:
            log.warning("This computer's own folder in Drive was renamed: made again")
            setup.own_folder = ""

    def _make_own_folder(self, mirror: Mirror, computer: Member, setup: Setup) -> None:
        """A relative's computer's own folder made again (0.4.0): its family moved to another
        Google project, whose client can't write in a folder the old one made; or its owner
        deleted it. Shared with the keeper's account, as the first was; what it wrote goes up
        into it. Not shared, it goes again: the next round makes another, every minute."""
        drive = mirror.drive
        own = drive.create_folder(f"{OWN_FOLDER} ({computer.family}, {computer.device})", None)
        keeper = mirror.owner("family.json")
        if keeper and keeper.casefold() != self._own_account().casefold():
            try:
                drive.share(own.id, keeper)
            except DriveError:
                with contextlib.suppress(DriveError, OfflineError):
                    drive.trash(own.id)
                raise
        setup.own_folder = own.id
        self._save_setup()

    def _push_own(self, mirror: Mirror, computer: Member, setup: Setup) -> None:
        """What this computer wrote, up to its own folder. With something in that deleted by its
        owner, there's nowhere for the rest to go: it goes to Drive's bin, and is made again
        with all this computer wrote, as one deleted whole is."""
        drive = mirror.drive
        try:
            self._relatives_mirror(drive, setup.own_folder, computer.device).push()
        except DriveError as error:
            if error.status != 404 or computer.role == "removed":
                raise
            log.warning("Something in this computer's own folder in Drive is gone: made again")
            with contextlib.suppress(DriveError):
                drive.trash(setup.own_folder)
            self._make_own_folder(mirror, computer, setup)
            self._relatives_mirror(drive, setup.own_folder, computer.device).push()

    def old_folder_deleted(self) -> None:
        """The keeper's word that the old family folder, left in Drive after a move, is gone."""
        if self.setup is not None and self.setup.moved_from:
            self.setup.moved_from = ""
            self._save_setup()

    # Keeping in step

    async def _round(self) -> None:
        """One round with Drive. The keeper's computer brings down what's new in the family
        folder and in relatives' own folders, puts back what went missing, publishes and sends
        up; then it stops sharing with the accounts it removed, as what went up first is locked
        with keys they don't have. A relative's brings down, takes in, and sends up what it
        wrote, to its own folder."""
        computer, mirror, setup = self.computer, self.mirror, self.setup
        if computer is None or mirror is None or setup is None:
            return
        note = old_folder = ""
        await self._settle_database()
        if isinstance(computer, Member) and setup.moved_from:  # it kept the family before
            old_folder = await asyncio.to_thread(self._bin_old_folder, mirror.drive, setup)
        try:
            await asyncio.to_thread(mirror.pull, list(computer.suspect))
        except DriveError as error:
            # Taken over, and the family folder here gone before this computer heard of it.
            if error.status != 404 or not isinstance(computer, Keeper) or not setup.offers:
                raise
            await self._gather(mirror.drive, computer, setup)
            taken = await self._taken(computer, setup, mirror, overtaken=False)
            if taken == "out of reach":
                self._replaced_here(setup)
            elif not taken:
                raise
            return
        if isinstance(computer, Keeper):
            overtaken = bool(setup.replaced) or await asyncio.to_thread(computer.overtaken)
            if overtaken and not setup.replaced:
                overtaken = not await self._at_once(mirror, computer, setup)
            unread: list[tuple[str, Exception]] = []
            if setup.offers:
                # The computer the family was offered to may have taken it: its word is
                # in the folder that was its own, which this computer reads.
                unread = await self._gather(mirror.drive, computer, setup)
                taken = await self._taken(computer, setup, mirror, overtaken=overtaken)
                if taken == "handed over":
                    return
                if taken:  # this one can't follow it there, and is no more its keeper
                    self._replaced_here(setup)
                    return
                self._let_offers_go(setup)
            if (
                overtaken
                and setup.offer
                and not await asyncio.to_thread(computer.brought_back, setup.offer["to"])
            ):
                # Taken in this folder, most likely by the computer it was offered to, whose
                # word is still on its way: nothing more here meanwhile.
                self.waiting = []
                self.last_sync, self.problem = datetime.now(UTC), TAKING
                return
            if overtaken:
                self._replaced_here(setup)
                return
            if not setup.offers:
                unread = await self._gather(mirror.drive, computer, setup)
            await asyncio.to_thread(self._earlier_offers, mirror, setup)
            await asyncio.to_thread(computer.let_go)  # a removal stopped half-way, if any
            await asyncio.to_thread(computer.lock_recovery)  # and a new recovery code
            await asyncio.to_thread(computer.repair)
            if setup.offer:
                note = await self._still_offered(computer, setup)  # keeping nothing meanwhile
                await asyncio.to_thread(self._leave_for_helpers, mirror, computer, setup)
            elif setup.recovering and not await self._take_in(backup_first=True):
                note = self.arriving  # said as on its way (`coming_back`)
            else:
                await self._publish()  # the keeper's own, before any relative's comes in
                await self._carry_out(computer, setup)  # its own computers' instructions
                await self._gather_changes(computer, setup)
                await asyncio.to_thread(self._leave_for_helpers, mirror, computer, setup)
            await asyncio.to_thread(mirror.push)
            await asyncio.to_thread(computer.went_up)  # a new role, if any, known from now
            if setup.own_folder:  # it took the family over
                note = await self._tell(mirror, computer, setup) or note
            await asyncio.to_thread(self._retire, mirror, computer, setup)
            for email in list(setup.unshare):
                await asyncio.to_thread(mirror.drive.unshare, setup.folder, email)
                setup.unshare.remove(email)
                setup.unshare_since.pop(email.casefold(), None)
                setup.unshare_at.pop(email.casefold(), None)
                self._save_setup()
            if setup.moved_from:  # not in the bin when it was rebuilt: the app ended, say
                note = note or await asyncio.to_thread(self._bin_old_folder, mirror.drive, setup)
            if unread and not note:
                names = ", ".join(
                    computer.known[device].name if device in computer.known else "A new computer"
                    for device, _ in unread
                )
                note = (
                    f"What {names} sends you couldn't be fetched just now ({unread[0][1]}). "
                    "The rest of the family is in step: AncesTree tries again every minute."
                )
        else:
            stopped = await asyncio.to_thread(
                self._put_aside, mirror.drive, computer, setup, mirror
            )
            await asyncio.to_thread(computer.receive)
            self._heard_back(computer, setup)
            waited = setup.gives_way  # since an earlier round
            again = await self._act_on_role(computer, setup)
            if computer.role == "removed":
                note = "This computer was removed from the family: nothing new reaches it."
            elif again is None:
                note = (
                    "Your keeper made this computer a viewer, and what you changed here couldn't "
                    "be backed up just now: the family arrives once it has. AncesTree tries again "
                    "every minute."
                )
            elif not await self._take_in(again=again, waited=waited):
                note = self.arriving
            else:
                await self._send()
                note = " ".join(self.taken_in)  # of this computer's, what stayed out
            if computer.role != "removed" and await asyncio.to_thread(computer.left_behind):
                self.trouble, note = "behind", LEFT_BEHIND
            await self._helping(mirror, computer, setup)  # one of the keeper's own
            if setup.own_folder and computer.role != "removed":
                await asyncio.to_thread(self._look_for_own_folder, mirror.drive, computer, setup)
            if not setup.own_folder:
                await asyncio.to_thread(self._make_own_folder, mirror, computer, setup)
            if setup.about != __version__ and computer.role not in ("waiting", "removed"):
                # Said in its own folder: the keeper knows it can take the family.
                await asyncio.to_thread(computer.write_about, __version__, setup.declined)
                setup.about = __version__
                self._save_setup()
            await asyncio.to_thread(self._push_own, mirror, computer, setup)
            note = note or old_folder or (NOT_TAKEN if stopped else "")
        if self._files_missing:
            keeps = isinstance(computer, Keeper)  # a relative's restores no backup
            self.trouble = "files"
            note = FILES_MISSING_KEEPER if keeps else FILES_MISSING_RELATIVE
        self.last_sync, self.problem = datetime.now(UTC), note

    async def _carry_out(self, keeper: Keeper, setup: Setup) -> None:
        """What the keeper's own other computers asked of this one, each checked before
        anything is done: signed with that computer's key and locked for this one, its number
        after the last, from a computer allowed to ask; and, to let a computer in, naming the
        code this computer works out itself from a request it has. One that doesn't check out
        is turned down, and said so, and never tried again. Only the keeper's own computers'
        are read: no relative's computer, nor one removed, has anything to ask (0.8.0)."""
        own = self._own_computers(keeper, setup)
        for device in sorted(own):
            after = setup.instructed.get(device, 0)
            for number, instruction in await asyncio.to_thread(keeper.instructions, device, after):
                done, why, name = await self._carried_out(keeper, setup, device, own, instruction)
                setup.instructed[device] = max(number, setup.instructed.get(device, 0))
                helped = {
                    "by": device,
                    "number": number,
                    "action": instruction.action if instruction else "",
                    "name": name,
                    "done": done,
                    "why": why,
                    "at": datetime.now(UTC).isoformat(timespec="seconds"),
                }
                setup.helped = [*setup.helped, helped][-HELPED_KEPT * 4 :]
                self._save_setup()
                by = keeper.known[device].name
                if done:
                    log.info("Carried out what %s asked: %s", by, name)
                else:
                    log.warning("Turned down what %s asked (%s): %s", by, name, why)

    async def _carried_out(
        self,
        keeper: Keeper,
        setup: Setup,
        device: str,
        own: set[str],
        instruction: Instruction | None,
    ) -> tuple[bool, str, str]:
        """One instruction, checked and carried out: whether it was, why not, and whom
        it was about: nobody named, for one that couldn't be read."""
        if instruction is None:
            return False, "It couldn't be checked as that computer's own.", ""
        if device not in own or device not in setup.helpers:
            about = instruction.email if instruction.action == "invited" else "A computer"
            return False, "That computer isn't allowed to invite and let in for you.", about
        if instruction.action == "invited":
            # It shares the family folder now: not to be stopped by a removal queued before;
            # but one queued after it was invited stands (0.8.0).
            wanted = instruction.email.casefold()
            if _after_removal(setup, wanted, instruction):
                setup.unshare = [email for email in setup.unshare if email.casefold() != wanted]
                setup.unshare_since.pop(wanted, None)
                setup.unshare_at.pop(wanted, None)
            return True, "", instruction.email
        asks = await asyncio.to_thread(keeper.asking, frozenset(setup.refused))
        ask = next((ask for ask in asks if ask.device == instruction.joining), None)
        if ask is None:
            known = keeper.known.get(instruction.joining)
            if known is not None:
                return False, "It's in the family already.", known.name
            return False, "It isn't asking to join any more.", "A computer"
        if ask.code != instruction.code:
            return False, "Its code isn't the one its request gives here.", ask.name
        await asyncio.to_thread(keeper.admit, ask, instruction.role)
        return True, "", ask.name

    def _leave_for_helpers(self, mirror: Mirror, keeper: Keeper, setup: Setup) -> None:
        """What each of the keeper's own other computers allowed to help needs: the
        invitation, the names of those asking to join, and what became of its instructions,
        locked for it alone. Written when that changes, and every few minutes besides, so it
        knows this computer runs. One no longer allowed, or removed, hears so once; so does one
        allowed by a keeper's computer before this one, recovered or taken over, whose word is
        still in the folder (0.8.0), here or in Drive. While the family is offered to another
        computer, none may help: this one lets nobody in."""
        own = self._own_computers(keeper, setup)
        now = datetime.now(UTC)
        keeper_name = keeper.known[keeper.device].name
        asking: list[Waiting] | None = None
        invitation = ""
        earlier = {path.stem for path in (keeper.folder / "helping").glob("*.bin")} | {
            Path(path).stem for path in mirror.files if path.startswith("helping/")
        }
        for device in sorted(set(setup.helpers) | set(setup.left) | earlier):
            if device not in keeper.known:
                continue
            allowed = device in setup.helpers and device in own and not setup.offer
            if allowed and asking is None:
                asking = [
                    Waiting(device=ask.device, name=ask.name, email=self._email_of(ask.device))
                    for ask in keeper.asking(frozenset(setup.refused))
                ]
                invitation = self.invitation().text() if self.client is not None else ""
            helping = Helping(
                device=device,
                allowed=allowed,
                keeper=keeper_name,
                looked="",
                invitation=invitation if allowed else "",
                asking=asking or [] if allowed else [],
                refused=sorted(setup.refused) if allowed else [],
                done=[
                    Outcome(
                        number=int(helped["number"]),
                        action=str(helped.get("action", "")),
                        name=str(helped["name"]),
                        done=bool(helped["done"]),
                        why=str(helped["why"]),
                    )
                    for helped in setup.helped
                    if helped["by"] == device
                ][-HELPED_KEPT:]
                if allowed
                else [],
            )
            fingerprint = hashlib.sha256(helping.model_dump_json().encode()).hexdigest()[:16]
            before = setup.left.get(device)
            # Written later than now, the clock was ahead then: said again, by the right one.
            stale = before is not None and not (
                0 <= (now - datetime.fromisoformat(before[1])).total_seconds() < LOOKS_EVERY
            )
            if before is not None and before[0] == fingerprint and not (allowed and stale):
                continue
            looked = now.isoformat(timespec="seconds")
            keeper.leave_helping(helping.model_copy(update={"looked": looked}))
            setup.left[device] = [fingerprint, looked]
            self._save_setup()

    async def _helping(self, mirror: Mirror, member: Member, setup: Setup) -> None:
        """On another of the keeper's own computers: what the keeper's computer left it;
        and, if it may invite and let in, the computers asking to join, each code worked out
        here from their own requests. What the keeper's computer answered isn't waiting any
        more. Its word counts while it's in Drive: a copy from a family folder this computer
        followed the family out of is an earlier keeper's."""
        helping = None
        if mirror.listed(f"helping/{member.device}.bin"):
            helping = await asyncio.to_thread(member.read_helping)
        self.helping = helping
        if helping is None or not helping.allowed or member.role in ("waiting", "removed"):
            self.requests = []
            return
        answered = max((outcome.number for outcome in helping.done), default=0)
        if any(int(asked["number"]) <= answered for asked in setup.asked):
            setup.asked = [asked for asked in setup.asked if int(asked["number"]) > answered]
            self._save_setup()
        try:
            self.requests = await self._requests(mirror.drive, member, setup, helping)
        except DriveError as error:
            log.warning("The computers asking to join couldn't be read: %s", error)

    async def _requests(
        self, drive: DriveLike, member: Member, setup: Setup, helping: Helping
    ) -> list[tuple[str, str, str]]:
        """The computers asking to join this family, read from their own folders as the
        keeper's computer reads them, this computer's Google account being the keeper's: each
        request checked as the asking computer's own, and its code worked out from it. Not
        those in the family already, nor those turned away."""
        sharing = {
            email.casefold() for email in await asyncio.to_thread(drive.shared_with, setup.folder)
        } | {self._own_account().casefold()}
        found = [
            *await asyncio.to_thread(drive.shared_folders, OWN_FOLDER),
            *await asyncio.to_thread(drive.own_folders, OWN_FOLDER, starting=True),
        ]
        passed = set(member.state["members"]) | set(helping.refused) | {member.device}
        requests: list[tuple[str, str, str]] = []
        for folder in sorted(found, key=lambda f: f.id):
            named = OWN_FOLDER_NAMED.fullmatch(folder.name)
            if named is None or folder.owner.casefold() not in sharing:
                continue
            family, device = named.groups()
            if family != member.family or device in passed:
                continue
            wanted = f"join/{device}.req"
            state = self.dir / "asking-state" / f"{device}-{folder.id}.json"
            mirror = Mirror(
                drive, folder.id, self.dir / "asking", state, self._own_account(), wanted.__eq__
            )
            try:
                await asyncio.to_thread(mirror.pull)
                blob = (self.dir / "asking" / wanted).read_bytes()
                ask = requested(blob, device)
                code = join_code(member.keeper, bytes.fromhex(ask.sign), bytes.fromhex(ask.dh))
            except DriveError, OSError, RefusedError, ValueError:
                continue  # not readable now, or not a request that checks out
            requests.append((device, code, folder.owner))
        return requests

    def _asking_name(self, device: str, email: str) -> str:
        """A computer asking to join, by the name it gave, which only the keeper's computer can
        read and leaves here; or, until it has, by its Google account."""
        helping = self.helping
        named = next(
            (waiting.name for waiting in helping.asking if waiting.device == device),
            None,
        ) if helping else None  # fmt: skip
        return named or f"A computer on {email}"

    def _earlier_offers(self, mirror: Mirror, setup: Setup) -> None:
        """Offers of the family that this computer didn't make, to Drive's bin: the keeper's
        computer before it did, and was lost, say, before they were answered. This one, brought
        back with the recovery code, wouldn't know one was taken, and both would keep the family."""
        mine = f"offers/{setup.offer['to']}.bin" if setup.offer else ""
        for path in [path for path in mirror.files if path.startswith("offers/")]:
            if path != mine:
                log.warning("An offer of the family from before this computer kept it is withdrawn")
                mirror.bin(path)

    def _let_offers_go(self, setup: Setup) -> None:
        """Offers withdrawn a week ago, and not taken by then: taking one counts no more. The
        computer it was made to has had the keeper's keys, and could say so at any time."""
        now = datetime.now(UTC)
        for offer in [each for each in setup.offers if each != setup.offer.get("id")]:
            since = setup.withdrawn.setdefault(offer, now.isoformat(timespec="seconds"))
            if datetime.fromisoformat(since) > now:  # noted while the clock was ahead
                setup.withdrawn[offer] = now.isoformat(timespec="seconds")
            elif now - datetime.fromisoformat(since) > WITHDRAWN_FOR:
                setup.offers.remove(offer)
                del setup.withdrawn[offer]
            self._save_setup()

    async def _still_offered(self, keeper: Keeper, setup: Setup) -> str:
        """While the keeper's offer of the family stands: the round's note. Turned down
        by the computer it was offered to, the offer goes, and this computer keeps the family
        again from the next round; said until it starts again, or offers it once more."""
        to = setup.offer["to"]
        name = keeper.known[to].name if to in keeper.known else "That computer"
        about = await asyncio.to_thread(keeper.about, to)
        if about is None or about.declined != setup.offer["id"]:
            return f"Offered to {name}: nothing is kept here until they answer."
        mirror = self.mirror
        if mirror is not None:
            await asyncio.to_thread(mirror.bin, f"offers/{to}.bin")
        if setup.offer["id"] in setup.offers:
            setup.offers.remove(setup.offer["id"])  # answered: it can't be taken any more
        setup.offer = {}
        self._save_setup()
        log.info("The offer of the family was turned down: this computer keeps it")
        self._news = f"{name} turned down the family: you keep it, as before."
        return ""

    def _retire(self, mirror: Mirror, keeper: Keeper, setup: Setup) -> None:
        """Recovery files locked with an old recovery code: put in Drive's bin, and gone from
        here, once the newest recovery file, locked with the new code, is in Drive. Until then
        the old code still opens the newest file there."""
        if not setup.retire:
            return
        recovery = self.local / "recovery"
        versions = [path for path in recovery.glob("*.bin") if path.stem.isdigit()]
        newest = max(versions, key=lambda path: int(path.stem), default=None)
        if newest is None:
            return
        relative = newest.relative_to(self.local).as_posix()
        if relative in setup.retire or not mirror.sent(relative):
            return
        for path in list(setup.retire):
            mirror.bin(path)
            keeper.forget(path)
            setup.retire.remove(path)
            self._save_setup()

    async def _gather(
        self, drive: DriveLike, keeper: Keeper, setup: Setup
    ) -> list[tuple[str, Exception]]:
        """Bring down what relatives' computers wrote in their own folders: this family's, by
        the family's id in their names, of the accounts the family folder is shared with, and
        of the keeper's own account, for computers of the keeper's own. Each computer's comes
        from one account only. A folder named before 0.4.0, without the family's id, is read
        only for a computer this family knows already. A folder Drive won't give just now is
        passed over, and named: one relative's trouble never holds up the rest of the
        family. Nor does one who fills theirs with thousands of files: each account has a
        round's fair share of time, and the next round carries on from there."""
        own = self._own_account().casefold()
        try:
            shared = await asyncio.to_thread(drive.shared_with, setup.folder)
        except DriveError as error:
            if error.status != 404:
                raise
            shared = list(setup.accounts.values())  # the family folder gone: those it knows
        sharing = {email.casefold() for email in shared} | {own}
        found = [
            *await asyncio.to_thread(drive.shared_folders, OWN_FOLDER),
            *await asyncio.to_thread(drive.own_folders, OWN_FOLDER, starting=True),
        ]
        folders: dict[str, list[str]] = {}
        for folder in sorted(found, key=lambda f: f.id):
            named = OWN_FOLDER_NAMED.fullmatch(folder.name)
            if named is None or folder.owner.casefold() not in sharing:
                continue
            family, device = named.groups()
            known = keeper.known.get(device)
            if known is not None and known.role == "removed":
                continue  # nothing it sends is taken any more
            if family is None and device not in setup.accounts:
                continue  # a computer from before 0.4.0 that this family doesn't know
            if family is not None and family != keeper.family:
                continue  # another family's: its keeper keeps it
            if device not in setup.accounts:
                setup.accounts[device] = folder.owner
                self._save_setup()
            if setup.accounts[device].casefold() == folder.owner.casefold():
                # Another account can't speak for it; its own may have a new folder, made
                # when the family moved to another Google project (0.4.0).
                folders.setdefault(device, []).append(folder.id)
        unread: list[tuple[str, Exception]] = []
        took: dict[str, float] = {}  # seconds, by account
        for device, folder_ids in folders.items():
            account = setup.accounts[device].casefold()
            for folder_id in folder_ids:
                relatives = self._relatives_mirror(drive, folder_id, device)
                relatives.me = ""  # only read here, though it's the keeper's own laptop's, say
                began = monotonic()
                relatives.until = began + ONE_ACCOUNT - took.get(account, 0.0)
                try:
                    await asyncio.to_thread(relatives.pull, list(keeper.suspect))
                except DriveError as error:
                    if error.status == 404:
                        continue  # gone, or no longer shared with this account, since the search
                    log.warning("A relative's own folder couldn't be read: %s", error)
                    unread.append((device, error))
                    break
                except (OSError, ValueError) as error:  # what's in it can't be kept here
                    log.warning("A relative's own folder couldn't be kept here: %s", error)
                    unread.append((device, error))
                    break
                finally:
                    took[account] = took.get(account, 0.0) + monotonic() - began
        return unread

    def attach(self, loop: asyncio.AbstractEventLoop) -> None:
        """The loop that keeps the family in step: Sync now from another thread reaches it."""
        self._loop = loop
        self.now = False

    def nudge(self) -> None:
        """A change here: a round in a few seconds, rather than within the minute."""
        if self.setup is not None:
            self.nudged.set()

    def sync_soon(self) -> None:
        """Sync now, from another thread: the icon by the clock's menu, through the engine."""
        loop = self._loop
        if loop is None:
            return

        def now() -> None:
            self.now = True
            self.nudged.set()

        loop.call_soon_threadsafe(now)

    async def last_round(self, within: float = 15.0) -> None:
        """One more round before the app closes or opens another family, so nothing that could
        go is left waiting; given up after `within` seconds."""
        if self.setup is None or self.mirror is None:
            return
        try:
            await asyncio.wait_for(self.sync(), timeout=within)
        except TimeoutError:
            log.warning("The last round before closing didn't finish in time")

    async def sync(self) -> None:
        """Keep in step now, if this computer takes part; what's in the way goes in `problem`."""
        async with self.lock:
            await self._finish_sign_in()
            if self.broken in (IN_USE, UNFINISHED):
                self.broken = ""
                await asyncio.to_thread(self._load)
            if self.setup is None or self.broken:
                return
            if self.mirror is None:
                self.problem = "Sign in to Google, so AncesTree can keep the family in step."
                self.went_through = False
                self.told()
                return
            await self._in_step()

    async def _in_step(self) -> None:
        """A round with Drive. What's in the way, if anything, goes in `problem`: what was done
        here stays done, and the next round carries it on. When it went through is kept across
        restarts; and whoever listens is told (0.4.0)."""
        self.syncing = True
        now = datetime.now(UTC)
        if self.last_sync is not None and self.last_sync > now:
            # Noted while the clock was ahead: it would seem in step until then.
            self.last_sync = now
        before = self.last_sync
        try:
            await self._try_round()
        finally:
            self.syncing = False
            self.tried = datetime.now(UTC)
            self.went_through = self.last_sync is not None and self.last_sync != before
            setup = self.setup
            if setup is not None and self.last_sync is not None:
                done = self.last_sync.isoformat(timespec="seconds")
                if setup.in_step != done:
                    setup.in_step = done
                    self._save_setup()
            self.told()

    def told(self) -> None:
        """Whoever listens, told how things stand: never a failure of theirs in a round."""
        if self._on_round is None:
            return
        try:
            self._on_round(self)
        except Exception:
            log.exception("The family folder's listener failed")

    async def _try_round(self) -> None:
        self.lost, self.trouble, self._why = False, "", ""
        self._files_missing = False
        try:
            try:
                await self._round_noted()
            except DriveError as error:
                # A relative's family folder gone: followed, if its keeper moved it (0.4.0). The
                # keeper's: said, unless another computer keeps the family, and moved it.
                setup, computer, drive = self.setup, self.computer, self.drive
                if error.status != 404 or setup is None or drive is None:
                    raise
                if await asyncio.to_thread(self._in_reach, drive, setup.folder):
                    raise  # something else, deleted in Drive just now: the next round's to do
                if isinstance(computer, Keeper):
                    if not setup.replaced and not await asyncio.to_thread(
                        self._kept_elsewhere, drive, computer, setup
                    ):
                        self.lost = True
                        raise
                    self._replaced_here(setup)
                    return
                if not await asyncio.to_thread(self._follow):
                    self.lost = True
                    raise
                await self._round_noted()
            if (
                isinstance(self.computer, Member)
                and self.computer.role != "removed"  # one waiting may have asked at an old one
                and monotonic() >= self._look_again
            ):
                self._look_again = monotonic() + LOOKS_AGAIN
                try:
                    followed = await asyncio.to_thread(partial(self._follow, further=True))
                except DriveError as error:  # the round went through all the same
                    log.warning("Other folders of the family couldn't be looked at: %s", error)
                else:
                    if followed:
                        await self._round_noted()
        except CertificateError:
            # Not the internet (0.8.6, D89): a Mac said "No internet" for two weeks.
            self.trouble = "certificate"
            self.problem = CERTIFICATE
        except NotGoogleError as error:
            self.trouble = "offline"
            self.problem = f"{error} AncesTree tries again every minute."
        except OfflineError:
            self.trouble = "offline"
            self.problem = "No internet just now: AncesTree tries again every minute."
        except SignedOutError:
            self.trouble = "signed_out"
            self._signed_out()
            self.problem = "The sign-in to Google has ended: sign in again."
        except ProjectGoneError:
            self.trouble = "project"
            self._signed_out()
            if self.setup is not None and self.setup.role == "member":
                self.problem = (
                    "Your family's Google project has changed: paste your keeper's newest "
                    "invitation, then sign in again."
                )
            else:
                self.problem = (
                    "The family's Google project no longer has this client: give AncesTree a "
                    "client file of the project, or rebuild the family folder in another."
                )
        except GoogleError as error:
            self.trouble = "problem"
            self.problem = str(error)
        except ProtectError as error:
            self.trouble = "problem"
            self.problem = f"This computer's keys couldn't be locked or opened here ({error})."
        except DriveError as error:
            member = self.setup is not None and self.setup.role == "member"
            self.trouble = "lost" if self.lost else "problem"
            if self.lost:
                self.problem = LOST_RELATIVE if member else LOST
            elif error.why == NOT_THIS_PROJECTS and not member:
                # A family folder made through another Google project: the one AncesTree
                # carried before 0.4.0, say. This project can read it, not change it.
                self.lost, self.trouble, self.problem = True, "foreign", FOREIGN
            else:
                self.problem = str(error)
        except RefusedError as error:
            self.trouble = "problem"
            self.problem = (
                f"Something in the family folder didn't check out ({error}), "
                "so nothing here changed."
            )
        except RuleError as error:
            self.trouble = "problem"
            self.problem = error.message
        except Exception as error:
            # Never nothing said: the family would seem in step while no round went through.
            self.trouble = "problem"
            if isinstance(error, OSError) and error.errno == errno.ENOSPC:
                self.problem = (
                    "This computer's disk is full, so the family isn't in step: make some room. "
                    "AncesTree tries again every minute."
                )
            else:
                self.problem = (
                    f"This computer can't keep the family in step just now: {plainly(error)}. "
                    "AncesTree tries again every minute."
                )
            if underneath(error) != self._failed:
                self._failed = underneath(error)
                log.exception("A round with the family folder failed")
        self._note_in_log()

    async def _round_noted(self) -> None:
        """A round, and what stopped it, if anything, kept for engine.log (0.8.6, D89)."""
        try:
            await self._round()
        except Exception as error:
            self._why, self._last_read = underneath(error), None
            raise

    def _note_in_log(self) -> None:
        """What stands in the round's way, in engine.log whenever it changes, with what lay
        under it (0.8.6, D89): "No internet" alone had hidden a certificate the Mac couldn't
        check. Only when it changes: a round a minute, each the same, would bury the rest."""
        noted = (self.trouble, self.problem) if self.trouble else ("", "")
        if noted == self._noted:
            return
        self._noted = noted
        if self.trouble:
            log.warning("The family folder can't keep in step: %s (%s)", self.problem, self._why)
        else:
            self._failed = ""
            log.warning("The family folder keeps in step again")


def _settings_in(familys: Entries) -> dict[str, Any]:
    """The family's titles and places among its entries, as app.json holds them."""
    parts = {part: familys.get(f"setting/{part}") for part in ("kinship", "places")}
    return {part: held for part, held in parts.items() if held}


def underneath(error: BaseException) -> str:
    """What lies under an error, for engine.log: the first of its causes, which says why
    (0.8.6, D89), such as urllib's own words for a certificate it couldn't check."""
    while error.__cause__ is not None:
        error = error.__cause__
    return f"{type(error).__name__}: {error}"


async def keep_in_step(folder: FamilyFolder, every: float = EVERY, soon: float = SOON) -> None:
    """While the app runs: in step with the family folder, a few seconds after it starts, then
    every minute; and a few seconds after a change here, or at once when asked from the icon by
    the clock (0.4.0)."""
    folder.attach(asyncio.get_running_loop())
    await asyncio.sleep(5)
    while True:
        folder.nudged.clear()
        try:
            await folder.sync()
        except Exception:  # never let the app lose its keeping in step
            log.exception("The family folder couldn't be kept in step")
        try:
            await asyncio.wait_for(folder.nudged.wait(), timeout=every)
        except TimeoutError:
            continue
        if not folder.now:
            await asyncio.sleep(soon)  # more changes may follow the first
        folder.now = False
