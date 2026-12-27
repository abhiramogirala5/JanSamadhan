from sqlalchemy import select

from app.core.constants import TELANGANA_DEPARTMENTS
from app.database.session import SessionLocal
from app.models.department import Department


def seed():
    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL is not configured in backend/.env")

    with SessionLocal() as db:
        for dept in TELANGANA_DEPARTMENTS:
            name = str(dept["name"])
            jurisdiction = str(dept["jurisdiction"])
            exists = db.scalar(select(Department).where(Department.name == name))
            if not exists:
                db.add(Department(name=name, jurisdiction=jurisdiction, is_active=True))
        db.commit()
    print("Department seed completed.")


if __name__ == "__main__":
    seed()
