"""
Tests websocket handlers

Author: Quintin Dunn
Date: 10/08/2026
"""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from QuickServe.Driver.networking.websockets import websocket_handlers

UUID = "b92cea29-b309-401e-a878-161ada76f2f4"


class TestWebsocketHandler(unittest.IsolatedAsyncioTestCase):
    """
    Tests the websocket message handlers
    """

    def setUp(self):
        self.server = MagicMock()
        self.connection = MagicMock()
        self.connection.remote_address = ("127.0.0.1", 54321)

        self.module = MagicMock()
        self.instance = SimpleNamespace(base_module=SimpleNamespace(module=self.module))

        self.server.get_instance_manager.return_value.from_uuid.return_value = (
            self.instance
        )

    async def test_instance_handler(self):
        """
        Tests that the instance handler properly forwards messages
        """

        messages = ["token", "hello", "world"]

        async def receive_messages():
            for message in messages:
                yield message

        self.connection.__aiter__.side_effect = receive_messages

        with patch.object(websocket_handlers, "InstanceWebsocketConnection"):
            await websocket_handlers.instance_handler(
                self.server, self.connection, UUID
            )

        self.server.register_instance.assert_called_once()
        self.server.get_instance_manager.return_value.from_uuid.assert_called_once_with(
            UUID
        )

        self.assertEqual(
            [
                unittest.mock.call(message, self.instance, unittest.mock.ANY)
                for message in messages[1:]
            ],
            self.module.on_message.call_args_list,
        )

    async def test_instance_handler_without_on_message(self):
        """
        Tests that only that the handler only forwards messages to instances with a message handler.
        """

        del self.module.on_message

        async def receive_messages():
            yield "hello"
            yield "world"

        self.connection.__aiter__.side_effect = receive_messages

        with patch.object(websocket_handlers, "InstanceWebsocketConnection"):
            await websocket_handlers.instance_handler(
                self.server, self.connection, UUID
            )

        self.server.register_instance.assert_called_once()
