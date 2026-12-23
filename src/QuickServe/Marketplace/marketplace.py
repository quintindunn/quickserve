"""
The QuickServe marketplace.

Master Manifest: https://github.com/quintindunn/QuickServeMarketplace.git

Author: Quintin Dunn
Date: 12/23/2026
"""
import uuid

from QuickServe.FileSystem.path_resolver import Workspace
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

        await self._clone_module(module_name=module_name)

    async def _get_module_repo_from_name(self, module_name: str):
        return "https://github.com/quintindunn/MinecraftSpigotQuickServe.git"  # TODO: Replace with URL from manifest.

    async def _clone_module(self, module_name: str):
        repo_url = await self._get_module_repo_from_name(module_name=module_name)
        working_dir = self.workspace.get_temp_folder()

        git = GitContext(cwd=working_dir)

        tmp_name = uuid.uuid4().hex

        await git.clone(repository_url=repo_url, output_name=tmp_name)
