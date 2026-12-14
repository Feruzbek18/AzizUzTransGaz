from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.core.admin_bootstrap import create_initial_admin
from app.services.zones.uzbekistan_admin_areas import AdministrativeArea, AdministrativeRegion
from tests.conftest import token_for


def test_liveness_is_available_without_database(client: TestClient) -> None:
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_admin_can_create_region_and_district(client: TestClient, seeded_user) -> None:
    token = token_for(client, "admin@example.com", "correct-horse-battery-staple")
    headers = {"Authorization": f"Bearer {token}"}

    region_response = client.post(
        "/api/v1/regions",
        json={"code": "tashkent_region", "name": "Tashkent Region"},
        headers=headers,
    )
    assert region_response.status_code == 201
    region = region_response.json()
    assert region["code"] == "TASHKENT_REGION"

    district_response = client.post(
        f"/api/v1/regions/{region['id']}/districts",
        json={"code": "yunusabad", "name": "Yunusabad"},
        headers=headers,
    )
    assert district_response.status_code == 201
    assert district_response.json()["region_id"] == region["id"]


def test_admin_catalog_lists_hierarchical_areas_and_boundaries(
    client: TestClient, seeded_user, monkeypatch
) -> None:
    catalog = (
        AdministrativeRegion(
            code="XORAZM-REGION",
            name="Xorazm viloyati",
            districts=(
                AdministrativeArea(
                    code="URGENCH",
                    name="Urganch tumani",
                    boundary={
                        "type": "Polygon",
                        "coordinates": [
                            [[60.5, 41.5], [60.6, 41.5], [60.6, 41.6], [60.5, 41.6], [60.5, 41.5]]
                        ],
                    },
                ),
            ),
        ),
    )
    monkeypatch.setattr(
        "app.api.routes.regions.get_uzbekistan_administrative_regions",
        lambda: catalog,
    )
    token = token_for(client, "admin@example.com", "correct-horse-battery-staple")
    response = client.get(
        "/api/v1/regions/catalog",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    result = response.json()
    assert result["regions"][0]["name"] == "Xorazm viloyati"
    assert result["regions"][0]["districts"][0]["name"] == "Urganch tumani"
    assert result["regions"][0]["districts"][0]["boundary"]["type"] == "Polygon"


def test_area_selection_rejects_unknown_region(
    client: TestClient, seeded_user, monkeypatch
) -> None:
    monkeypatch.setattr(
        "app.api.routes.zones.get_uzbekistan_administrative_regions",
        lambda: (),
    )
    token = token_for(client, "admin@example.com", "correct-horse-battery-staple")
    response = client.post(
        "/api/v1/zones/select-area",
        json={"region_code": "UNKNOWN", "district_code": "UNKNOWN"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Selected region was not found"


def test_regular_user_cannot_create_region(client: TestClient, seeded_user) -> None:
    token = token_for(client, "member@example.com", "another-correct-password")
    response = client.post(
        "/api/v1/regions",
        json={"code": "samarkand", "name": "Samarkand"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403


def test_user_list_does_not_expose_password_hash(client: TestClient, seeded_user) -> None:
    token = token_for(client, "admin@example.com", "correct-horse-battery-staple")
    response = client.get("/api/v1/users", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert len(response.json()) == 2
    assert all("password_hash" not in user for user in response.json())


def test_initial_admin_bootstrap_is_one_time(client: TestClient) -> None:
    session_dependency = client.app.dependency_overrides[get_session]
    session_generator = session_dependency()
    session: Session = next(session_generator)
    admin_id = create_initial_admin(session, "first-admin@example.com", "first-admin-password")
    assert admin_id is not None

    try:
        create_initial_admin(session, "second-admin@example.com", "second-admin-password")
    except ValueError as error:
        assert "already exists" in str(error)
    else:
        raise AssertionError("Bootstrap must reject creating a second initial administrator")
    finally:
        session_generator.close()


def test_invalid_zone_polygon_is_rejected_before_database_write(
    client: TestClient, seeded_user
) -> None:
    token = token_for(client, "admin@example.com", "correct-horse-battery-staple")
    response = client.post(
        "/api/v1/zones",
        json={
            "code": "BAD_SHAPE",
            "name": "Invalid shape",
            "region_id": "00000000-0000-0000-0000-000000000001",
            "boundary": {
                "type": "Polygon",
                "coordinates": [[[0, 0], [1, 1], [1, 0], [0, 1], [0, 0]]],
            },
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 422
    assert "polygon topology" in response.json()["detail"].lower()