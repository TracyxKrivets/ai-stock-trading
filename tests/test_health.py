import pytest


@pytest.mark.asyncio
async def test_health_returns_ok(client):
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["paper_trading"] is True
    assert data["live_trading"] is False


@pytest.mark.asyncio
async def test_root_returns_paper_mode(client):
    response = await client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert "PAPER TRADING" in data["mode"]


@pytest.mark.asyncio
async def test_markets_endpoint(client):
    response = await client.get("/markets")
    assert response.status_code == 200
    data = response.json()
    assert "markets" in data
    assert len(data["markets"]) == 2


@pytest.mark.asyncio
async def test_assets_endpoint(client):
    response = await client.get("/assets")
    assert response.status_code == 200
    assert "assets" in response.json()


@pytest.mark.asyncio
async def test_portfolio_endpoint(client):
    response = await client.get("/portfolio")
    assert response.status_code == 200
    assert "portfolios" in response.json()


@pytest.mark.asyncio
async def test_risk_endpoint(client):
    response = await client.get("/risk")
    assert response.status_code == 200
    data = response.json()
    assert "limits" in data
    assert data["limits"]["leverage_enabled"] is False
    assert data["limits"]["margin_enabled"] is False
