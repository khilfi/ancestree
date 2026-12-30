# PyInstaller recipe for the desktop app's engine: the app's pages and the copy's
# app go inside it. From backend/:
#
#   uv run --locked --group build pyinstaller ../desktop/engine/engine.spec --noconfirm \
#       --distpath ../desktop/engine/dist --workpath ../desktop/engine/build
#
# One folder, not one file: a single file unpacks itself on every start, which is slower
# and more often mistaken for malware by antivirus.

import sys
import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

here = Path(SPECPATH)  # noqa: F821 (PyInstaller provides it)
sys.path.insert(0, str(here))
from licences import gathered  # noqa: E402 (beside this file)

pages = here.parents[1] / "frontend" / "dist"
viewer = here.parents[1] / "frontend" / "dist-viewer" / "viewer.html"
if not all((pages / each).is_file() for each in ("index.html", "licences.md")):
    raise SystemExit("Build the frontend first: pnpm build, in frontend/")
if not viewer.is_file():
    raise SystemExit("Build the copy's app first: pnpm build:viewer, in frontend/")

# No Google client goes in, even one left in the package while developing: each family signs
# in through its keeper's own Google project.
package = [
    (source, target)
    for source, target in collect_data_files("ancestree")
    if Path(source).name != "google-client.json"
]

# This build's own version, beside the package (0.8.1, D76): `ancestree/__init__.py` reads it,
# so an earlier version's record, left by an update, never speaks for this one.
project = tomllib.loads((here.parents[1] / "backend" / "pyproject.toml").read_text("utf-8"))
built = Path(workpath) / "VERSION"  # noqa: F821 (PyInstaller provides it)
built.parent.mkdir(parents=True, exist_ok=True)
built.write_text(project["project"]["version"], encoding="utf-8")

analysis = Analysis(  # noqa: F821
    [str(here / "engine.py")],
    pathex=[str(here)],
    datas=[
        *package,
        *((str(built), "ancestree"), (str(pages), "pages"), (str(viewer), "viewer")),
        *gathered(),  # the licences of what's packed, which PyInstaller leaves behind
    ],
    hiddenimports=[*collect_submodules("ancestree"), *collect_submodules("uvicorn")],
    # What checks and tests the code, and what only they use: pydantic's plug-in for mypy would
    # bring mypy in with it.
    excludes=[
        *("tkinter", "pytest", "_pytest", "hypothesis", "IPython"),
        *("mypy", "pydantic.mypy", "pydantic.v1.mypy", "setuptools", "requests", "urllib3"),
    ],
)
program = EXE(  # noqa: F821
    PYZ(analysis.pure),  # noqa: F821
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="ancestree-engine",
    console=True,  # the shell starts it with no window, and reads its output
    upx=False,
)
COLLECT(program, analysis.binaries, analysis.datas, name="ancestree-engine", upx=False)  # noqa: F821

# Every file of the engine, as built (0.8.1, D76): at its start, an install tidies away
# anything else in its folder, left there by earlier versions' updates (engine.py's
# `tidy_install`).
folder = Path(DISTPATH) / "ancestree-engine"  # noqa: F821 (PyInstaller provides it)
files = sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())
(folder / "install-files.txt").write_text("\n".join(files) + "\n", encoding="utf-8")
