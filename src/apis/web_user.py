# from typing import Dict, List
# from xml.dom import NotFoundErr
from flask import (
    Blueprint,
    render_template,
    request,
    session,
)

# from db_setting import Engine, Session
from flask_jwt_extended import create_access_token

from application_models.page_contents import PageContents, ViewUserInfoData
from middlewares import login_required
from use_cases.web.view_user_info_use_case import ViewUserInfoUseCase

web_user_blueprint = Blueprint("web_user_blueprint", __name__, url_prefix="/web_user")


@web_user_blueprint.route("/me", methods=["GET"])
@login_required
def view_me():
    page_contents = PageContents[ViewUserInfoData](session, request, ViewUserInfoData)
    page_contents = ViewUserInfoUseCase().execute(page_contents=page_contents)
    return render_template(
        "me.html",
        page_contents=page_contents,
    )


@web_user_blueprint.route("/me/generate_api_token", methods=["POST"])
@login_required
def generate_api_token():
    user_id = session.get("login_user_id", None)
    if user_id is None:
        raise Exception("システムエラーが発生しました。")
    return "Bearer " + create_access_token(identity=str(user_id))
