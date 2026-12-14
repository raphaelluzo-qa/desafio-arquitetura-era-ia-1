"""F2 — Sugerir resposta: POST /tickets/reply-suggestion."""

TEXT = "Meu pedido #481516 não chegou e já passou do prazo, urgente"


def test_suggestion_body(client):
    r = client.post(
        "/tickets/reply-suggestion",
        json={"ticket_id": "TK-00042", "text": TEXT},
    )
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"ticket_id", "suggestion"}
    assert body["ticket_id"] == "TK-00042"
    assert body["suggestion"].startswith(
        "Olá! Sinto muito pelo transtorno com a entrega do seu pedido."
    )
    assert "fazemos o reenvio sem nenhum custo adicional." in body["suggestion"]
    assert "solicitar o cancelamento com reembolso integral." in body["suggestion"]
    assert body["suggestion"].rstrip().endswith("Um abraço, equipe de atendimento.")


def test_suggestion_is_deterministic(client):
    def collect():
        r = client.post(
            "/tickets/reply-suggestion",
            json={"ticket_id": "TK-A", "text": TEXT},
        )
        assert r.status_code == 200
        return r.json()

    assert collect() == collect()


def test_suggestion_input_error_empty_text(client):
    r = client.post("/tickets/reply-suggestion", json={"ticket_id": "TK-1", "text": ""})
    assert r.status_code == 422
