import dataclasses
import logging
from typing import TYPE_CHECKING, Literal, TypeAlias

from QuickServe.Driver.instance.base_instance import BaseInstance

if TYPE_CHECKING:
    from QuickServe.Database.users import UserModel
    from QuickServe.Audit.audit import AuditManager
    from QuickServe.contracts import Module

logger = logging.getLogger(__name__)


@dataclasses.dataclass
class ModuleAuditLog:
    module: "Module"
    interface_name: str
    message: str


@dataclasses.dataclass
class InstanceAuditLog:
    instance: "BaseInstance"
    interface_name: str
    message: str


@dataclasses.dataclass
class UserAuditLog:
    user: "UserModel"
    interface_name: str
    message: str


@dataclasses.dataclass
class GenericAuditLog:
    interface_name: str
    message: str


LOG_TYPE: TypeAlias = (
    "ModuleAuditLog | InstanceAuditLog | UserAuditLog | GenericAuditLog"
)


class AuditInterface:
    manager: "AuditManager"
    instance: "BaseInstance"
    interface_name: str

    def __init__(self, interface_name, audit_manager: "AuditManager"):
        self.interface_name = interface_name
        self.manager = audit_manager
        logger.debug(f"Creating new audit interface {interface_name!r}")

    def submit(self, log: LOG_TYPE):
        logger.debug(f"Submitting log {log.interface_name}")
        self.manager.submit(log)

    def build_log(
        self,
        message: str,
        log_type: Literal["module", "instance", "users", "generic"] = "generic",
        user_model: "UserModel | None" = None,
        instance: "BaseInstance | None" = None,
        module: "Module | None" = None,
    ) -> LOG_TYPE:

        if log_type == "module" and module is None:
            raise ValueError("Cannot make module audit log without a valid module!")
        if log_type == "instance" and instance is None:
            raise ValueError(
                "Cannot make an instance audit log without a valid instance!"
            )
        if log_type == "users" and user_model is None:
            raise ValueError("Cannot make a users audit log without a valid user!")

        if log_type == "module":
            assert module
            return ModuleAuditLog(
                module=module, message=message, interface_name=self.interface_name
            )
        elif log_type == "instance":
            assert instance
            return InstanceAuditLog(
                instance=instance, message=message, interface_name=self.interface_name
            )
        elif log_type == "user":
            assert user_model
            return UserAuditLog(
                user=user_model, message=message, interface_name=self.interface_name
            )
        elif log_type == "generic":
            return GenericAuditLog(message=message, interface_name=self.interface_name)
        else:
            raise ValueError("Invalid log type!")

    def __str__(self) -> str:
        return f"<AuditInterface `{self.interface_name!r}`>"
