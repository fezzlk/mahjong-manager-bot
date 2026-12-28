"""Bot をブロックした人が友だちに戻る流れのテスト。"""
from repositories import user_repository


def test_user_keeps_record_and_gets_current_name(line):
    # Purpose: ブロックして名前を変えて戻っても、同じ利用者として続きから使える
    # Expected output: _id は変わらず、名前は今の LINE の名前になる
    taro = line.follow("太郎")
    (before,) = user_repository.find({"line_user_id": taro})
    talk = line.direct(taro)

    talk.send(taro, {"type": "unfollow"})
    line.names[taro] = "タロウ"
    reply = talk.send(taro, {"type": "follow", "follow": {"isUnblocked": True}})

    assert "タロウ" in reply
    (after,) = user_repository.find({"line_user_id": taro})
    assert after._id == before._id
    assert after.line_user_name == "タロウ"
