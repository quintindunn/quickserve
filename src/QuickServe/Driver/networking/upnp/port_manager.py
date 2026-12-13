"""
The port manager for QuickServe

Author: Quintin Dunn
Date: 12/12/2026
"""

import logging
from datetime import timedelta
from threading import Thread
from typing import Literal

from QuickServe.Driver.networking.upnp.upnp import (
    UPnPClient,
    UPnPMapping,
    InvalidProtocolError,
)
from QuickServe.Driver.shutdown import Shutdown
from QuickServe.FileSystem.config import DriverModel

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from QuickServe.Scheduler.scheduler import Scheduler

logger = logging.getLogger(__name__)


class PortManager:
    def __init__(
        self,
        driver_settings: "DriverModel",
        scheduler: "Scheduler",
        shutdown_handler: "Shutdown",
    ):
        self.driver_settings = driver_settings
        self._upnp_client = UPnPClient(
            driver_settings=driver_settings,
            scheduler=scheduler,
            shutdown_handler=shutdown_handler,
        )

    def add_mapping(
        self,
        port: int,
        protocol: Literal["TCP", "UDP"],
        description: str,
        blocking: bool = False,
    ) -> "UPnPMapping | None":
        """
        Adds a port forwarding mapping.
        :param port: The port to forward.
        :param protocol: The protocol to forward.
        :param description: The description of the UPnP forwarding.
        :param blocking: Whether this function should spawn a new thread to add a mapping.
        :return: The UPnPMapping object if the request is blocking, else None.
        """
        if not blocking:
            Thread(
                target=self.add_mapping,
                kwargs={
                    "port": port,
                    "protocol": protocol,
                    "description": description,
                    "blocking": True,
                },
            ).start()
            return None

        if protocol not in ("TCP", "UDP"):
            raise InvalidProtocolError(f"Protocol {protocol} is not a valid protocol!")

        mapping = UPnPMapping(
            internal_port=port,
            external_port=port,
            protocol=protocol,
            remote_host="",
            internal_host=self._upnp_client.lanaddr,
            description=description,
        )
        self._upnp_client.add_mapping(mapping=mapping)
        return mapping

    def delete_mappings(
        self, port: int, protocol: Literal["TCP", "UDP"], blocking: bool = False
    ):
        """
        Deletes any QuickServe PortManager mappings on a port.
        :param port: The port to try to remove a mapping for.
        :param protocol: The protocol for the mapping.
        :param blocking: Whether this function should spawn a new thread to remove a mapping.
        :return: None
        """
        if not blocking:
            Thread(
                target=self.delete_mappings,
                kwargs={"port": port, "protocol": protocol, "blocking": True},
            ).start()
            return None

        self._upnp_client.remove_mapping(
            UPnPMapping(
                internal_port=port,
                external_port=port,
                protocol=protocol,
                remote_host="",
                internal_host=self._upnp_client.lanaddr,
                description="",
            )
        )
        return None

    def get_mappings(self, refresh: bool = False) -> list[UPnPMapping]:
        """
        Returns a list of all QuickServe UPnP mappings.
        :param refresh: If true, UPnPClient re-queries the IGD for all mappings related to QuickServe.
        :return: List of all found mappings.
        """
        return self._upnp_client.get_mappings(refresh=refresh)

    def check_if_port_is_mapped(
        self, port: int, protocol: Literal["TCP", "UDP"]
    ) -> bool:
        """
        Checks if a port is forwarded for QuickServe.
        :return: True if the port is forwarded, else False
        """
        return self._upnp_client.check_is_forwarded(
            internal_port=port,
            external_port=port,
            remote_host="",
            internal_host=self._upnp_client.lanaddr,
            protocol=protocol,
        )

    def enable_periodic_upnp_refresh(self, interval: timedelta | None = None) -> None:
        """
        Enables periodic refreshes of the UPnPClient's mappings
        :param interval: The interval for how often to refresh the mappings.
        :return: None
        """

        if interval is None:
            interval = timedelta(minutes=5)

        self._upnp_client.schedule_periodic_refreshes(interval=interval)
