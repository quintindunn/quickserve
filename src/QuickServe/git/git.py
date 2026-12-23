import asyncio
import time
from pathlib import Path


class GitContext:
    def __init__(self, cwd: Path | str):
        if isinstance(cwd, str):
            cwd = Path(cwd)

        if not cwd.exists() or not cwd.is_dir():
            raise FileNotFoundError(f"Path \"{cwd.resolve()}\" doesn't exist!")

        self._cwd = cwd

    def cd(self, new_dir: str | Path, make_if_not_exist):
        new_dir = self._cwd / new_dir

        if not new_dir.exists():
            if make_if_not_exist:
                new_dir.mkdir(exist_ok=True)
            else:
                raise NotADirectoryError(f"Path \"{new_dir.resolve()}\" doesn't exist!")
        elif new_dir.is_file():
            raise NotADirectoryError(f"Path \"{new_dir.resolve()}\" is a file.")

        self._cwd = new_dir

    def pwd(self):
        return self._cwd

    async def _run_command(
            self,
            command: list[str],
            text: bool = True,
            silence_timeout: float = 5 * 60,
            force_timeout: float = 10 * 60
    ):
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=self._cwd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )

        start_time = last_output = time.monotonic()

        stdout = bytearray()
        stderr = bytearray()

        async def read_stream(stream, buffer):
            nonlocal last_output

            while chunk := await stream.read(4096):
                last_output = time.monotonic()
                buffer.extend(chunk)

        async def monitor():
            while process.returncode is None:
                now = time.monotonic()

                if now - start_time >= force_timeout:
                    raise TimeoutError("Force timeout exceeded")

                if now - last_output >= silence_timeout:
                    raise TimeoutError("Silence timeout exceeded")

                await asyncio.sleep(0.1)

        assert process.stdout
        assert process.stderr

        tasks = [
            asyncio.create_task(read_stream(process.stdout, stdout)),
            asyncio.create_task(read_stream(process.stderr, stderr)),
            asyncio.create_task(monitor())
        ]

        try:
            await asyncio.gather(*tasks)
            await process.wait()

        finally:
            if process.returncode is None:
                process.kill()

            await process.wait()

            for task in tasks:
                task.cancel()

            await asyncio.gather(*tasks, return_exceptions=True)

        if text:
            return stdout.decode(), stderr.decode(), process.returncode

        return bytes(stdout), bytes(stderr), process.returncode

    async def clone(self, repository_url, output_name: str) -> bool:
        command = ["git", "clone", repository_url, output_name]
        stdout, stderr, code = await self._run_command(command=command)

        return code == 0

    async def checkout(self, commit: str) -> bool:
        command = ["git", "checkout", commit]
        stdout, stderr, code = await self._run_command(command=command)

        return code == 0
