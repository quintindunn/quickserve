"""
The QuickServe marketplace.

Master Manifest: https://github.com/quintindunn/QuickServeMarketplace.git

Author: Quintin Dunn
Date: 12/23/2026
"""
import hashlib
import uuid
from pathlib import Path

from QuickServe.FileSystem.path_resolver import Workspace
from QuickServe.Marketplace.exceptions import InvalidQuickserveModule, ModuleHasSymLink
from QuickServe.Marketplace.quickservemodule_parser import QuickServeModuleTOML
from QuickServe.git import GitContext

class Marketplace:
    def __init__(self, workspace: "Workspace"):
        self.workspace = workspace

    async def install_module(self, module_name: str):
        """
        Installs a module from the QuickServe Marketplace.
        :param module_name: The name of the module to be installed.
        :return: None
        """

        working_dir = await self._clone_module(module_name=module_name)
        await self._hash_module(working_dir)

    async def _get_module_repo_from_name(self, module_name: str):
        return "https://github.com/quintindunn/MinecraftSpigotQuickServe.git"  # TODO: Replace with URL from manifest.

    async def _clone_module(self, module_name: str):
        repo_url = await self._get_module_repo_from_name(module_name=module_name)
        working_dir = self.workspace.get_temp_folder()

        git = GitContext(cwd=working_dir)

        tmp_name = uuid.uuid4().hex

        await git.clone(repository_url=repo_url, output_name=tmp_name)
        repo_folder = working_dir / tmp_name

        if not repo_folder.exists():
            raise FileNotFoundError(f"Failed to clone {module_name} to {repo_folder}. I'm not sure how this happened.")

        return repo_folder

    async def _hash_module(self, root_dir: str | Path):
        if isinstance(root_dir, str):
            root_dir = Path(root_dir)

        toml_path = root_dir / "quickservemodule.toml"

        if not toml_path.exists():
            raise InvalidQuickserveModule("Module is missing \"quickservemodule.toml\"")

        toml = QuickServeModuleTOML(toml_path)
        toml.load_and_validate()

        module_root = root_dir / toml.module_root

        if not module_root.is_dir():
            raise InvalidQuickserveModule("Path defined in TOML `module.root` doesn't exist!")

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

        print(hasher.hexdigest())