"""No test reaches anything outside this computer: every outside service has a stand-in, and one
forgotten would send it made-up families, or real requests, at every run of the checks."""

import socket
from collections.abc import Iterator
from typing import Any

import pytest

HERE = {"", "localhost", "127.0.0.1", "::1", "0.0.0.0"}  # noqa: S104 (compared with, never bound)

asked: list[str] = []


class OutsideError(Exception):
    """Not an OSError, which the app would take for no internet, and go on."""


def _outside(host: object) -> bool:
    name = host.decode() if isinstance(host, bytes) else host
    return isinstance(name, str) and name not in HERE and not name.startswith("127.")


def refuse(host: object) -> None:
    if _outside(host):
        asked.append(str(host))
        raise OutsideError(f"A test asked for {host}, outside this computer: give it a stand-in")


def refuse_outside() -> None:
    """From now on, whoever asks: the app's own code, Drive's, Photon's and the updater's."""
    look_up, connect = socket.getaddrinfo, socket.socket.connect

    def getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        refuse(host)
        return look_up(host, *args, **kwargs)

    def connecting(self: socket.socket, address: Any) -> None:
        if isinstance(address, tuple):
            refuse(address[0])
        connect(self, address)

    setattr(socket, "getaddrinfo", getaddrinfo)  # noqa: B010 (mypy knows them as they were)
    setattr(socket.socket, "connect", connecting)  # noqa: B010


@pytest.fixture(autouse=True)
def nothing_outside() -> Iterator[None]:
    """Said by the test that asked, even where the app went on without an answer."""
    asked.clear()
    yield
    assert asked == [], "asked for something outside this computer"
