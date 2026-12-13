"""
ManagedProcesses for easy integration with modules

Author: Quintin Dunn
Date: 10/10/2026
"""

import json
from pathlib import Path
from subprocess import Popen, PIPE
from typing import Callable, Tuple

from threading import Thread, RLock

import signal
import os

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from QuickServe.FileSystem.modules import BaseModule
    from QuickServe.FileSystem.config import Config


class ManagedProcess:
    """
    Creates processes with easy to handle stdio, start, stop
    """

    proc: Popen | None
    _on_stdout: list[Callable[[bytes], None]]
    _on_stderr: list[Callable[[bytes], None]]
    command: str
    root_dir: Path | None
    base_module: "BaseModule"
    custom_stop_command: str | None
    on_start: Callable | None
    on_stop: Callable | None

    def __init__(
        self,
        command,
        base_module: "BaseModule",
        root_dir: Path | None = None,
        history_buffer_flush_interval: int = 20,
        custom_stop_command: str | None = None,
        on_start: Callable | None = None,
        on_stop: Callable | None = None,
    ):
        self.command = command
        self.base_module = base_module
        self.proc = None
        self._on_stderr = list()
        self._on_stdout = list()
        self.root_dir = root_dir
        self.lines_buffer: list[bytes] = []
        self.line_buffer_lock: RLock = RLock()
        self.line_buffer_has_written: bool = False
        self.history_buffer_flush_interval: int = history_buffer_flush_interval
        self.custom_stop_command = custom_stop_command
        self.config: "Config" = base_module.config
        self.on_start = on_start
        self.on_stop = on_stop

    def get_stdout_callbacks(self) -> list[Callable[[bytes], None]]:
        """
        Gets the registered callbacks for stdout
        :return: A list of the callbacks
        """

        return self._on_stdout

    def get_stderr_callbacks(self) -> list[Callable[[bytes], None]]:
        """
        Gets the registered callbacks for stderr
        :return: A list of the callbacks
        """

        return self._on_stderr

    def save_stdout(self, stdout: bytes) -> None:
        """
        Saves stdout for retrieval later for terminal history
        :param stdout: The raw stdout in bytes.
        :return: None
        """

        self._save_stdio(b"stdout", stdout)

    def save_stderr(self, stderr: bytes) -> None:
        """
        Saves stderr for retrieval later for terminal history
        :param stderr: The raw stdout in bytes.
        :return: None
        """

        self._save_stdio(b"stderr", stderr)

    def save_stdin(self, stdin: bytes) -> None:
        """
        Saves stdin for retrieval later for terminal history
        :param stdin: The raw stdout in bytes.
        :return: None
        """

        self._save_stdio(b"stdin" b"", stdin)

    def _save_stdio(self, io_type: bytes, data: bytes) -> None:
        """
        Saves stdio for retrieval later for terminal history
        :param io_type: The type of stdio (stdout, stderr, stdin)
        :param data: The data being stored.
        :return: None
        """

        line = b"%b:::%b" % (io_type, data)
        self.lines_buffer.append(line)
        if len(self.lines_buffer) >= self.history_buffer_flush_interval:
            self._flush_line_buffer()

    def _flush_line_buffer(self) -> None:
        """
        Flushes the line buffer into the log file.
        :return: None
        """

        if not self.line_buffer_has_written:
            path = self.base_module.workspace.ensure_directory("tmp") / (
                str(self.pid) + ".quickservehistory"
            )
            if path.exists():
                os.remove(path)
            self.line_buffer_has_written = True

        with open(
            self.base_module.workspace.ensure_directory("tmp")
            / (str(self.pid) + ".quickservehistory"),
            "ab",
        ) as f:
            f.writelines(self.lines_buffer)
        self.lines_buffer.clear()

    def _get_terminal_history(self) -> Tuple[list[bytes], list[bytes]]:
        """
        Retrieves the raw, unparsed terminal history from the log file, and the line buffer.
        :return: A list of the lines from the history.
        """

        if self.proc is None:
            return self.lines_buffer, []

        history_path = self.base_module.workspace.ensure_directory("tmp") / (
            str(self.pid) + ".quickservehistory"
        )
        if not history_path.exists():
            return self.lines_buffer, []

        n = self.config.web.simple_controller_terminal_buffer
        chars = 0
        preparsed = []

        with open(history_path, "rb") as f:
            f.seek(0, 2)
            position = f.tell()
            buffer = b""

            while position > 0 and chars < n:
                size = min(8192, position)
                position -= size
                f.seek(position)
                buffer = f.read(size) + buffer

                lines = buffer.split(b"\n")
                buffer = lines.pop(0)

                for line in reversed(lines):
                    if b":::" not in line:
                        continue
                    line += b"\n"
                    stdio_type, content = line.split(b":::", 1)
                    preparsed.insert(0, (stdio_type, content))
                    chars += len(content)

                    if chars >= n:
                        break

            if buffer and chars < n and b":::" in buffer:
                buffer += b"\n"
                stdio_type, content = buffer.split(b":::", 1)
                preparsed.insert(0, (stdio_type, content))

        return self.lines_buffer, preparsed

    @staticmethod
    def _parse_line_history(lines: list[bytes]) -> list[Tuple[bytes, bytes]]:
        """
        Parses the line history into something to be sent to the frontend
        :param lines: The raw line history from ManagedProcess._get_terminal_history()
        :return: A list of tuples with (stdio_type, data)
        """

        new_lines = []
        for line in lines:
            stdio_type, line = line.split(b":::", 1)
            new_lines.append((stdio_type, line))
        return new_lines

    def get_terminal_history(self) -> list[Tuple[bytes, bytes]]:
        """
        Gets the terminal history
        :return: A list of tuples with (stdio_type, data)
        """

        raw_history, final = self._get_terminal_history()
        final.extend(self._parse_line_history(raw_history))
        return final

    def start(self) -> None:
        """
        Starts the process
        :return: None
        """

        self.proc: Popen = Popen(
            self.command, stdin=PIPE, stderr=PIPE, stdout=PIPE, cwd=self.root_dir
        )
        Thread(target=self._handle_stdout, daemon=True).start()
        Thread(target=self._handle_stderr, daemon=True).start()
        if self.on_start:
            self.on_start()

    def _handle_stdout(self) -> None:
        """
        Handles stdout from the process.
        :return: None
        """

        assert self.proc is not None
        for line in iter(self.proc.stdout.readline, b""):  # noqa
            for callback in self._on_stdout:
                with self.line_buffer_lock:
                    self.save_stdout(line)
                callback(
                    json.dumps({"type": "stdout", "value": line.decode()}).encode()
                )

    def _handle_stderr(self):
        """
        Handles stderr from the process.
        :return: None
        """

        assert self.proc is not None
        for line in iter(self.proc.stderr.readline, b""):  # noqa
            for callback in self._on_stderr:
                with self.line_buffer_lock:
                    self.save_stderr(line)
                callback(
                    json.dumps({"type": "stdout", "value": line.decode()}).encode()
                )

    @property
    def pid(self) -> int:
        """
        Returns the processes PID.
        :return: The PID of the process.
        """
        assert self.proc is not None
        return self.proc.pid

    @staticmethod
    def call_on_stop(proc: Popen, func: Callable):
        try:
            proc.wait(timeout=60 * 60)
        finally:
            func()

    def terminate(self) -> None:
        """
        Sends a SIGTERM signal to the process.
        :return: None
        """

        if not self.is_alive():
            return

        if self.custom_stop_command:
            stop_command = f"{self.custom_stop_command}{'\n' if not self.custom_stop_command.endswith('\n') else ''}"
            self.write(stop_command.encode())
        else:
            os.kill(self.pid, signal.SIGTERM)

        if self.on_stop:
            Thread(target=self.call_on_stop, args=(self.proc, self.on_stop)).start()
            self.on_stop()

    def kill(self) -> None:
        """
        Sends a SIGKILL signal to the process.
        :return: None
        """

        if not self.is_alive():
            return
        os.kill(self.pid, signal.SIGKILL)

    def is_alive(self) -> bool:
        """
        Checks if the process is still running.
        :return: True if the process is running, else False.
        """
        if self.proc is None:
            return False
        self.proc.poll()
        return self.proc.returncode is None

    def on_stdout(self, callback: Callable[[bytes], None]) -> Callable[[bytes], None]:
        """
        Registers a callback to be called when stdout is received.
        :return: The callback
        """

        self._on_stdout.append(callback)
        return callback

    def on_stderr(self, callback: Callable[[bytes], None]) -> Callable[[bytes], None]:
        """
        Registers a callback to be called when stderr is received.
        :return: The callback
        """

        self._on_stderr.append(callback)
        return callback

    def wait(self) -> int:
        """
        Waits for the process to terminate.
        :return: The process's exit code.
        """

        assert self.proc is not None
        return self.proc.wait()

    def write(self, stdin: bytes) -> int:
        """
        Sends standard input to the process.

        :param stdin: The data to send to the process.
        :return: Number of bytes written, if proc is dead returns -1
        """

        if self.is_alive():
            assert self.proc is not None
            assert self.proc.stdin is not None

            with self.line_buffer_lock:
                self.save_stdin(stdin)
            written = self.proc.stdin.write(stdin)
            self.proc.stdin.flush()
            return written
        return -1
