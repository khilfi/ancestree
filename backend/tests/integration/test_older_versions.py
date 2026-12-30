"""One computer on one version, then on another: an update that disappoints is undone by putting
the earlier version back, and it's updated again later. What each leaves for the other. Names
are the fictional family's."""

import os
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from neo4j import AsyncDriver

from ancestree.config import Settings
from ancestree.domain.familyfolder import ReviewChanges
from ancestree.exchange import restore as restoring
from ancestree.exchange.backup import create_backup
from ancestree.services.context import Context
from tests.integration.test_crashes_and_locks import opened_again, with_a_photo_and_a_story
from tests.integration.test_familyfolder_changes import someone_real, two_computers

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


class _PowerCutError(BaseException):
    pass


async def test_a_restore_cut_short_then_used_by_an_earlier_version_is_never_put_back_over_it(
    client: httpx.AsyncClient,
    driver: AsyncDriver,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An earlier version passes over what says a restore was cut short, and goes on from where
    it stopped. Once AncesTree is updated again, putting the folders back as they were before
    the restore would delete every photo and story added since."""
    ctx = Context(driver, settings.neo4j_database, settings.data_dir)
    siti = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    backup = await create_backup(ctx.driver, ctx.database, ctx.data_dir, ctx.backups)
    swap_in = restoring._swap_in

    def then_cut(*folders: Path) -> Any:
        swap_in(*folders)
        raise _PowerCutError

    unlink = Path.unlink
    monkeypatch.setattr(restoring, "_swap_in", then_cut)
    monkeypatch.setattr(restoring, "_remove", lambda _: None)
    monkeypatch.setattr(
        Path,
        "unlink",
        lambda self, **kwargs: None if self.name == restoring.RESTORING else unlink(self, **kwargs),
    )
    with pytest.raises(_PowerCutError):
        await restoring.restore_archive(ctx, backup.path)
    monkeypatch.undo()
    marker = ctx.data_dir / restoring.RESTORING
    yesterday = time.time() - 24 * 60 * 60
    for path in (marker, *(p for p in (ctx.data_dir / "people").rglob("*") if p.is_file())):
        os.utime(path, (yesterday, yesterday))

    ali = await with_a_photo_and_a_story(client, "Ali bin Hassan")  # the earlier version, since

    pages = [
        f"/api/persons/{pid}/{what}"
        for pid in (siti, ali)
        for what in ("photo/display", "biography")
    ]
    answers = await opened_again(settings, *pages)
    assert [page.status_code for page in answers] == [200] * 4
    assert [page.json()["story"] for page in answers[1::2]] == ["Her story."] * 2
    assert not marker.exists()
    left = [path.name for path in ctx.data_dir.iterdir() if path.name.startswith(".re")]
    assert [name.partition("-")[0] for name in left] == [".replaced"]  # what was there, kept


@pytest.mark.parametrize("encoding", ["utf-16", "cp1252", "utf-8-sig"])
async def test_a_story_another_program_saved_is_no_change_of_whoever_sends_something(
    driver: AsyncDriver, settings: Settings, tmp_path: Path, encoding: str
) -> None:
    """Misread as it's compared, it seemed changed by them too, once the keeper had changed it
    since: what they'd sent as a trusted computer's never came in by itself, and brought in, it
    would have put the old story back."""
    keeper, relative, theirs, device, ctx = await two_computers(driver, settings, tmp_path)
    who = someone_real(theirs.graph)["id"]
    folder = ctx.data_dir / "people" / who
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "biography.md").write_bytes(
        "# A story\r\n\r\nSaved at the café.\r\n".encode(encoding)
    )
    await keeper.sync()
    await relative.sync()
    someone_real(theirs.graph)["nickname"] = "Tok Su"
    await relative.sync()
    (folder / "biography.md").write_text("# A story\n\nWritten again.\n", encoding="utf-8")
    await keeper.sync()
    [waiting] = (await keeper.status()).changes
    preview = await keeper.review(device, waiting.proposal, ReviewChanges())
    assert [(change.kind, change.clash) for change in preview.changes] == [("set", False)]
