from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app


def fake_settings() -> Settings:
    return Settings.model_construct(
        app_env="test",
        openai_api_key=None,
        tavily_api_key=None,
        gnews_api_key=None,
        database_url=None,
        openai_model="gpt-4.1-mini",
        smtp_host=None,
        smtp_port=587,
        smtp_username=None,
        smtp_password=None,
        smtp_sender=None,
        smtp_use_tls=True,
        request_timeout_seconds=1,
        max_articles=10,
    )


def test_analyze_returns_balanced_market_intelligence() -> None:
    app.dependency_overrides[get_settings] = fake_settings
    client = TestClient(app)

    response = client.post("/analyze", json={"topic": "Tesla"})

    app.dependency_overrides.clear()
    assert response.status_code == 200
    payload = response.json()
    assert payload["topic"] == "Tesla"
    assert payload["tldr"]
    assert payload["bullCase"]
    assert payload["bearCase"]
    assert payload["risks"]
    assert payload["scenarioOutlook"]["upside"]
    assert payload["scenarioOutlook"]["base"]
    assert payload["scenarioOutlook"]["downside"]
    assert len(payload["citations"]) >= 2
    assert payload["emailSent"] is False
    assert payload["emailError"] is None
    assert "Not financial advice" in payload["disclaimer"]


def test_analyze_accepts_email_without_smtp_config() -> None:
    app.dependency_overrides[get_settings] = fake_settings
    client = TestClient(app)

    response = client.post(
        "/analyze",
        json={"topic": "Tesla", "recipientEmail": "analyst@example.com"},
    )

    app.dependency_overrides.clear()
    assert response.status_code == 200
    payload = response.json()
    assert payload["emailSent"] is False
    assert payload["emailRecipient"] == "analyst@example.com"
    assert payload["emailError"]
