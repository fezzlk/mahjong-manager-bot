from datetime import datetime

from domain_model.entities.web_user import WebUser
from repositories import web_user_repository

before = WebUser(
    user_code="code",
    name="name1",
    linked_line_user_id=None,
    created_at=datetime(2022, 1, 1, 12, 0, 0),
    updated_at=datetime(2022, 1, 1, 12, 0, 0),
)
after = WebUser(
    user_code="code",
    name="name2",
    linked_line_user_id="U1",
    created_at=datetime(2022, 1, 1, 12, 0, 0),
    updated_at=datetime(2022, 1, 1, 12, 0, 0),
)


def test_hit_1_record():
    # Arrange
    web_user_repository.create(
        before,
    )

    # Act
    web_user_repository.update(
        query={"user_code": before.user_code},
        new_values={
            "name": after.name,
            "linked_line_user_id": after.linked_line_user_id,
        },
    )

    # Assert
    result = web_user_repository.find()[0]
    assert isinstance(result, WebUser)
    assert result.user_code == after.user_code
    assert result.name == after.name
    assert result.linked_line_user_id == after.linked_line_user_id
