"""他人の Web アカウントを自分の LINE に紐づけられないことと、廃止後の画面表示"""
from application_service import request_info_service
from domain_model.entities.user import User
from domain_model.entities.web_user import WebUser
from line_models.event import Event
from repositories import user_repository, web_user_repository
from routing_by_text_in_personal_line import routing_by_text_in_personal_line

VICTIM = "U_link_victim_000000000000000001"
ATTACKER = "U_link_attacker_0000000000000001"


def test_message_with_email_does_not_link_the_account(client):
    victim = web_user_repository.create(WebUser(
        user_code="victim@example.com",
        name="Victim",
        email="victim@example.com",
        linked_line_user_id=VICTIM,
    ))
    # 攻撃者は Bot を友だち追加済み(未登録だとコマンドが処理されない)
    user_repository.create(User(line_user_id=ATTACKER, line_user_name="attacker"))
    request_info_service.set_req_info(
        Event(user_id=ATTACKER, text="アカウント連携 victim@example.com"),
    )

    with client.application.test_request_context():
        routing_by_text_in_personal_line()

    assert web_user_repository.find_by_id(victim._id).linked_line_user_id == VICTIM


def test_logged_in_pages_render(authenticated_client):
    """削除した連携ページへのリンクが残っていると BuildError になる。"""
    assert authenticated_client.get("/legacy/").status_code == 200


def test_register_page_renders_after_line_login(client):
    with client.session_transaction() as sess:
        sess["login_line_user_id"] = ATTACKER
        sess["login_name"] = "new user"

    assert client.get("/web_user/register").status_code == 200


def test_same_line_account_cannot_register_twice(client):
    with client.session_transaction() as sess:
        sess["login_line_user_id"] = ATTACKER
        sess["login_name"] = "new user"

    for email in ("first@example.com", "second@example.com"):
        client.post("/web_user/register", data={"name": "n", "email": email})

    linked = web_user_repository.find({"linked_line_user_id": ATTACKER})
    assert [u.email for u in linked] == ["first@example.com"]
