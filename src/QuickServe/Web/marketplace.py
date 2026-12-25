"""
The Marketplace blueprint for QuickServe

Author: Quintin Dunn
Date: 10/06/2026
"""

from flask import Blueprint, render_template, redirect, current_app, request
from flask_login import current_user

from QuickServe.Audit.audit import AuditManager
from QuickServe.Database.users import UserModel
from QuickServe.FileSystem.plugins import ModuleCatalog
from QuickServe.Marketplace import Marketplace

marketplace_blueprint = Blueprint("marketplace", __name__, url_prefix="/marketplace")


@marketplace_blueprint.route("/")
async def marketplace_list():
    marketplace: "Marketplace" = current_app.extensions["quickserve.marketplace"]

    return render_template(
        "marketplace/marketplace.html",
        context={"listings": await marketplace.get_marketplace_listings_context()},
    )


@marketplace_blueprint.route("/<module_name>")
async def marketplace_listing(module_name: str):
    marketplace: "Marketplace" = current_app.extensions["quickserve.marketplace"]
    catalog: "ModuleCatalog" = current_app.extensions["quickserve.catalog"]
    return render_template(
        "marketplace/marketplace_listing.html",
        context={
            "listing": await marketplace.get_module_page_context(
                module_name=module_name
            ),
            "is-installed": module_name in catalog,
            "module_name": module_name,
        },
    )
