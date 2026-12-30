"""App settings in DATA_DIR/settings/app.json: readable by hand, and part of every backup.

Each part (the tree's, Me, the kinship language, the places put on the map by hand) is written
with the others as they are in the file: one at a time, and never over a file that's there but
couldn't be read, which would lose the others. In a family folder, a file that's gone or damaged
is read, and written to, as holding the family's titles and places, which that folder has: as
none, they'd be taken away from everyone's computer.
"""

import contextlib
import json
import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any
from weakref import WeakMethod

from pydantic import BaseModel, ValidationError

from ancestree.domain.graph import RETIRED_WAYS, MeSettings, TreeSettings
from ancestree.domain.kinship import KinshipSettings
from ancestree.domain.map import MapPins
from ancestree.storage.files import (
    bytes_when_free,
    moved,
    read_when_free,
    unused_path,
    write_json,
)

log = logging.getLogger(__name__)
_writing = threading.Lock()
# Who knows a family's titles and places as its family folder has them, by its data folder.
_familys: dict[Path, WeakMethod[Callable[[], dict[str, Any]]]] = {}


def ask_the_family_folder(data_dir: Path, familys: Callable[[], dict[str, Any]]) -> None:
    """From now on, what's lost from this family's settings is had from `familys`, a method."""
    _familys[data_dir] = WeakMethod(familys)


def _lost(data_dir: Path) -> dict[str, Any]:
    """What a file that's gone or damaged is taken to hold: nothing, but in a family folder."""
    asked = _familys.get(data_dir)
    familys = asked() if asked is not None else None
    return familys() if familys is not None else {}


def _path(data_dir: Path) -> Path:
    return data_dir / "settings" / "app.json"


def _read_all(data_dir: Path, *, surely: bool = False) -> dict[str, Any]:
    path = _path(data_dir)
    if not path.exists():
        return _lost(data_dir)
    try:
        data = json.loads(read_when_free(path))
    except OSError:
        if surely:
            raise
        return {}
    except ValueError:
        return _lost(data_dir)
    return data if isinstance(data, dict) else _lost(data_dir)


def _write_part(data_dir: Path, name: str, part: BaseModel) -> None:
    """One part of the file changed, anything else in it kept (OSError if it can't be read)."""
    path = _path(data_dir)
    with _writing:
        kept: Any = None
        if path.exists():
            try:
                kept = json.loads(read_when_free(path))
            except ValueError:
                kept = None
            if not isinstance(kept, dict):  # damaged: beside it, for whoever can mend it
                log.warning("app.json couldn't be read: kept as app.damaged.json")
                moved(path, unused_path(path.with_name("app.damaged.json")))
        if not isinstance(kept, dict):
            kept = _lost(data_dir)
        write_json(path, kept | {name: part.model_dump(mode="json")})


def mend_settings(data_dir: Path, familys: dict[str, Any]) -> bool:
    """A damaged file, or one that's gone, made again with `familys`, the family's titles and
    places as its family folder has them; whether it was. A damaged one is kept beside, for
    whoever can mend the rest. Left as it is, they'd be read as none: taken away, and so from
    everyone's computer. OSError while it's in use."""
    path = _path(data_dir)
    with _writing:
        try:
            if isinstance(json.loads(read_when_free(path)), dict):
                return False
            damaged = True
        except FileNotFoundError:
            damaged = False
        except ValueError:
            damaged = True
        if damaged:
            log.warning("app.json couldn't be read: made again, and kept as app.damaged.json")
            beside = unused_path(path.with_name("app.damaged.json"))
            beside.write_bytes(bytes_when_free(path))
        else:
            log.warning("app.json was gone: made again")
        write_json(path, familys)  # over it at once: it's never missing, which reads as none too
        return True


def read_tree_settings(data_dir: Path, *, surely: bool = False) -> TreeSettings:
    """The tree's settings. The defaults while the file is in use; or, `surely`, for Undo to
    put them back by, OSError."""
    stored = _read_all(data_dir, surely=surely).get("tree") or {}
    # A way of placing married-in families that retired, settled fans: fans instead,
    # and stored so, so it doesn't change again. Discs, retired with it, are back, and
    # read as discs.
    way = stored.get("married_in") if isinstance(stored, dict) else None
    retired = isinstance(way, str) and way in RETIRED_WAYS
    if retired:
        stored = stored | {"married_in": "fans"}
    try:
        settings = TreeSettings.model_validate(stored)
    except ValidationError:
        return TreeSettings()  # edited by hand into something unusable: the defaults
    if retired:
        with contextlib.suppress(OSError):  # in use: another time
            write_tree_settings(data_dir, settings)
    return settings


def write_tree_settings(data_dir: Path, settings: TreeSettings) -> None:
    _write_part(data_dir, "tree", settings)


def read_me(data_dir: Path) -> MeSettings:
    try:
        return MeSettings.model_validate(_read_all(data_dir).get("me") or {})
    except ValidationError:
        return MeSettings()


def write_me(data_dir: Path, settings: MeSettings) -> None:
    _write_part(data_dir, "me", settings)


def read_kinship_settings(data_dir: Path) -> KinshipSettings:
    try:
        return KinshipSettings.model_validate(_read_all(data_dir).get("kinship") or {})
    except ValidationError:
        return KinshipSettings()


def write_kinship_settings(data_dir: Path, settings: KinshipSettings) -> None:
    _write_part(data_dir, "kinship", settings)


def read_pins(data_dir: Path, *, surely: bool = False) -> MapPins:
    """The places put on the map by hand. None while the file is in use; or, `surely`, to
    write them again with a change, OSError: it would leave none of the rest."""
    try:
        return MapPins.model_validate(_read_all(data_dir, surely=surely).get("places") or {})
    except ValidationError:
        return MapPins()


def write_pins(data_dir: Path, pins: MapPins) -> None:
    _write_part(data_dir, "places", pins)
