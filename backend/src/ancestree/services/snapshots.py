"""person.json snapshots: each folder explains itself without the app."""

import asyncio
import logging
from collections.abc import Iterable, Mapping
from functools import partial
from itertools import batched

from ancestree.domain.views import PersonDetail
from ancestree.services.context import Context, NotFoundError, read
from ancestree.services.detail import Everyone, load_detail
from ancestree.storage.files import write_snapshot

log = logging.getLogger("uvicorn.error")

# More people than this at once, as an import brings, are made from the whole family read
# once: again for each so many, so nobody's is written long after it was read.
FEW = 20
AT_ONCE = 250


async def refresh_snapshots(ctx: Context, person_ids: Iterable[str]) -> None:
    """Written again after a change. The change is saved by then, and nothing reads these back:
    one that can't be written, on a full disk or with it open elsewhere, waits for the next
    change to them. Said to have failed, the change would be made again, and be there twice."""
    ids = sorted(set(person_ids))
    if len(ids) > FEW:
        for some in batched(ids, AT_ONCE, strict=False):
            everyone, under = await read(ctx, Everyone.read)
            await asyncio.to_thread(_write_many, ctx, some, everyone, under)
        return
    for person_id in ids:
        try:
            detail = await read(ctx, partial(load_detail, person_id=person_id, kept=True))
        except NotFoundError:
            continue
        await asyncio.to_thread(_write, ctx, person_id, detail)


def _write_many(
    ctx: Context, ids: Iterable[str], everyone: Everyone, under: Mapping[str, str]
) -> None:
    for person_id in ids:
        detail = everyone.detail(person_id, under, kept=True)
        if detail is not None:
            _write(ctx, person_id, detail)


def _write(ctx: Context, person_id: str, detail: PersonDetail) -> None:
    if not detail.placeholder:
        # The app's own words for where they live stay out, as they always were.
        snapshot = detail.model_dump(mode="json", exclude={"residence_district"})
        try:
            write_snapshot(ctx.data_dir, person_id, snapshot)
        except OSError as error:
            log.warning("%s's person.json couldn't be written: %s", person_id, error)
