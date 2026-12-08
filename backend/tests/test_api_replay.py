"""End-to-end API tests on a recorded TomTom response (Denver -> Salt Lake City, three truck
routes) and synthetic Open-Meteo weather. No network: respx intercepts every request."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import respx
from django.test import Client

from routing_app.schemas import PlanOut

from .conftest import (
    OPEN_METEO,
    TOMTOM_ROUTE,
    calm,
    load_tomtom,
    open_meteo_responder,
    windy_wyoming,
)


def payload(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "origin": {"label": "Denver, CO", "lat": 39.7392, "lon": -104.9903},
        "destination": {"label": "Salt Lake City, UT", "lat": 40.7608, "lon": -111.891},
        "departure": (datetime.now(UTC) + timedelta(hours=3)).isoformat(),
        "load_lb": 38_000,
        "interval_mi": 25,
    }
    body.update(overrides)
    return body


def post_plan(body: dict[str, Any]) -> Any:
    return Client().post("/api/plan", body, content_type="application/json")


def route_by_id(plan: dict[str, Any], rid: str) -> dict[str, Any]:
    return next(r for r in plan["routes"] if r["id"] == rid)


@pytest.fixture
def three_routes(mock_api: respx.MockRouter) -> respx.MockRouter:
    mock_api.get(url__startswith=TOMTOM_ROUTE).respond(200, json=load_tomtom("denver_slc"))
    return mock_api


def test_health() -> None:
    assert Client().get("/api/health").json() == {"status": "ok"}


def test_full_plan_matches_schema_and_excludes_the_wind_closed_route(
    three_routes: respx.MockRouter,
) -> None:
    three_routes.post(OPEN_METEO).mock(side_effect=open_meteo_responder(windy_wyoming))
    resp = post_plan(payload(load_lb=38_000))
    assert resp.status_code == 200, resp.content
    plan = resp.json()
    PlanOut.model_validate(plan)  # the response honours the documented contract

    assert [r["id"] for r in plan["routes"]] == ["A", "B", "C"]
    a = route_by_id(plan, "A")  # I-25 / I-80 through southern Wyoming
    assert a["via"] and "I-80" in a["via"]
    # 47 mph gusts with 38,000 lb (> 30,000) -> No Travel -> route A is ineligible
    assert a["metrics"]["no_travel_mi"] > 0
    assert a["metrics"]["eligible"] is False
    rec = plan["recommendation"]
    assert rec["state"] == "PREFERRED"
    assert rec["route_id"] != "A"
    assert rec["ranking"][-1] == "A"
    assert any("Route A is excluded" in r for r in rec["reasons"])

    for route in plan["routes"]:
        m = route["metrics"]
        level_sum = sum(
            m[k]
            for k in (
                "low_mi",
                "moderate_mi",
                "high_mi",
                "severe_mi",
                "no_travel_mi",
                "unknown_mi",
            )
        )
        assert level_sum == pytest.approx(route["distance_mi"], abs=0.5)
        cps = route["checkpoints"]
        assert cps[0]["mile"] == 0
        assert cps[-1]["mile"] == pytest.approx(route["distance_mi"], abs=0.1)
        etas = [c["eta_utc"] for c in cps]
        assert etas == sorted(etas)
        assert all(c["timezone"] == "America/Denver" for c in cps)

    severe_cp = next(c for c in a["checkpoints"] if c["level"] == "NO_TRAVEL")
    assert severe_cp["drivers"][0]["condition"] == "WIND_GUST"
    assert severe_cp["drivers"][0]["load_adjusted"] is True
    assert severe_cp["forecast_hour_utc"] is not None

    grid = plan["grid"]
    features = grid["cells"]["features"]
    assert 0 < len(features) <= 200
    assert all(len(f["properties"]["levels"]) == 49 for f in features)
    assert plan["meta"]["forecast_coverage"] == 1.0
    assert plan["meta"]["weather_calls"]["failed"] == 0


def test_lighter_load_turns_no_travel_into_severe(three_routes: respx.MockRouter) -> None:
    three_routes.post(OPEN_METEO).mock(side_effect=open_meteo_responder(windy_wyoming))
    plan = post_plan(payload(load_lb=20_000)).json()
    a = route_by_id(plan, "A")
    assert a["metrics"]["no_travel_mi"] == 0
    assert a["metrics"]["severe_mi"] > 0
    assert a["metrics"]["eligible"] is True
    assert plan["recommendation"]["route_id"] != "A"


def test_calm_weather_picks_by_average_then_time(three_routes: respx.MockRouter) -> None:
    three_routes.post(OPEN_METEO).mock(side_effect=open_meteo_responder(calm))
    plan = post_plan(payload()).json()
    # all routes all-Low -> identical risk -> shortest drive time wins
    fastest = min(plan["routes"], key=lambda r: r["drive_s"])
    assert plan["recommendation"]["route_id"] == fastest["id"]


def test_weather_outage_makes_everything_unknown_and_provisional(
    three_routes: respx.MockRouter,
) -> None:
    three_routes.post(OPEN_METEO).respond(503)
    resp = post_plan(payload())
    assert resp.status_code == 200
    plan = resp.json()
    assert plan["recommendation"]["state"] == "PROVISIONAL"
    assert plan["meta"]["forecast_coverage"] == 0
    assert plan["meta"]["warnings"]
    for route in plan["routes"]:
        assert route["metrics"]["low_mi"] == 0  # missing weather never counts as Low
        assert all(c["level"] == "UNKNOWN" for c in route["checkpoints"])
    assert all(
        lv == -1 for f in plan["grid"]["cells"]["features"] for lv in f["properties"]["levels"]
    )


def test_partial_weather_failure_keeps_the_plan(three_routes: respx.MockRouter) -> None:
    good = open_meteo_responder(calm)

    def flaky(request: httpx.Request) -> httpx.Response:
        # The last, smaller batch fails on both attempts; full batches succeed.
        points = request.content.decode().split("longitude=")[0].count("%2C") + 1
        return httpx.Response(500) if points < 100 else good(request)

    three_routes.post(OPEN_METEO).mock(side_effect=flaky)
    plan = post_plan(payload()).json()
    assert 0 < plan["meta"]["weather_calls"]["failed"] < plan["meta"]["weather_calls"]["unique"]
    assert 0 < plan["meta"]["forecast_coverage"] <= 1


def test_repeat_plan_is_served_from_the_weather_cache(three_routes: respx.MockRouter) -> None:
    om = three_routes.post(OPEN_METEO).mock(side_effect=open_meteo_responder(calm))
    body = payload()
    first = post_plan(body).json()
    calls_after_first = om.call_count
    second = post_plan(body).json()
    assert om.call_count == calls_after_first
    assert second["meta"]["weather_calls"]["from_cache"] == first["meta"]["weather_calls"]["unique"]


def test_fewer_routes_are_reported_honestly(mock_api: respx.MockRouter) -> None:
    data = load_tomtom("denver_slc")
    data["routes"] = data["routes"][:2]
    mock_api.get(url__startswith=TOMTOM_ROUTE).respond(200, json=data)
    mock_api.post(OPEN_METEO).mock(side_effect=open_meteo_responder(calm))
    plan = post_plan(payload()).json()
    assert len(plan["routes"]) == 2
    assert "TomTom returned 2 route(s) for this trip." in plan["meta"]["warnings"]


def test_routing_rate_limit_becomes_a_clean_502(mock_api: respx.MockRouter) -> None:
    route = mock_api.get(url__startswith=TOMTOM_ROUTE).respond(429)
    resp = post_plan(payload())
    assert resp.status_code == 502
    assert resp.json()["code"] == "tomtom_error"
    assert route.call_count == 2  # one retry


def test_routing_timeout_becomes_a_clean_502(mock_api: respx.MockRouter) -> None:
    mock_api.get(url__startswith=TOMTOM_ROUTE).mock(side_effect=httpx.ReadTimeout("slow"))
    resp = post_plan(payload())
    assert resp.status_code == 502
    assert "test-key" not in resp.content.decode()


def test_no_route_found(mock_api: respx.MockRouter) -> None:
    mock_api.get(url__startswith=TOMTOM_ROUTE).respond(
        400,
        json={
            "detailedError": {
                "message": "Engine error while executing route request: NO_ROUTE_FOUND"
            }
        },
    )
    resp = post_plan(payload())
    assert resp.status_code == 502
    assert resp.json()["message"] == "No truck route was found between these places."


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"departure": (datetime.now(UTC) - timedelta(hours=2)).isoformat()}, "departure"),
        ({"departure": (datetime.now(UTC) + timedelta(days=8)).isoformat()}, "departure"),
        (
            {"destination": {"label": "Denver", "lat": 39.7392, "lon": -104.9903}},
            "destination",
        ),
    ],
)
def test_business_validation_errors(overrides: dict[str, Any], field: str) -> None:
    resp = post_plan(payload(**overrides))
    assert resp.status_code == 422
    assert resp.json()["field"] == field


@pytest.mark.parametrize(
    "overrides",
    [{"load_lb": 90_000}, {"load_lb": -1}, {"interval_mi": 15}, {"origin": {"label": "x"}}],
)
def test_schema_validation_errors(overrides: dict[str, Any]) -> None:
    assert post_plan(payload(**overrides)).status_code == 422


def test_geocode_proxies_tomtom_search(mock_api: respx.MockRouter) -> None:
    mock_api.get(url__startswith="https://api.tomtom.com/search/2/geocode/").respond(
        200,
        json={
            "results": [
                {
                    "type": "Geography",
                    "address": {"municipality": "Denver", "countrySubdivisionCode": "CO"},
                    "position": {"lat": 39.74, "lon": -104.99},
                },
                {
                    "type": "Street",
                    "address": {
                        "freeformAddress": "Denver Ave, Fort Lupton, CO 80621, United States"
                    },
                    "position": {"lat": 40.08, "lon": -104.81},
                },
            ]
        },
    )
    resp = Client().get("/api/geocode", {"q": "Denver"})
    assert resp.status_code == 200
    assert resp.json() == [
        {"label": "Denver, CO", "lat": 39.74, "lon": -104.99},
        {"label": "Denver Ave, Fort Lupton, CO 80621", "lat": 40.08, "lon": -104.81},
    ]


def test_geocode_short_query_returns_nothing_without_calling_tomtom(
    mock_api: respx.MockRouter,
) -> None:
    resp = Client().get("/api/geocode", {"q": "De"})
    assert resp.json() == []
    assert not mock_api.calls


def test_plan_endpoint_is_rate_limited_per_client(three_routes: respx.MockRouter) -> None:
    three_routes.post(OPEN_METEO).mock(side_effect=open_meteo_responder(calm))
    client = Client()
    codes = [
        client.post("/api/plan", payload(), content_type="application/json").status_code
        for _ in range(7)
    ]
    assert codes[:6] == [200] * 6
    assert codes[6] == 429


def test_interactive_api_docs_render() -> None:
    page = Client().get("/api/docs")
    assert page.status_code == 200
    # Swagger UI assets must be served too, under /api/ so the proxy/deploy reaches Django
    assert b'src="/api/static/ninja/swagger-ui-bundle.js"' in page.content
    assert Client().get("/api/static/ninja/swagger-ui-bundle.js").status_code == 200
    assert (
        Client().get("/api/openapi.json").json()["info"]["title"] == "Weather-Aware Truck Routing"
    )


def test_timezone_lookup_is_cached(mock_api: respx.MockRouter) -> None:
    om = mock_api.get(url__startswith=OPEN_METEO).respond(
        200, json={"timezone": "America/Denver", "hourly": {}}
    )
    for _ in range(2):
        resp = Client().get("/api/timezone", {"lat": 39.74, "lon": -104.99})
        assert resp.json() == {"timezone": "America/Denver"}
    assert om.call_count == 1
    assert Client().get("/api/timezone", {"lat": 99, "lon": 0}).status_code == 422
