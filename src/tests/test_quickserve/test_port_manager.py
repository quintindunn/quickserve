"""
Tests the port manager.

Author: Quintin Dunn
Date: 12/13/2026
"""

import unittest
from unittest.mock import MagicMock, patch

from QuickServe.Driver.networking.upnp.port_manager import PortManager
from QuickServe.Driver.networking.upnp.upnp import (
    UPnPMapping,
    InvalidProtocolError,
)


class TestPortManager(unittest.TestCase):
    """
    Tests the port manager.
    """

    def setUp(self):
        self.settings = MagicMock()
        self.scheduler = MagicMock()
        self.shutdown_handler = MagicMock()

        self.upnp_patcher = patch(
            "QuickServe.Driver.networking.upnp.port_manager.UPnPClient"
        )
        self.mock_upnp_client = self.upnp_patcher.start()
        self.addCleanup(self.upnp_patcher.stop)

        self.client = self.mock_upnp_client.return_value
        self.client.lanaddr = "192.168.1.100"

        self.thread_patcher = patch(
            "QuickServe.Driver.networking.upnp.port_manager.Thread"
        )
        self.mock_thread = self.thread_patcher.start()
        self.addCleanup(self.thread_patcher.stop)

        self.port_manager = PortManager(
            self.settings,
            self.scheduler,
            self.shutdown_handler,
        )

    def make_mapping(self, **kwargs):
        defaults = {
            "external_port": 25565,
            "protocol": "TCP",
            "internal_host": "192.168.1.100",
            "internal_port": 25565,
            "description": "Minecraft",
            "remote_host": "",
        }
        defaults.update(kwargs)
        return UPnPMapping(**defaults)

    def test_add_mapping_non_blocking(self):
        """
        Tests that adding a mapping without blocking starts a new thread.
        """

        result = self.port_manager.add_mapping(
            port=25565,
            protocol="TCP",
            description="Minecraft",
        )

        self.assertIsNone(result)

        self.mock_thread.assert_called_once_with(
            target=self.port_manager.add_mapping,
            kwargs={
                "port": 25565,
                "protocol": "TCP",
                "description": "Minecraft",
                "blocking": True,
            },
        )

        self.mock_thread.return_value.start.assert_called_once_with()
        self.client.add_mapping.assert_not_called()

    def test_add_mapping_blocking_tcp(self):
        """
        Tests that adding a TCP mapping registers the correct mapping with UPnPClient.
        """

        result = self.port_manager.add_mapping(
            port=25565,
            protocol="TCP",
            description="Minecraft",
            blocking=True,
        )

        expected = self.make_mapping()

        self.assertEqual(result, expected)
        self.client.add_mapping.assert_called_once_with(mapping=expected)
        self.mock_thread.assert_not_called()

    def test_add_mapping_blocking_udp(self):
        """
        Tests that adding a UDP mapping registers the correct mapping with UPnPClient.
        """

        result = self.port_manager.add_mapping(
            port=25565,
            protocol="UDP",
            description="Minecraft",
            blocking=True,
        )

        expected = self.make_mapping(protocol="UDP")

        self.assertEqual(result, expected)
        self.client.add_mapping.assert_called_once_with(mapping=expected)
        self.mock_thread.assert_not_called()

    def test_add_mapping_invalid_protocol(self):
        """
        Tests that adding a mapping with an unsupported protocol raises an InvalidProtocolError.
        """

        with self.assertRaises(InvalidProtocolError):
            self.port_manager.add_mapping(
                port=25565,
                protocol="ICMP",
                description="Minecraft",
                blocking=True,
            )

        self.client.add_mapping.assert_not_called()
        self.mock_thread.assert_not_called()

    def test_delete_mappings_non_blocking(self):
        """
        Tests that deleting mappings without blocking starts a new thread and returns None.
        """

        result = self.port_manager.delete_mappings(
            port=25565,
            protocol="TCP",
        )

        self.assertIsNone(result)

        self.mock_thread.assert_called_once_with(
            target=self.port_manager.delete_mappings,
            kwargs={
                "port": 25565,
                "protocol": "TCP",
                "blocking": True,
            },
        )

        self.mock_thread.return_value.start.assert_called_once_with()
        self.client.remove_mapping.assert_not_called()

    def test_delete_mappings_blocking_tcp(self):
        """
        Tests that deleting a mapping removes the correct mapping from the UPnPClient.
        """

        result = self.port_manager.delete_mappings(
            port=25565,
            protocol="TCP",
            blocking=True,
        )

        expected = self.make_mapping(description="")

        self.assertIsNone(result)
        self.client.remove_mapping.assert_called_once_with(expected)
        self.mock_thread.assert_not_called()

    def test_delete_mappings_blocking_udp(self):
        """
        Tests that deleting a UDP mapping removes the correct mapping from UPnPClient.
        """

        self.port_manager.delete_mappings(
            port=25565,
            protocol="UDP",
            blocking=True,
        )

        expected = self.make_mapping(
            protocol="UDP",
            description="",
        )

        self.client.remove_mapping.assert_called_once_with(expected)

    def test_get_mappings(self):
        """
        Test getting mappings (without refresh)
        """

        mappings = [
            self.make_mapping(),
            self.make_mapping(
                external_port=25566,
                internal_port=25566,
            ),
        ]
        self.client.get_mappings.return_value = mappings

        result = self.port_manager.get_mappings()

        self.assertEqual(result, mappings)
        self.client.get_mappings.assert_called_once_with(refresh=False)

    def test_check_if_port_is_mapped(self):
        """
        Tests checking whether a port is mapped.
        """

        self.client.check_is_forwarded.return_value = True

        result = self.port_manager.check_if_port_is_mapped(
            port=25565,
            protocol="TCP",
        )

        self.assertTrue(result)
        self.client.check_is_forwarded.assert_called_once_with(
            internal_port=25565,
            external_port=25565,
            remote_host="",
            internal_host="192.168.1.100",
            protocol="TCP",
        )

    def test_check_if_port_is_not_mapped(self):
        """
        Tests that checking an unmapped port returns False.
        """

        self.client.check_is_forwarded.return_value = False

        result = self.port_manager.check_if_port_is_mapped(
            port=25565,
            protocol="TCP",
        )

        self.assertFalse(result)
