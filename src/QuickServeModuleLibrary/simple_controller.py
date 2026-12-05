"""
Helper class for routing websocket messages between the ManagedProcess, and the websocket.

Author: Quintin Dunn
Date: 10/01/2026
"""

import json
import logging

from typing import TYPE_CHECKING, Callable

from QuickServe.Audit.audit import AuditManager
from QuickServe.Database.users import UserModel
from QuickServe.contracts import Module
from .audit import (
    AuditSimpleControllerStart,
    AuditSimpleControllerStop,
    AuditSimpleControllerKill,
    AuditSimpleControllerCommand,
)

if TYPE_CHECKING:
    from .process import ManagedProcess
    from QuickServe.Driver.instance.base_instance import BaseInstance
    from uuid import UUID

logger = logging.getLogger(__name__)


class SimpleControllerProcessManager:
    """
    Helper class to aid in routing websocket messages between ManagedProcess and the websocket.
    """

    _instance_process_map: dict["UUID", "ManagedProcess"]
    audit_manager: "AuditManager"
    module: "Module"

    def __init__(self, module: "Module", audit_manager: "AuditManager"):
        """
        Instantiated the SimpleControllerProcessManager
        """

        self.audit_manager = audit_manager
        self.module = module
        self._instance_process_map = dict()

        def module_cleanup(instance: "BaseInstance"):
            process = self.get_process(instance)

            if process is None or not process.is_alive():
                return

            logger.info("Killing process %d", process.pid)
            process.kill()

        setattr(module, "QS_INTERNAL_SIMPLE_PROCESS_MANAGER", self)

        setattr(
            module,
            "QS_INTERNAL_SIMPLE_PROCESS_MANAGER_INSTANCE_DELETE",
            staticmethod(module_cleanup),
        )

    def get_process(self, instance: "BaseInstance") -> ManagedProcess | None:
        if not self.has_instance(instance):
            return None

        return self._instance_process_map[instance.uuid]

    def has_instance(self, instance: "BaseInstance") -> bool:
        """
        Checks if the manager has an instance's process made.
        :param instance: The instance to check if is contained in SimpleControllerProcessManager.
        :return: bool True if the instance is stored in the manager.
        """

        return instance.uuid in self._instance_process_map

    def register(self, instance: "BaseInstance", process: "ManagedProcess") -> None:
        """
        Registers a process in the manager.

        if there's an existing registration, it will attempt to kill it, and then overwrite it.

        :param instance: The instance for the process.
        :param process: The process to manage.
        :return: None
        """

        if self.has_instance(instance):
            existing = self._instance_process_map[instance.uuid]
            if existing.is_alive():
                existing.terminate()

        self._instance_process_map[instance.uuid] = process

    def on_message(self, msg: str, instance: "BaseInstance", user: "UserModel") -> bool:
        """
        Handles websocket messages
        :param msg: The websocket message
        :param instance: The instance corresponding to the message
        :param user: The user sending the message
        :return: True if the message was for a SimpleController, else False.
        """

        logger.debug(f"New message for instance {instance.uuid}")
        msg = json.loads(msg)
        is_simple_controller = msg.get("isSimpleController") == True
        if not is_simple_controller:
            return False

        msg_type = msg.get("type")

        process = self._instance_process_map.get(instance.uuid)

        if msg_type == "start":
            self._on_start(instance=instance, user=user)
        elif msg_type == "history":
            self._on_history(instance=instance)
        elif msg_type == "queryAlive":
            self._on_query_alive(instance=instance)
        elif (process is None) or (not process.is_alive()):
            logger.debug("Not continuing checks, process it dead or non-existent.")
            return True
        elif msg_type == "stop":
            self._on_stop(instance=instance, user=user)
        elif msg_type == "kill":
            self._on_kill(instance=instance, user=user)
        elif msg_type == "command":
            self._on_command(instance=instance, command=msg.get("raw"), user=user)
        else:
            logger.warning(f"Unknown message type {msg_type}")

        return True

    def _on_query_alive(self, instance: "BaseInstance"):
        """
        Called when the websocket sends the process a `queryAlive` command, responds with if the process is alive.

        :param instance: The instance which holds the process.
        :return: None
        """

        process: "ManagedProcess" = self._instance_process_map[instance.uuid]
        message = "alive" if process.is_alive() else "dead"

        for callback in process.get_stdout_callbacks():
            callback(json.dumps({"type": "process-status", "value": message}).encode())

    def _on_start(self, instance: "BaseInstance", user: "UserModel") -> None:
        """
        Called when the websocket sends the process a `start` command, starts the process.

        :param instance: The instance which holds the process.
        :param user: The user performing the action.
        :return: None
        """

        process: "ManagedProcess" = self._instance_process_map[instance.uuid]
        logger.info(f"Starting process {instance.uuid}")
        if process.proc is None or not process.is_alive():
            AuditSimpleControllerStart(self.module, self.audit_manager).log(
                instance, user=user
            )
            process.start()
            return

        logger.info(f"Process already started {instance.uuid}")

    def _on_stop(self, instance: "BaseInstance", user: "UserModel"):
        """
        Called when the websocket sends the process a `stop` command, stops the process.

        :param instance: The instance which holds the process.
        :param user: The user performing the action
        :return: None
        """

        process: "ManagedProcess" = self._instance_process_map[instance.uuid]
        logger.info(f"Stopping process for {instance.uuid}")
        if process.is_alive():
            AuditSimpleControllerStop(self.module, self.audit_manager).log(
                instance, user=user
            )
            process.terminate()
        logger.info(f"Process already dead {instance.uuid}")

    def _on_kill(self, instance: "BaseInstance", user: "UserModel"):
        """
        Called when the websocket sends the process a `kill` command, kills the process.

        :param instance: The instance which holds the process.
        :param user: The user performing the action
        :return: None
        """

        process: "ManagedProcess" = self._instance_process_map[instance.uuid]
        logger.info(f"Killing process {instance.uuid}")
        if process.is_alive():
            AuditSimpleControllerKill(self.module, self.audit_manager).log(
                instance, user=user
            )
            process.kill()
        logger.info(f"Process already dead {instance.uuid}")

    def _on_command(self, instance: "BaseInstance", command: str, user: "UserModel"):
        """
        Called when the websocket sends the process a `command` command, sends the process the command to stdin.

        :param instance: The instance which holds the process.
        :param command: The command to send to the stdin of the process.
        :param user: The user performing the action.
        :return: None
        """

        logger.info(
            f"Sending command {command[:32]}{'...' if len(command) > 32 else ''} to process {instance.uuid}"
        )
        process: "ManagedProcess" = self._instance_process_map[instance.uuid]
        if not process.is_alive():
            return
        AuditSimpleControllerCommand(self.module, self.audit_manager).log(
            instance, user=user, command=command
        )
        process.write(command.encode())

    def _on_history(self, instance: "BaseInstance") -> None:
        """
        Called when the websocket sends the process a `history` command, sends the process history to the client.

        :param instance: The instance which holds the process.
        :return: None
        """
        process = self._instance_process_map.get(instance.uuid)
        if process is None:
            return

        terminal_history = process.get_terminal_history()

        for stdio_type, line in terminal_history:
            if stdio_type == b"stdout" or stdio_type == b"stdin":
                for callback in process.get_stdout_callbacks():
                    callback(
                        json.dumps({"type": "stdout", "value": line.decode()}).encode()
                    )
            elif stdio_type == b"stderr":
                for callback in process.get_stderr_callbacks():
                    callback(
                        json.dumps({"type": "stderr", "value": line.decode()}).encode()
                    )
