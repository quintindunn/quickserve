import logging

from QuickServe.Database.audit import AuditModel

logger = logging.getLogger(__name__)


def run(database):
    logger.info("Running migration 0004")

    with database.atomic():
        database.create_tables([AuditModel])
