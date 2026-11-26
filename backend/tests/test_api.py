def test_health_after_bootstrap(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["mode"] == "demo" and body["ai_provider"] == "rules"
    assert body["counts"] == {"outlets": 20, "articles": 60, "actors": 5}


def test_outlets_expose_audit_fields(client):
    outlets = client.get("/api/outlets").json()
    assert len(outlets) == 20
    ara = next(o for o in outlets if o["slug"] == "ara")
    assert ara["spectrum"]["esquerra_dreta"]["justificacio"]
    assert ara["status"] == "provisional"
    assert ara["article_count"] == 5  # Rodalies, lloguers, vaga de metges, atur, finançament


def test_outlet_detail_has_history(client):
    d = client.get("/api/outlets/ara").json()
    assert len(d["history"]) == 1 and d["history"][0]["note"] == "Alta inicial"
    assert client.get("/api/outlets/no-existeix").status_code == 404


def test_articles_filter_and_pagination(client):
    page = client.get("/api/articles", params={"limit": 10}).json()
    assert page["total"] == 60 and len(page["items"]) == 10
    assert all(i["is_synthetic"] for i in page["items"])
    dates = [i["published_at"] for i in page["items"]]
    assert dates == sorted(dates, reverse=True)

    only = client.get("/api/articles", params={"outlet": "ara"}).json()
    assert only["total"] > 0 and {i["outlet_slug"] for i in only["items"]} == {"ara"}

    found = client.get("/api/articles", params={"q": "Rodalies"}).json()
    assert found["total"] >= 8


def test_manual_ingest_endpoint_is_idempotent(client):
    r = client.post("/api/press/ingest").json()
    assert r["totals"]["new"] == 0 and r["totals"]["duplicates"] == 60


def test_spectrum_axes_endpoint(client):
    axes = client.get("/api/spectrum/axes").json()
    assert {"esquerra_dreta", "nacional", "fiabilitat"} <= set(axes["eixos"])
    assert axes["criteris"] and all(isinstance(c, str) for c in axes["criteris"])
