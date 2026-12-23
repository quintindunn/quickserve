"""
Provides vendoring for marketplace modules.

Why: Requirements for modules cannot all be installed into the main environment's site-packages. If this was done,
if two modules had conflicting requirements, then it wouldn't be possible to have them both installed.

Author: Quintin Dunn
Date: 12/23/2026
"""

import sys
from pathlib import Path

from QuickServe.Common.asyncio_utils import async_run_command
from QuickServe.Marketplace.exceptions import (
    InvalidQuickserveModule,
    VendoringFailedException,
)
from QuickServe.Marketplace.quickservemodule_parser import QuickServeModuleTOML


async def vendor_module(working_dir: str | Path, module_name: str):
    if isinstance(working_dir, str):
        working_dir = Path(working_dir)

    toml_path = working_dir / "quickservemodule.toml"

    if not toml_path.exists():
        raise InvalidQuickserveModule("Module missing quickservemodule.toml")

    module_toml = QuickServeModuleTOML(file_path=toml_path)
    module_toml.load()

    module_root = working_dir / module_toml.module_root

    await download_requirements(
        working_dir=module_root,
        requirements=module_toml.requirements,
        module_name=module_name,
    )

    return module_root


async def download_requirements(
    working_dir: str | Path, requirements: list[str], module_name: str
):
    stdout, stderr, code = await async_run_command(
        cwd=working_dir,
        command=[
            sys.executable,
            "-m",
            "pip",
            "install",
            *requirements,
            "--target",
            "QS_VENDORING",
            "--ignore-installed",
            "--no-compile",
        ],
    )

    if code != 0:
        raise VendoringFailedException(
            f"Downloading requirements for {module_name} failed."
        )
