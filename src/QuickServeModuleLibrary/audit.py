import dataclasses
import logging
from typing import TYPE_CHECKING, TypeAlias
from uuid import UUID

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
            module=module,
        )

    def __str__(self) -> str:
        return f"<AuditInterface `{self.interface_name!r}`>"


from flask_login import current_user
from peewee import Model

from QuickServe.Database.users import UserModel
from QuickServe.Driver.instance.base_instance import BaseInstance
from QuickServeModuleLibrary.audit import AuditInterface, LogTypes

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from QuickServe.Audit.audit import AuditManager
    from QuickServe.contracts import Module


class AuditCreateInstance(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Create Instance", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance"):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=current_user,
                instance=instance,
                message=f"Created new instance `{instance.instance_name}`",
            )
        )


class AuditDeleteInstance(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Delete Instance", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance"):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=current_user,
                instance=instance,
                message=f"Deleted instance `{instance.instance_name}`",
            )
        )


class AuditRenameInstance(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Rename Instance", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance", old_name: str, new_name: str):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=current_user,
                instance=instance,
                message=f"Renamed instance `{old_name}` to`{new_name}`",
            )
        )


class AuditDuplicateInstance(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Duplicate Instance", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance", new_instance_uuid: UUID):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=current_user,
                instance=instance,
                message=f"Duplicated instance `{instance.instance_name}` to`{new_instance_uuid}`",
            )
        )


class AuditSimpleControllerStart(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Instance Process", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance", user: "UserModel"):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=user,
                instance=instance,
                message=f"Started instance",
            )
        )


class AuditSimpleControllerStop(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Instance Process", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance", user: "UserModel"):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=user,
                instance=instance,
                message=f"Stopped instance",
            )
        )


class AuditSimpleControllerKill(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Instance Process", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance", user: "UserModel"):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=user,
                instance=instance,
                message=f"Killed instance",
            )
        )


class AuditSimpleControllerCommand(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Instance Process", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance", user: "UserModel", command: str):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=user,
                instance=instance,
                message=f"Sent command `{command}`",
            )
        )


class AuditSimpleFSSaveFile(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Filesystem", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance", filepath: str):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=current_user,
                instance=instance,
                message=f"Edited `{filepath}`",
            )
        )


class AuditSimpleFSDeleteFile(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Filesystem", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance", filepath: str):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=current_user,
                instance=instance,
                message=f"Deleted `{filepath}`",
            )
        )


class AuditSimpleFSRenameFile(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Filesystem", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance", old_filepath: str, new_filepath: str):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=current_user,
                instance=instance,
                message=f"Renamed `{old_filepath}` to `{new_filepath}`",
            )
        )


class AuditSimpleFSDownloadFile(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Filesystem", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance", filepath: str):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=current_user,
                instance=instance,
                message=f"Downloaded `{filepath}`",
            )
        )


class AuditSimpleFSCreateFile(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Filesystem", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance", filepath: str):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=current_user,
                instance=instance,
                message=f"Created file `{filepath}`",
            )
        )


class AuditSimpleFSCreateFolder(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Filesystem", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance", filepath: str):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=current_user,
                instance=instance,
                message=f"Created folder `{filepath}`",
            )
        )


class AuditSimpleFSUploadFile(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Filesystem", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance", filepath: str):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=current_user,
                instance=instance,
                message=f"Uploaded `{filepath}`",
            )
        )


@dataclasses.dataclass()
class MockModule:
    NAME: str


class AuditSimpleBackupAutomatic(AuditInterface):
    def __init__(self, module: "Module | str", audit_manager: "AuditManager"):
        if isinstance(module, str):
            module = MockModule(NAME=module)
        self.module = module

        super().__init__("Automatic Backup", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance"):
        self.submit(
            self.build_log(
                log_type=LogTypes.MODULE,
                module=self.module,
                user_model=None,
                instance=instance,
                message=f"Automatic backup",
            )
        )


class AuditSimpleBackupForced(AuditInterface):
    def __init__(self, module: "Module | str", audit_manager: "AuditManager"):
        if isinstance(module, str):
            module = MockModule(NAME=module)
        self.module = module
        super().__init__("Forced Backup", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance"):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=current_user,
                instance=instance,
                message=f"Forced backup",
            )
        )


class AuditUserPasswordChange(AuditInterface):
    def __init__(self, audit_manager: "AuditManager"):
        super().__init__("QuickServer Users", audit_manager=audit_manager)

    def log(self, target: "UserModel"):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=None,
                user_model=current_user,
                instance=None,
                message=f"Changed user `{target.username}`'s password",
            )
        )


class AuditUserDelete(AuditInterface):
    def __init__(self, audit_manager: "AuditManager"):
        super().__init__("QuickServer Users", audit_manager=audit_manager)

    def log(self, username: str):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=None,
                user_model=current_user,
                instance=None,
                message=f"Deleted user `{username}`",
            )
        )


class AuditPortForwarding(AuditInterface):
    def __init__(self, audit_manager: "AuditManager"):
        super().__init__("QuickServer Port Forwarding", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance", module: "Module", is_on: bool):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=module,
                user_model=current_user,
                instance=instance,
                message=f"Turned port forwarding {'on' if is_on else 'off'} for {instance.uuid}`",
            )
        )
