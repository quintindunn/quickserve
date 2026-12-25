"""
Provides vendoring for marketplace modules.

Why: Requirements for modules cannot all be installed into the main environment's site-packages. If this was done,
if two modules had conflicting requirements, then it wouldn't be possible to have them both installed.

Author: Quintin Dunn
Date: 12/23/2026
"""

import builtins
import hashlib
import importlib
import logging
import sys
import threading
from pathlib import Path

from QuickServe.Common.asyncio_utils import async_run_command
from QuickServe.FileSystem.path_resolver import Workspace
from QuickServe.Marketplace.exceptions import (
    InvalidQuickserveModule,
    VendoringFailedException,
)
from QuickServe.Marketplace.quickservemodule_parser import QuickServeModuleTOML

logger = logging.getLogger(__name__)


async def vendor_module(working_dir: str | Path, module_name: str):
    if isinstance(working_dir, str):
        working_dir = Path(working_dir)

    toml_path = working_dir / "quickservemodule.toml"

    if not toml_path.exists():
        raise InvalidQuickserveModule("Module missing quickservemodule.toml")

    module_toml = QuickServeModuleTOML(file_path=toml_path)
    module_toml.load_and_validate()

    working_dir = working_dir.resolve()
    module_root = (working_dir / module_toml.module_root).resolve()

    if not module_root.is_relative_to(working_dir) or not module_root.is_dir():
        raise InvalidQuickserveModule(
            "Path defined in TOML `module.root` must be a directory within the module!"
        )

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


class QuickServeDistributionFinder:
    def __init__(self, modules_dir: Path):
        self.modules_dir = modules_dir

    def find_spec(self, fullname, path=None, target=None):
        return None

    def find_distributions(self, context=None):
        if context is None:
            context = importlib.metadata.DistributionFinder.Context()

        frame = sys._getframe(1)

        while frame is not None:
            caller_file = frame.f_code.co_filename

            if not caller_file.startswith("<"):
                caller_path = Path(caller_file).resolve()

                if caller_path.is_relative_to(self.modules_dir):
                    relative_path = caller_path.relative_to(self.modules_dir)

                    module_name = relative_path.parts[0]
                    vendor_dir = self.modules_dir / module_name / "QS_VENDORING"

                    logger.debug(
                        "Searching vendored metadata for %s in %s",
                        context.name,
                        vendor_dir,
                    )

                    yield from importlib.metadata.MetadataPathFinder.find_distributions(
                        importlib.metadata.DistributionFinder.Context(
                            name=context.name,
                            path=[str(vendor_dir)],
                        )
                    )

                    return

            frame = frame.f_back


def initialize_quickserve_importer(workspace: "Workspace"):
    modules_dir = Path(workspace.ensure_directory("modules")).resolve()
    vendor_lock = threading.RLock()
    original_import = builtins.__import__

    def load_vendored_package(name: str, package_path: Path):
        package_path = package_path.resolve()

        identifier = hashlib.sha256(str(package_path).encode()).hexdigest()[:16]

        unique_name = f"_quickserve_{identifier}_{name}"

        with vendor_lock:
            if unique_name in sys.modules:
                logger.debug("Using cached vendored package %s", unique_name)
                return unique_name

            logger.debug(
                "Loading vendored package %s from %s as %s",
                name,
                package_path,
                unique_name,
            )

            spec = importlib.util.spec_from_file_location(
                unique_name,
                package_path / "__init__.py",
                submodule_search_locations=[str(package_path)],
            )

            if spec is None or spec.loader is None:
                logger.debug("Unable to resolve vendored package %s", name)
                raise ImportError(f"Unable to load {name}")

            module = importlib.util.module_from_spec(spec)
            sys.modules[unique_name] = module

            try:
                spec.loader.exec_module(module)
            except BaseException:
                sys.modules.pop(unique_name, None)
                logger.debug(
                    "Failed to load vendored package %s", unique_name, exc_info=True
                )
                raise

            logger.debug("Loaded vendored package %s", unique_name)

        return unique_name

    def import_hook(name, globals=None, locals=None, fromlist=(), level=0):
        frame = sys._getframe(1)

        caller_file = frame.f_code.co_filename

        # Relative imports already are handled
        if level != 0:
            return original_import(name, globals, locals, fromlist, level)

        # Sometimes they get imported with import lib, in this case there's not much to do, so assume it's going to
        # work, duh.
        if not isinstance(caller_file, str) or caller_file.startswith("<"):
            return original_import(name, globals, locals, fromlist, level)

        caller_path = Path(caller_file).resolve()

        if not caller_path.is_relative_to(modules_dir):
            return original_import(name, globals, locals, fromlist, level)

        root_name = name.split(".")[0]

        if root_name in sys.stdlib_module_names:
            return original_import(name, globals, locals, fromlist, level)

        relative_path = caller_path.relative_to(modules_dir)
        module_name = relative_path.parts[0]
        module_dir = modules_dir / module_name

        original_package_name = "".join(module_name.split())

        if root_name == original_package_name:
            rewritten_name = module_name + name[len(root_name) :]

            logger.debug(
                "Redirecting module import %s -> %s (%s)",
                name,
                rewritten_name,
                module_name,
            )

            return original_import(rewritten_name, globals, locals, fromlist, 0)

        vendor_dir = module_dir / "QS_VENDORING"
        package_path = vendor_dir / root_name
        resolved_vendor_dir = vendor_dir.resolve()
        resolved_package_path = package_path.resolve()

        if not resolved_package_path.is_relative_to(resolved_vendor_dir):
            raise ImportError(
                f"Vendored package {root_name} resolves outside QS_VENDORING"
            )

        if not (resolved_package_path / "__init__.py").is_file():
            logger.debug(
                "No vendored package found for %s in %s, using default importer",
                root_name,
                module_name,
            )

            return original_import(name, globals, locals, fromlist, level)

        unique_name = load_vendored_package(root_name, resolved_package_path)

        rewritten_name = unique_name + name[len(root_name) :]

        logger.debug(
            "Redirecting vendored import %s -> %s (%s)",
            name,
            rewritten_name,
            module_name,
        )

        return original_import(rewritten_name, globals, locals, fromlist, 0)

    builtins.__import__ = import_hook

    sys.meta_path.insert(0, QuickServeDistributionFinder(modules_dir))

    logger.debug("Initialized QuickServe importer for %s", modules_dir)
