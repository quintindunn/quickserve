"""
The UPnP client for QuickServe

Author: Quintin Dunn
Date: 12/12/2026
"""

import dataclasses
import logging
from functools import wraps
from typing import TYPE_CHECKING

import sys
from miniupnpc import UPnP

if TYPE_CHECKING:
    from QuickServe.FileSystem.config import DriverModel

logger = logging.getLogger(__name__)

UPNP_MAPPING_PREFIX = "QuickServeUPNP-"


class UPnPDisabled(Exception): ...


class NoInternetGatewayDeviceFound(Exception):
    def __init__(self, msg: str):
        self.msg = msg

    def __str__(self):
        return self.msg

    __repr__ = __str__


def requires_upnp(func):
    """
    Wraps a function to require settings.DriverModel.allow_upnp_forwarding to be true for the function to run
    """

    @wraps(func)
    def wrapper(self, *args, **kwargs):
        if not self.settings.allow_upnp_forwarding:
            raise UPnPDisabled()

        return func(self, *args, **kwargs)

    return wrapper


@dataclasses.dataclass
class UPnPMapping:
    external_port: int
    protocol: str
    internal_host: str
    internal_port: int
    description: str
    remote_host: str


class UPnPClient:
    """
    Client for UPnP within QuickServe
    """

    settings: "DriverModel"
    client: "UPnP"
    _mappings: list[UPnPMapping]

    def __init__(self, driver_settings: "DriverModel"):
        self.settings = driver_settings
        self._mappings = list()
        if not self.settings.allow_upnp_forwarding:
            return

        self.client = UPnP()
        self._select_igd()
        self._update_mappings()

    @requires_upnp
    def _select_igd(self):
        logger.debug("Finding internet gateway device...")
        devices = self.client.discover()
        if devices == 0:
            # TODO: Add a form page regarding checking if UPnP is enabled on your router, and checking firewall rules.
            raise NoInternetGatewayDeviceFound("No internet gateway device found!")
        logger.debug(
            "Found %d device%s, selecting internet gateway device.",
            devices,
            "s" if devices > 1 else "",
        )
        self.client.selectigd()
        logger.debug("Internet gateway device selected.")

    @requires_upnp
    def _update_mappings(self):
        self._mappings = self.get_mappings()

    @requires_upnp
    def _clear_mappings(self):
        logger.debug("Clearing all UPnP mappings associated with QuickServe")
        for mapping in self._mappings:
            logger.debug(
                f"Removing mapping from %s -> %s:%d",
                mapping.external_port,
                mapping.internal_host,
                mapping.internal_port,
            )
            self.remove_mapping(mapping)

    @requires_upnp
    def get_mappings(self) -> list[UPnPMapping]:
        """
        Gets all current mappings.
        :return: List of UPnPMapping objects from the IGD which have the correct description prefix.
        """

        logger.debug("Scanning for existing port mappings.")

        index = 0
        mapping = self.client.getgenericportmapping(index)

        mappings: list[UPnPMapping] = list()
        while mapping:
            if mapping[3].startswith(UPNP_MAPPING_PREFIX):
                mappings.append(
                    UPnPMapping(
                        external_port=mapping[0],
                        protocol=mapping[1],
                        internal_host=mapping[2][0],
                        internal_port=mapping[2][1],
                        description=mapping[3],
                        remote_host=mapping[5],
                    )
                )

            index += 1
            mapping = self.client.getgenericportmapping(index)

        logger.info("Found %d existing port mappings.", len(mappings))

        return mappings

    @requires_upnp
    def remove_mapping(self, mapping: "UPnPMapping"):
        logger.info(
            "Deleting port mapping %s -> %s:%d",
            mapping.external_port,
            mapping.internal_host,
            mapping.internal_port,
        )
        self.client.deleteportmapping(mapping.external_port, mapping.protocol)

        try:
            self._mappings.remove(mapping)
        except ValueError:
            pass

    @requires_upnp
    def add_mapping(self, mapping: "UPnPMapping"):
        logger.info(
            "Adding port mapping %s -> %s:%s",
            mapping.external_port,
            mapping.internal_host,
            mapping.internal_port,
        )
        self.client.addportmapping(
            mapping.external_port,
            mapping.protocol,
            mapping.internal_host,
            mapping.internal_port,
            UPNP_MAPPING_PREFIX + mapping.description,
            mapping.remote_host,
        )
        self._mappings.append(mapping)

    @requires_upnp
    def check_is_forwarded(
        self,
        remote_host: str,
        external_port: int,
        internal_host: str,
        internal_port: int,
    ):
        """
        Checks that a UPnP rule exists.
        :param remote_host:
        :param external_port:
        :param internal_host:
        :param internal_port:
        :return:
        """

        # Would be slightly faster to use a hashmap for this, however the chance for it to have any noticeable
        # impact is nil.
        logger.debug(
            "Checking if %s:%d has a mapping to %s:%d",
            remote_host,
            external_port,
            internal_host,
            internal_port,
        )
        for mapping in self._mappings:
            if (
                mapping.remote_host == remote_host
                and mapping.external_port == external_port
                and mapping.internal_host == internal_host
                and mapping.internal_port == internal_port
            ):
                return True
        return False

    @property
    @requires_upnp
    def lanaddr(self):
        return self.client.lanaddr

    def __del__(self):
        self._clear_mappings()


if __name__ == "__main__":
    logging.basicConfig(stream=sys.stdout, level=logging.DEBUG)

    class SampleSettings:
        def __init__(self):
            self.allow_upnp_forwarding: bool = True

    client = UPnPClient(SampleSettings())  # noqa

    new_mapping = UPnPMapping(
        external_port=25999,
        protocol="TCP",
        internal_host=client.client.lanaddr,
        internal_port=25999,
        description="Minecraft Server",
        remote_host="",
    )
    assert not (client.check_is_forwarded("", 25999, client.client.lanaddr, 25999))
    client.add_mapping(new_mapping)
    assert client.check_is_forwarded("", 25999, client.client.lanaddr, 25999)
    client.remove_mapping(new_mapping)
    assert not (client.check_is_forwarded("", 25999, client.client.lanaddr, 25999))
