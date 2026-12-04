"""
Audit log manager for QuickServe.

Author: Quintin Dunn
Date 12/3/2026
"""

import logging
import math
from typing import Any, Generator

from QuickServe.Database.audit import AuditModel
from QuickServeModuleLibrary.audit import (
    LOG_TYPE,
    ModuleAuditLog,
    AuditInterface,
    InstanceAuditLog,
    UserAuditLog,
)

logger = logging.getLogger(__name__)


class AuditManager:
    interfaces: list["AuditInterface"]

    def __init__(self):
        self.interfaces = list()

    @staticmethod
    def submit(log: "LOG_TYPE"):
        logger.info(f"Sample log {log}")

        if isinstance(log, ModuleAuditLog):
            log: "ModuleAuditLog"
            AuditModel.create(
                interface_name=log.interface_name,
                module_name=log.module.NAME,
                message=log.message,
            )
        elif isinstance(log, InstanceAuditLog):
            log: "InstanceAuditLog"
            AuditModel.create(
                interface_name=log.interface_name,
                instance_uuid=log.instance.uuid,
                message=log.message,
            )
        elif isinstance(log, UserAuditLog):
            log: "UserAuditLog"
            AuditModel.create(
                interface_name=log.interface_name, user=log.user, message=log.message
            )

    @staticmethod
    def all_logs() -> Generator[AuditModel, Any, None]:
        for model in AuditModel.select():
            yield model

    @staticmethod
    def paginated_logs(
        page_num: int, count_per_page: int = 50
    ) -> Generator[AuditModel, Any, None]:
        for model in AuditModel.select().paginate(page_num, count_per_page):
            yield model

    @staticmethod
    def paginated_page_count(count_per_page: int = 50) -> int:
        total_logs = AuditModel.select().count()
        return (total_logs + count_per_page - 1) // count_per_page
