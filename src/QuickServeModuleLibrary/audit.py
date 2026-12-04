import dataclasses
import logging
from enum import Enum
from typing import TYPE_CHECKING, Literal, TypeAlias

from QuickServe.Driver.instance.base_instance import BaseInstance

if TYPE_CHECKING:
    from QuickServe.Database.users import UserModel
    from QuickServe.Audit.audit import AuditManager
    from QuickServe.contracts import Module

logger = logging.getLogger(__name__)

class LogTypes:
    MODULE: str = "module"
    INSTANCE: str = "instance"
    USER: str = "user"
    GENERIC: str = "generic"

@dataclasses.dataclass
class GenericAuditLog:
    interface_name: str
    message: str
    user: "UserModel | None"
    instance: "BaseInstance | None"
    module: "Module | None"


LOG_TYPE: TypeAlias = GenericAuditLog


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
        log_type: str = "generic",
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

        return GenericAuditLog(
            message=message,
            interface_name=self.interface_name,
            user=user_model,
            instance=instance,
            module=module
        )

    def __str__(self) -> str:
        return f"<AuditInterface `{self.interface_name!r}`>"
