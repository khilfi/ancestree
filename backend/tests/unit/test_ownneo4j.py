"""The app's own Neo4j: fetching, checking and unpacking it, and how it's set up.

Nothing here fetches anything or starts Neo4j. The integration tests run on the app's own
Neo4j with ANCESTREE_TEST_NEO4J=own (tests/integration/conftest.py).
"""

from __future__ import annotations

import hashlib
import io
import os
import platform
import re
import subprocess
import sys
import tarfile
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, ClassVar

import pytest

from ancestree.ownneo4j import runtime as runtime_module
from ancestree.ownneo4j import server
from ancestree.ownneo4j.runtime import (
    JAVA,
    NEO4J,
    Download,
    FetchError,
    Runtime,
    fetch,
    java_reads,
    runtime_place,
    this_system,
    unpack,
)
from ancestree.ownneo4j.server import (
    FAMILY_SIZED,
    AdminError,
    OwnNeo4j,
    StoppedError,
    for_java,
    short_name,
)

SHIPPED = """# Neo4j's own settings, as shipped (a few of them)
server.default_listen_address=0.0.0.0
server.jvm.additional=-XX:+UseG1GC
#server.jvm.additional=-Dnot.this.one=1
server.jvm.additional=-Djdk.nio.maxCachedBufferSize=1024
db.tx_log.rotation.retention_policy=2 days
dbms.usage_report.enabled=true
"""


def made_up_runtime(tmp_path: Path, system: tuple[str, str] = ("windows", "x64")) -> Runtime:
    runtime = Runtime(tmp_path / "runtime", system)
    (runtime.neo4j_home / "conf").mkdir(parents=True)
    (runtime.neo4j_home / "conf" / "neo4j.conf").write_text(SHIPPED, encoding="utf-8")
    return runtime


@pytest.fixture
def admin_calls() -> list[tuple[str, ...]]:
    return []


@pytest.fixture
def own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, admin_calls: list[tuple[str, ...]]
) -> OwnNeo4j:
    neo4j = OwnNeo4j(tmp_path / "neo4j", made_up_runtime(tmp_path), ["helper"])
    monkeypatch.setattr(neo4j, "_admin", lambda *arguments: admin_calls.append(arguments))
    return neo4j


def conf_lines(own: OwnNeo4j) -> list[str]:
    return (own.conf_dir / "neo4j.conf").read_text(encoding="utf-8").splitlines()


def test_it_listens_on_this_computer_alone_and_reports_nothing(own: OwnNeo4j) -> None:
    settings = own.settings(7690, None, FAMILY_SIZED)

    assert settings["server.default_listen_address"] == "127.0.0.1"
    assert settings["server.bolt.listen_address"] == "127.0.0.1:7690"
    assert settings["server.http.enabled"] == "false"
    assert settings["server.https.enabled"] == "false"
    assert settings["dbms.routing.enabled"] == "false"
    for off in (
        "dbms.usage_report.enabled",
        "client.allow_telemetry",
        "server.bolt.telemetry.enabled",
        "server.fleet_discovery.enabled",
        "dbms.fleet_manager.enabled",
        "dbms.security.allow_csv_import_from_file_urls",
    ):
        assert settings[off] == "false", off
    browser = own.settings(7690, 7691, FAMILY_SIZED)
    assert browser["server.http.enabled"] == "true"
    assert browser["server.http.listen_address"] == "127.0.0.1:7691"


def test_its_settings_take_the_place_of_neo4js_own_and_keep_the_rest(
    own: OwnNeo4j, admin_calls: list[tuple[str, ...]]
) -> None:
    own.configure(7690)
    lines = conf_lines(own)

    assert [line for line in lines if line.startswith("server.default_listen_address")] == [
        "server.default_listen_address=127.0.0.1"
    ]
    assert [line for line in lines if line.startswith("dbms.usage_report.enabled")] == [
        "dbms.usage_report.enabled=false"
    ]
    assert "db.tx_log.rotation.retention_policy=2 days" in lines
    assert "#server.jvm.additional=-Dnot.this.one=1" in lines
    password = own.root / "password"
    assert admin_calls == [("dbms", "set-initial-password", f"@{password.resolve()}")]


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows has short names")
def test_a_family_opens_for_a_user_whose_name_has_other_letters(tmp_path: Path) -> None:
    """This Neo4j reads such a letter in its settings as "\\u00E9": the family's store was to be
    made in C:/Users/Jos/u00E9, where nothing may be, and AncesTree never opened for that user."""
    home = tmp_path / "José" / "neo4j"
    own = OwnNeo4j(home, made_up_runtime(home), ["helper"])
    (own.store / "data").mkdir(parents=True)
    if short_name(own.store) == own.store:
        pytest.skip("this disk keeps no short names")

    def folders() -> dict[str, str]:
        settings = own.settings(7690, None, FAMILY_SIZED)
        return {
            name.rsplit(".", 1)[1]: value
            for name, value in settings.items()
            if name.startswith("server.directories.")
        }

    assert set(folders()) == {"data", "logs", "run", "import"}
    assert "".join(folders().values()).isascii()
    assert Path(folders()["data"]).samefile(own.store / "data")

    # Where such a folder could be made, the family is in it, and it's still found there.
    coded = Path(str(own.store).replace("é", "\\u00E9"))
    (coded / "data" / "databases").mkdir(parents=True)
    assert folders()["data"] == (own.store / "data").as_posix()


def test_java_is_unpacked_in_ancestrees_own_folder(tmp_path: Path) -> None:
    assert runtime_place(tmp_path) == tmp_path / "neo4j" / "runtime"
    assert not (tmp_path / "neo4j").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Java reads other systems' names whole")
def test_java_is_unpacked_elsewhere_if_it_couldnt_run_from_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, programs = tmp_path / "\u0627\u062d\u0645\u062f" / "AncesTree", tmp_path / "programs"
    if java_reads(root):
        pytest.skip("Windows reads these letters")
    programs.mkdir()
    monkeypatch.setenv("PROGRAMDATA", str(programs))
    place = runtime_place(root)
    assert place.parent == programs
    assert place.is_dir()
    assert java_reads(place)
    assert runtime_place(root) == place  # the same one from then on
    place.rmdir()
    again = runtime_place(root)  # taken away since: another
    assert again != place
    assert again.is_dir()
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "nowhere"))
    again.rmdir()
    assert runtime_place(root) == root / "neo4j" / "runtime"  # as before, and logged


@pytest.mark.skipif(sys.platform != "win32", reason="Java reads other systems' names whole")
@pytest.mark.parametrize("who", ["\u0627\u062d\u0645\u062f", "\u9648\u7f8e\u73b2"])
def test_java_is_given_a_folder_named_in_letters_it_would_misread(
    tmp_path: Path, own: OwnNeo4j, admin_calls: list[tuple[str, ...]], who: str
) -> None:
    """A Windows user named in Jawi or Chinese, where Windows is in English or Malay: Java read
    the name as "????", and AncesTree never started."""
    root = tmp_path / who / "AncesTree"
    root.mkdir(parents=True)
    named = for_java(root)
    if named == str(root):
        pytest.skip("this disk keeps no short names, or Windows reads these letters")
    named.encode("mbcs")  # in the letters Java reads
    assert os.path.samefile(named, root)
    assert for_java(tmp_path) == str(tmp_path)  # as it is, where Java reads it

    own.root, own.conf_dir, own.store = root, root / "conf", root / "store"
    own.configure(7690)
    for given in (*admin_calls[0], *own.server_command(), *own._environment().values()):
        if "AncesTree" in given or "ANCEST" in given:
            given.encode("mbcs")
    assert own.server_command()[-2].startswith("--config-dir=")
    assert os.path.samefile(own.server_command()[-2].partition("=")[2], own.conf_dir)


@pytest.mark.parametrize("damage", [None, b"", bytes(48), b"\xff\xfe5", b"cut sho"])
def test_a_lost_password_is_set_again_with_the_door_shut_before_and_after(
    own: OwnNeo4j, monkeypatch: pytest.MonkeyPatch, damage: bytes | None
) -> None:
    """The one start that asks for no password has no web page of Neo4j's either, and however
    it ends, the settings ask for one again."""
    (own.store / "data" / "databases" / "system").mkdir(parents=True)
    kept = own.root / "password"
    if damage is not None:
        kept.write_bytes(damage)
    seen: list[list[str]] = []

    def start() -> None:
        seen.append(conf_lines(own))
        raise OSError("no room")

    monkeypatch.setattr(own, "start", start)
    with pytest.raises(OSError, match="no room"):
        own.configure(7690, browser_port=7474)
    [unlocked] = seen
    assert "dbms.security.auth_enabled=false" in unlocked
    assert "server.http.enabled=false" in unlocked
    assert "dbms.security.auth_enabled=false" not in conf_lines(own)
    assert "server.http.enabled=true" in conf_lines(own)
    assert (kept.read_bytes() if kept.exists() else None) == damage  # still to be done


def test_a_password_that_cant_be_read_just_now_isnt_a_lost_one(
    own: OwnNeo4j, monkeypatch: pytest.MonkeyPatch
) -> None:
    (own.store / "data" / "databases" / "system").mkdir(parents=True)
    first = own.password()

    def in_use(path: Path) -> str:
        raise PermissionError(13, "The process cannot access the file", str(path))

    with monkeypatch.context() as held:
        held.setattr(server, "read_when_free", in_use)
        held.setattr(own, "start", lambda: pytest.fail("Neo4j was started without a password"))
        with pytest.raises(PermissionError):
            own.configure(7690)
    assert own.password() == first


def test_the_password_is_set_in_neo4j_only_before_its_first_start(
    own: OwnNeo4j, admin_calls: list[tuple[str, ...]]
) -> None:
    own.password()
    (own.store / "data" / "databases" / "system").mkdir(parents=True)
    own.configure(7690)
    assert admin_calls == []


def test_the_server_starts_as_neo4js_launcher_would_start_it(own: OwnNeo4j) -> None:
    own.configure(7690)
    home = own.runtime.neo4j_home

    command = own.server_command()

    assert command[0] == str(own.runtime.java_program)
    folders = (home / "plugins", own.conf_dir, home / "lib")
    assert command[1:3] == ["-cp", ";".join(str(folder / "*") for folder in folders)]
    assert command[3:9] == [
        "-XX:+UseG1GC",
        "-Djdk.nio.maxCachedBufferSize=1024",
        "--sun-misc-unsafe-memory-access=allow",
        "-Dfile.encoding=UTF-8",
        "-Xms128m",
        "-Xmx384m",
    ]
    assert command[9:] == [
        "org.neo4j.server.Neo4jCommunity",
        f"--home-dir={home}",
        f"--config-dir={own.conf_dir}",
        "--console-mode",
    ]


def test_on_macos_and_linux_the_class_path_takes_colons(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    own = OwnNeo4j(tmp_path / "neo4j", made_up_runtime(tmp_path, ("linux", "x64")), ["helper"])
    monkeypatch.setattr(own, "_admin", lambda *arguments: None)
    own.configure(7690)

    classpath = own.server_command()[2]

    assert classpath.count(":") >= 2
    assert ";" not in classpath


def test_the_password_is_made_once(own: OwnNeo4j) -> None:
    first = own.password()
    assert own.password() == first
    assert len(first) >= 32
    if sys.platform != "win32":
        assert (own.root / "password").stat().st_mode & 0o777 == 0o600


def test_the_password_is_on_the_disk_before_its_file_has_its_name(
    own: OwnNeo4j, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After a power cut the file could be there and empty, and the family never opened again."""
    done: list[str] = []
    monkeypatch.setattr(os, "fsync", lambda _: done.append("on the disk"))

    def named(source: Path, target: Path) -> None:
        done.append("named")
        source.replace(target)

    monkeypatch.setattr("ancestree.ownneo4j.server.moved", named)

    own.password()

    assert done == ["on the disk", "named"]


def test_a_password_never_reads_as_an_option(tmp_path: Path) -> None:
    """One starting with "-" read as an option to Neo4j's admin tool, which then set none: a
    first start failed, and every start after it (found by its error, for 0.4.0)."""
    runtime = made_up_runtime(tmp_path)
    for number in range(50):
        own = OwnNeo4j(tmp_path / str(number), runtime, ["helper"])
        assert re.fullmatch(r"[0-9a-f]{48}", own.password())


def test_a_password_that_reads_as_an_option_and_was_never_set_is_made_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    own = OwnNeo4j(tmp_path / "neo4j", made_up_runtime(tmp_path), ["helper"])
    own.root.mkdir(parents=True)
    (own.root / "password").write_text("-made-up-before-0-4-0", encoding="utf-8")
    given: list[str] = []

    def working(command: list[str], **_: Any) -> subprocess.CompletedProcess[bytes]:
        given.append(command[-1])
        return subprocess.CompletedProcess(command, 0, b"Changed password for user 'neo4j'.", b"")

    monkeypatch.setattr(subprocess, "run", working)
    own.configure(7690)
    assert given == [f"@{(own.root / 'password').resolve()}"]
    assert not own.password().startswith("-")


def test_the_first_password_is_never_on_a_command_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neo4j's admin tool reads it from its file, the user's alone: on a command line, another
    account on a Mac or Linux computer could see it while the tool runs (0.4.2)."""
    own = OwnNeo4j(tmp_path / "neo4j", made_up_runtime(tmp_path), ["helper"])
    commands: list[list[str]] = []

    def working(command: list[str], **_: Any) -> subprocess.CompletedProcess[bytes]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, b"Changed password for user 'neo4j'.", b"")

    monkeypatch.setattr(subprocess, "run", working)
    own.configure(7690)
    [command] = commands
    assert not any(own.password() in part for part in command)
    file = Path(command[-1].removeprefix("@"))
    assert command[-1].startswith("@")
    assert file.is_absolute()
    assert file.read_text(encoding="utf-8") == own.password()  # whole, as the tool reads it


def test_asked_to_stop_while_starting_it_stops_at_once(own: OwnNeo4j) -> None:
    stopping = threading.Event()
    stopping.set()
    with pytest.raises(StoppedError):
        own.wait_ready(timeout=60, stopping=stopping)


def test_a_failed_first_password_says_why_and_never_shows_the_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    own = OwnNeo4j(tmp_path / "neo4j", made_up_runtime(tmp_path), ["helper"])
    password = own.password()
    said = f"Picked up options\nCould not write {password}: the file is locked by another program\n"

    def failing(command: list[str], **_: Any) -> subprocess.CompletedProcess[bytes]:
        # Neo4j's tool reads it from its file, and is given that alone (0.4.2)
        assert command[-1] == f"@{(own.root / 'password').resolve()}"
        return subprocess.CompletedProcess(command, 1, b"Selecting JVM\n", said.encode())

    monkeypatch.setattr(subprocess, "run", failing)
    with pytest.raises(AdminError) as failed:
        own.configure(7690)
    message = str(failed.value)
    assert "Neo4j couldn't set the database's first password" in message
    assert "ended with code 1" in message
    assert "the file is locked by another program" in message  # its own last words
    assert password not in message
    log = (own.store / "logs" / "neo4j-admin.log").read_text(encoding="utf-8")
    assert "the file is locked by another program" in log
    assert password not in log

    def working(command: list[str], **_: Any) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(command, 0, b"Changed password for user 'neo4j'.\n", b"")

    monkeypatch.setattr(subprocess, "run", working)
    own.configure(7690)  # the next start tries again, and it's done
    log = (own.store / "logs" / "neo4j-admin.log").read_text(encoding="utf-8")
    assert "code 0\nChanged password for user 'neo4j'." in log


def test_only_what_comes_over_https_is_fetched(tmp_path: Path) -> None:
    with pytest.raises(FetchError, match="https"):
        fetch(Download("http://example.org/neo4j.zip", "0" * 64), tmp_path, lambda *a: None)


class FakeResponse(io.BytesIO):
    headers: ClassVar[dict[str, str]] = {}
    status = 200

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def serving(monkeypatch: pytest.MonkeyPatch, data: bytes) -> list[str]:
    asked: list[str] = []

    def urlopen(request: Any, timeout: float) -> FakeResponse:
        asked.append(request.full_url)
        return FakeResponse(data)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return asked


def test_a_download_that_doesnt_match_its_fingerprint_isnt_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    serving(monkeypatch, b"not what was pinned")
    download = Download("https://example.org/neo4j.zip", hashlib.sha256(b"pinned").hexdigest())

    with pytest.raises(FetchError, match="fingerprint"):
        fetch(download, tmp_path, lambda *a: None)
    assert list(tmp_path.iterdir()) == []


def test_a_download_that_matches_is_kept_and_not_fetched_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = serving(monkeypatch, b"pinned")
    download = Download("https://example.org/neo4j.zip", hashlib.sha256(b"pinned").hexdigest())

    first = fetch(download, tmp_path, lambda *a: None)
    again = fetch(download, tmp_path, lambda *a: None)

    assert first == again == tmp_path / "neo4j.zip"
    assert first.read_bytes() == b"pinned"
    assert asked == ["https://example.org/neo4j.zip"]


@pytest.mark.parametrize("ranges", [True, False], ids=["carries-on", "whole-again"])
def test_a_download_cut_off_carries_on_where_it_stopped(
    ranges: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neo4j and Java are 330 MB: from the first byte each time, a connection that breaks every
    few minutes never brought them, and AncesTree never opened. A server that can't carry on
    sends it whole."""
    whole = b"neo4j" * 1_000
    asked: list[str | None] = []

    def urlopen(request: Any, timeout: float) -> FakeResponse:
        wanted = request.get_header("Range")
        asked.append(wanted)
        start = int(wanted.removeprefix("bytes=").removesuffix("-")) if wanted and ranges else 0
        if start == len(whole):
            raise urllib.error.HTTPError(request.full_url, 416, "", {}, None)  # type: ignore[arg-type]
        most = 2_000 if len(asked) < 3 else len(whole)  # cut off twice
        response = FakeResponse(whole[start : start + most])
        response.headers = {"Content-Length": str(len(whole) - start)}  # type: ignore[misc]
        response.status = 206 if start else 200
        return response

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    download = Download("https://example.org/neo4j.zip", hashlib.sha256(whole).hexdigest())
    told: list[tuple[str, int, int | None]] = []
    for _ in range(2):
        with pytest.raises(FetchError, match="carries on"):
            fetch(download, tmp_path, lambda *a: told.append(a))
    assert not (tmp_path / "neo4j.zip").exists()  # never under its name until it's checked
    assert fetch(download, tmp_path, lambda *a: told.append(a)).read_bytes() == whole
    assert asked == [None, "bytes=2000-", "bytes=4000-" if ranges else "bytes=2000-"]
    assert told[-1] == ("neo4j.zip", 5_000, 5_000)

    # All of it came, and AncesTree was closed before it was checked.
    (tmp_path / "neo4j.zip").rename(tmp_path / "neo4j.zip.part")
    assert fetch(download, tmp_path, lambda *a: None).read_bytes() == whole
    # What came is some other file's: gone, so the next try starts again.
    (tmp_path / "neo4j.zip").unlink()
    (tmp_path / "neo4j.zip.part").write_bytes(b"other" * 1_000)
    if ranges:
        with pytest.raises(FetchError, match="fingerprint"):
            fetch(download, tmp_path, lambda *a: None)
        assert list(tmp_path.iterdir()) == []


def zipped(tmp_path: Path, members: dict[str, bytes]) -> Path:
    path = tmp_path / "archive.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return path


def test_an_archive_unpacks_whole_into_place(tmp_path: Path) -> None:
    archive = zipped(tmp_path, {"neo4j-x/lib/a.jar": b"jar", "neo4j-x/conf/neo4j.conf": b"#"})
    target = tmp_path / "runtime" / "neo4j-community"

    unpack(archive, target)

    assert (target / "lib" / "a.jar").read_bytes() == b"jar"
    assert not (tmp_path / "runtime" / "neo4j-community.unpacking").exists()


def test_an_archive_reaching_outside_its_folder_is_refused(tmp_path: Path) -> None:
    archive = zipped(tmp_path, {"neo4j-x/lib/a.jar": b"jar", "../../outside.txt": b"no"})

    with pytest.raises(FetchError, match="outside"):
        unpack(archive, tmp_path / "runtime" / "neo4j")
    assert not list(tmp_path.rglob("outside.txt"))

    tarred = tmp_path / "archive.tar.gz"
    with tarfile.open(tarred, "w:gz") as archive_file:
        info = tarfile.TarInfo("../outside.txt")
        info.size = 2
        archive_file.addfile(info, io.BytesIO(b"no"))
    with pytest.raises(tarfile.FilterError):
        unpack(tarred, tmp_path / "runtime" / "java")
    assert not list(tmp_path.rglob("outside.txt"))


def test_an_archive_holding_more_than_one_folder_is_refused(tmp_path: Path) -> None:
    archive = zipped(tmp_path, {"one/a": b"1", "two/b": b"2"})
    with pytest.raises(FetchError, match="one folder"):
        unpack(archive, tmp_path / "runtime" / "neo4j")


def test_nothing_is_fetched_once_it_is_all_here(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = Runtime(tmp_path / "runtime", ("windows", "x64"))
    (runtime.neo4j_home / "lib").mkdir(parents=True)
    runtime.java_program.parent.mkdir(parents=True)
    runtime.java_program.write_bytes(b"java")

    def refuse(*arguments: object) -> Path:
        raise AssertionError("fetched although it was all here")

    monkeypatch.setattr(runtime_module, "fetch", refuse)
    assert runtime.ready()
    assert runtime.install(lambda *a: None) is False


def test_older_versions_are_tidied_away_after_an_update(tmp_path: Path) -> None:
    runtime = Runtime(tmp_path / "runtime", ("windows", "x64"))
    for folder in (
        runtime.neo4j_home,
        runtime.java,
        runtime.root / "neo4j-community-2026.07.0",
        runtime.root / "jdk-25.0.3+9-jre",
    ):
        folder.mkdir(parents=True)

    assert runtime.tidy() == ["jdk-25.0.3+9-jre", "neo4j-community-2026.07.0"]
    assert sorted(path.name for path in runtime.root.iterdir()) == sorted(
        [runtime.neo4j_home.name, runtime.java.name]
    )


def test_every_system_has_neo4j_and_its_java_pinned() -> None:
    for download in [*NEO4J.values(), *JAVA.values()]:
        assert download.url.startswith("https://")
        assert len(download.sha256) == 64
        assert int(download.sha256, 16) >= 0
    assert {("windows", "x64"), ("mac", "aarch64"), ("linux", "x64")} <= set(JAVA)


def test_a_mac_with_apple_silicon_is_named_as_its_java_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(platform, "machine", lambda: "arm64")
    assert this_system() == ("mac", "aarch64")
    assert Runtime(Path("x"), this_system()).java_home == Path("x/jdk-25.0.4+7-jre/Contents/Home")
