"""
PeeWee models for deployed instances.

Author: Quintin Dunn
Date: 09/09/2026
"""

from peewee import DateTimeField, UUIDField, Model, CharField, BooleanField

from datetime import datetime

from QuickServe.Database.database import database_proxy


class InstanceModel(Model):
    """Model for registered instances."""

    instance_uuid = UUIDField(null=False)
    original_instance_name = CharField(null=False)
    instance_name = CharField(null=False, default="")
    module_name = CharField(null=False)
    created_on = DateTimeField(default=datetime.now)
    upnp_forwarding = BooleanField(default=False)

    class Meta:
        database = database_proxy
