"""
The api blueprint for QuickServe

Author: Quintin Dunn
Date: 10/06/2026
"""

from flask import Blueprint, render_template, redirect, current_app
from flask_login import current_user

from QuickServe.Database.users import UserModel

admin = Blueprint("admin", __name__, url_prefix="/admin")
settings = Blueprint("settings", __name__, url_prefix="/settings")

admin.register_blueprint(settings)


@settings.route("/users/")
def user():
    if not current_user.is_admin:
        login_manager = current_app.extensions["quickserve.login_manager"]
        return login_manager.unauthorized()

    users = list(UserModel.select())
    return render_template("admin/settings/users.html", context={"users": users})


@admin.route("/audit/")
def audit():
    if not current_user.is_admin:
        login_manager = current_app.extensions["quickserve.login_manager"]
        return login_manager.unauthorized()

    audit_manager = current_app.extensions["quickserve.audit_manager"]
    return render_template(
        "admin/audit/audit.html", context={"logs": audit_manager.all_logs()}
    )
