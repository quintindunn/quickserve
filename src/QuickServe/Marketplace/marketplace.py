"""
The QuickServe marketplace.

Master Manifest: https://github.com/quintindunn/QuickServeMarketplace.git

Author: Quintin Dunn
Date: 12/23/2026
"""

import hashlib
import logging
import shutil
import uuid
from pathlib import Path
from typing import Literal

import requests

from QuickServe.FileSystem.path_resolver import Workspace
from QuickServe.Marketplace.exceptions import (
    InvalidQuickserveModule,
    ModuleHasSymLink,
    InvalidManifestException,
    HashMisMatchException,
)
from QuickServe.Marketplace.quickservemodule_parser import QuickServeModuleTOML
from QuickServe.Marketplace.vendoring import vendor_module

from QuickServe.git import GitContext

logger = logging.getLogger(__name__)


class Manifest:
    def __init__(self, manifest_url: str):
        self.manifest_url = manifest_url
        self._manifest: dict | None = None

    async def _load_manifest(self) -> None:
        request = requests.get(self.manifest_url)
        request.raise_for_status()
        self._manifest = request.json()

    async def get_manifest(self) -> dict:
        if self._manifest is None:
            await self._load_manifest()
        assert self._manifest is not None
        return self._manifest

    async def get_module_manifest(self, module_name: str):
        manifest = await self.get_manifest()

        if module_name not in manifest:
            raise KeyError(f"Cannot find module {module_name} in manifest!")

        return manifest[module_name]

    async def get_module_meta(self, module_name: str):
        module_manifest = await self.get_module_manifest(module_name=module_name)

        if "meta" not in module_manifest:
            raise InvalidManifestException(
                f"Manifest listing for {module_name} is missing `meta` key."
            )

        return module_manifest["meta"]


class Marketplace:
    # TODO: Replace with config setting.
    MANIFEST_FILE_DEV_URL: str = (
        "https://raw.githubusercontent.com/quintindunn/QuickServeMarketplace/refs/heads/dev/manifest/dev.json"
    )

    def __init__(
        self,
        workspace: "Workspace",
        mode: Literal["default", "dev"] = "default",
        manifest_default_url: str = "https://raw.githubusercontent.com/quintindunn/QuickServeMarketplace/refs/heads/main/manifest/master.json",
        manifest_dev_url: str = "https://raw.githubusercontent.com/quintindunn/QuickServeMarketplace/refs/heads/dev/manifest/dev.json",
    ):
        self.workspace = workspace
        self.mode = mode

        if self.mode == "default":
            self.manifest = Manifest(manifest_url=manifest_default_url)
        elif self.mode == "dev":
            self.manifest = Manifest(manifest_url=manifest_dev_url)

    async def install_module(self, module_name: str, overwrite_existing: bool = False):
        """
        Installs a module from the QuickServe Marketplace.
        :param module_name: The name of the module to be installed.
        :return: None
        """

        url, commit = await self._get_context_from_name(module_name=module_name)

        working_dir = await self._clone_module(url=url)
        try:
            git = GitContext(cwd=working_dir)
            await git.checkout(commit)
            await self._check_hash(working_dir, module_name=module_name)
            module_root = await vendor_module(
                working_dir=working_dir, module_name=module_name
            )
            await self._move_to_requirements(
                module_root=module_root,
                module_name=module_name,
                overwrite=overwrite_existing,
            )

            await self.get_module_page_context(module_name=module_name)
        finally:
            if working_dir.is_dir() and not working_dir.is_symlink():
                shutil.rmtree(working_dir)

    async def _get_context_from_name(self, module_name: str):
        repo = await self._get_module_repo_from_name(module_name=module_name)
        commit = await self._get_module_commit_from_name(module_name=module_name)

        return repo, commit

    async def _get_module_repo_from_name(self, module_name: str) -> str:
        meta = await self.manifest.get_module_meta(module_name=module_name)
        return meta["repository_url"]

    async def _get_module_commit_from_name(self, module_name: str):
        meta = await self.manifest.get_module_meta(module_name=module_name)
        return meta["commit"]

    async def _get_module_expected_hash(self, module_name: str):
        meta = await self.manifest.get_module_meta(module_name=module_name)
        return meta["sha256"]

    async def exists(self, module_name: str):
        meta = await self.manifest.get_manifest()
        return module_name in meta

    async def _clone_module(self, url: str):
        working_dir = self.workspace.get_temp_folder()
        git = GitContext(cwd=working_dir)

        tmp_name = uuid.uuid4().hex

        await git.clone(repository_url=url, output_name=tmp_name)
        repo_folder = working_dir / tmp_name

        if not repo_folder.exists():
            raise FileNotFoundError(
                f"Failed to clone {url} to {repo_folder}. I'm not sure how this happened."
            )

        return repo_folder

    async def _check_hash(self, root_dir: str | Path, module_name: str):
        if isinstance(root_dir, str):
            root_dir = Path(root_dir)

        toml_path = root_dir / "quickservemodule.toml"

        if not toml_path.exists():
            raise InvalidQuickserveModule('Module is missing "quickservemodule.toml"')

        toml = QuickServeModuleTOML(toml_path)
        toml.load_and_validate()

        module_root = root_dir / toml.module_root

        if module_root.is_symlink():
            raise ModuleHasSymLink("QuickServe modules cannot have symlinks.")

        if not module_root.is_dir():
            raise InvalidQuickserveModule(
                "Path defined in TOML `module.root` doesn't exist!"
            )

        hasher = hashlib.sha256()

        with open(toml_path, "rb") as f:
            content = hashlib.file_digest(f, "sha256").digest()
            hasher.update(b"F")
            hasher.update(len(content).to_bytes(8, "big"))
            hasher.update(content)

        for path in sorted(module_root.rglob("*")):
            relative = path.relative_to(module_root).as_posix().encode("utf-8")

            if path.is_symlink():
                raise ModuleHasSymLink("QuickServe modules cannot have symlinks.")
            elif path.is_file():
                entry_type = b"F"
                with path.open("rb") as f:
                    content = hashlib.file_digest(f, "sha256").digest()
            elif path.is_dir():
                entry_type = b"D"
                content = b""
            else:
                raise ValueError(f"Unsupported file type: {path}")

            hasher.update(entry_type)
            hasher.update(len(relative).to_bytes(8, "big"))
            hasher.update(relative)
            hasher.update(len(content).to_bytes(8, "big"))
            hasher.update(content)

        observed_hash = hasher.hexdigest()
        logger.info(f"Observed hash of {observed_hash} for {module_name}")

        expected_hash = await self._get_module_expected_hash(module_name=module_name)

        if observed_hash != expected_hash:
            raise HashMisMatchException(
                f"Module hash {observed_hash} != expected hash {expected_hash} ({observed_hash} != {expected_hash}"
            )

    async def _move_to_requirements(
        self, module_root: str | Path, module_name: str, overwrite: bool = False
    ):
        if isinstance(module_root, str):
            module_root = Path(module_root)

        modules_dir = self.workspace.get_path("modules").resolve()
        dst = (modules_dir / module_name).resolve()

        if dst == modules_dir or not dst.is_relative_to(modules_dir):
            raise InvalidQuickserveModule(
                "Module name must remain within the workspace modules directory!"
            )

        if dst.exists():
            if overwrite:
                shutil.rmtree(dst)
            else:
                raise FileExistsError(f"There's already a module at {dst.absolute()}!")

        shutil.move(module_root, dst)

    async def get_module_page_context(self, module_name: str):
        manifest = await self.manifest.get_manifest()
        if module_name not in manifest:
            raise KeyError(f"Manifest doesn't have entry for {module_name}!")

        if "marketplace" not in manifest[module_name]:
            raise InvalidManifestException("Manifest doesn't have marketplace context!")

        return manifest[module_name]["marketplace"]

    async def get_marketplace_listings_context(self):
        modules = []
        manifest = await self.manifest.get_manifest()
        for module_name, module_manifest in manifest.items():
            if "marketplace" not in module_manifest:
                raise InvalidManifestException(
                    f"Manifest listing for {module_name} is missing marketplace context!"
                )

            modules.append(
                {"name": module_name, "marketplace": module_manifest["marketplace"]}
            )

        return modules
