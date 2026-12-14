import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import httpx
from shapely.geometry import shape

CATALOG_URL = "https://www.geoboundaries.org/api/current/gbOpen/UZB/{level}/"

REGION_NAMES = {
    "Andijan Region": "Andijon viloyati",
    "Bukhara Region": "Buxoro viloyati",
    "Fergana Region": "Fargʻona viloyati",
    "Jizzakh Region": "Jizzax viloyati",
    "Namangan Region": "Namangan viloyati",
    "Navoi Region": "Navoiy viloyati",
    "Qashqadaryo Region": "Qashqadaryo viloyati",
    "Republic of Karakalpakstan": "Qoraqalpogʻiston Respublikasi",
    "Samarkand Region": "Samarqand viloyati",
    "Sirdaryo Region": "Sirdaryo viloyati",
    "Surxondaryo Region": "Surxondaryo viloyati",
    "Tashkent": "Toshkent shahri",
    "Tashkent Region": "Toshkent viloyati",
    "Xorazm Region": "Xorazm viloyati",
}

DISTRICT_NAMES = {
    "Urgench": "Urganch tumani",
    "Urgench city": "Urganch shahri",
}


class AdministrativeAreaSourceError(ValueError):
    pass


@dataclass(frozen=True)
class AdministrativeArea:
    code: str
    name: str
    boundary: dict[str, Any]


@dataclass(frozen=True)
class AdministrativeRegion:
    code: str
    name: str
    districts: tuple[AdministrativeArea, ...]


def _code(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    result = re.sub(r"[^A-Za-z0-9]+", "-", normalized).strip("-").upper()
    if not result:
        raise AdministrativeAreaSourceError("An administrative area has no usable name")
    return result[:32].rstrip("-")


def _features(level: str, client: httpx.Client) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    try:
        metadata_response = client.get(CATALOG_URL.format(level=level))
        metadata_response.raise_for_status()
        metadata = metadata_response.json()
        download_url = metadata["simplifiedGeometryGeoJSON"]
        if not download_url.startswith("https://www.geoboundaries.org/"):
            raise AdministrativeAreaSourceError("Administrative boundary source URL is invalid")
        geojson_response = client.get(download_url)
        geojson_response.raise_for_status()
        document = geojson_response.json()
    except AdministrativeAreaSourceError:
        raise
    except (httpx.HTTPError, ValueError, KeyError) as error:
        raise AdministrativeAreaSourceError(
            f"Could not load Uzbekistan administrative boundaries ({level}): {error}"
        ) from error

    features = document.get("features") if isinstance(document, dict) else None
    if not isinstance(features, list) or not features:
        raise AdministrativeAreaSourceError(
            f"Uzbekistan administrative boundary source returned no {level} areas"
        )
    return metadata, features


@lru_cache(maxsize=1)
def get_uzbekistan_administrative_regions() -> tuple[AdministrativeRegion, ...]:
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        _, region_features = _features("ADM1", client)
        metadata, district_features = _features("ADM2", client)

    regions: list[tuple[str, str, str, Any]] = []
    for feature in region_features:
        properties = feature.get("properties") or {}
        source_name = properties.get("shapeName")
        if not isinstance(source_name, str) or not feature.get("geometry"):
            continue
        regions.append(
            (
                source_name,
                _code(source_name),
                REGION_NAMES.get(source_name, source_name),
                shape(feature["geometry"]),
            )
        )

    districts: dict[str, list[AdministrativeArea]] = {
        region_code: [] for _, region_code, _, _ in regions
    }
    for feature in district_features:
        properties = feature.get("properties") or {}
        source_name = properties.get("shapeName")
        geometry_data = feature.get("geometry")
        if not isinstance(source_name, str) or not isinstance(geometry_data, dict):
            continue
        district_geometry = shape(geometry_data)
        if district_geometry.is_empty or not district_geometry.is_valid:
            continue
        point = district_geometry.representative_point()
        matching = [region for region in regions if region[3].covers(point)]
        if not matching:
            matching = sorted(
                regions,
                key=lambda region: region[3].intersection(district_geometry).area,
                reverse=True,
            )[:1]
        if not matching or not matching[0][3].intersects(district_geometry):
            continue

        _, region_code, _, _ = matching[0]
        district_name = DISTRICT_NAMES.get(source_name, f"{source_name} tumani")
        districts[region_code].append(
            AdministrativeArea(
                code=_code(source_name),
                name=district_name,
                boundary=geometry_data,
            )
        )

    result = tuple(
        AdministrativeRegion(
            code=region_code,
            name=display_name,
            districts=tuple(sorted(districts[region_code], key=lambda item: item.name.casefold())),
        )
        for _, region_code, display_name, _ in regions
        if districts.get(region_code)
    )
    if not result:
        source_name = metadata.get("boundarySource", "unknown source")
        raise AdministrativeAreaSourceError(
            "Uzbekistan administrative boundaries are unavailable: "
            f"{source_name}"
        )
    return tuple(sorted(result, key=lambda item: item.name.casefold()))
