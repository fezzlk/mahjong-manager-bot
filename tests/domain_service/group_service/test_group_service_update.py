from datetime import datetime

from domain_model.entities.group import Group, GroupMode
from domain_service import (
    group_service,
)
from repositories import group_repository

dummy_groups = [
    Group(
        _id=999,
        line_group_id="G0123456789abcdefghijklmnopqrstu1",
        mode=GroupMode.wait.value,
        created_at=datetime(2010,1,2,3,4,0,0),
        updated_at=datetime(2010,1,2,3,4,0,0),
    ),
]


def test_ok(mocker):
    # Arrange
    mock_update = mocker.patch.object(
        group_repository,
        "update",
    )

    # Act
    group_service.update(dummy_groups[0])

    # Assert
    mock_update.assert_called_once_with(
        {"_id": 999},
        {
            "line_group_id": "G0123456789abcdefghijklmnopqrstu1",
            "mode": "wait",
            "active_match_id": None,
            "sim_match_id": None,
            "badai_match_id": None,
            "badai_personal_expenses": {},
            "settings": None,
            "last_command": None,
            "group_name": None,
            "group_picture_url": None,
            "last_command_at": None,
            "merged_into": None,
            "created_at": datetime(2010,1,2,3,4,0,0),
            "updated_at": datetime(2010,1,2,3,4,0,0),
        },
    )
