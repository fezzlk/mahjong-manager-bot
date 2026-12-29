import pytest

from domain_model.name_list import join_names


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        (0, ""),
        (1, "0"),
        (2, "0、1"),
        (20, "、".join(map(str, range(20)))),
        (21, "、".join(map(str, range(20))) + " ほか1人"),
        (500, "、".join(map(str, range(20))) + " ほか480人"),
    ],
)
def test_join_names(count, expected):
    assert join_names([str(i) for i in range(count)]) == expected
