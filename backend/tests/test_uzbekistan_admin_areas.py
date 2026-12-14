from shapely.geometry import Polygon, mapping

from app.services.zones import uzbekistan_admin_areas as areas


def _feature(name: str, geometry: Polygon) -> dict:
    return {
        "type": "Feature",
        "properties": {"shapeName": name},
        "geometry": mapping(geometry),
    }


def test_catalog_groups_districts_by_province(monkeypatch) -> None:
    province = Polygon(
        [(60.0, 41.0), (61.0, 41.0), (61.0, 42.0), (60.0, 42.0), (60.0, 41.0)]
    )
    district = Polygon(
        [(60.2, 41.2), (60.4, 41.2), (60.4, 41.4), (60.2, 41.4), (60.2, 41.2)]
    )

    def fake_features(level, _client):
        if level == "ADM1":
            return {}, [_feature("Xorazm Region", province)]
        return {"boundarySource": "test"}, [_feature("Urgench", district)]

    monkeypatch.setattr(areas, "_features", fake_features)
    areas.get_uzbekistan_administrative_regions.cache_clear()
    try:
        catalog = areas.get_uzbekistan_administrative_regions()
    finally:
        areas.get_uzbekistan_administrative_regions.cache_clear()

    assert len(catalog) == 1
    assert catalog[0].name == "Xorazm viloyati"
    assert catalog[0].districts[0].code == "URGENCH"
    assert catalog[0].districts[0].name == "Urganch tumani"
