import json
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, UploadFile, status
from geoalchemy2.shape import from_shape, to_shape
from pydantic import ValidationError
from shapely.geometry import mapping
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.deps import AdminUser, CurrentUser, SessionDep
from app.models.consumption import DailyConsumption
from app.models.region import District, Region
from app.models.zone import GasZone, WeatherPoint, ZoneStatistics
from app.schemas.zone import (
    GeoJSONImportResult,
    SelectedAreaRequest,
    SelectedAreaResult,
    ZoneCreate,
    ZoneRead,
    ZoneStatisticsRead,
    ZoneUpdate,
    ZoneWeatherPointRead,
)
from app.services.zones.geometry import (
    ZoneGeometryError,
    parse_zone_geometry,
    sample_zone_points,
    zone_center,
)
from app.services.zones.uzbekistan_admin_areas import (
    AdministrativeAreaSourceError,
    get_uzbekistan_administrative_regions,
)

router = APIRouter(prefix="/zones", tags=["geozones"])
MAX_GEOJSON_BYTES = 10 * 1024 * 1024
MAX_GEOJSON_FEATURES = 1000


def _validate_boundary(boundary: dict[str, Any]):
    try:
        return parse_zone_geometry(boundary)
    except ZoneGeometryError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


def _validate_region_and_district(
    session: SessionDep, region_id: UUID, district_id: UUID | None
) -> None:
    region = session.get(Region, region_id)
    if region is None or not region.is_active:
        raise HTTPException(status_code=404, detail="Active region not found")
    if district_id is not None:
        district = session.get(District, district_id)
        if district is None or not district.is_active or district.region_id != region_id:
            raise HTTPException(
                status_code=422, detail="District must belong to the selected region"
            )


def _make_zone(payload: ZoneCreate, geometry) -> GasZone:
    zone = GasZone(
        code=payload.code,
        name=payload.name,
        region_id=payload.region_id,
        district_id=payload.district_id,
        boundary=from_shape(geometry, srid=4326),
        center_point=from_shape(zone_center(geometry), srid=4326),
    )
    zone.weather_points = [
        WeatherPoint(
            code=f"P{index:03d}",
            location=from_shape(point, srid=4326),
            weight=1,
        )
        for index, point in enumerate(sample_zone_points(geometry), start=1)
    ]
    if payload.statistics is not None:
        statistics = payload.statistics
        if any(
            value is not None
            for value in (
                statistics.population,
                statistics.households,
                statistics.industrial_facilities,
                statistics.supply_capacity_m3_day,
            )
        ):
            zone.statistics.append(
                ZoneStatistics(
                    effective_on=statistics.effective_on,
                    population=statistics.population,
                    households=statistics.households,
                    industrial_facilities=statistics.industrial_facilities,
                    supply_capacity_m3_day=statistics.supply_capacity_m3_day,
                    source="admin",
                )
            )
    return zone


def _zone_read(zone: GasZone) -> ZoneRead:
    boundary = mapping(to_shape(zone.boundary))
    center = mapping(to_shape(zone.center_point)) if zone.center_point is not None else None
    points = [
        ZoneWeatherPointRead(
            id=point.id,
            code=point.code,
            longitude=to_shape(point.location).x,
            latitude=to_shape(point.location).y,
            weight=float(point.weight),
        )
        for point in zone.weather_points
    ]
    statistics = [ZoneStatisticsRead.model_validate(item) for item in zone.statistics]
    return ZoneRead(
        id=zone.id,
        code=zone.code,
        name=zone.name,
        region_id=zone.region_id,
        district_id=zone.district_id,
        boundary=boundary,
        center_point=center,
        is_active=zone.is_active,
        statistics=statistics,
        weather_points=points,
    )


def _zone_query():
    return select(GasZone).options(
        selectinload(GasZone.statistics), selectinload(GasZone.weather_points)
    )


@router.post(
    "/select-area",
    response_model=SelectedAreaResult,
    summary="Create or select a zone from the Uzbekistan region and district catalog",
)
def select_administrative_area(
    payload: SelectedAreaRequest,
    session: SessionDep,
    _: AdminUser,
) -> SelectedAreaResult:
    try:
        catalog = get_uzbekistan_administrative_regions()
    except AdministrativeAreaSourceError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error

    region_data = next((item for item in catalog if item.code == payload.region_code), None)
    if region_data is None:
        raise HTTPException(status_code=404, detail="Selected region was not found")
    district_data = next(
        (item for item in region_data.districts if item.code == payload.district_code),
        None,
    )
    if district_data is None:
        raise HTTPException(status_code=404, detail="Selected district was not found")

    region = session.scalar(select(Region).where(Region.code == region_data.code))
    if region is None:
        region = Region(code=region_data.code, name=region_data.name)
        session.add(region)
        session.flush()
    elif not region.is_active:
        region.is_active = True

    district = session.scalar(
        select(District).where(
            District.region_id == region.id,
            District.code == district_data.code,
        )
    )
    if district is None:
        district = District(
            region_id=region.id,
            code=district_data.code,
            name=district_data.name,
        )
        session.add(district)
        session.flush()
    elif not district.is_active:
        district.is_active = True

    zone_code = f"{region.code}-{district.code}"[:32].rstrip("-")
    existing_zone = session.scalar(_zone_query().where(GasZone.code == zone_code))
    if existing_zone is not None:
        session.commit()
        zone = existing_zone
    else:
        geometry = _validate_boundary(district_data.boundary)
        zone = _make_zone(
            ZoneCreate(
                code=zone_code,
                name=district_data.name,
                region_id=region.id,
                district_id=district.id,
                boundary=district_data.boundary,
            ),
            geometry,
        )
        session.add(zone)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raise HTTPException(
                status_code=409, detail="Selected district conflicts with existing data"
            ) from None
        session.refresh(zone)

    actual_rows = session.scalar(
        select(func.count())
        .select_from(DailyConsumption)
        .where(
            DailyConsumption.zone_id == zone.id,
            DailyConsumption.data_kind == "actual",
        )
    )
    return SelectedAreaResult(
        zone=_zone_read(zone),
        actual_consumption_rows=actual_rows or 0,
    )


@router.get("/geojson", summary="Export active zones as a GeoJSON FeatureCollection")
def export_geojson(session: SessionDep, _: CurrentUser) -> dict[str, Any]:
    zones = session.scalars(
        _zone_query().where(GasZone.is_active).order_by(GasZone.code)
    ).all()
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": str(zone.id),
                "geometry": mapping(to_shape(zone.boundary)),
                "properties": {
                    "code": zone.code,
                    "name": zone.name,
                    "region_id": str(zone.region_id),
                    "district_id": str(zone.district_id) if zone.district_id else None,
                    "is_active": zone.is_active,
                },
            }
            for zone in zones
        ],
    }


@router.post(
    "/geojson",
    response_model=GeoJSONImportResult,
    status_code=status.HTTP_201_CREATED,
    summary="Import zones from a GeoJSON FeatureCollection (admin only)",
)
async def import_geojson(
    file: UploadFile,
    session: SessionDep,
    _: AdminUser,
) -> GeoJSONImportResult:
    raw_content = await file.read(MAX_GEOJSON_BYTES + 1)
    if len(raw_content) > MAX_GEOJSON_BYTES:
        raise HTTPException(status_code=413, detail="GeoJSON upload exceeds 10 MiB")
    try:
        document = json.loads(raw_content)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(
            status_code=400, detail="Upload must contain valid UTF-8 GeoJSON"
        ) from None

    if not isinstance(document, dict) or document.get("type") != "FeatureCollection":
        raise HTTPException(status_code=422, detail="GeoJSON root must be a FeatureCollection")
    features = document.get("features")
    if not isinstance(features, list) or not features:
        raise HTTPException(status_code=422, detail="FeatureCollection must contain features")
    if len(features) > MAX_GEOJSON_FEATURES:
        raise HTTPException(status_code=413, detail="A maximum of 1000 features may be imported")

    prepared: list[tuple[ZoneCreate, Any]] = []
    seen_codes: set[str] = set()
    for index, feature in enumerate(features):
        try:
            if not isinstance(feature, dict) or feature.get("type") != "Feature":
                raise ValueError("Each item must be a GeoJSON Feature")
            properties = feature.get("properties")
            if not isinstance(properties, dict):
                raise ValueError("Feature properties must be an object")
            region_code = str(properties.get("region_code", "")).strip().upper()
            region = session.scalar(select(Region).where(Region.code == region_code))
            if region is None or not region.is_active:
                raise ValueError(f"Unknown active region_code: {region_code}")
            district_id = None
            district_code = properties.get("district_code")
            if district_code:
                district = session.scalar(
                    select(District).where(
                        District.region_id == region.id,
                        District.code == str(district_code).strip().upper(),
                    )
                )
                if district is None or not district.is_active:
                    raise ValueError(f"Unknown district_code: {district_code}")
                district_id = district.id
            payload = ZoneCreate(
                code=properties.get("code", ""),
                name=properties.get("name", ""),
                region_id=region.id,
                district_id=district_id,
                boundary=feature.get("geometry") or {},
            )
            if payload.code in seen_codes:
                raise ValueError(f"Duplicate zone code in upload: {payload.code}")
            seen_codes.add(payload.code)
            geometry = _validate_boundary(payload.boundary)
            prepared.append((payload, geometry))
        except (ValueError, ValidationError, HTTPException) as error:
            detail = error.detail if isinstance(error, HTTPException) else str(error)
            raise HTTPException(
                status_code=422, detail=f"Feature {index + 1}: {detail}"
            ) from error

    existing_codes = set(
        session.scalars(select(GasZone.code).where(GasZone.code.in_(seen_codes))).all()
    )
    if existing_codes:
        raise HTTPException(
            status_code=409,
            detail=f"Zone codes already exist: {', '.join(sorted(existing_codes))}",
        )

    zones = [_make_zone(payload, geometry) for payload, geometry in prepared]
    session.add_all(zones)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409, detail="A zone code conflicts with existing data"
        ) from None
    return GeoJSONImportResult(imported_count=len(zones), zone_ids=[zone.id for zone in zones])


@router.get("", response_model=list[ZoneRead], summary="List geozones")
def list_zones(
    session: SessionDep,
    _: CurrentUser,
    region_id: UUID | None = None,
    district_id: UUID | None = None,
    active: bool = True,
) -> list[ZoneRead]:
    statement = _zone_query().where(GasZone.is_active == active).order_by(GasZone.code)
    if region_id is not None:
        statement = statement.where(GasZone.region_id == region_id)
    if district_id is not None:
        statement = statement.where(GasZone.district_id == district_id)
    return [_zone_read(zone) for zone in session.scalars(statement).all()]


@router.post("", response_model=ZoneRead, status_code=status.HTTP_201_CREATED)
def create_zone(payload: ZoneCreate, session: SessionDep, _: AdminUser) -> ZoneRead:
    geometry = _validate_boundary(payload.boundary)
    _validate_region_and_district(session, payload.region_id, payload.district_id)
    zone = _make_zone(payload, geometry)
    session.add(zone)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409, detail="Zone code already exists or data conflicts"
        ) from None
    session.refresh(zone)
    return _zone_read(zone)


@router.get("/{zone_id}", response_model=ZoneRead, summary="Get a geozone")
def get_zone(zone_id: UUID, session: SessionDep, _: CurrentUser) -> ZoneRead:
    zone = session.scalar(_zone_query().where(GasZone.id == zone_id))
    if zone is None:
        raise HTTPException(status_code=404, detail="Geozone not found")
    return _zone_read(zone)


@router.patch("/{zone_id}", response_model=ZoneRead, summary="Update a geozone (admin only)")
def update_zone(
    zone_id: UUID,
    payload: ZoneUpdate,
    session: SessionDep,
    _: AdminUser,
) -> ZoneRead:
    zone = session.scalar(_zone_query().where(GasZone.id == zone_id))
    if zone is None:
        raise HTTPException(status_code=404, detail="Geozone not found")

    changes = payload.model_dump(exclude_unset=True)
    if "boundary" in changes and changes["boundary"] is not None:
        geometry = _validate_boundary(changes.pop("boundary"))
        zone.boundary = from_shape(geometry, srid=4326)
        zone.center_point = from_shape(zone_center(geometry), srid=4326)
        zone.weather_points.clear()
        zone.weather_points.extend(
            WeatherPoint(
                code=f"P{index:03d}", location=from_shape(point, srid=4326), weight=1
            )
            for index, point in enumerate(sample_zone_points(geometry), start=1)
        )
    if "district_id" in changes and changes["district_id"] is not None:
        _validate_region_and_district(session, zone.region_id, changes["district_id"])
    for field, value in changes.items():
        setattr(zone, field, value)

    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409, detail="Zone update conflicts with existing data"
        ) from None
    session.refresh(zone)
    return _zone_read(zone)