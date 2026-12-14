"""F3 — Relatório de temas: POST /reports/topics."""

ONE_DAY = {"start": "2026-08-01", "end": "2026-08-01"}


def test_report_body_and_status(client):
    r = client.post("/reports/topics", json=ONE_DAY)
    assert r.status_code == 200
    body = r.json()
    assert set(body.keys()) == {"start", "end", "total_tickets", "topics"}
    assert body["start"] == "2026-08-01"
    assert body["end"] == "2026-08-01"
    assert body["total_tickets"] == 137


def test_report_topic_values(client):
    r = client.post("/reports/topics", json=ONE_DAY)
    assert r.status_code == 200
    topics = r.json()["topics"]

    counts = [t["count"] for t in topics]
    assert counts == sorted(counts, reverse=True)

    for t in topics:
        assert set(t.keys()) == {"topic", "count", "examples"}
        assert isinstance(t["topic"], str) and t["topic"]
        assert isinstance(t["count"], int) and t["count"] > 0
        assert isinstance(t["examples"], list) and len(t["examples"]) <= 3

    top3 = [(t["topic"], t["count"]) for t in topics[:3]]
    assert top3 == [
        ("Problema no rastreio", 20),
        ("Pedido extraviado", 15),
        ("Troca por tamanho", 11),
    ]
    assert topics[0]["examples"] == ["TK-00001", "TK-00007", "TK-00008"]


def test_report_input_error_start_after_end(client):
    r = client.post("/reports/topics", json={"start": "2026-08-31", "end": "2026-08-01"})
    assert r.status_code == 422


def test_report_input_error_bad_date(client):
    r = client.post("/reports/topics", json={"start": "not-a-date", "end": "2026-08-01"})
    assert r.status_code == 422
