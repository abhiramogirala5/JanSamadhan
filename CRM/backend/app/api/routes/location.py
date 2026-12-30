from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models.social import (
    Corporation,
    District,
    GramPanchayat,
    Mandal,
    Municipality,
    State,
    Taluka,
)
from app.services.geocoding import reverse_geocode

router = APIRouter(prefix="/location", tags=["Location"])


class ResolveGPSRequest(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


@router.get("/states")
def get_states(db: Session = Depends(get_db)):
    rows = list(db.scalars(select(State).order_by(State.name)).all())
    return {"states": [{"id": s.id, "name": s.name, "code": s.code} for s in rows]}


@router.get("/districts/{state_id}")
def get_districts(state_id: str, db: Session = Depends(get_db)):
    rows = list(
        db.scalars(
            select(District).where(District.state_id == state_id).order_by(District.name)
        ).all()
    )
    return {
        "districts": [
            {"id": d.id, "state_id": d.state_id, "name": d.name, "code": d.code} for d in rows
        ]
    }


@router.get("/corporations/{district_id}")
def get_corporations(district_id: str, db: Session = Depends(get_db)):
    rows = list(
        db.scalars(
            select(Corporation)
            .where(Corporation.district_id == district_id)
            .order_by(Corporation.name)
        ).all()
    )
    return {
        "corporations": [
            {"id": r.id, "district_id": r.district_id, "name": r.name, "code": r.code}
            for r in rows
        ]
    }


@router.get("/municipalities/{district_id}")
def get_municipalities(district_id: str, db: Session = Depends(get_db)):
    rows = list(
        db.scalars(
            select(Municipality)
            .where(Municipality.district_id == district_id)
            .order_by(Municipality.name)
        ).all()
    )
    return {
        "municipalities": [
            {"id": r.id, "district_id": r.district_id, "name": r.name, "code": r.code}
            for r in rows
        ]
    }


@router.get("/talukas/{district_id}")
def get_talukas(district_id: str, db: Session = Depends(get_db)):
    rows = list(
        db.scalars(
            select(Taluka).where(Taluka.district_id == district_id).order_by(Taluka.name)
        ).all()
    )
    return {
        "talukas": [
            {"id": r.id, "district_id": r.district_id, "name": r.name, "code": r.code}
            for r in rows
        ]
    }


@router.get("/mandals/{taluka_id}")
def get_mandals(taluka_id: str, db: Session = Depends(get_db)):
    rows = list(
        db.scalars(
            select(Mandal).where(Mandal.taluka_id == taluka_id).order_by(Mandal.name)
        ).all()
    )
    return {
        "mandals": [
            {"id": r.id, "taluka_id": r.taluka_id, "name": r.name, "code": r.code}
            for r in rows
        ]
    }


@router.get("/gram-panchayats/{mandal_id}")
def get_gram_panchayats(mandal_id: str, db: Session = Depends(get_db)):
    rows = list(
        db.scalars(
            select(GramPanchayat)
            .where(GramPanchayat.mandal_id == mandal_id)
            .order_by(GramPanchayat.name)
        ).all()
    )
    return {
        "gram_panchayats": [
            {"id": r.id, "mandal_id": r.mandal_id, "name": r.name, "code": r.code}
            for r in rows
        ]
    }


@router.post("/resolve-gps")
def resolve_gps(payload: ResolveGPSRequest, db: Session = Depends(get_db)):
    geo = reverse_geocode(payload.latitude, payload.longitude)
    matched_state = None
    matched_district = None

    if geo.get("state"):
        state_row = db.scalar(select(State).where(State.name.ilike(f"%{geo['state']}%")))
        if state_row:
            matched_state = {"id": state_row.id, "name": state_row.name}
            if geo.get("district"):
                dist_row = db.scalar(
                    select(District).where(
                        District.state_id == state_row.id,
                        District.name.ilike(f"%{geo['district']}%"),
                    )
                )
                if dist_row:
                    matched_district = {"id": dist_row.id, "name": dist_row.name}

    return {
        "address": geo["address"],
        "pincode": geo["pincode"],
        "state": matched_state,
        "district": matched_district,
    }
