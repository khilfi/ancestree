"""Neo4j started, watched and stopped with the app: on this computer only, reporting nothing."""

from __future__ import annotations

import contextlib
import logging
import os
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from neo4j import GraphDatabase
from neo4j.exceptions import Neo4jError, ServiceUnavailable

from ancestree.ownneo4j.runtime import Runtime, java_reads
from ancestree.storage.files import moved, read_when_free

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Memory:
    heap_initial: str
    heap_max: str
    pagecache: str


# Enough for a family of a few thousand, with room for the app's biggest queries.
FAMILY_SIZED = Memory(heap_initial="128m", heap_max="384m", pagecache="64m")


class StoppedError(Exception):
    """Asked to stop while Neo4j was still starting."""


class AdminError(RuntimeError):
    """Neo4j's admin tool failed: what it was for, how it ended, and its last words."""


# What each of Neo4j's admin commands is for, in words, so a failure says what didn't happen.
ADMIN_WORDS: dict[tuple[str, ...], str] = {
    ("dbms", "set-initial-password"): "set the database's first password"
}
# As it's made, or was before 0.4.0 (base64, which "-" could begin); a damaged one is neither.
PASSWORD = re.compile(r"[A-Za-z0-9_-]{16,}")
UNLOCKED = {"dbms.security.auth_enabled": "false"}  # only while a lost password is set again
ADMIN_LOG = "neo4j-admin.log"  # in the database's logs folder, beside Neo4j's own


def short_name(folder: Path) -> Path:
    """Windows' own short name for a folder that's there, "C:/Users/JOS~1" for "C:/Users/José":
    the same folder, in plain letters. The folder as it is, where Windows keeps none."""
    if sys.platform != "win32":
        return folder
    import ctypes

    short = ctypes.create_unicode_buffer(32768)
    ctypes.WinDLL("kernel32").GetShortPathNameW(str(folder), short, len(short))
    return Path(short.value) if short.value else folder


def for_java(path: Path) -> str:
    """A path as Java can be given it. On Windows Java reads its command line in the letters of
    Windows' own language: any others, such as Chinese or Jawi in the user's name where Windows
    is in English or Malay, reach it as "?", and Neo4j never starts. Such a folder is given by
    its short name."""
    if java_reads(path):
        return str(path)
    short = short_name(path)
    if not java_reads(short):
        log.warning("Java can't be given the folder %s, as Windows keeps no short name of it", path)
        return str(path)
    return str(short)


def _setting_name(line: str) -> str:
    text = line.strip()
    return "" if not text or text.startswith("#") else text.split("=", 1)[0].strip()


class OwnNeo4j:
    """The database in `root`: conf/ (its settings), store/ (the family) and a password."""

    def __init__(self, root: Path, runtime: Runtime, helper: Sequence[str]) -> None:
        self.root = root
        self.runtime = runtime
        # How to run a small helper that presses Ctrl+C in Neo4j's console (Windows).
        self.helper = list(helper)
        self.conf_dir = root / "conf"
        self.store = root / "store"
        self.bolt_port = 0
        self.memory = FAMILY_SIZED
        self.process: subprocess.Popen[bytes] | None = None

    @property
    def uri(self) -> str:
        return f"bolt://127.0.0.1:{self.bolt_port}"

    def password(self) -> str:
        """Made once, kept in this folder, readable by this user alone where that's possible.
        Letters and digits alone: one starting with "-", as base64 can, reads as an option to
        Neo4j's admin tool, which then sets no password at all (0.4.0)."""
        kept = self._kept_password()
        if kept:
            return kept
        value = secrets.token_hex(24)
        self._keep_password(value)
        return value

    def _kept_password(self) -> str:
        """The password as it's kept; empty if there's none, or its file is damaged. One that
        can't be read just now is neither: that's said, and nothing is changed."""
        try:
            kept = read_when_free(self.root / "password").strip()
        except FileNotFoundError, UnicodeDecodeError:
            return ""
        return kept if PASSWORD.fullmatch(kept) else ""

    def _keep_password(self, value: str) -> None:
        path = self.root / "password"
        self.root.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(path.name + ".part")
        partial.unlink(missing_ok=True)
        # Readable by this user alone from its first byte: never, for a moment, by everyone.
        handle = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as written:
            written.write(value)
            written.flush()
            # On the disk before it has its name: after a power cut an empty one would be all
            # there is, and Neo4j opens the family to no other password.
            os.fsync(written.fileno())
        moved(partial, path)

    def _folder(self, name: str) -> str:
        """The store's folder `name`, for Neo4j's settings. This Neo4j takes a letter beyond ASCII
        there for its code, "\\u00E9" for "é": the store of a user named José went to
        C:/Users/Jos/u00E9, which only an administrator may make, and the family never opened.
        Windows' short name for it is read as it is."""
        folder = self.store / name
        if sys.platform != "win32" or str(folder).isascii():
            return folder.as_posix()
        coded = "".join(c if c.isascii() else f"\\u{ord(c):04X}" for c in str(self.store))
        if (Path(coded) / "data" / "databases").is_dir():
            return folder.as_posix()  # it could be made there, and the family is in it
        self.store.mkdir(parents=True, exist_ok=True)
        return (short_name(self.store) / name).as_posix()

    def settings(self, bolt_port: int, browser_port: int | None, memory: Memory) -> dict[str, str]:
        """Ours, in place of Neo4j's own where they differ."""
        return {
            "server.directories.data": self._folder("data"),
            "server.directories.logs": self._folder("logs"),
            "server.directories.run": self._folder("run"),
            "server.directories.import": self._folder("import"),
            # This computer only: Bolt for the app, and Neo4j Browser if asked for.
            "server.default_listen_address": "127.0.0.1",
            "server.bolt.listen_address": f"127.0.0.1:{bolt_port}",
            "server.bolt.advertised_address": f"127.0.0.1:{bolt_port}",
            "server.http.enabled": "true" if browser_port else "false",
            "server.http.listen_address": f"127.0.0.1:{browser_port or 7474}",
            "server.https.enabled": "false",
            "dbms.routing.enabled": "false",
            # Reporting nothing to Neo4j, and announcing nothing to the local network.
            "dbms.usage_report.enabled": "false",
            "client.allow_telemetry": "false",
            "server.bolt.telemetry.enabled": "false",
            "server.fleet_discovery.enabled": "false",
            "dbms.fleet_manager.enabled": "false",
            "dbms.security.allow_csv_import_from_file_urls": "false",
            "server.memory.heap.initial_size": memory.heap_initial,
            "server.memory.heap.max_size": memory.heap_max,
            "server.memory.pagecache.size": memory.pagecache,
        }

    def configure(
        self,
        bolt_port: int,
        browser_port: int | None = None,
        memory: Memory = FAMILY_SIZED,
        stopping: threading.Event | None = None,
    ) -> None:
        """Neo4j's shipped settings with ours in their place, and the password: the first time,
        or again if it was lost, which takes a start of its own (StoppedError if asked to stop)."""
        self.bolt_port = bolt_port
        self.memory = memory
        self._write_settings(self.settings(bolt_port, browser_port, memory))
        if (self.store / "data" / "databases" / "system").exists():
            if not self._kept_password():
                self._write_settings(self.settings(bolt_port, None, memory) | UNLOCKED)
                try:
                    self._set_password_again(stopping)
                finally:
                    self._write_settings(self.settings(bolt_port, browser_port, memory))
        else:
            password = self.root / "password"
            if self.password().startswith("-"):
                # Made before 0.4.0, and never set: Neo4j's admin tool took it for an option.
                password.unlink()
            self.password()  # made now, if it's the first time
            # The tool reads it from its file, the user's alone, as "@<file>" (0.4.2): on a
            # command line, another account on the computer could see it while the tool runs.
            self._admin("dbms", "set-initial-password", f"@{for_java(password.resolve())}")

    def _write_settings(self, ours: dict[str, str]) -> None:
        shipped = (self.runtime.neo4j_home / "conf" / "neo4j.conf").read_text(encoding="utf-8")
        kept = [line for line in shipped.splitlines() if _setting_name(line) not in ours]
        lines = [*kept, "", "# AncesTree's own settings", *(f"{k}={v}" for k, v in ours.items())]
        self.conf_dir.mkdir(parents=True, exist_ok=True)
        (self.conf_dir / "neo4j.conf").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def _set_password_again(self, stopping: threading.Event | None) -> None:
        """A new password for the family's database, whose own was lost with its file: without
        one it could never be opened again. Neo4j is started once, answering this computer
        alone as always, asking for none, and stopped as soon as the new one is set. The file is
        written last, so one stopped half-way is done again."""
        log.warning("The database's password was lost or can't be read, so another is set")
        value = secrets.token_hex(24)
        self.start()
        try:
            self._answering(None, 180.0, stopping)
            with (
                GraphDatabase.driver(self.uri) as driver,
                driver.session(database="system") as session,
            ):
                session.run(
                    "ALTER USER neo4j SET PASSWORD $new CHANGE NOT REQUIRED", new=value
                ).consume()
        finally:
            self.stop()
        self._keep_password(value)

    def _environment(self) -> dict[str, str]:
        environment = dict(os.environ)
        environment.update(
            JAVA_HOME=for_java(self.runtime.java_home),
            NEO4J_HOME=for_java(self.runtime.neo4j_home),
            NEO4J_CONF=for_java(self.conf_dir),
        )
        return environment

    def launcher(self, entry: str, *arguments: str) -> list[str]:
        """Neo4j's launcher, which starts the server itself: it only waits, so it's kept small."""
        small = ["-Xms16m", "-Xmx64m", "-XX:+UseSerialGC", "-XX:TieredStopAtLevel=1"]
        home = Path(for_java(self.runtime.neo4j_home))
        return [
            for_java(self.runtime.java_program),
            *small,
            "-cp",
            str(home / "lib" / "*"),
            f"-Dbasedir={home}",
            entry,
            *arguments,
        ]

    def server_command(self) -> list[str]:
        """The server itself, started just as Neo4j's launcher starts it, without the launcher.

        The launcher adds to the settings' `server.jvm.additional` flags only the heap, UTF-8
        and, on Java 24 and later, leave to use sun.misc.Unsafe. A test checks this against
        the launcher's own command for the pinned version.
        """
        home, conf_dir = Path(for_java(self.runtime.neo4j_home)), Path(for_java(self.conf_dir))
        separator = ";" if self.runtime.system[0] == "windows" else ":"
        classpath = separator.join(
            str(folder / "*") for folder in (home / "plugins", conf_dir, home / "lib")
        )
        conf = (self.conf_dir / "neo4j.conf").read_text(encoding="utf-8").splitlines()
        additional = [
            line.split("=", 1)[1].strip()
            for line in conf
            if _setting_name(line) == "server.jvm.additional"
        ]
        return [
            for_java(self.runtime.java_program),
            "-cp",
            classpath,
            *additional,
            "--sun-misc-unsafe-memory-access=allow",
            "-Dfile.encoding=UTF-8",
            f"-Xms{self.memory.heap_initial}",
            f"-Xmx{self.memory.heap_max}",
            "org.neo4j.server.Neo4jCommunity",
            f"--home-dir={home}",
            f"--config-dir={conf_dir}",
            "--console-mode",
        ]

    def _admin(self, *arguments: str) -> None:
        """Neo4j's own admin tool: a command (`dbms set-initial-password`) and its values. What
        it says goes to the logs folder, whatever happens. If it fails, the error says what
        didn't happen and why, in its own last words: never with the values it was given,
        such as the password."""
        done = subprocess.run(  # noqa: S603 - Neo4j's own tool, from the runtime unpacked here
            self.launcher("org.neo4j.server.startup.Neo4jAdminCommand", *arguments),
            env=self._environment(),
            cwd=self.runtime.neo4j_home,
            check=False,
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        said = (done.stdout + b"\n" + done.stderr).decode("utf-8", errors="replace").strip()
        hidden = list(arguments[2:])
        for value in arguments[2:]:
            if value.startswith("@"):  # a value the tool reads from a file: never shown either
                with contextlib.suppress(OSError):
                    hidden.append(Path(value[1:]).read_text(encoding="utf-8").strip())
        for value in hidden:
            if value:
                said = said.replace(value, "[not shown]")
        what = ADMIN_WORDS.get(tuple(arguments[:2]), "do what the app asked of it")
        logs = self.store / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        with (logs / ADMIN_LOG).open("a", encoding="utf-8") as log:
            when = datetime.now(UTC).isoformat(timespec="seconds")
            log.write(f"{when} to {what}: code {done.returncode}\n{said}\n\n")
        if done.returncode != 0:
            last = [line.strip() for line in said.splitlines() if line.strip()]
            why = " / ".join(last[-3:])[-400:] or "it said nothing"
            raise AdminError(
                f"Neo4j couldn't {what}: its admin tool ended with code {done.returncode} and "
                f"said: {why}. All it said is in {logs / ADMIN_LOG}"
            )

    def start(self) -> None:
        logs = self.store / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        command = self.server_command()
        with (logs / "console.log").open("ab") as console:
            if sys.platform == "win32":
                # A console of its own, hidden, so Ctrl+C can reach Neo4j alone (see stop). A
                # process started to ignore Ctrl+C passes that on, so clear it for Neo4j first.
                import ctypes

                ctypes.WinDLL("kernel32").SetConsoleCtrlHandler(None, False)
                hidden = subprocess.STARTUPINFO()
                hidden.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                hidden.wShowWindow = 0  # SW_HIDE
                self.process = subprocess.Popen(  # noqa: S603 - Neo4j, from the runtime here
                    command,
                    env=self._environment(),
                    cwd=self.runtime.neo4j_home,
                    stdin=subprocess.DEVNULL,
                    stdout=console,
                    stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NEW_CONSOLE,
                    startupinfo=hidden,
                )
            else:
                self.process = subprocess.Popen(  # noqa: S603 - Neo4j, from the runtime here
                    command,
                    env=self._environment(),
                    cwd=self.runtime.neo4j_home,
                    stdin=subprocess.DEVNULL,
                    stdout=console,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,  # its own process group, to stop it whole
                )

    def wait_ready(self, timeout: float = 180.0, stopping: threading.Event | None = None) -> float:
        """Seconds until the family's database answers; StoppedError if asked to stop first."""
        return self._answering(("neo4j", self.password()), timeout, stopping)

    def _answering(
        self, auth: tuple[str, str] | None, timeout: float, stopping: threading.Event | None
    ) -> float:
        started = time.monotonic()
        while True:
            if stopping is not None and stopping.is_set():
                raise StoppedError
            if self.process is not None and self.process.poll() is not None:
                raise RuntimeError(
                    f"Neo4j stopped while starting (code {self.process.returncode}): "
                    f"see {self.store / 'logs'}"
                )
            try:
                # A plain session: execute_query would retry, and log each try.
                with (
                    GraphDatabase.driver(self.uri, auth=auth) as driver,
                    driver.session(database="neo4j") as session,
                ):
                    session.run("RETURN 1").consume()
                return time.monotonic() - started
            except ServiceUnavailable, Neo4jError, OSError:
                if time.monotonic() - started > timeout:
                    message = f"Neo4j didn't answer within {timeout:.0f} seconds"
                    raise TimeoutError(message) from None
                time.sleep(0.25)

    def stop(self, timeout: float = 30.0) -> str:
        """Ask Neo4j to stop as if Ctrl+C were pressed; kill it only if it doesn't."""
        process = self.process
        if process is None or process.poll() is not None:
            return "already stopped"
        if sys.platform == "win32":
            subprocess.run(  # noqa: S603 - the app's own Ctrl+C helper
                [*self.helper, str(process.pid)],
                creationflags=subprocess.CREATE_NO_WINDOW,
                check=False,
            )
        else:
            os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout)
            return "stopped cleanly"
        except subprocess.TimeoutExpired:
            if sys.platform == "win32":
                system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
                subprocess.run(  # noqa: S603 - Windows' own taskkill, by its full path
                    [str(system / "taskkill.exe"), "/PID", str(process.pid), "/T", "/F"],
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    capture_output=True,
                    check=False,
                )
            else:
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            return "killed"


def send_ctrl_c(pid: int) -> None:
    """Windows: press Ctrl+C in the console of process `pid` (run as a helper with no console)."""
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.FreeConsole()
    if not kernel32.AttachConsole(pid):
        raise SystemExit(f"Couldn't reach the console of process {pid}")
    kernel32.SetConsoleCtrlHandler(None, True)  # the helper itself ignores it
    kernel32.GenerateConsoleCtrlEvent(0, 0)  # CTRL_C_EVENT, to everything on that console
    time.sleep(0.5)
    kernel32.FreeConsole()


if __name__ == "__main__":  # the helper: python -m ancestree.ownneo4j.server <pid>
    send_ctrl_c(int(sys.argv[1]))
