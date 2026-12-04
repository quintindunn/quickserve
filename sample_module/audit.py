from QuickServeModuleLibrary.audit import AuditInterface

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from QuickServe.Audit.audit import AuditManager
    from QuickServe.contracts import Module


class OpenModulePage(AuditInterface):
    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        self.module = module
        super().__init__("OpenPage", audit_manager=audit_manager)

    def log(self, page_name):
        self.submit(
            self.build_log(
                log_type="module",
                module=self.module,
                message=f"Module - Page opened {page_name}",
            )
        )
