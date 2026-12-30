import asyncio
import json
from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Path,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from pydantic import ValidationError

from ancestree.api.deps import Ctx, Hist
from ancestree.domain.biography import Biography, BiographyUpdate, PictureAdded, SaidWords
from ancestree.domain.merge import MergePreview, MergeRequest
from ancestree.domain.requests import (
    ChildrenOrder,
    FillIn,
    NewRelative,
    PersonInput,
    PersonPatch,
)
from ancestree.domain.views import (
    JournalEntry,
    PersonDetail,
    PersonSaved,
    PersonSummary,
    RelativeAdded,
    TrashEntry,
)
from ancestree.media.photos import AVATAR_SIZES, MAX_UPLOAD_BYTES, Crop
from ancestree.services import biography, journal, merge, people, photos, placing
from ancestree.services.context import RuleError
from ancestree.services.familyfolder import FamilyFolder

router = APIRouter(prefix="/persons", tags=["people"])

# The version in the URL changes with every new photo, so browsers may cache forever.
_FOREVER = {"Cache-Control": "public, max-age=31536000, immutable"}


@router.get("")
async def search_people(
    ctx: Ctx, q: str = "", limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> list[PersonSummary]:
    """Find people by name or nickname: every word matches the start of a word."""
    return await people.search(ctx, q, limit)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_person(ctx: Ctx, history: Hist, data: PersonInput) -> PersonSaved:
    """Someone new, placed where they live from its address, with anyone already there."""
    mates = await placing.household(ctx, data.residence)
    async with history.change(ctx, mates) as change:
        saved = await people.create_person(ctx, data, mates)
        change.people.add(str(saved.person.id))
        change.label = f"Add {saved.person.full_name}"
    return saved


@router.get("/{person_id}")
async def get_person(ctx: Ctx, person_id: UUID) -> PersonDetail:
    return await people.get_person(ctx, person_id)


@router.put("/{person_id}")
async def update_person(ctx: Ctx, history: Hist, person_id: UUID, data: PersonInput) -> PersonSaved:
    """Replace everything the person form edits. Where they live is shared by everyone at its
    address, one Undo step with them."""
    mates = await placing.household(ctx, data.residence, str(person_id))
    async with history.change(ctx, [person_id, *mates]) as change:
        saved = await people.update_person(ctx, person_id, data, mates)
        change.label = f"Edit {saved.person.full_name}"
    return saved


# What a quick fix changed, for its Undo step: "Set Hassan bin Ismail's birthplace".
_PATCHED = {
    "gender": "gender",
    "birth_date": "date of birth",
    "residence": "place they live",
    "birth_place": "birthplace",
    "death_place": "place of death",
}


@router.patch("/{person_id}")
async def patch_person(ctx: Ctx, history: Hist, person_id: UUID, patch: PersonPatch) -> PersonSaved:
    """Change only what's given: a gender, a date of birth, where they live, were born or
    died, for the quick fixes in What's missing and on the map. One Undo
    step."""
    changes = patch.changes()
    if not changes:
        raise RuleError("nothing_to_change", "Give a gender, a date of birth or a place to change.")
    mates = []
    if "residence" in changes:
        mates = await placing.household(ctx, patch.residence, str(person_id))
    async with history.change(ctx, [person_id, *mates]) as change:
        saved = await people.patch_person(ctx, person_id, patch, mates)
        what = _PATCHED[next(iter(changes))] if len(changes) == 1 else "details"
        change.label = f"Set {saved.person.full_name}'s {what}"
    return saved


@router.delete("/{person_id}")
async def delete_person(ctx: Ctx, history: Hist, person_id: UUID) -> TrashEntry:
    """Move to the Trash, restorable for 30 days."""

    async def run() -> tuple[TrashEntry, str]:
        entry = await people.delete_person(ctx, person_id)
        return entry, f"Move {entry.full_name} to the Trash"

    return await history.trash_step("out", person_id, run)


@router.post("/{person_id}/relatives", status_code=status.HTTP_201_CREATED)
async def add_relative(
    ctx: Ctx, history: Hist, person_id: UUID, request: NewRelative
) -> RelativeAdded:
    """Create a parent, spouse, child or sibling of this person, already linked."""
    others = [request.other_parent] if request.other_parent else []
    async with history.change(ctx, [person_id, *others]) as change:
        added = await people.add_relative(ctx, person_id, request)
        change.people.add(str(added.person.id))
        change.label = f"Add {added.person.full_name}"
    return added


@router.post("/{person_id}/fill-in")
async def fill_in_unknown_parent(
    ctx: Ctx, history: Hist, person_id: UUID, request: FillIn
) -> RelativeAdded:
    """Turn an unknown parent into someone new, or someone already in the tree."""
    existing = [request.existing] if request.existing else []
    async with history.change(ctx, [person_id, *existing]) as change:
        added = await people.fill_in(ctx, person_id, request)
        change.people.add(str(added.person.id))
        change.label = f"Fill in {added.person.full_name} as a parent"
    return added


@router.put("/{person_id}/children/order")
async def set_children_order(
    ctx: Ctx, history: Hist, person_id: UUID, order: ChildrenOrder
) -> PersonDetail:
    async with history.change(ctx, [person_id]) as change:
        detail = await people.set_children_order(ctx, person_id, order.child_ids)
        change.label = f"Order {detail.full_name}'s children"
    return detail


@router.put("/{person_id}/photo")
async def upload_photo(
    ctx: Ctx,
    person_id: UUID,
    file: Annotated[UploadFile, File(description="JPEG, PNG, WebP, HEIC, GIF, BMP or TIFF")],
    crop: Annotated[str | None, Form(description="JSON crop in percent; centred if absent")] = None,
) -> PersonDetail:
    return await photos.upload_photo(ctx, person_id, await _upload(file), _crop(crop))


@router.get("/{person_id}/photo/crop")
async def get_photo_crop(ctx: Ctx, person_id: UUID) -> Crop:
    """The square kept from the photo, so a new crop can start from it."""
    return await photos.current_crop(ctx, person_id)


@router.put("/{person_id}/photo/crop")
async def recrop_photo(ctx: Ctx, person_id: UUID, crop: Crop) -> PersonDetail:
    return await photos.recrop_photo(ctx, person_id, crop)


@router.delete("/{person_id}/photo")
async def remove_photo(ctx: Ctx, person_id: UUID) -> PersonDetail:
    """The photo moves to profile/previous/ in the person's folder; nothing is deleted."""
    return await photos.remove_photo(ctx, person_id)


@router.get("/{person_id}/photo/avatar", response_class=FileResponse)
async def get_avatar(
    ctx: Ctx, person_id: UUID, size: int = 128, v: int | None = None
) -> FileResponse:
    if size not in AVATAR_SIZES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="size must be 128 or 512")
    path = await photos.shown(ctx, person_id, f"avatar-{size}.webp")
    return FileResponse(path, media_type="image/webp", headers=_cache(v))


@router.get("/{person_id}/photo/display", response_class=FileResponse)
async def get_display_photo(ctx: Ctx, person_id: UUID, v: int | None = None) -> FileResponse:
    """The whole photo, upright, for choosing a new crop."""
    path = await photos.shown(ctx, person_id, "display.webp")
    return FileResponse(path, media_type="image/webp", headers=_cache(v))


@router.get("/{person_id}/merge/{other_id}")
async def preview_merge(ctx: Ctx, person_id: UUID, other_id: UUID) -> MergePreview:
    """What merging someone entered twice into this person would do: rehearsed, then rolled
    back. Nothing is written."""
    return await merge.preview_merge(ctx, person_id, other_id)


@router.post("/{person_id}/merge")
async def merge_into(ctx: Ctx, history: Hist, person_id: UUID, body: MergeRequest) -> PersonSaved:
    """Merge someone entered twice into this person: their details where this one has none,
    their links through the rules, then them to the Trash. One Undo step."""
    return await merge.merge_people(ctx, history, person_id, body.other)


@router.get("/{person_id}/journal")
async def get_journal(ctx: Ctx, person_id: UUID) -> list[JournalEntry]:
    """Who changed this person, and when, the newest first: as their journal keeps it, kept
    by the keeper's computer and travelling with the family."""
    return await asyncio.to_thread(journal.journal_of, ctx.data_dir, str(person_id))


async def _writer(request: Request, ctx: Ctx) -> biography.Writer:
    """Who writes here: their Me's name, or the computer's; this computer, as the family
    knows it; and whether it keeps the family."""
    folder: FamilyFolder | None = getattr(request.app.state, "family_folder", None)
    device, computer = folder.here() if folder is not None else (None, biography.ON_THIS_COMPUTER)
    keeper = folder is None or folder.editing
    computers = folder.computers() if folder is not None else {}
    return biography.Writer(await biography.writer_name(ctx, computer), device, keeper, computers)


Writes = Annotated[biography.Writer, Depends(_writer)]
SaidId = Annotated[str, Path(pattern=r"^[0-9a-f]{8}$")]


@router.get("/{person_id}/biography")
async def get_biography(ctx: Ctx, writer: Writes, person_id: UUID) -> Biography:
    """The life story (Markdown), its parts, what people say about them, and its Sources, from
    biography.md in the person's folder."""
    return await biography.read_biography(ctx, person_id, writer)


@router.put("/{person_id}/biography")
async def save_biography(
    ctx: Ctx, writer: Writes, person_id: UUID, update: BiographyUpdate
) -> Biography:
    """Save the story. Refused (409, "changed_outside") if the file changed since
    `base_version`, e.g. in Obsidian; the answer carries the file as it is now. What people say
    about them stays as the file has it."""
    return await biography.save_biography(ctx, person_id, update, writer)


@router.post("/{person_id}/said", status_code=status.HTTP_201_CREATED)
async def add_said(ctx: Ctx, writer: Writes, person_id: UUID, words: SaidWords) -> Biography:
    """Your words about them, signed with your Me's name, or your computer's, and
    today's date. On a viewer's computer too: the keeper's computer takes only these from it."""
    return await biography.add_said(ctx, person_id, words.text, writer)


@router.put("/{person_id}/said/{said_id}")
async def change_said(
    ctx: Ctx, writer: Writes, person_id: UUID, said_id: SaidId, words: SaidWords
) -> Biography:
    """Change your own words: refused (409, "not_yours") on any other computer."""
    return await biography.change_said(ctx, person_id, said_id, words.text, writer)


@router.delete("/{person_id}/said/{said_id}")
async def take_out_said(ctx: Ctx, writer: Writes, person_id: UUID, said_id: SaidId) -> Biography:
    """Take back your own words, or, on the keeper's computer, take out anyone's: refused (409,
    "not_yours") otherwise."""
    return await biography.take_out_said(ctx, person_id, said_id, writer)


@router.post("/{person_id}/media", status_code=status.HTTP_201_CREATED)
async def add_picture(
    ctx: Ctx,
    person_id: UUID,
    file: Annotated[UploadFile, File(description="JPEG, PNG, WebP, HEIC, GIF, BMP or TIFF")],
) -> PictureAdded:
    """A picture for the story, kept in the person's media/ folder."""
    return await biography.add_picture(ctx, person_id, await _upload(file))


@router.get("/{person_id}/media/{name}", response_class=FileResponse)
async def get_picture(ctx: Ctx, person_id: UUID, name: str) -> FileResponse:
    # Every name is new, so a picture never changes: browsers may cache forever.
    path = biography.picture_path(ctx, person_id, name)
    return FileResponse(path, media_type="image/webp", headers=_FOREVER)


async def _upload(file: UploadFile) -> bytes:
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            detail={"code": "too_large", "message": "That file is larger than 20 MB."},
        )
    return data


def _cache(version: int | None) -> dict[str, str]:
    return _FOREVER if version is not None else {"Cache-Control": "no-cache"}


def _crop(text: str | None) -> Crop | None:
    if not text:
        return None
    try:
        return Crop.model_validate(json.loads(text))
    except (ValueError, ValidationError) as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "bad_crop", "message": "The crop couldn't be read."},
        ) from error
