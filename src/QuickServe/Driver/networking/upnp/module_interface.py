"""
The interface for the port manager that modules see.

Author: Quintin Dunn
Date: 12/13/2026
"""

import logging
from typing import Literal
from uuid import UUID

from QuickServe.Driver.instance.base_instance import BaseInstance
from QuickServe.Driver.networking.upnp.port_manager import PortManager
from QuickServe.Driver.networking.upnp.upnp import InvalidProtocolError

from threading import RLock

logger = logging.getLogger(__name__)


class PortInterface:
    _port_manager: "PortManager"
    _port_owners_tcp: dict[UUID, set[int]]
    _port_owners_udp: dict[UUID, set[int]]
    _lookup_lock: RLock

    def __init__(self, port_manager: "PortManager"):
        self._port_manager = port_manager
        self._port_owners_tcp = dict()
        self._port_owners_udp = dict()
        self._lookup_lock = RLock()

    def check_if_port_is_mapped(
        self, port: int, protocol: Literal["TCP", "UDP"] | None
    ) -> bool:
        """
        Checks whether a port is already allocated from UPnP.
        :param port: The port that is being checked
        :param protocol: The protocol for the mapping.
        :return: True if it's already mapped, else False
        """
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
        """
        Requests a port from the UPnP client.
        :param instance: The instance requesting the port.
        :param port: The port being requested.
        :param description: The description of the port being requested
        :param protocol: The protocol of the port being requested.
        :return: True if QuickServe can allocate the port for the instance, else False.
        """

        if port not in instance.base_module.module.get_ports(instance=instance):
            logger.debug(
                "Module %s requested port %d, but the module's get_ports method doesn't contain %d.",
                instance.module_name,
                port,
                port,
            )
            return False

        if protocol is None:
            if not self.request_port(
                instance=instance,
                port=port,
                description=description,
                protocol="TCP",
            ):
                return False

            if not self.request_port(
                instance=instance,
                port=port,
                description=description,
                protocol="UDP",
            ):
                self.free_port(instance=instance, port=port, protocol="TCP")
                return False

            return True

        if protocol not in ("TCP", "UDP"):
            raise InvalidProtocolError(f"Protocol {protocol} is not supported.")

        with self._lookup_lock:
            if self.check_if_port_is_mapped(port=port, protocol=protocol):
                logger.info("Port %d is already mapped", port)
                return False

            if instance.uuid not in self._port_owners_tcp:
                self._port_owners_tcp[instance.uuid] = set()
            if instance.uuid not in self._port_owners_udp:
                self._port_owners_udp[instance.uuid] = set()

            if protocol == "TCP":
                self._port_owners_tcp[instance.uuid].add(port)
            else:
                self._port_owners_udp[instance.uuid].add(port)

        self._port_manager.add_mapping(
            port=port, description=description, protocol=protocol
        )
        return True

    def free_port(
        self,
        instance: "BaseInstance",
        port: int,
        protocol: Literal["TCP", "UDP"] | None = None,
    ) -> None:
        """
        Frees a port owned by a given instance.
        :param instance: The instance that owns the port.
        :param port: The port being freed.
        :param protocol: The protocol of the port.
        :return: None
        """
        if protocol is None:
            self.free_port(instance=instance, port=port, protocol="TCP")
            self.free_port(instance=instance, port=port, protocol="UDP")
            return

        with self._lookup_lock:
            tcp_set = self._port_owners_tcp.get(instance.uuid, set())
            udp_set = self._port_owners_udp.get(instance.uuid, set())
            if (
                protocol == "TCP"
                and port not in tcp_set
                or protocol == "UDP"
                and port not in udp_set
            ):
                logger.debug(
                    f"{instance.uuid} attempted to free {protocol}/{port} but doesn't own it!"
                )
                return
            elif protocol == "TCP":
                self._port_owners_tcp.get(instance.uuid, set()).discard(port)
            elif protocol == "UDP":
                self._port_owners_udp.get(instance.uuid, set()).discard(port)

        logger.info("Freeing port %s/%d", protocol, port)
        self._port_manager.delete_mappings(port=port, protocol=protocol)

    def free_instance(self, instance: "BaseInstance"):
        """
        Frees all ports allocated to a given instance.
        :param instance: The instance to free.
        :return: The number of ports freed.
        """
        with self._lookup_lock:
            tcp_ports = self._port_owners_tcp.get(instance.uuid, set()).copy()
            udp_ports = self._port_owners_udp.get(instance.uuid, set()).copy()

        count = 0
        for tcp_port in tcp_ports:
            self.free_port(instance=instance, port=tcp_port, protocol="TCP")
            count += 1
        for udp_port in udp_ports:
            self.free_port(instance=instance, port=udp_port, protocol="UDP")
            count += 1
        return count
