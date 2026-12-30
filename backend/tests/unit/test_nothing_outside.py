"""The tests' own guard (tests/nothing_outside.py): an address outside is refused before it's
even looked up, and this computer's own still answers."""

import socket
import urllib.request

import pytest

from tests.nothing_outside import OutsideError, asked


@pytest.mark.parametrize("address", ["https://oauth2.googleapis.com/token", "http://192.0.2.1/"])
def test_an_address_outside_is_refused(address: str) -> None:
    with pytest.raises(OutsideError):
        urllib.request.urlopen(address, timeout=1)  # noqa: S310
    assert asked != []
    asked.clear()


def test_this_computers_own_answers() -> None:
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
        for name in ("127.0.0.1", "localhost"):
            socket.create_connection((name, port), timeout=5).close()
