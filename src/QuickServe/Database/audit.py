"""
PeeWee models for registered users.

Author: Quintin Dunn
Date: 12/04/2026
"""

from datetime import datetime

from peewee import (
    Model,
    CharField,
    AutoField,
    BooleanField,
    ForeignKeyField,
    DateTimeField,
)
from flask_login import UserMixin
from sqlalchemy import ForeignKey

from QuickServe.Database.database import database_proxy
from QuickServe.Database.users import UserModel


class AuditModel(UserMixin, Model):
    """Model for audit logs."""

    id = AutoField()
    interface_name = CharField(max_length=255, null=False)
    instance_uuid = CharField(max_length=255, null=True)
    module_name = CharField(max_length=255, null=True)
    user = ForeignKeyField(UserModel, backref="audit_logs", null=True)
    message = CharField(max_length=512, null=True)
    date = DateTimeField(default=datetime.now)

    class Meta:
        database = database_proxy
