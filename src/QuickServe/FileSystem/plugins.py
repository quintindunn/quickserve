"""
Discovers and loads QuickServe modules.

Author: Quintin Dunn
Date: 09/14/2026
"""

from __future__ import annotations

import logging
from pathlib import Path

from typing import TYPE_CHECKING

from QuickServe.Audit.audit import AuditManager
from QuickServe.Driver.networking.upnp.module_interface import PortInterface
from QuickServe.FileSystem.modules import BaseModule
from QuickServe.FileSystem.path_resolver import Workspace
from QuickServe.Runtimes.runtime_manager import RuntimeManager

if TYPE_CHECKING:
    from QuickServe.FileSystem.config import Config
    from QuickServe.Scheduler.scheduler import Scheduler

logger = logging.getLogger("QuickServe.plugins")


class ModuleCatalog:
    """
    Stores loaded plugins by name.
    """

    def __init__(self, modules: dict[str, BaseModule] | None = None) -> None:
        """
        Initializes a module catalog.

        :param modules: Loaded modules indexed by module name.
        :return: None
        """
        self._modules = modules or {}

    def submit(self, module_name, module: "BaseModule"):
        if module_name in self._modules:
            raise NameError(f"Module named {module_name} already loaded!")

        self._modules[module_name] = module

    def get(self, name: str) -> BaseModule | None:
        """
        Gets a module if it is loaded.

        :param name: The module name.
        :return: The loaded module, or None when it is unknown.
        """
        return self._modules.get(name)

    def require(self, name: str) -> BaseModule:
        """
        Gets a module or raises when it is unknown.

        :param name: The module name.
        :return: The loaded module.
        :raises KeyError: If no module has the requested module name.
        """
        module = self.get(name)
        if module is None:
            raise KeyError(f"Unknown module: {name}")
        return module

    def __contains__(self, name: str) -> bool:
        """
        Checks whether a module is loaded.

        :param name: The module name.
        :return: True when the module is loaded.
        """
        return name in self._modules

    def items(self):
        """
        Gets the loaded module-name and module pairs.

        :return: The catalog items view.
        """
        return self._modules.items()

    @property
    def modules(self) -> dict[str, BaseModule]:
        """
        Gets a copy of the loaded modules.

        A copy prevents web code from mutating the loaded catalog.

        :return: Loaded modules indexed by module name.
        """
        return self._modules.copy()


class PluginLoader:
    """
    Loads and validates module packages from the workspace modules directory.
    """

    def __init__(
        self,
        workspace: Workspace,
        runtime_manager: "RuntimeManager",
        config: "Config",
        scheduler: "Scheduler",
        qs_version: str,
        audit_manager: "AuditManager",
        port_interface: "PortInterface",
    ) -> None:
        """
        Initializes the plugin loader.

        :param workspace: The workspace containing the directory of modules.
        :param runtime_manager: The server runtime manager.
        :param config: The QuickServe config.
        :param scheduler: The QuickServe scheduler object.
        :param qs_version: The QuickServe version.
        :param audit_manager: The QuickServe audit log manager.
        :param port_interface: The QuickServe port interface for within modules.
        :return: None
        """
        self.workspace = workspace
        self.runtime_manager = runtime_manager
        self.config = config
        self.scheduler = scheduler
        self.qs_version = qs_version
        self.audit_manager = audit_manager
        self.port_interface = port_interface

    def load_all(self) -> ModuleCatalog:
        """
        Discovers, validates, and loads every module.

        :return: The catalog of loaded modules.
        :raises ValueError: If more than one plugin exposes the same module name.
        """
        modules_path = self.workspace.ensure_directory("modules")
        loaded: dict[str, BaseModule] = {}
        for path in modules_path.iterdir():
            if not path.resolve().is_dir() or path.name.startswith("."):
                logger.info(f"Skipping {path.resolve()}")
                continue
            logger.info("Loading module %s", path)
            module = BaseModule(
                module_path=path,
                workspace=self.workspace,
                runtime_manager=self.runtime_manager,
                config=self.config,
                scheduler=self.scheduler,
                qs_version=self.qs_version,
                audit_manager=self.audit_manager,
                port_interface=self.port_interface,
            )
            module.load_module()
            name = module.module.NAME
            if name in loaded:
                raise ValueError(f"Duplicate module name: {name}")
            loaded[name] = module
        return ModuleCatalog(loaded)

    def load(self, module_path: str | Path, catalog: "ModuleCatalog"):
        if isinstance(module_path, str):
            module_path = Path(module_path)

        logger.info(f"Loading module {module_path.absolute()}")

        module = BaseModule(
            module_path=module_path,
            workspace=self.workspace,
            runtime_manager=self.runtime_manager,
            config=self.config,
            scheduler=self.scheduler,
            qs_version=self.qs_version,
            audit_manager=self.audit_manager,
            port_interface=self.port_interface,
        )
        module.load_module()
        catalog.submit(module_name=module.module.NAME, module=module)
