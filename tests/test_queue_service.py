"""Unit coverage for the queue service's concurrency boundary.

The production race-safety guarantee is provided by the database RPC. This
test verifies that the service delegates every issuance to that RPC and does
not calculate ticket numbers in application memory.
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from uuid import UUID, uuid4

from app.services.queue import create_ticket
from fastapi import HTTPException


class _Result:
    def __init__(self, data):
        self.data = data
        self.count = None


class _Builder:
    def __init__(self, client, operation):
        self.client = client
        self.operation = operation

    def select(self, *_args, **_kwargs): return self
    def eq(self, *_args, **_kwargs): return self
    def lt(self, *_args, **_kwargs): return self
    def order(self, *_args, **_kwargs): return self
    def upsert(self, *_args, **_kwargs): return self
    def insert(self, *_args, **_kwargs): return self
    def execute(self):
        if self.operation == "fields":
            return _Result([])
        return _Result({"id": str(uuid4())})


class _Rpc:
    def __init__(self, client):
        self.client = client

    def execute(self):
        with self.client.lock:
            number = self.client.next_number
            self.client.next_number += 1
        return _Result({
            "id": str(uuid4()),
            "event_id": str(self.client.event_id),
            "service_id": str(self.client.service_id),
            "number": number,
            "status": "waiting",
            "joined_at": "2026-12-03T00:00:00+00:00",
            "called_at": None,
            "served_at": None,
        })


class _Client:
    def __init__(self):
        self.event_id = uuid4()
        self.service_id = uuid4()
        self.next_number = 1
        self.lock = Lock()

    def table(self, name):
        return _Builder(self, "fields" if name == "event_fields" else name)

    def rpc(self, _name, _params):
        return _Rpc(self)


def test_concurrent_issuance_uses_rpc_for_unique_numbers():
    client = _Client()
    with ThreadPoolExecutor(max_workers=16) as pool:
        tickets = list(pool.map(lambda _: create_ticket(client, str(uuid4()), client.event_id, client.service_id, [], {}), range(100)))
    numbers = sorted(ticket["number"] for ticket in tickets)
    assert numbers == list(range(1, 101))


def test_public_ticket_redacts_sensitive_submission_data():
    from app.services.queue import public_ticket

    response = public_ticket({
        "id": "ticket",
        "event_id": "event",
        "service_id": "service",
        "number": 4,
        "status": "waiting",
        "submitted_data": {"national_id": "secret"},
    }, 2)
    assert response["number"] == 4
    assert "submitted_data" not in response
    assert "national_id" not in response


def test_ticket_rejects_data_without_explicit_consent():
    client = _Client()
    client.table = lambda name: _Builder(client, "fields") if name == "event_fields" else _Builder(client, name)
    try:
        create_ticket(client, str(uuid4()), client.event_id, client.service_id, [], {"full_name": "Ada"})
    except HTTPException as error:
        assert error.status_code == 422
    else:
        raise AssertionError("Unconsented fields should be rejected")
