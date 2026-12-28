"""LINE が同じイベントを2回届けたときのテスト。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest

import handle_event
from mongo_client import webhook_events_collection
from repositories import webhook_event_repository


@pytest.fixture
def handled(monkeypatch):
    """グループの発言を処理した回数を、発言ごとに記録する。"""
    calls = []
    monkeypatch.setattr(handle_event, "routing_by_text_in_group_line", lambda: calls.append(1))
    return calls


def _event(event_id, *, redelivery=False):
    return {
        "type": "message",
        "message": {"type": "text", "id": "1", "text": "_start", "quoteToken": "q"},
        "mode": "active",
        "timestamp": 1700000000000,
        "webhookEventId": event_id,
        "deliveryContext": {"isRedelivery": redelivery},
        "replyToken": "token",
        "source": {"type": "group", "groupId": "C1", "userId": "U1"},
    }


def test_redelivered_event_is_handled_once(line, handled):
    line.post(_event("event-a"))
    line.post(_event("event-a", redelivery=True))
    assert len(handled) == 1


def test_different_events_are_all_handled(line, handled):
    line.post(_event("event-a"))
    line.post(_event("event-b"))
    assert len(handled) == 2


def test_event_is_handled_when_claim_fails(line, handled, monkeypatch):
    # Purpose: 番号を記録できないときも、Bot を止めない
    def _raise(_event_id):
        raise RuntimeError("db error")

    monkeypatch.setattr(webhook_event_repository, "claim", _raise)
    line.post(_event("event-a"))
    assert len(handled) == 1


def test_only_one_of_simultaneous_claims_wins():
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(webhook_event_repository.claim, ["event-a"] * 8))
    assert results.count(True) == 1


def test_old_ids_are_removed():
    webhook_events_collection.insert_many([
        {"_id": "old", "created_at": datetime.now() - timedelta(days=8)},
        {"_id": "recent", "created_at": datetime.now() - timedelta(days=6)},
    ])
    webhook_event_repository.claim("new")
    assert {d["_id"] for d in webhook_events_collection.find()} == {"recent", "new"}
