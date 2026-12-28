from dummies import (
    generate_dummy_unfollow_event,
    generate_dummy_user_list,
)

from application_service import (
    request_info_service,
)
from repositories import UserRepository
from use_cases.personal_line.unfollow_use_case import UnfollowUseCase


def test_execute():
    # Purpose: 友だち解除で利用者の記録を消さない
    # Expected output: 記録が同じ _id のまま残る
    request_info_service.set_req_info(event=generate_dummy_unfollow_event())
    user_repository = UserRepository()
    user = user_repository.create(generate_dummy_user_list()[0])

    UnfollowUseCase().execute()

    assert [u._id for u in user_repository.find()] == [user._id]
