"""
The module blueprint for installed modules

Author: Quintin Dunn
Date: 09/09/2026
"""

import base64
import logging
import os.path
import shutil

from flask import (
    Blueprint,
    current_app,
    render_template_string,
    url_for,
    send_file,
    request,
    redirect,
)
from flask.typing import ResponseReturnValue
from werkzeug.utils import secure_filename

from QuickServe.Common.search import Search
from QuickServe.Database.instances import InstanceModel
from QuickServe.Driver.networking.websockets.websocket import WebsocketServer
from QuickServe.Driver.instance.base_instance import BaseInstance
from QuickServe.FileSystem.plugins import ModuleCatalog
from QuickServe.contracts import Module
from QuickServe.Common.file_size_conversion import convert_size

from pathlib import Path

from typing import TYPE_CHECKING

from QuickServeModuleLibrary.audit import (
    AuditDeleteInstance,
    AuditRenameInstance,
    AuditDuplicateInstance,
    AuditSimpleFSSaveFile,
    AuditSimpleFSDeleteFile,
    AuditSimpleFSRenameFile,
    AuditSimpleFSDownloadFile,
    AuditSimpleFSCreateFile,
    AuditSimpleFSCreateFolder,
    AuditSimpleFSUploadFile,
)

if TYPE_CHECKING:
    from QuickServe.Application.instances import InstanceManager
    from QuickServeModuleLibrary.decorators import Page
    from QuickServe.Web import Registry


modules = Blueprint("modules", __name__, url_prefix="/module/")
instances = Blueprint("instances", __name__, url_prefix="/instance/")
instance_static = Blueprint("instancestatic", __name__, url_prefix="/instancestatic/")
modules.register_blueprint(instances)
modules.register_blueprint(instance_static)

logger = logging.getLogger(__name__)


# TODO: Add check for invalid page.
def _render_module_page(
    module_name: str,
    page: str,
    context: dict | None = None,
) -> ResponseReturnValue:
    """
    Helper function to render a module's pages, along with helper functions, and base context values.

    :param module_name: The name of the module being rendered.
    :param page: The page being rendered.
    :return: The rendered page.
    """
    catalog = current_app.extensions["quickserve.catalog"]

    request.module = module_name

    if context is None:
        context = dict()

    if module_name not in catalog:
        return (
            "<!DOCTYPE HTML>"
            "<html><head><title>404 Not Found!</title></head>"
            "<body><h1>Page not found!</h1></body></html>"
        )

    base_module = catalog.require(module_name)
    module = base_module.module

    websocket_server: "WebsocketServer" = current_app.extensions[
        "quickserve.websocket_server"
    ]

    pages: list[dict] = []

    if hasattr(module, "QS_INTERNAL_REGISTERED_PAGES"):
        for page_name, registered_page in module.QS_INTERNAL_REGISTERED_PAGES.items():
            if registered_page.instance_specific and "instance_uuid" not in context:
                continue
            pages.append({"name": page_name, "selected": page_name == page})

    ctx = {
        "module_name": module.NAME,
        "module_version": module.VERSION,
        "module_pages": pages,
        "websocket_host": websocket_server.host,
        "websocket_port": websocket_server.port,
        "page_name": page,
        "upnp_supported": current_app.extensions[
            "quickserve.driver_config"
        ].allow_upnp_forwarding,
    }

    if hasattr(module, "AUTHORS"):
        ctx["module_authors"] = module.AUTHORS

    if (
        not hasattr(module, "QS_INTERNAL_REGISTERED_PAGES")
        or page not in module.QS_INTERNAL_REGISTERED_PAGES
    ):
        raise ValueError(f"Module {module_name} doesn't have page {page}")

    page = module.QS_INTERNAL_REGISTERED_PAGES[page]
    if "instance_uuid" in context:
        ctx["isInstance"] = True
        instance = (
            InstanceModel.select()
            .where(InstanceModel.instance_uuid == context["instance_uuid"])
            .first()
        )
        ctx["instance_upnp_enabled"] = instance.upnp_forwarding

        def build_callback():
            def callback(message: str):
                return websocket_server.send_instance(context["instance_uuid"], message)

            return callback

        values = page(send_callback=build_callback())
    else:
        values = page()

    if isinstance(values, str):
        template = values

    elif isinstance(values, tuple):
        template, extra_ctx = values

        for key, value in extra_ctx.items():
            ctx[f"param_{key}"] = value

    else:
        template = "ERROR"

    for key, value in context.items():
        ctx[key] = value

    kwargs = {}

    registry = current_app.extensions["quickserve.template_registry"]
    if "instance_uuid" in context:
        for key, builder in registry.registered.items():
            kwargs[key] = builder(module_name, context["instance_uuid"])
    else:
        for key, builder in registry.registered.items():
            kwargs[key] = builder(module_name)

    return render_template_string(str(template), context=ctx, **kwargs)


@modules.route("/<module_name>")
def module_about(module_name: str) -> ResponseReturnValue:
    """
    Route for the about page returned from Module.about.

    :param module_name: The name of the module being rendered.
    :return: the rendered page.
    """
    return _render_module_page(module_name, "about")


@modules.route("/<module_name>/<page>")
def module_page(module_name: str, page: str) -> ResponseReturnValue:
    """
    Route for the custom pages registered in Module.PAGES.

    :param module_name: The name of the module being rendered.
    :param page: The page to render
    :return: The rendered page.
    """
    return _render_module_page(module_name, page=page)


def get_instance_from_db(uuid: str) -> "BaseInstance":
    return current_app.extensions["quickserve.instance_manager"].from_uuid(uuid)


@instances.route("/<uuid>/<page>")
def module_instance(uuid: str, page: str) -> ResponseReturnValue:
    instance = get_instance_from_db(uuid=uuid)
    working_dir = instance.working_directory()

    instance_size_raw = sum(
        f.stat().st_size for f in Path(working_dir).rglob("*") if f.is_file()
    )

    setattr(request, "instance", instance)
    ctx = {
        "instance_uuid": instance.uuid,
        "instance_name": instance.instance_name,
        "instance_size_raw": instance_size_raw,
        "instance_size_formatted": convert_size(instance_size_raw),
    }
    return _render_module_page(module_name=instance.module_name, page=page, context=ctx)


@modules.route("/resources/<module_name>/<filename>")
def resource(module_name: str, filename: str) -> ResponseReturnValue:
    """
    Route for serving resources within modules.

    :param module_name: The module that holds the resource.
    :param filename: The filename/path for the resource being rendered.
    :return: The resource being served.
    """
    catalog = current_app.extensions["quickserve.catalog"]
    module = catalog.require(module_name)

    file_path = module.get_resource_path(filename)

    return send_file(file_path)


@modules.route("/action/<module_name>/<method>", methods=["POST"])
def action(module_name: str, method: str) -> ResponseReturnValue:
    """
    Calls an action within a given module.

    ** Kwargs that are in the current request are passed into the action **
    :param module_name: The module that holds the action.
    :param method: The action being called.
    :return:
    """

    catalog = current_app.extensions["quickserve.catalog"]
    base_module = catalog.require(module_name)
    module: "Module" = base_module.module

    if not hasattr(module, "QS_INTERNAL_REGISTERED_ACTIONS"):
        return "500", 500

    actions = module.QS_INTERNAL_REGISTERED_ACTIONS  # noqa
    method = actions.get(method)

    if method is None:
        return "500", 500

    instance_manager = current_app.extensions["quickserve.instance_manager"]
    values = method(instance_manager, **request.form.to_dict())
    code = 302

    instance = None
    if isinstance(values, tuple) and len(values) >= 2 and isinstance(values[1], int):
        code = values[1]
        endpoint = values[0]
        if len(values) >= 3:
            instance = values[2]
            assert isinstance(instance, BaseInstance)
    elif isinstance(values, str):
        endpoint = values
    else:
        raise ValueError(f"Invalid response from action {module_name}.{action}")

    if instance is not None:
        url = url_for(
            "modules.instances.module_instance", uuid=instance.uuid, page=endpoint
        )
    else:
        url = url_for("modules.module_page", module_name=module.NAME, page=endpoint)
    return redirect(url, code=code)


def _get_working_dir(instance: BaseInstance, fs_root: str) -> Path:
    return (instance.working_directory() / fs_root).resolve()


def _get_path(
    instance: BaseInstance,
    filepath: str,
    fs_root: str,
    *,
    must_exist: bool = True,
    must_be_file: bool | None = None,
) -> Path | None:
    working_dir = _get_working_dir(instance, fs_root=fs_root)
    path = (working_dir / filepath.lstrip("/")).resolve()

    if not path.is_relative_to(working_dir):
        return None

    if must_exist and not path.exists():
        return None

    if must_be_file is True and not path.is_file():
        return None

    if must_be_file is False and not path.is_dir():
        return None

    return path


def _get_instance(uuid: str) -> BaseInstance:
    instance_manager: "InstanceManager" = current_app.extensions[
        "quickserve.instance_manager"
    ]
    return instance_manager.from_uuid(uuid)


@instance_static.route("/<uuid>/savefile/", methods=["POST"])
def instance_save_file(uuid: str):
    data = request.get_json()
    filepath = data.get("filepath")
    content = data.get("content")
    hashed_root = data.get("hashed_root")

    if not filepath:
        return {"error": "Missing filepath"}, 400
    if not content:
        return {"error": "Missing content"}, 400

    registry: "Registry" = current_app.extensions["quickserve.template_registry"]
    root = registry.registered_controller_roots[hashed_root]

    instance = _get_instance(uuid)
    file = _get_path(instance, str(filepath), must_be_file=True, fs_root=root)

    if file is None:
        logger.warning(f"Save file failed: uuid={uuid} filepath={filepath}")
        return {"error": "File not found!"}, 400

    catalog: "ModuleCatalog" = current_app.extensions["quickserve.catalog"]
    module = catalog.get(instance.module_name)
    AuditSimpleFSSaveFile(
        module.module, current_app.extensions["quickserve.audit_manager"]
    ).log(instance, filepath)

    with open(file, "wb") as f:
        f.write(base64.b64decode(content))

    logger.info(f"File saved: uuid={uuid} filepath={file}")

    return "ok", 200


@instance_static.route("/<uuid>/downloadfile/", methods=["POST"])
def instance_download_file(uuid: str):
    data = request.get_json()
    filepath = data.get("filepath")
    hashed_root = data.get("hashed_root")

    if not filepath:
        return {"error": "Missing filepath"}, 400

    registry: "Registry" = current_app.extensions["quickserve.template_registry"]
    root = registry.registered_controller_roots[hashed_root]

    instance = _get_instance(uuid)
    file = _get_path(instance, str(filepath), must_be_file=True, fs_root=root)

    if file is None:
        logger.warning(f"Download file failed: uuid={uuid} filepath={filepath}")
        return {"error": "File not found!"}, 400

    catalog: "ModuleCatalog" = current_app.extensions["quickserve.catalog"]
    module = catalog.get(instance.module_name)
    AuditSimpleFSDownloadFile(
        module.module, current_app.extensions["quickserve.audit_manager"]
    ).log(instance, filepath)

    logger.info(f"File downloaded: uuid={uuid} filepath={file}")

    return send_file(file)


@instance_static.route("/<uuid>/deletepath/", methods=["POST"])
def instance_delete_path(uuid: str):
    data = request.get_json()
    filepath = data.get("filepath")
    hashed_root = data.get("hashed_root")

    registry: "Registry" = current_app.extensions["quickserve.template_registry"]
    root = registry.registered_controller_roots[hashed_root]

    if not filepath:
        return {"error": "Missing filepath"}, 400

    instance = _get_instance(uuid)
    working_dir = _get_working_dir(instance=instance, fs_root=root)
    file = _get_path(instance, str(filepath), fs_root=root)

    if file is None or file == working_dir:
        logger.warning(f"Delete path failed: uuid={uuid} filepath={filepath}")
        return {"error": "Path doesn't exist!"}, 400

    catalog: "ModuleCatalog" = current_app.extensions["quickserve.catalog"]
    module = catalog.get(instance.module_name)
    AuditSimpleFSDeleteFile(
        module.module, current_app.extensions["quickserve.audit_manager"]
    ).log(instance, filepath)

    assert file is not None
    if file.is_dir():
        shutil.rmtree(file)
    else:
        os.remove(file)

    logger.info(f"Path deleted: uuid={uuid} path={file}")

    return "ok", 200


@instance_static.route("/<uuid>/renamefile/", methods=["POST"])
def instance_rename_file(uuid: str):
    data = request.get_json()
    cwd = data.get("cwd")
    src = data.get("src")
    dst = data.get("dst")
    hashed_root = data.get("hashed_root")

    if not cwd:
        return {"error": "Missing current working directory"}, 400
    if not src:
        return {"error": "Missing source file"}, 400
    if not dst:
        return {"error": "Missing destination file"}, 400

    registry: "Registry" = current_app.extensions["quickserve.template_registry"]
    root = registry.registered_controller_roots[hashed_root]

    src = src.lstrip("/")

    if "/" in src or "\\" in src:
        return {"error": "Invalid source file"}, 400
    if "/" in dst or "\\" in dst:
        return {"error": "Invalid destination file"}, 400

    instance = _get_instance(uuid)

    catalog: "ModuleCatalog" = current_app.extensions["quickserve.catalog"]
    module = catalog.get(instance.module_name)
    AuditSimpleFSRenameFile(
        module.module, current_app.extensions["quickserve.audit_manager"]
    ).log(instance, src, dst)

    src_file = _get_path(
        instance,
        f"{cwd.lstrip('/')}/{src}",
        must_be_file=True,
        fs_root=root,
    )
    dst_file = _get_path(
        instance,
        f"{cwd.lstrip('/')}/{dst}",
        must_exist=False,
        fs_root=root,
    )

    if src_file is None:
        logger.warning(f"Rename failed: uuid={uuid} source={src} destination={dst}")
        return {"error": "Missing source file"}, 400

    if dst_file is None:
        logger.warning(f"Rename failed: uuid={uuid} source={src} destination={dst}")
        return {"error": "Invalid destination file"}, 400

    if dst_file.exists():
        logger.warning(
            f"Rename failed: uuid={uuid} destination already exists={dst_file}"
        )
        return {"error": "Destination file already exists"}, 400

    shutil.move(src_file, dst_file)

    logger.info(f"File renamed: uuid={uuid} source={src_file} destination={dst_file}")

    return "ok", 200


@instance_static.route("/<uuid>/createfile/", methods=["POST"])
def instance_create_file(uuid: str):
    data = request.get_json()
    cwd = data.get("cwd")
    file_name = data.get("filename")
    hashed_root = data.get("hashed_root")

    if not cwd:
        return {"error": "Missing current working directory"}, 400
    if not file_name:
        return {"error": "Missing file name"}, 400
    if "/" in file_name or "\\" in file_name:
        return {"error": "Invalid filename"}, 400
    registry: "Registry" = current_app.extensions["quickserve.template_registry"]
    root = registry.registered_controller_roots[hashed_root]

    instance = _get_instance(uuid)
    file_path = _get_path(
        instance,
        f"{cwd.lstrip('/')}/{file_name}",
        must_exist=False,
        fs_root=root,
    )

    if file_path is None:
        logger.warning(f"Create file failed: uuid={uuid} filename={file_name}")
        return {"error": "Invalid file path"}, 400

    if file_path.exists():
        logger.warning(
            f"Create file failed: uuid={uuid} path already exists={file_path}"
        )
        return {"error": "File already exists"}, 400

    file_path.touch()

    catalog: "ModuleCatalog" = current_app.extensions["quickserve.catalog"]
    module = catalog.get(instance.module_name)
    AuditSimpleFSCreateFile(
        module.module, current_app.extensions["quickserve.audit_manager"]
    ).log(instance, f"{cwd.lstrip('/')}/{file_name}")

    logger.info(f"File created: uuid={uuid} path={file_path}")

    return "ok", 200


@instance_static.route("/<uuid>/createfolder/", methods=["POST"])
def instance_create_folder(uuid: str):
    data = request.get_json()
    cwd = data.get("cwd")
    folder_name = data.get("foldername")
    hashed_root = data.get("hashed_root")

    if not cwd:
        return {"error": "Missing current working directory"}, 400
    if not folder_name:
        return {"error": "Missing folder name"}, 400

    registry: "Registry" = current_app.extensions["quickserve.template_registry"]
    root = registry.registered_controller_roots[hashed_root]

    instance = _get_instance(uuid)
    folder_path = _get_path(
        instance, f"{cwd.lstrip('/')}/{folder_name}", must_exist=False, fs_root=root
    )

    if folder_path is None:
        logger.warning(f"Create folder failed: uuid={uuid} folder={folder_name}")
        return {"error": "Invalid folder path"}, 400

    if folder_path.exists():
        logger.warning(
            f"Create folder failed: uuid={uuid} path already exists={folder_path}"
        )
        return {"error": "Folder already exists"}, 400

    catalog: "ModuleCatalog" = current_app.extensions["quickserve.catalog"]
    module = catalog.get(instance.module_name)
    AuditSimpleFSCreateFolder(
        module.module, current_app.extensions["quickserve.audit_manager"]
    ).log(instance, f"{cwd.lstrip('/')}/{folder_name}")

    os.makedirs(folder_path, exist_ok=True)

    logger.info(f"Folder created: uuid={uuid} path={folder_path}")

    return "ok", 200


@instance_static.route("/<uuid>/uploadfile/", methods=["POST"])
def instance_upload_file(uuid: str):
    file = request.files["file"]
    root = request.form.get("root")
    hashed_root = request.form.get("hashed_root")

    if not root:
        return {"error": "Missing root"}, 400
    if not file:
        return {"error": "Missing file"}, 400
    if not hashed_root:
        return {"error": "Missing hashed root"}, 400
    instance = _get_instance(uuid)
    path = Path(root)

    registry: "Registry" = current_app.extensions["quickserve.template_registry"]
    root = registry.registered_controller_roots[hashed_root]

    assert file and file.filename
    local_path = str(path / secure_filename(file.filename))
    path = _get_path(
        instance,
        local_path,
        must_exist=False,
        fs_root=root,
    )

    if path is None:
        return {"error": ""}, 400

    if path.exists():
        return {"error": "File already exists"}, 400

    catalog: "ModuleCatalog" = current_app.extensions["quickserve.catalog"]
    module = catalog.get(instance.module_name)
    AuditSimpleFSUploadFile(
        module.module, current_app.extensions["quickserve.audit_manager"]
    ).log(instance, local_path)

    file.save(path)

    return ""


@instance_static.route("/<uuid>/delete", methods=["POST"])
def instance_delete(uuid: str):
    instance_manager: "InstanceManager" = current_app.extensions[
        "quickserve.instance_manager"
    ]
    catalog: "ModuleCatalog" = current_app.extensions["quickserve.catalog"]

    instance = instance_manager.from_uuid(uuid)
    working_dir = instance.working_directory()

    module = catalog.get(instance.module_name)

    assert module
    AuditDeleteInstance(
        module.module, current_app.extensions["quickserve.audit_manager"]
    ).log(instance)

    if hasattr(module, "module") and hasattr(
        module.module, "QS_INTERNAL_DELETE_INSTANCE"
    ):
        logger.info("Running module on_delete_instance")
        module.module.QS_INTERNAL_DELETE_INSTANCE(instance)
    else:
        logger.info("No module on_delete_instance")

    if hasattr(module, "module") and hasattr(
        module.module, "QS_INTERNAL_SIMPLE_PROCESS_MANAGER_INSTANCE_DELETE"
    ):
        logger.info("Running module simple process manager instance delete routine")
        module.module.QS_INTERNAL_SIMPLE_PROCESS_MANAGER_INSTANCE_DELETE(instance)
    else:
        logger.info("No module simple process manager registered.")

    if working_dir.exists():
        shutil.rmtree(working_dir.resolve())
    instance_manager.delete_from_uuid(uuid=uuid)

    search: "Search" = current_app.extensions["quickserve.search"]
    search.reload_instances()

    return "OK", 200


@instance_static.route("/<uuid>/duplicate", methods=["POST"])
def instance_duplicate(uuid: str):
    instance_manager: "InstanceManager" = current_app.extensions[
        "quickserve.instance_manager"
    ]
    new_name = request.json["instance_name"]
    instance = _get_instance(uuid)

    new_instance = instance_manager.new_instance(
        module_name=instance.module_name, instance_name=new_name
    )

    shutil.copytree(
        instance.working_directory(),
        new_instance.working_directory(),
        dirs_exist_ok=True,
    )

    catalog: "ModuleCatalog" = current_app.extensions["quickserve.catalog"]
    module = catalog.get(instance.module_name)

    assert module
    AuditDuplicateInstance(
        module.module, current_app.extensions["quickserve.audit_manager"]
    ).log(instance_manager.from_uuid(uuid), new_instance.uuid)

    if hasattr(module, "module") and hasattr(
        module.module, "QS_INTERNAL_DUPLICATE_INSTANCE"
    ):
        module.module.QS_INTERNAL_DUPLICATE_INSTANCE(instance, new_instance)

    return (
        url_for(
            "modules.instances.module_instance",
            uuid=str(new_instance.uuid),
            page="about",
        ),
        200,
    )


@instance_static.route("/<uuid>/rename", methods=["POST"])
def instance_rename(uuid: str):
    model: InstanceModel = (
        InstanceModel.select().where(InstanceModel.instance_uuid == uuid).first()
    )
    old_name = model.instance_name
    new_name = request.json.get("instance_name", model.instance_name)
    model.instance_name = new_name
    model.save()

    instance_manager: "InstanceManager" = current_app.extensions[
        "quickserve.instance_manager"
    ]

    catalog: "ModuleCatalog" = current_app.extensions["quickserve.catalog"]
    module = catalog.get(model.module_name)
    assert module
    AuditRenameInstance(
        module.module, current_app.extensions["quickserve.audit_manager"]
    ).log(instance_manager.from_uuid(uuid), old_name, new_name)

    return "", 200
