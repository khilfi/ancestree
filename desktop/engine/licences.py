"""The licences of what the engine is packed with: every Python package the app needs, by its own
word, and Python itself. PyInstaller takes a package's code and leaves its licence behind, while
nearly all of them ask that it goes wherever the code does. `engine.spec` puts these in the
engine's `licences` folder; the pages' own are in `pages/licences.md`, written as they're built.
"""

import re
import sys
from importlib.metadata import Distribution, PackageNotFoundError, distribution
from pathlib import Path

from packaging.requirements import Requirement  # PyInstaller's own, and pytest's

# A licence, by the names packages give one: LICENSE, COPYING, and the notices beside them,
# such as pillow-heif's list of the libraries inside it and where each one's source is.
_NAMED = re.compile(r"licen[cs]e|copying|notice|authors", re.IGNORECASE)
# The licences of packages that leave theirs out of what they publish, as their own source has it.
KEPT = Path(__file__).with_name("licences")


def needed(name: str) -> dict[str, Distribution]:
    """Every package `name` needs on this system, and what those need in turn, by its name."""
    found: dict[str, Distribution] = {}
    seen: set[tuple[str, str]] = set()
    waiting = [(name, "")]  # a package, and an extra of it that was asked for
    while waiting:
        one = waiting.pop()
        if one in seen:
            continue
        seen.add(one)
        package, extra = one
        try:
            here = distribution(package)
        except PackageNotFoundError:
            continue  # never packed, then: there's nothing to give a licence for
        if package != name:
            found[package] = here
        for line in here.requires or []:
            wanted = Requirement(line)
            if wanted.marker is None or wanted.marker.evaluate({"extra": extra}):
                key = re.sub(r"[-_.]+", "-", wanted.name).lower()
                waiting += [(key, each) for each in ("", *wanted.extras)]
    return dict(sorted(found.items()))


def texts(name: str, package: Distribution) -> list[Path]:
    """A package's licence files, from the record of what was installed with it; or the one kept
    here."""
    kept = KEPT / f"{name}.txt"
    return (
        [kept]
        if kept.is_file()
        else [
            Path(str(package.locate_file(file)))
            for file in package.files or []
            if ".dist-info/" in file.as_posix() and _NAMED.search(file.name)
        ]
    )


def gathered(name: str = "ancestree") -> list[tuple[str, str]]:
    """Each licence file and the engine's folder it goes in, as PyInstaller takes them."""
    files = [
        (str(text), f"licences/{key}")
        for key, package in needed(name).items()
        for text in texts(key, package)
    ]
    # Python's own, with those of the libraries built into it: beside it on Windows, and in its
    # library folder on the Mac and Linux.
    base = Path(sys.base_prefix)
    library = base / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}"
    for own in (base / "LICENSE.txt", library / "LICENSE.txt"):
        if own.is_file():
            files.append((str(own), "licences/python"))
            break
    return files
