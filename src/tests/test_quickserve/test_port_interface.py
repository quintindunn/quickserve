"""
Tests for the port interface.

Author: Quintin Dunn
Date: 12/13/2026
"""

import unittest
from unittest.mock import MagicMock, call
from uuid import UUID

from QuickServe.Driver.networking.upnp.module_interface import PortInterface
from QuickServe.Driver.networking.upnp.upnp import InvalidProtocolError


class TestPortInterface(unittest.TestCase):
    """
    Tests for the PortInterface class.
    """

    def setUp(self):
        """
        Set up a mocked port manager and instance.
        """

        self.port_manager = MagicMock()
        self.port_manager.check_if_port_is_mapped.return_value = False
        self.port_interface = PortInterface(port_manager=self.port_manager)

        self.instance = MagicMock()
        self.instance.uuid = UUID("12345678-1234-5678-1234-567812345678")
        self.instance.base_module.module.get_ports.return_value = [
            25565,
            25566,
            25567,
        ]

    def test_initialization(self):
        """
        Tests that the interface initializes with empty ownership dictionaries.
        """

        self.assertEqual(self.port_interface._port_owners_tcp, {})
        self.assertEqual(self.port_interface._port_owners_udp, {})

    def test_request_port_not_allowed_by_module(self):
        """
        Tests that an instance cannot request a port not provided by its module.
        """
        result = self.port_interface.request_port(
            instance=self.instance,
            port=25568,
            description="Minecraft",
            protocol="TCP",
        )

        self.assertFalse(result)
        self.port_manager.check_if_port_is_mapped.assert_not_called()
        self.port_manager.add_mapping.assert_not_called()

    def test_check_if_port_is_mapped(self):
        """
        Tests checking whether a port is mapped for TCP, UDP, or both.
        """

        self.port_manager.check_if_port_is_mapped.side_effect = [
            True,
            True,
        ]

        self.assertTrue(
            self.port_interface.check_if_port_is_mapped(port=25565, protocol="TCP")
        )

        self.port_manager.check_if_port_is_mapped.reset_mock()
        self.port_manager.check_if_port_is_mapped.side_effect = [
            True,
            True,
        ]

        self.assertTrue(
            self.port_interface.check_if_port_is_mapped(port=25565, protocol="UDP")
        )

        self.port_manager.check_if_port_is_mapped.reset_mock()
        self.port_manager.check_if_port_is_mapped.side_effect = [
            True,
            True,
        ]

        self.assertTrue(
            self.port_interface.check_if_port_is_mapped(port=25565, protocol=None)
        )

    def test_check_if_port_is_mapped_invalid_protocol(self):
        """
        Tests that checking a port with an unsupported protocol raises an error.
        """

        with self.assertRaises(InvalidProtocolError):
            self.port_interface.check_if_port_is_mapped(port=25565, protocol="INVALID")

        self.port_manager.check_if_port_is_mapped.assert_not_called()

    def test_request_port(self):
        """
        Tests requesting a port for TCP, UDP, and both protocols.
        """

        for protocol in ("TCP", "UDP", None):
            with self.subTest(protocol=protocol):
                self.port_manager.reset_mock()
                self.port_manager.check_if_port_is_mapped.return_value = False

                result = self.port_interface.request_port(
                    instance=self.instance,
                    port=25565,
                    description="Minecraft",
                    protocol=protocol,
                )

                self.assertTrue(result)

                expected_protocols = ["TCP", "UDP"] if protocol is None else [protocol]

                self.assertEqual(
                    self.port_manager.add_mapping.call_args_list,
                    [
                        call(
                            port=25565,
                            description="Minecraft",
                            protocol=expected,
                        )
                        for expected in expected_protocols
                    ],
                )

    def test_request_port_already_mapped(self):
        """
        Tests that requesting an already mapped port fails.
        """

        self.port_manager.check_if_port_is_mapped.return_value = True

        result = self.port_interface.request_port(
            instance=self.instance,
            port=25565,
            description="Minecraft",
            protocol="TCP",
        )

        self.assertFalse(result)
        self.port_manager.add_mapping.assert_not_called()

    def test_request_port_invalid_protocol(self):
        """
        Tests that requesting a port with an unsupported protocol raises an error.
        """

        with self.assertRaises(InvalidProtocolError):
            self.port_interface.request_port(
                instance=self.instance,
                port=25565,
                description="Minecraft",
                protocol="INVALID",
            )

        self.port_manager.add_mapping.assert_not_called()

    def test_request_multiple_ports(self):
        """
        Tests that an instance can own multiple ports.
        """

        for port in (25565, 25566):
            self.port_interface.request_port(
                instance=self.instance,
                port=port,
                description="Minecraft",
                protocol="TCP",
            )

        self.assertEqual(
            self.port_interface._port_owners_tcp[self.instance.uuid],
            {25565, 25566},
        )

    def test_request_port_multiple_instances(self):
        """
        Tests that different instances can own separate ports.
        """

        other_instance = MagicMock()
        other_instance.uuid = UUID("87654321-4321-8765-4321-876543218765")
        other_instance.base_module.module.get_ports.return_value = [
            25566,
        ]

        self.port_interface.request_port(
            instance=self.instance,
            port=25565,
            description="Minecraft",
            protocol="TCP",
        )
        self.port_interface.request_port(
            instance=other_instance,
            port=25566,
            description="Minecraft",
            protocol="TCP",
        )

        self.assertEqual(
            self.port_interface._port_owners_tcp[self.instance.uuid],
            {25565},
        )
        self.assertEqual(
            self.port_interface._port_owners_tcp[other_instance.uuid],
            {25566},
        )

    def test_free_port(self):
        """
        Tests freeing ports owned through TCP, UDP, or both protocols.
        """

        self.port_interface._port_owners_tcp[self.instance.uuid] = {25565}
        self.port_interface._port_owners_udp[self.instance.uuid] = {25565}

        self.port_interface.free_port(
            instance=self.instance,
            port=25565,
        )

        self.assertEqual(
            self.port_manager.delete_mappings.call_args_list,
            [
                call(port=25565, protocol="TCP"),
                call(port=25565, protocol="UDP"),
            ],
        )
        self.assertEqual(
            self.port_interface._port_owners_tcp[self.instance.uuid],
            set(),
        )
        self.assertEqual(
            self.port_interface._port_owners_udp[self.instance.uuid],
            set(),
        )

    def test_free_port_not_owned(self):
        """
        Tests that an instance cannot free a port it does not own.
        """

        self.port_interface._port_owners_tcp[self.instance.uuid] = {25566}

        self.port_interface.free_port(
            instance=self.instance,
            port=25565,
            protocol="TCP",
        )

        self.port_manager.delete_mappings.assert_not_called()
        self.assertEqual(
            self.port_interface._port_owners_tcp[self.instance.uuid],
            {25566},
        )

    def test_free_instance(self):
        """
        Tests freeing all ports owned by an instance without affecting others.
        """

        other_instance = MagicMock()
        other_instance.uuid = UUID("87654321-4321-8765-4321-876543218765")

        self.port_interface._port_owners_tcp[self.instance.uuid] = {
            25565,
            25566,
        }
        self.port_interface._port_owners_udp[self.instance.uuid] = {25567}
        self.port_interface._port_owners_tcp[other_instance.uuid] = {25568}

        result = self.port_interface.free_instance(instance=self.instance)

        self.assertEqual(result, 3)
        self.assertEqual(self.port_manager.delete_mappings.call_count, 3)

        self.assertEqual(
            self.port_interface._port_owners_tcp[self.instance.uuid],
            set(),
        )
        self.assertEqual(
            self.port_interface._port_owners_udp[self.instance.uuid],
            set(),
        )
        self.assertEqual(
            self.port_interface._port_owners_tcp[other_instance.uuid],
            {25568},
        )

    def test_free_instance_no_ports(self):
        """
        Tests freeing an instance that does not own any ports.
        """

        result = self.port_interface.free_instance(instance=self.instance)

        self.assertEqual(result, 0)
        self.port_manager.delete_mappings.assert_not_called()
