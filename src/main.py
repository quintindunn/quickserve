"""
Main entry point for quickserve

Author: Quintin Dunn
Date: 09/09/2026
"""

import gzip
import sys
from datetime import datetime, timedelta
from threading import Thread

import logging
import time

import asyncio

from QuickServe.Driver.networking.upnp.module_interface import PortInterface
from QuickServe.Marketplace import Marketplace
from QuickServe.Marketplace.vendoring import initialize_quickserve_importer

QS_VERSION = "0.3.0"


def start_websocket(ws_server):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(ws_server.start())
    loop.stop()


def start_scheduler(scheduler_: "Scheduler"):
    scheduler_.runner_loop()


if __name__ == "__main__":
    from QuickServe.Audit.audit import AuditManager
    from QuickServe.Application.instances import InstanceManager

    from QuickServe.Database.database import create_database
    from QuickServe.Database.database import connect as db_connect
    from QuickServe.Database.database import initialize as db_initialize
    from QuickServe.Database.models import MODELS
    from QuickServe.Database.repositories import PeeweeInstanceManager

    from QuickServe.Web import create_app

    from QuickServe.FileSystem.config import Config
    from QuickServe.FileSystem.path_resolver import Workspace
    from QuickServe.FileSystem.plugins import PluginLoader

    from QuickServe.Driver.networking.websockets.websocket import WebsocketServer
    from QuickServe.Driver.networking.websockets.token_manager import (
        WebsocketTokenManager,
    )

    from QuickServe.Driver.networking.upnp.port_manager import PortManager

    from QuickServe.Runtimes.runtime_manager import RuntimeManager

    from QuickServe.Common.search import Search

    from QuickServe.Scheduler.scheduler import Scheduler

    from QuickServe.Driver.shutdown import Shutdown

    from QuickServe.Web.server import FlaskServer

    logging.getLogger("websockets.server").setLevel(logging.ERROR)
    logging.getLogger(
        "QuickServe.Driver.networking.websockets.websocket_handlers"
    ).setLevel(logging.INFO)
    logging.getLogger("QuickServe.Driver.networking.websockets.websocket").setLevel(
        logging.INFO
    )
    logging.getLogger("QuickServeModuleLibrary.simple_controller").setLevel(
        logging.INFO
    )
    logging.getLogger("peewee").setLevel(
        logging.INFO
    )

    workspace = Workspace()

    log_folder = workspace.root / "logs"

    log_folder.mkdir(exist_ok=True)

    log_path = log_folder / "log-latest.txt"

    if log_path.exists() and log_path.is_file():
        stat = log_path.stat()
        created = datetime.fromtimestamp(getattr(stat, "st_birthtime", stat.st_mtime))

        with open(log_path, "rb") as f:
            compressed = gzip.compress(f.read())

        archive_path = log_folder / f"{created.isoformat().replace(':', '-')}.txt.gz"

        with open(archive_path, "wb") as f:
            f.write(compressed)

        log_path.unlink()

    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(log_path, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )

    shutdown_handler = Shutdown()

    scheduler = Scheduler(shutdown_handler=shutdown_handler)

    runtime_manager = RuntimeManager(workspace=workspace)

    config = Config(workspace=workspace)

    initialize_quickserve_importer(workspace=workspace)
    marketplace = Marketplace(
        workspace=workspace,
        mode=config.driver.manifest_mode,
        manifest_dev_url=config.driver.manifest_dev_url,
        manifest_default_url=config.driver.manifest_default_url,
    )

    port_manager = PortManager(
        driver_settings=config.driver,
        scheduler=scheduler,
        shutdown_handler=shutdown_handler,
    )
    if config.driver.allow_upnp_forwarding:
        port_manager.enable_periodic_upnp_refresh(timedelta(minutes=5))

    port_interface = PortInterface(port_manager=port_manager)

    database = create_database(file_path=config.database.file_path)
    db_initialize(database=database)
    db_connect(database=database)
    database.create_tables(models=MODELS)

    audit_manager = AuditManager()

    plugin_loader = PluginLoader(
        workspace=workspace,
        runtime_manager=runtime_manager,
        config=config,
        scheduler=scheduler,
        qs_version=QS_VERSION,
        audit_manager=audit_manager,
        port_interface=port_interface,
    )
    catalog = plugin_loader.load_all()

    instance_manager = InstanceManager(
        catalog=catalog,
        workspace=workspace,
        repository=PeeweeInstanceManager(),
        shutdown_handler=shutdown_handler,
    )

    search_engine = Search(catalog=catalog, instance_manager=instance_manager)
    search_engine.update_all()

    websocket_token_manager = WebsocketTokenManager(config=config)
    websocket_server = WebsocketServer(
        config=config.web,
        instance_manager=instance_manager,
        token_manager=websocket_token_manager,
        shutdown_handler=shutdown_handler,
    )

    Thread(
        target=start_websocket,
        args=(websocket_server,),
        daemon=True,
    ).start()

    Thread(
        target=start_scheduler,
        args=(scheduler,),
        daemon=True,
    ).start()

    app = create_app(
        config=config,
        catalog=catalog,
        instance_manager=instance_manager,
        websocket_server=websocket_server,
        search_engine=search_engine,
        token_manager=websocket_token_manager,
        audit_manager=audit_manager,
        marketplace_manager=marketplace,
        plugin_loader=plugin_loader,
        workspace=workspace,
    )

    flask_server = FlaskServer(
        app=app,
        host=config.web.website_host,
        port=config.web.website_port,
        debug=config.web.website_debug,
        shutdown_handler=shutdown_handler,
    )
    flask_server.start()

    while not shutdown_handler.shutdown_event.is_set():
        time.sleep(1)
