from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, CurrentUser, SessionDep
from app.models.region import District, Region
from app.schemas.region import (
    AdministrativeDistrictCatalog,
    AdministrativeRegionCatalog,
    DistrictCreate,
    DistrictRead,
    RegionCreate,
    RegionRead,
)
from app.services.zones.uzbekistan_admin_areas import (
    AdministrativeAreaSourceError,
    get_uzbekistan_administrative_regions,
)

router = APIRouter(prefix="/regions", tags=["regions"])


@router.get("/catalog", summary="List Uzbek regions and districts with map boundaries")
def list_uzbekistan_catalog(_: CurrentUser) -> dict:
    try:
        regions = get_uzbekistan_administrative_regions()
    except AdministrativeAreaSourceError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    return {
        "source": "geoBoundaries gbOpen Uzbekistan ADM1/ADM2",
        "license": "CC BY 3.0 IGO (districts); Open Data Commons ODbL 1.0 (regions)",
        "source_url": "https://www.geoboundaries.org/",
        "regions": [
            AdministrativeRegionCatalog(
                code=region.code,
                name=region.name,
                districts=[
                    AdministrativeDistrictCatalog(
                        code=district.code,
                        name=district.name,
                        boundary=district.boundary,
                    )
                    for district in region.districts
                ],
            ).model_dump()
            for region in regions
        ],
    }


@router.get("", response_model=list[RegionRead], summary="List regions")
def list_regions(session: SessionDep, _: CurrentUser) -> list[Region]:
    return list(session.scalars(select(Region).where(Region.is_active).order_by(Region.name)))


@router.post("", response_model=RegionRead, status_code=status.HTTP_201_CREATED)
def create_region(payload: RegionCreate, session: SessionDep, _: AdminUser) -> Region:
    region = Region(code=payload.code, name=payload.name)
    session.add(region)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409, detail="A region with this code already exists"
        ) from None
    session.refresh(region)
    return region


@router.get("/{region_id}/districts", response_model=list[DistrictRead])
def list_districts(region_id: UUID, session: SessionDep, _: CurrentUser) -> list[District]:
    if session.get(Region, region_id) is None:
        raise HTTPException(status_code=404, detail="Region not found")
    statement = select(District).where(
        District.region_id == region_id, District.is_active
    ).order_by(District.name)
    return list(session.scalars(statement))


@router.post(
    "/{region_id}/districts",
    response_model=DistrictRead,
    status_code=status.HTTP_201_CREATED,
)
def create_district(
    region_id: UUID,
    payload: DistrictCreate,
    session: SessionDep,
    _: AdminUser,
) -> District:
    if session.get(Region, region_id) is None:
        raise HTTPException(status_code=404, detail="Region not found")
    district = District(region_id=region_id, code=payload.code, name=payload.name)
    session.add(district)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409, detail="A district with this code already exists in the region"
        ) from None
    session.refresh(district)
    return district