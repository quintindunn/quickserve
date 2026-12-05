"""
Audit log manager for QuickServe.

Author: Quintin Dunn
Date 12/3/2026
"""

import logging
from typing import Any, Generator

from QuickServe.Database.audit import AuditModel
from QuickServeModuleLibrary.audit import (
    LOG_TYPE,
    AuditInterface,
)

logger = logging.getLogger(__name__)


class AuditManager:
    interfaces: list["AuditInterface"]

    def __init__(self):
        self.interfaces = list()

    @staticmethod
    def submit(log: "LOG_TYPE"):
        logger.info(f"Sample log {log}")

        module_name = log.module.NAME if log.module else None
        instance_uuid = log.instance.uuid if log.instance else None

        AuditModel.create(
            interface_name=log.interface_name,
            module_name=module_name,
            instance_uuid=instance_uuid,
            user=log.user,
            message=log.message,
        )

    @staticmethod
    def all_logs() -> Generator[AuditModel, Any, None]:
        for model in AuditModel.select():
            yield model

    @staticmethod
    def paginated_logs(
            page_num: int, count_per_page: int = 50, reverse: bool = True
    ) -> Generator[AuditModel, Any, None]:
        query = AuditModel.select()

        if reverse:
            query = query.order_by(AuditModel.id.desc())
        else:
            query = query.order_by(AuditModel.id.asc())

        for model in query.paginate(page_num, count_per_page):
            yield model

    @staticmethod
    def paginated_page_count(count_per_page: int = 50) -> int:
        total_logs = AuditModel.select().count()
        return (total_logs + count_per_page - 1) // count_per_page
