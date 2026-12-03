"""
Audit log manager for QuickServe.

Author: Quintin Dunn
Date 12/3/2026
"""

import logging
from typing import Literal
from uuid import UUID

from QuickServe.Application.instances import InstanceManager
from QuickServe.Database.users import UserModel
from QuickServe.FileSystem.modules import BaseModule
from QuickServe.FileSystem.plugins import ModuleCatalog

logger = logging.getLogger(__name__)


class AuditInterface:
    manager: "AuditManager"
    instance_manager: "InstanceManager"
    catalog: "ModuleCatalog"
    interface_name: str

    def __init__(self, interface_name, instance_manager: "InstanceManager", catalog: "ModuleCatalog"):
        logger.debug(f"Creating new audit interface {interface_name!r}")

    @classmethod
    def from_context(cls, interface_name: str, ctx: "BaseModule"):
        return cls.__init__(
            interface_name=interface_name,
            instance_manager=ctx.instance_manager,
            catalog=ctx.module_catalog,
        )


    def log(self, user: str):
        raise NotImplementedError("Not implemented! Extend AuditInterface to implement.")

    def build_log(
        self,
        log_type: Literal["module", "instance", "users"],
        user_uuid: str | UUID | None,
        instance_uuid: str | UUID | None,
        module_name: str | None,
        message: str,
    ):
        log_type = log_type.lower()
        user = None
        module = None
        instance = None

        if user_uuid:
            user = UserModel.select().where(UserModel.UUID).first()
        if instance_uuid:
            instance = self.instance_manager.from_uuid(instance_uuid)
        if module_name:
            module = self.catalog.get(str(module_name))


        if log_type == "module" and module is None:
            raise ValueError("Cannot make module audit log without a valid module!")
        if log_type == "instance" and instance is None:
            raise ValueError("Cannot make an instance audit log without a valid instance!")
        if log_type == "users" and user is None:
            raise ValueError("Cannot make a users audit log without a valid user!")

        return {
            i[0]: i[1]
            for i in [
                ("type", log_type),
                ("user", user),
                ("instance", instance),
                ("module", module),
                ("message", message),
            ]
            if i[1] is not None
        }

    def __str__(self) -> str:
        return f"<AuditInterface `{self.interface_name!r}`>"


class AuditManager:
    interfaces: list["AuditInterface"]

    def __init__(self):
        self.interfaces = list()

    def register_interface(self, interface: "AuditInterface"):
        logger.info(f"Registering audit interface {interface.name}")
        self.interfaces.append(interface)
