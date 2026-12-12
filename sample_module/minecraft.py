"""
Module main class for generating Minecraft Vanilla servers.

Author: Quintin Dunn
Date: 09/09/2026
"""

import datetime
import json
import logging
import time

from typing import TYPE_CHECKING, Callable

import requests

from QuickServe.Database.users import UserModel
from QuickServeModuleLibrary.audit import AuditCreateInstance, AuditSimpleBackupForced
from QuickServeModuleLibrary.process import ManagedProcess
from QuickServeModuleLibrary.simple_backups import SimpleBackup, BackupOptions
from QuickServeModuleLibrary.simple_controller import SimpleControllerProcessManager
from QuickServeModuleLibrary.decorators import (
    page,
    action,
    on_instance_duplicate,
    on_quickserve_load,
    on_quickserve_shutdown,
    on_upnp_state_change,
)
from .audit import AuditConfigureServerMemory, AuditPlayerManagement
from .downloader import Downloader, VersionManifestReleaseTypeEnum
from .forms import (
    BanIp,
    BanPlayer,
    UnBanIP,
    UnBanPlayer,
    OpPlayer,
    DeOpPlayer,
    WhitelistPlayer,
    WhitelistRemove,
    KickPlayer,
    ServerConfiguration,
    BackupForm,
)
from .properties_parser import PropertiesParser

if TYPE_CHECKING:
    from QuickServe.FileSystem.modules import BaseModule
    from QuickServe.Driver.instance.base_instance import BaseInstance
    from QuickServe.Application.instances import InstanceManager
    from QuickServe.Runtimes.runtime_manager import RuntimeManager
    from QuickServe.Audit.audit import AuditManager
    from QuickServe.Driver.networking.upnp.module_interface import PortInterface

    from pathlib import Path

logger = logging.getLogger("minecraft-vanilla")


class Module:
    NAME: str = "Minecraft-Vanilla"
    VERSION: str = "0.1.0"
    QUICKSERVE_VERSION: str = "0.2.0"
    AUTHORS: list[dict] = [
        {"name": "Quintin Dunn", "github": "https://github.com/quintindunn"}
    ]
    DESCRIPTION: str = "Create a Minecraft Java Edition Vanilla Server!"
    SUPPORTED_OPERATING_SYSTEMS: list[str] = ["Darwin", "Linux"]

    module: "BaseModule"
    runtime_manager: "RuntimeManager"
    downloader: "Downloader"
    ws_send_callback: Callable

    simple_controller_process_manager: "SimpleControllerProcessManager"

    audit_manager: "AuditManager"

    def __init__(
        self,
        module: "BaseModule",
        runtime_manager: "RuntimeManager",
        audit_manager: "AuditManager",
        port_interface: "PortInterface",
    ):
        logger.info(f"Loading module: {self.NAME}")
        self.module = module
        self.downloader = Downloader()
        self.versions = [
            {
                "is_release": version.type == VersionManifestReleaseTypeEnum.release,
                "id": id_,
            }
            for id_, version in self.downloader.version_manifest.versions.items()
        ]
        self.runtime_manager = runtime_manager
        self.port_interface = port_interface

        self.simple_controller_process_manager = SimpleControllerProcessManager(
            self, audit_manager=audit_manager
        )

        self.backup = SimpleBackup(
            self,
            datetime.timedelta(minutes=25),
            options=BackupOptions(
                root_dir="server",
                backup_dir="backups",
                ignored_paths=["eula.txt", "logs/*", "world/session.lock"],
            ),
            pre_backup_fn=self.pre_backup,
            post_backup_fn=self.post_backup,
            max_stored_backups=250,
            max_total_backup_size=40 * 1024 * 1024 * 1024,
            audit_manager=audit_manager,
        )

        self.audit_manager = audit_manager

        self.create_instance_audit_log = AuditCreateInstance(self, audit_manager)

    @on_quickserve_shutdown
    def on_shutdown(self, instance: "BaseInstance"):
        proc = self.simple_controller_process_manager.get_process(instance)
        if proc and proc.is_alive():
            logger.info(f"Shutting down process for %s", instance.uuid)
            proc.terminate()

            while proc.is_alive():
                time.sleep(0.1)

    @staticmethod
    def get_ports(instance: "BaseInstance") -> list[int]:
        server_properties_location = (
            instance.working_directory() / "server" / "server.properties"
        )
        if not server_properties_location.exists():
            return []
        parser = PropertiesParser(server_properties_location.resolve())

        try:
            value = parser["server-port"].value
            if value == "":
                return []
            elif not value.isnumeric():
                return []
            return [int(value)]
        except KeyError:
            return []

    @staticmethod
    def get_configuration(instance: "BaseInstance"):
        cwd = instance.working_directory()
        configuration_path = cwd / "configuration.json"

        with configuration_path.open("r") as f:
            return json.load(f)

    def pre_backup(self, instance: "BaseInstance"):
        proc = self.simple_controller_process_manager.get_process(instance)
        if proc and proc.is_alive():
            self.execute_command(
                instance=instance, args=["say", "Backing", "up", "server..."]
            )

    def post_backup(self, instance: "BaseInstance", file_path: Path):
        proc = self.simple_controller_process_manager.get_process(instance)
        if proc and proc.is_alive():
            self.execute_command(instance=instance, args=["say", "Backup", "complete!"])

    @on_upnp_state_change
    def set_forwarding_rules(self, instance: "BaseInstance"):
        logger.info("Updating forwarding rules")
        proc = self.simple_controller_process_manager.get_process(instance)

        if instance.upnp_enabled:
            for port in self.get_ports(instance=instance):
                if proc and proc.is_alive():
                    self.port_interface.request_port(
                        instance=instance,
                        port=port,
                        description=f"Instance {instance.uuid}",
                    )
                else:
                    self.port_interface.free_port(instance=instance, port=port)
        else:
            for port in self.get_ports(instance=instance):
                self.port_interface.free_port(instance=instance, port=port)

    @page(page_name="about")
    def about(self, *_, **__) -> str:
        """HTML about for the page"""

        asset = self.module.get_resource_path("about.html")
        with open(asset, "r") as f:
            return f.read()

    @page(page_name="create")
    def create(self, *_, **__) -> tuple[str, dict]:
        """HTML create for the page"""

        asset = self.module.get_resource_path("create.html")
        with open(asset, "r") as f:
            return f.read(), {"versions": self.versions}

    @action
    def install(self, instances: "InstanceManager", **kwargs):
        """
        Installation action
        :param instances: InstanceManager reference, used for record insertion
        :param kwargs: Required Kwargs:
        - minecraft-version: A valid Minecraft version, listed in Minecraft version manifest v2
        (https://piston-meta.mojang.com/mc/game/version_manifest_v2.json)
        - instance-name: The name of the instance being created.
        :return: The routing to the 'about' page, response code 302.
        """
        assert "minecraft-version" in kwargs
        assert "instance-name" in kwargs

        minecraft_version = kwargs["minecraft-version"]
        instance_name = kwargs["instance-name"]

        logger.info(
            f"Installing new minecraft-vanilla instance with version {kwargs['minecraft-version']} with name {kwargs['instance-name']}"
        )

        manifest = self.downloader.get_release_manifest(id_=minecraft_version)
        jar_url = manifest.server.url
        java_major = manifest.java.major_version

        instance = instances.new_instance(
            module_name=self.NAME, instance_name=instance_name
        )
        self.create_instance_audit_log.log(instance)
        cwd = instance.working_directory()

        with open(cwd / "configuration.json", "w") as f:
            json.dump(
                {
                    "jre-version": java_major,
                    "minecraft-version": minecraft_version,
                    "xms": "4G",
                    "xmx": "4G",
                },
                f,
            )

        server_dir = cwd / "server"
        self.module.workspace.ensure_directory(server_dir)

        with open(server_dir / "server.jar", "wb") as f:
            request = requests.get(
                jar_url,
                stream=True,
                headers={
                    "User-Agent": f"QuickServe/{self.module.qs_version_real} (https://github.com/quintindunn/QuickServe; mailto:dunnquintin07@gmail.com)"
                },
            )
            request.raise_for_status()

            for chunk in request.iter_content(chunk_size=1024 * 1024 * 10):
                f.write(chunk)

        with open(server_dir / "eula.txt", "w") as f:
            f.write("eula=true")

        return "start", 302, instance

    def _migration_01(self, instance: "BaseInstance"):
        """
        Migrates instance from v0.0.1 to v0.0.2
        :param instance: The instance being migrated
        :return:
        """

        cwd = instance.working_directory()
        jre_requirements_path = cwd / "jre-requirements"
        if jre_requirements_path.exists():
            with jre_requirements_path.open(mode="r") as f:
                jre_version = int(f.read())
        else:
            return

        configuration_path = cwd / "configuration.json"
        configuration = {}

        if configuration_path.exists():
            configuration = self.get_configuration(instance=instance)

        configuration["jre-version"] = jre_version
        configuration["minecraft-version"] = "UNKNOWN"
        configuration["xmx"] = "4G"
        configuration["xms"] = "4G"

        with configuration_path.open(mode="w") as f:
            json.dump(configuration, f)

        jre_requirements_path.unlink(missing_ok=True)

    def _post_migration_patches(self, instance: "BaseInstance"):
        configuration = self.get_configuration(instance=instance)

        changed = False

        if configuration.get("xmx") is None or configuration.get("xms") is None:
            configuration["xmx"] = "4G"
            configuration["xms"] = "4G"
            changed = True

        if changed:
            with open(instance.working_directory() / "configuration.json", "w") as f:
                json.dump(configuration, f)

    def _load_backwards_compatability(self, instance: "BaseInstance"):
        migrations: list[Callable[["BaseInstance"], None]] = [
            self._migration_01,
            self._post_migration_patches,
        ]

        for migration in migrations:
            migration(instance)

    def build_process(
        self,
        instance: "BaseInstance",
        send_callback: Callable,
    ):
        self._load_backwards_compatability(instance=instance)

        configuration = self.get_configuration(instance=instance)

        java_executable = self.runtime_manager.get_java_executable(
            configuration.get("jre-version", 8), "jre"
        )

        command = [
            java_executable,
            f"-Xmx{configuration.get('xmx')}",
            f"-Xms{configuration.get('xms')}",
            "-jar",
            "./server.jar",
            "nogui",
        ]
        process = ManagedProcess(
            command=command,
            base_module=self.module,
            root_dir=instance.working_directory() / "server",
            history_buffer_flush_interval=20,
            custom_stop_command="stop",
            on_start=lambda: self.set_forwarding_rules(instance=instance),
            on_stop=lambda: self.set_forwarding_rules(instance=instance),
        )
        process.on_stderr(send_callback)
        process.on_stdout(send_callback)

        self.backup.submit_instance(instance=instance)
        return process

    @on_instance_duplicate
    def on_instance_duplicate(
        self, old_instance: "BaseInstance", new_instance: "BaseInstance"
    ):
        logger.info(f"Cloning instance {old_instance.uuid} to {new_instance.uuid}")

    def on_message(self, msg: str, instance: "BaseInstance", user: "UserModel") -> None:
        self.simple_controller_process_manager.on_message(
            msg=msg, instance=instance, user=user
        )

    @on_quickserve_load
    def on_quickserve_load(self, instance: "BaseInstance"):
        logger.info(f"Loaded instance {instance.uuid}-{instance.instance_name}")

    @page(instance_specific=True, page_name="start")
    def start(
        self, instance: "BaseInstance", send_callback: Callable
    ) -> tuple[str, dict]:
        asset = self.module.get_resource_path("start.html")

        if not self.simple_controller_process_manager.has_instance(instance=instance):
            self.simple_controller_process_manager.register(
                instance=instance,
                process=self.build_process(
                    instance=instance, send_callback=send_callback
                ),
            )
        with open(asset, "r") as f:
            return f.read(), {"versions": self.versions}

    @page(instance_specific=True, page_name="file manager")
    def filesystem(self, instance: "BaseInstance", *args, **kwargs):
        asset = self.module.get_resource_path("filesystem.html")

        with open(asset, "r") as f:
            return f.read(), dict()

    @page(instance_specific=True, page_name="Player Management")
    def player_management(self, instance: "BaseInstance", *args, **kwargs):
        asset = self.module.get_resource_path("management.html")

        context = {
            "forms": {
                "ban_player": BanPlayer(
                    action_name="ban-player-action", instance_uuid=str(instance.uuid)
                ).compile(submit_text="Ban Player"),
                "ban_ip": BanIp(
                    action_name="ban-ip-action", instance_uuid=str(instance.uuid)
                ).compile(submit_text="Ban IP"),
                "unban_player": UnBanPlayer(
                    action_name="unban-player-action", instance_uuid=str(instance.uuid)
                ).compile(submit_text="Unban Player"),
                "unban_ip": UnBanIP(
                    action_name="unban-ip-action", instance_uuid=str(instance.uuid)
                ).compile(submit_text="Unban IP"),
                "whitelist_add": WhitelistPlayer(
                    action_name="whitelist-add-action", instance_uuid=str(instance.uuid)
                ).compile(submit_text="Whitelist Player"),
                "whitelist_remove": WhitelistRemove(
                    action_name="whitelist-remove-action",
                    instance_uuid=str(instance.uuid),
                ).compile(submit_text="Unwhitelist Player"),
                "op": OpPlayer(
                    action_name="op-action", instance_uuid=str(instance.uuid)
                ).compile(submit_text="OP player"),
                "deop": DeOpPlayer(
                    action_name="deop-action", instance_uuid=str(instance.uuid)
                ).compile(submit_text="DeOP player"),
                "kick": KickPlayer(
                    action_name="kick-action", instance_uuid=str(instance.uuid)
                ).compile(submit_text="Kick"),
            }
        }

        with open(asset, "r") as f:
            return f.read(), context

    def execute_command(self, instance: "BaseInstance", args: list[str]) -> bool:
        process = self.simple_controller_process_manager.get_process(instance=instance)
        if process is None:
            logger.warning("No process for instance %s!", instance.uuid)
            return False
        for arg in args:
            if " " in arg:
                logger.warning("Space in argument!")
                return False

        command = " ".join(args) + "\n"
        process.write(command.encode())
        return True

    @action(action_name="ban-player-action")
    def ban_player_action(self, instances: "InstanceManager", **kwargs):
        form = BanPlayer.response_from_request(kwargs)
        instance = instances.from_uuid(form.instance_uuid.response)

        command = ["ban", form.playerName.response]
        if form.banReason.response:
            command.append(form.banReason.response)

        logger.info(
            "Command %s - %s", repr(command), self.execute_command(instance, command)
        )
        AuditPlayerManagement(self, self.audit_manager).log(
            instance, "ban", form.playerName.response
        )

        return "Player Management", 302, instance

    @action(action_name="ban-ip-action")
    def ban_ip_action(self, instances: "InstanceManager", **kwargs):
        form = BanIp.response_from_request(kwargs)
        instance = instances.from_uuid(form.instance_uuid.response)

        command = ["ban-ip", form.ip.response]
        if form.banReason.response:
            command.append(form.banReason.response)

        logger.info(
            "Command %s - %s", repr(command), self.execute_command(instance, command)
        )
        AuditPlayerManagement(self, self.audit_manager).log(
            instance, "ban-ip", form.ip.response
        )

        return "Player Management", 302, instance

    @action(action_name="unban-player-action")
    def unban_player_action(self, instances: "InstanceManager", **kwargs):
        form = UnBanPlayer.response_from_request(kwargs)
        instance = instances.from_uuid(form.instance_uuid.response)

        command = ["pardon", form.playerName.response]
        logger.info(
            "Command %s - %s", repr(command), self.execute_command(instance, command)
        )
        AuditPlayerManagement(self, self.audit_manager).log(
            instance, "pardon", form.playerName.response
        )

        return "Player Management", 302, instance

    @action(action_name="unban-ip-action")
    def unban_ip_action(self, instances: "InstanceManager", **kwargs):
        form = UnBanIP.response_from_request(kwargs)
        instance = instances.from_uuid(form.instance_uuid.response)

        command = ["pardon-ip", form.ip.response]
        logger.info(
            "Command %s - %s", repr(command), self.execute_command(instance, command)
        )
        AuditPlayerManagement(self, self.audit_manager).log(
            instance, "pardon-ip", form.ip.response
        )

        return "Player Management", 302, instance

    @action(action_name="whitelist-add-action")
    def whitelist_add_action(self, instances: "InstanceManager", **kwargs):
        form = WhitelistPlayer.response_from_request(kwargs)
        instance = instances.from_uuid(form.instance_uuid.response)

        command = ["whitelist", "add", form.username.response]
        logger.info(
            "Command %s - %s", repr(command), self.execute_command(instance, command)
        )
        AuditPlayerManagement(self, self.audit_manager).log(
            instance, "whitelist add", form.username.response
        )

        return "Player Management", 302, instance

    @action(action_name="whitelist-remove-action")
    def whitelist_remove_action(self, instances: "InstanceManager", **kwargs):
        form = WhitelistRemove.response_from_request(kwargs)
        instance = instances.from_uuid(form.instance_uuid.response)

        command = ["whitelist", "remove", form.username.response]
        logger.info(
            "Command %s - %s", repr(command), self.execute_command(instance, command)
        )
        AuditPlayerManagement(self, self.audit_manager).log(
            instance, "whitelist remove", form.username.response
        )

        return "Player Management", 302, instance

    @action(action_name="op-action")
    def op_player_action(self, instances: "InstanceManager", **kwargs):
        form = OpPlayer.response_from_request(kwargs)
        instance = instances.from_uuid(form.instance_uuid.response)

        command = ["op", form.username.response]
        logger.info(
            "Command %s - %s", repr(command), self.execute_command(instance, command)
        )
        AuditPlayerManagement(self, self.audit_manager).log(
            instance, "op", form.username.response
        )

        return "Player Management", 302, instance

    @action(action_name="deop-action")
    def deop_player_action(self, instances: "InstanceManager", **kwargs):
        form = DeOpPlayer.response_from_request(kwargs)
        instance = instances.from_uuid(form.instance_uuid.response)

        command = ["deop", form.username.response]
        logger.info(
            "Command %s - %s", repr(command), self.execute_command(instance, command)
        )
        AuditPlayerManagement(self, self.audit_manager).log(
            instance, "deop", form.username.response
        )

        return "Player Management", 302, instance

    @action(action_name="kick-action")
    def kick_player_action(self, instances: "InstanceManager", **kwargs):
        form = KickPlayer.response_from_request(kwargs)
        instance = instances.from_uuid(form.instance_uuid.response)

        command = ["kick", form.username.response]
        if form.kickReason.response:
            command.append(form.kickReason.response)
        logger.info(
            "Command %s - %s", repr(command), self.execute_command(instance, command)
        )

        AuditPlayerManagement(self, self.audit_manager).log(
            instance, "kick", form.username.response
        )

        return "Player Management", 302, instance

    @page(instance_specific=True, page_name="Server Configuration")
    def server_configuration(self, instance: "BaseInstance", *args, **kwargs):
        context = {
            "configuration_form": ServerConfiguration(
                action_name="server-configuration-action",
                instance_uuid=str(instance.uuid),
            ).compile("Update Configuration (Server restart required)")
        }
        asset = self.module.get_resource_path("configuration.html")

        with open(asset, "r") as f:
            return f.read(), context

    @action(action_name="server-configuration-action")
    def configure_server(self, instances: "InstanceManager", **kwargs):
        form = ServerConfiguration.response_from_request(kwargs)
        instance = instances.from_uuid(form.instance_uuid.response)
        self._load_backwards_compatability(instance=instance)

        try:
            xmx = float(form.maxHeapSize.response)
            xms = float(form.minHeapSize.response)
        except ValueError:
            return "Server Configuration", 302, instance

        if xmx <= 0 or xms <= 0:
            return "Server Configuration", 302, instance

        if xms > xmx:
            return "Server Configuration", 302, instance

        xmx_arg = f"{int(float(xmx) * 1024)}M"
        xms_arg = f"{int(float(xms) * 1024)}M"

        configuration = self.get_configuration(instance=instance)

        configuration["xmx"] = xmx_arg
        configuration["xms"] = xms_arg

        AuditConfigureServerMemory(self, self.audit_manager).log(
            instance, xmx_arg, xms_arg
        )

        with open(instance.working_directory() / "configuration.json", "w") as f:
            json.dump(configuration, f)

        return "start", 302, instance

    @page(instance_specific=True, page_name="Backups")
    def backups(self, instance: "BaseInstance", *args, **kwargs):
        backups_path_relative = self.backup.backup_dir()
        backups_path_absolute = instance.working_directory() / backups_path_relative
        backups_path_absolute.mkdir(exist_ok=True)

        backup_form = BackupForm("backup-instance", instance_uuid=str(instance.uuid))

        context = {
            "backup_dir": str(backups_path_relative),
            "backup_form": backup_form.compile(with_submit=False),
        }
        asset = self.module.get_resource_path("backups.html")

        with open(asset, "r") as f:
            return f.read(), context

    @action(action_name="backup-instance")
    def backup_instance(self, instances: "InstanceManager", *args, **kwargs):
        form = BackupForm.response_from_request(kwargs)
        instance = instances.from_uuid(form.instance_uuid.response)
        self.backup.single_submit_instance(instance=instance, ignore_is_alive=True)
        AuditSimpleBackupForced(self, self.audit_manager).log(instance)

        return "Backups", 302, instance
