from pathlib import Path
from tomllib import load as toml_load
from typing import Any

from QuickServe.Marketplace.exceptions import (
    NotLoadedException,
    InvalidQuickserveModule,
)

import logging

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.DEBUG)


def _rule_must_have_key(obj: dict, key: str, path: str):
    if not key in obj.keys():
        raise InvalidQuickserveModule(f"TOML must have `{path}` section!")


def _rule_must_be_type(obj: Any, type: object, path: str):
    if not isinstance(obj, type):
        raise InvalidQuickserveModule(f"`{path}` must be a {type.__name__}!")


def _rule_str_not_empty(text: str, path: str):
    if text == "":
        raise InvalidQuickserveModule(f"`{path}` must not be empty!")


class QuickServeModuleTOML:
    def __init__(self, file_path: str | Path):
        if isinstance(file_path, str):
            file_path = Path(file_path)
        self.file_path = file_path
        self.raw: dict | None = {}

    def load(self):
        logger.debug("Validating file path")
        if not self.file_path.exists() or not self.file_path.is_file(
            follow_symlinks=False
        ):
            raise FileNotFoundError(f'No file found at "{self.file_path.absolute()}"')

        logger.debug("Loading TOML file.")
        with open(self.file_path, "rb") as f:
            toml = toml_load(f)

        self.raw = toml
        return toml

    def raise_if_not_loaded(self):
        if self.raw is None or not self.raw:
            raise NotLoadedException(
                "The TOML file was not loaded. Call QuickServeModuleTOML.load()"
            )

    def validate(self):
        self.raise_if_not_loaded()
        assert self.raw

        # Module Section
        logger.debug("Validating `module`")
        _rule_must_have_key(obj=self.raw, key="module", path="module")
        module = self.raw["module"]

        ## module.name
        logger.debug("Validating module.name")
        _rule_must_have_key(obj=module, key="name", path="module.name")
        module_name = module["name"]
        _rule_must_be_type(module_name, str, "module.name")
        _rule_str_not_empty(module_name, "module.name")

        ## module.root
        logger.debug("Validating module.root")

        _rule_must_have_key(obj=module, key="root", path="module.root")
        module_root = module["root"]
        _rule_must_be_type(module_root, str, "module.root")
        _rule_str_not_empty(module_root, "module.root")

        base = self.file_path.resolve().parent
        root = Path(module_root)

        if root.is_absolute() or not (base / root).resolve().is_relative_to(base):
            raise InvalidQuickserveModule(
                "module.root must remain within the root directory"
            )

        logger.debug("Validating module.version")
        _rule_must_have_key(obj=module, key="version", path="module.version")
        module_version = module["version"]
        _rule_must_be_type(module_version, str, "module.version")
        _rule_str_not_empty(module_version, "module.version")

        # Requirements section
        logger.debug("Validating `requirements`")

        if "requirements" in self.raw and "requirements" in self.raw["requirements"]:
            requirements = self.raw["requirements"]["requirements"]
            _rule_must_be_type(
                obj=requirements, type=list, path="requirements.requirements"
            )

            for k, requirement in enumerate(requirements):
                _rule_must_be_type(
                    obj=requirement, type=str, path=f"requirements.requirements[{k}]"
                )

                if requirement.startswith("-"):
                    raise InvalidQuickserveModule(
                        f"`requirements.requirements[{k}]` cannot be a pip option!"
                    )

    def load_and_validate(self):
        self.load()
        self.validate()

    @property
    def module(self) -> dict:
        self.raise_if_not_loaded()
        return self.raw["module"]  # noqa

    @property
    def module_name(self):
        self.raise_if_not_loaded()
        return self.module["name"]

    @property
    def module_root(self):
        self.raise_if_not_loaded()
        return self.module["root"]

    @property
    def version(self):
        self.raise_if_not_loaded()
        return self.module["version"]

    @property
    def requirements(self) -> list[str]:
        self.raise_if_not_loaded()
        assert self.raw
        if "requirements" in self.raw and "requirements" in self.raw["requirements"]:
            return self.raw["requirements"]["requirements"]
        return []

    def __str__(self):
        return f'<quickservemodule.toml, name="{self.module_name}", version="{self.version}">'
