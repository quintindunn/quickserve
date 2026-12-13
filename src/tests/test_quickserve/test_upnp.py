"""
Tests the UPnP Client.

Author: Quintin Dunn
Date: 12/13/2026
"""

import unittest
from datetime import timedelta
from unittest.mock import MagicMock, patch, call

from QuickServe.Driver.networking.upnp.upnp import (
    UPnPClient,
    UPnPMapping,
    UPnPDisabled,
    NoInternetGatewayDeviceFound,
    UPNP_MAPPING_PREFIX,
)


class TestUPnPClient(unittest.TestCase):
    """
    Tests the UPnPClient.
    """

    def setUp(self):
        self.settings = MagicMock()
        self.settings.allow_upnp_forwarding = True

        self.scheduler = MagicMock()
        self.shutdown_handler = MagicMock()

        self.upnp_patcher = patch("QuickServe.Driver.networking.upnp.upnp.UPnP")
        self.mock_upnp = self.upnp_patcher.start()
        self.addCleanup(self.upnp_patcher.stop)

        self.client = self.mock_upnp.return_value
        self.client.discover.return_value = 1
        self.client.getgenericportmapping.return_value = None

        self.upnp = UPnPClient(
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

    def make_router_mapping(self, **kwargs):
        defaults = (
            25565,
            "TCP",
            ("192.168.1.100", 25565),
            UPNP_MAPPING_PREFIX + "Minecraft",
            0,
            "",
        )
        values = list(defaults)

        for key, value in kwargs.items():
            index = {
                "external_port": 0,
                "protocol": 1,
                "internal_host": 2,
                "internal_port": 2,
                "description": 3,
                "remote_host": 5,
            }[key]

            if key == "internal_host":
                values[2] = (value, values[2][1])
            elif key == "internal_port":
                values[2] = (values[2][0], value)
            elif key == "description":
                values[3] = value
            else:
                values[index] = value

        return tuple(values)

    def test_no_gateway_found(self):
        """
        Tests that initialization raises an exception when no IGD is discovered.
        """

        self.client.discover.return_value = 0

        with self.assertRaises(NoInternetGatewayDeviceFound):
            UPnPClient(
                self.settings,
                self.scheduler,
                self.shutdown_handler,
            )

    def test_select_igd_disabled(self):
        """
        Tests that selecting an IGD is prevented when UPnP forwarding is disabled.
        ** mostly tests the @require_upnp decorator **
        """

        self.settings.allow_upnp_forwarding = False

        with self.assertRaises(UPnPDisabled):
            self.upnp._select_igd()

    def test_get_mappings_cached(self):
        """
        Tests that cached mappings are returned without querying the IGD.
        """

        mapping = self.make_mapping()
        self.upnp._mappings = [mapping]

        self.client.getgenericportmapping.reset_mock()

        result = self.upnp.get_mappings()

        self.assertEqual(result, [mapping])
        self.client.getgenericportmapping.assert_not_called()

    def test_get_mappings_refresh(self):
        """
        Tests that refreshing mappings retrieves and caches existing QuickServe mappings from the IGD.
        """

        router_mapping = self.make_router_mapping()

        self.client.getgenericportmapping.side_effect = [
            router_mapping,
            None,
        ]

        mappings = self.upnp.get_mappings(refresh=True)

        self.assertEqual(len(mappings), 1)
        self.assertEqual(
            mappings[0],
            self.make_mapping(),
        )

    def test_get_mappings_ignores_other_applications(self):
        """
        Tests that mappings not belonging to QuickServe are ignored.
        """

        self.client.getgenericportmapping.side_effect = [
            self.make_router_mapping(description="FooBar"),
            None,
        ]

        mappings = self.upnp.get_mappings(refresh=True)

        self.assertEqual(mappings, [])

    def test_get_mappings_multiple(self):
        """
        Tests that refreshing mappings correctly retrieves multiple QuickServe mappings.
        """

        first = self.make_router_mapping()
        second = self.make_router_mapping(
            external_port=25566,
            internal_port=25566,
            description=UPNP_MAPPING_PREFIX + "AnotherServer",
        )

        self.client.getgenericportmapping.side_effect = [
            first,
            second,
            None,
        ]

        mappings = self.upnp.get_mappings(refresh=True)

        self.assertEqual(len(mappings), 2)
        self.assertEqual(mappings[0].external_port, 25565)
        self.assertEqual(mappings[1].external_port, 25566)

    def test_add_mapping(self):
        """
        Tests that a TCP mapping is registered properly.
        """

        mapping = self.make_mapping()

        self.upnp.add_mapping(mapping)

        self.client.addportmapping.assert_called_once_with(
            25565,
            "TCP",
            "192.168.1.100",
            25565,
            UPNP_MAPPING_PREFIX + "Minecraft",
            "",
        )

        self.assertIn(mapping, self.upnp._mappings)

    def test_add_mapping_udp(self):
        """
        Tests that a UDP mapping is registered properly.
        """

        mapping = self.make_mapping(protocol="UDP")

        self.upnp.add_mapping(mapping)

        self.client.addportmapping.assert_called_once_with(
            25565,
            "UDP",
            "192.168.1.100",
            25565,
            UPNP_MAPPING_PREFIX + "Minecraft",
            "",
        )

    def test_remove_mapping(self):
        """
        Tests that removing a mapping deletes it from the IGD and the local cache.
        """

        mapping = self.make_mapping()
        self.upnp._mappings.append(mapping)

        self.upnp.remove_mapping(mapping)

        self.client.deleteportmapping.assert_called_once_with(
            25565,
            "TCP",
        )

        self.assertNotIn(mapping, self.upnp._mappings)

    def test_remove_mapping_not_cached(self):
        """
        Tests that a mapping can be removed from the IGD even if it is not present in the local cache.
        """

        mapping = self.make_mapping()

        self.upnp.remove_mapping(mapping)

        self.client.deleteportmapping.assert_called_once_with(
            25565,
            "TCP",
        )

        self.assertEqual(self.upnp._mappings, [])

    def test_check_is_forwarded(self):
        """
        Tests that an existing mapping is correctly identified.
        """

        mapping = self.make_mapping()
        self.upnp._mappings = [mapping]

        self.assertTrue(
            self.upnp.check_is_forwarded(
                "",
                25565,
                "192.168.1.100",
                25565,
                "TCP",
            )
        )

    def test_check_is_forwarded_not_found(self):
        """
        Tests that a mapping that does not exist is correctly identified as not forwarded.
        """

        self.assertFalse(
            self.upnp.check_is_forwarded(
                "",
                25565,
                "192.168.1.100",
                25565,
                "TCP",
            )
        )

    def test_check_is_forwarded_wrong_remote_host(self):
        """
        Tests that mappings with a different remote host are not considered a match.
        """

        self.upnp._mappings = [self.make_mapping()]

        self.assertFalse(
            self.upnp.check_is_forwarded(
                "192.168.1.1",
                25565,
                "192.168.1.100",
                25565,
                "TCP",
            )
        )

    def test_check_is_forwarded_wrong_external_port(self):
        """
        Tests that mappings with a different external port are not considered a match.
        """

        self.upnp._mappings = [self.make_mapping()]

        self.assertFalse(
            self.upnp.check_is_forwarded(
                "",
                25566,
                "192.168.1.100",
                25565,
                "TCP",
            )
        )

    def test_check_is_forwarded_wrong_internal_host(self):
        """
        Tests that mappings with a different internal host are not considered a match.
        """

        self.upnp._mappings = [self.make_mapping()]

        self.assertFalse(
            self.upnp.check_is_forwarded(
                "",
                25565,
                "192.168.1.101",
                25565,
                "TCP",
            )
        )

    def test_check_is_forwarded_wrong_internal_port(self):
        """
        Tests that mappings with a different internal port are not considered a match.
        """

        self.upnp._mappings = [self.make_mapping()]

        self.assertFalse(
            self.upnp.check_is_forwarded(
                "",
                25565,
                "192.168.1.100",
                25566,
                "TCP",
            )
        )

    def test_check_is_forwarded_wrong_protocol(self):
        """
        Tests that mappings with a different protocol are not considered a match.
        """

        self.upnp._mappings = [self.make_mapping()]

        self.assertFalse(
            self.upnp.check_is_forwarded(
                "",
                25565,
                "192.168.1.100",
                25565,
                "UDP",
            )
        )

    def test_schedule_periodic_refreshes(self):
        """
        Tests that periodic mapping refreshes are scheduled using the specified interval and callback.
        """

        interval = timedelta(minutes=5)

        self.upnp.schedule_periodic_refreshes(interval)

        self.scheduler.submit_recurring_job.assert_called_once()

        kwargs = self.scheduler.submit_recurring_job.call_args.kwargs

        self.assertEqual(kwargs["interval"], interval)
        self.assertEqual(kwargs["func"], self.upnp._update_mappings)

        self.assertGreaterEqual(
            kwargs["initial_start_time"].timestamp(),
            0,
        )

    def test_clear_mappings(self):
        """
        Tests that all QuickServe mappings are removed from the IGD and local cache.
        """

        self.client.getgenericportmapping.side_effect = [
            self.make_router_mapping(),
            self.make_router_mapping(
                external_port=25566,
                internal_port=25566,
            ),
            None,
        ]

        self.upnp._clear_mappings()

        self.assertEqual(
            self.client.deleteportmapping.call_args_list,
            [
                call(25565, "TCP"),
                call(25566, "TCP"),
            ],
        )

        self.assertEqual(self.upnp._mappings, [])
