from flask_login import current_user
from peewee import Model

from QuickServe.Database.users import UserModel
from QuickServe.Driver.instance.base_instance import BaseInstance
from QuickServeModuleLibrary.audit import AuditInterface, LogTypes

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from QuickServe.Audit.audit import AuditManager
    from QuickServe.contracts import Module


class CreateInstance(AuditInterface):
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
