import logging
from typing import Callable, Any

from flask import Flask
from werkzeug import Response

from QuickServe.Driver.shutdown import Shutdown


from threading import Thread

from werkzeug.debug import DebuggedApplication
from werkzeug.middleware.shared_data import SharedDataMiddleware
from werkzeug.serving import (
    WSGIRequestHandler,
    make_server,
)

logger = logging.getLogger(__name__)


class FlaskServer:
    def __init__(
        self,
        app: Flask,
        host: str,
        port: int,
        shutdown_handler: "Shutdown",
        debug: bool = False,
        use_evalex: bool = True,
        threaded: bool = False,
        processes: int = 1,
        request_handler: type[WSGIRequestHandler] | None = None,
        static_files: dict[str, str | tuple[str, str]] | None = None,
        passthrough_errors: bool = False,
        ssl_context: Any = None,
    ):
        self.shutdown_handler = shutdown_handler

        if not isinstance(port, int):
            raise TypeError("port must be an integer")

        if static_files:
            app = SharedDataMiddleware(app, static_files)

        if debug:
            app = DebuggedApplication(app, evalex=use_evalex)
            app.trusted_hosts.append(host)

        self.server = make_server(
            host,
            port,
            app,
            threaded,
            processes,
            request_handler,
            passthrough_errors,
            ssl_context,
        )

        self.server.socket.set_inheritable(True)

        self.thread = Thread(
            target=self.server.serve_forever,
            daemon=True,
        )

    def start(self):
        self.server.log_startup()
        self.shutdown_handler.register_callback(self.stop)
        self.thread.start()

    def stop(self):
        logger.info("Received shutdown event!")
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
