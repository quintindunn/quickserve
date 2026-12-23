import asyncio
import time
from pathlib import Path

from QuickServe.Common.asyncio_utils import async_run_command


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

    async def clone(self, repository_url, output_name: str) -> bool:
        command = ["git", "clone", repository_url, output_name]
        stdout, stderr, code = await async_run_command(cwd=self._cwd, command=command)

        return code == 0

    async def checkout(self, commit: str) -> bool:
        command = ["git", "checkout", commit]
        stdout, stderr, code = await async_run_command(cwd=self._cwd, command=command)

        return code == 0
