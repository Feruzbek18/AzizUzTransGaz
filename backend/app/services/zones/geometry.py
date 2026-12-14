from typing import Any

from shapely import force_2d
from shapely.geometry import MultiPolygon, Point, Polygon, shape
from shapely.validation import explain_validity


class ZoneGeometryError(ValueError):
    """Raised when input GeoJSON is not a valid WGS84 polygon geometry."""


def parse_zone_geometry(geojson: dict[str, Any]) -> MultiPolygon:
    if not isinstance(geojson, dict) or geojson.get("type") not in {"Polygon", "MultiPolygon"}:
        raise ZoneGeometryError("Geometry must be a GeoJSON Polygon or MultiPolygon")
    try:
        geometry = force_2d(shape(geojson))
    except (TypeError, ValueError, KeyError) as error:
        raise ZoneGeometryError(f"Invalid GeoJSON geometry: {error}") from error

    if isinstance(geometry, Polygon):
        geometry = MultiPolygon([geometry])
    if not isinstance(geometry, MultiPolygon) or geometry.is_empty:
        raise ZoneGeometryError("Geometry must contain at least one polygon")
    if len(geometry.geoms) > 16:
        raise ZoneGeometryError("Geometry may contain at most 16 separate polygon parts")
    if not geometry.is_valid:
        raise ZoneGeometryError(f"Invalid polygon topology: {explain_validity(geometry)}")
    if geometry.area <= 0:
        raise ZoneGeometryError("Polygon area must be greater than zero")
    min_x, min_y, max_x, max_y = geometry.bounds
    if min_x < -180 or max_x > 180 or min_y < -90 or max_y > 90:
        raise ZoneGeometryError("Coordinates must use longitude/latitude in EPSG:4326")
    return geometry


def sample_zone_points(geometry: MultiPolygon, max_points: int = 16) -> list[Point]:
    if max_points < 3:
        raise ValueError("At least three weather points must be allowed per zone")
    polygons = sorted(geometry.geoms, key=lambda polygon: polygon.area, reverse=True)
    if len(polygons) > max_points:
        raise ValueError("Polygon has more separate parts than the weather point limit")

    points = [polygon.representative_point() for polygon in polygons]
    seen = {(point.x, point.y) for point in points}
    target_count = min(max_points, max(3, len(polygons)))

    for polygon, representative in zip(polygons, tuple(points), strict=True):
        distance_to_boundary = representative.distance(polygon.boundary)
        offset = distance_to_boundary * 0.25
        for delta_x, delta_y in ((offset, 0), (-offset, 0), (0, offset), (0, -offset)):
            candidate = Point(representative.x + delta_x, representative.y + delta_y)
            key = (candidate.x, candidate.y)
            if geometry.contains(candidate) and key not in seen:
                seen.add(key)
                points.append(candidate)
                if len(points) >= target_count:
                    return points[:max_points]

    min_x, min_y, max_x, max_y = geometry.bounds

    for divisions in (4, 8, 16, 32, 64):
        columns = divisions
        rows = divisions
        for row in range(rows):
            y = min_y + (row + 0.5) * (max_y - min_y) / rows
            for column in range(columns):
                x = min_x + (column + 0.5) * (max_x - min_x) / columns
                point = Point(x, y)
                key = (x, y)
                if key not in seen and geometry.contains(point):
                    seen.add(key)
                    points.append(point)
                    if len(points) >= target_count:
                        return points[:max_points]

    if len(points) < target_count:
        raise ZoneGeometryError("Could not generate three distinct interior weather sample points")
    return points[:max_points]


def zone_center(geometry: MultiPolygon) -> Point:
    center = geometry.centroid
    return center if geometry.covers(center) else geometry.representative_point()