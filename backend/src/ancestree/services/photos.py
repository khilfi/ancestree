"""Profile photos: upload, re-crop, remove.

A new photo never destroys the old one: the previous original moves to profile/previous/. One
change at a time to a person's folder (`folder_lock`): a photo being made ready as they're moved
to the Trash is refused, never left in a folder of its own that spoils bringing them back.
"""

import asyncio
import logging
from pathlib import Path
from uuid import UUID

from ancestree.domain.views import PersonDetail
from ancestree.media.photos import Crop, PhotoError, process_photo
from ancestree.repo import people as people_repo
from ancestree.services.context import Context, NotFoundError, RuleError, folder_lock, write
from ancestree.services.people import get_person, in_use
from ancestree.services.snapshots import refresh_snapshots
from ancestree.storage import files

log = logging.getLogger("uvicorn.error")


async def upload_photo(
    ctx: Context, person_id: UUID, data: bytes, crop: Crop | None
) -> PersonDetail:
    person = await get_person(ctx, person_id)
    if person.placeholder:
        raise RuleError("placeholder", "An unknown parent can't have a photo.")
    processed = await asyncio.to_thread(process_photo, data, crop)
    async with folder_lock(person_id):
        await get_person(ctx, person_id)  # still there, now it's ready
        try:
            await asyncio.to_thread(files.store_photo, ctx.data_dir, person_id, data, processed)
        except PermissionError as error:
            raise in_use(person.full_name) from error
        return await _saved(ctx, person_id, has_photo=True)


async def recrop_photo(ctx: Context, person_id: UUID, crop: Crop) -> PersonDetail:
    person = await get_person(ctx, person_id)
    async with folder_lock(person_id):
        original = await asyncio.to_thread(files.read_original, ctx.data_dir, person_id)
        if original is None:
            raise NotFoundError("There's no photo to crop.")
        processed = await asyncio.to_thread(process_photo, original, crop)
        try:
            await asyncio.to_thread(files.store_rendering, ctx.data_dir, person_id, processed)
        except PermissionError as error:
            raise in_use(person.full_name) from error
        return await _saved(ctx, person_id, has_photo=True)


async def current_crop(ctx: Context, person_id: UUID) -> Crop:
    crop = await asyncio.to_thread(files.read_crop, ctx.data_dir, person_id)
    if crop is None:
        raise NotFoundError("There's no photo.")
    return crop


async def remove_photo(ctx: Context, person_id: UUID) -> PersonDetail:
    async with folder_lock(person_id):
        person = await get_person(ctx, person_id)
        try:
            await asyncio.to_thread(files.remove_photo, ctx.data_dir, person_id)
        except PermissionError as error:
            raise in_use(person.full_name) from error
        return await _saved(ctx, person_id, has_photo=False)


async def settle_photos(ctx: Context) -> int:
    """As the app starts: a new photo that a crash or a power cut stopped as it took the place of
    the one before, finished, so there's never none. How many."""
    settled = 0
    for pid in await asyncio.to_thread(files.photos_cut_short, ctx.data_dir):
        try:
            await get_person(ctx, UUID(pid))
            await asyncio.to_thread(files.finish_photo, ctx.data_dir, pid)
            await _saved(ctx, UUID(pid), has_photo=True)
            settled += 1
        except (NotFoundError, ValueError, OSError) as error:
            log.warning("A photo stopped as it was changed couldn't be finished yet: %r", error)
    return settled


async def shown(ctx: Context, person_id: UUID | str, name: str) -> Path:
    """A picture made from someone's photo, to show: made again from the photo beside it, if it's
    damaged or gone."""
    if not await asyncio.to_thread(_there, ctx.data_dir, person_id, name):
        async with folder_lock(person_id):
            await asyncio.to_thread(_mend, ctx.data_dir, person_id)
    path = files.photo_file(ctx.data_dir, person_id, name)
    if path is None:
        raise NotFoundError("There's no photo.")
    return path


def _there(data_dir: Path, person_id: UUID | str, name: str) -> bool:
    path = files.photo_file(data_dir, person_id, name)
    try:
        return path is not None and files.whole_webp(path)
    except OSError:
        return True  # in use: shown as it can be


def _mend(data_dir: Path, person_id: UUID | str) -> None:
    try:
        original = files.read_original(data_dir, person_id)
        if original is None:
            return
        made = process_photo(original, files.read_crop(data_dir, person_id))
        files.mend_rendering(data_dir, person_id, made)
    except (PhotoError, OSError) as error:  # damaged itself, or a full disk: shown as it is
        log.warning("%s's photo couldn't be made ready again: %s", person_id, error)


async def _saved(ctx: Context, person_id: UUID, *, has_photo: bool) -> PersonDetail:
    await write(ctx, lambda tx: people_repo.set_photo(tx, str(person_id), has_photo=has_photo))
    await refresh_snapshots(ctx, [str(person_id)])
    return await get_person(ctx, person_id)
