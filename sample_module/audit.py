"""
Audit interfaces for the sample module.

Author: Quintin Dunn
Date: 12/04/2026
"""

from flask_login import current_user

from QuickServeModuleLibrary.audit import AuditInterface, LogTypes
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from QuickServe.Audit.audit import AuditManager
    from QuickServe.Driver.instance.base_instance import BaseInstance
    from QuickServe.contracts import Module


class AuditConfigureServerMemory(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Server Configuration", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance", xmx: str, xms: str):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=current_user,
                instance=instance,
                message=f"Set configuration to -xmx{xmx} -xms{xms}",
            )
        )


class AuditPlayerManagement(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("Player Management", audit_manager=audit_manager)

    def log(self, instance: "BaseInstance", command_type: str, target: str):
        self.submit(
            self.build_log(
                log_type=LogTypes.USER,
                module=self.module,
                user_model=current_user,
                instance=instance,
                message=f"Ran {command_type} on {target}",
            )
        )
