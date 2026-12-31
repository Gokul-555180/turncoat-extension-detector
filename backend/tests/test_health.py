def test_health_reports_ok(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.get_json() == {
        "status": "ok",
        "name": "turncoat",
        "version": "0.1.0",
    }


def test_other_host_names_are_rejected(client):
    response = client.get("/api/health", headers={"Host": "attacker.example"})

    assert response.status_code == 400
