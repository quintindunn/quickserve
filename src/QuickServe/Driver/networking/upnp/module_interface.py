import logging
from typing import Literal

from QuickServe.Driver.instance.base_instance import BaseInstance
from QuickServe.Driver.networking.upnp.port_manager import PortManager
from QuickServe.Driver.networking.upnp.upnp import InvalidProtocolError

logger = logging.getLogger(__name__)


class PortInterface:
    _port_manager: "PortManager"

    def __init__(self, port_manager: "PortManager"):
        self._port_manager = port_manager

    def check_if_port_is_mapped(
        self, port: int, protocol: Literal["TCP", "UDP"] | None
    ) -> bool:
        if protocol is None:
            return self.check_if_port_is_mapped(
                port=port, protocol="TCP"
            ) and self.check_if_port_is_mapped(port=port, protocol="UDP")

        if protocol not in ("TCP", "UDP"):
            raise InvalidProtocolError(f"Protocol {protocol} is not supported.")

        mapped = self._port_manager.check_if_port_is_mapped(
            port=port, protocol=protocol
        )
        return mapped

    def request_port(
        self,
        instance: "BaseInstance",
        port: int,
        description: str,
        protocol: Literal["TCP", "UDP"] | None = None,
    ) -> bool:
        if self.check_if_port_is_mapped(port=port, protocol=protocol):
            logger.info("Port %d is already mapped", port)
            return False

        if protocol is None:
            return self.request_port(
                instance=instance, port=port, description=description, protocol="TCP"
            ) and self.request_port(
                instance=instance, port=port, description=description, protocol="UDP"
            )

        if protocol not in ("TCP", "UDP"):  # Redundant, but why not.
            raise InvalidProtocolError(f"Protocol {protocol} is not supported.")

        # TODO: Add logic for when to deny a port (If needed here, I'm not quite sure yet).
        self._port_manager.add_mapping(
            port=port, description=description, protocol=protocol
        )
        return True

    def free_port(
        self,
        instance: "BaseInstance",
        port: int,
        protocol: Literal["TCP", "UDP"] | None = None,
    ):
        if protocol is None:
            self.free_port(instance=instance, port=port, protocol="TCP")
            self.free_port(instance=instance, port=port, protocol="UDP")
            return

        logger.info("Freeing port %s/%d", protocol, port)
        self._port_manager.delete_mappings(port=port, protocol=protocol)
