import pytest
from pydantic import ValidationError
from shapely.geometry import MultiPolygon

from app.schemas.zone import ZoneUpdate
from app.services.zones.geometry import (
    ZoneGeometryError,
    parse_zone_geometry,
    sample_zone_points,
    zone_center,
)


def test_polygon_is_normalized_and_sample_points_are_inside() -> None:
    polygon = parse_zone_geometry(
        {
            "type": "Polygon",
            "coordinates": [[[69.0, 41.0], [69.2, 41.0], [69.2, 41.2], [69.0, 41.2], [69.0, 41.0]]],
        }
    )

    assert isinstance(polygon, MultiPolygon)
    points = sample_zone_points(polygon)
    assert len(points) >= 3
    assert all(polygon.contains(point) for point in points)
    assert polygon.covers(zone_center(polygon))


def test_very_narrow_polygon_still_gets_multiple_interior_samples() -> None:
    polygon = parse_zone_geometry(
        {
            "type": "Polygon",
            "coordinates": [
                [[69.0, 40.0], [69.0000001, 40.0], [69.0000001, 41.0], [69.0, 41.0], [69.0, 40.0]]
            ],
        }
    )

    points = sample_zone_points(polygon)
    assert len(points) >= 3
    assert all(polygon.contains(point) for point in points)


@pytest.mark.parametrize(
    "geometry",
    [
        {"type": "Point", "coordinates": [69.0, 41.0]},
        {
            "type": "Polygon",
            "coordinates": [[[0, 0], [1, 1], [1, 0], [0, 1], [0, 0]]],
        },
        {
            "type": "Polygon",
            "coordinates": [[[190, 0], [191, 0], [191, 1], [190, 1], [190, 0]]],
        },
    ],
)
def test_rejects_non_polygon_invalid_topology_and_out_of_range_coordinates(geometry) -> None:
    with pytest.raises(ZoneGeometryError):
        parse_zone_geometry(geometry)


@pytest.mark.parametrize("payload", [{}, {"name": None}, {"boundary": None}, {"is_active": None}])
def test_zone_patch_rejects_empty_or_null_non_nullable_fields(payload) -> None:
    with pytest.raises(ValidationError):
        ZoneUpdate.model_validate(payload)