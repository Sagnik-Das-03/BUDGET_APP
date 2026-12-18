from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import KpiDefinition
from app.repositories.app_settings import AppSettingRepository

# An amount; an amount as a share of income; a formula that is a share already.
FORMATS = ("money", "pct_of_income", "percent")

# Seeded once per profile, then entirely the user's: editing or deleting one
# is never undone, which is why seeding is tracked by a flag rather than by
# "does a KPI with this name exist".
DEFAULT_KPIS = [
    ("Remaining", "income - savings - investment", "money",
     "Income minus Savings and Investments: what this period's income leaves you to spend after setting money aside."),
]
_SEEDED_KEY = "kpis_seeded"


class KpiRepository:
    def __init__(self, session: Session):
        self.session = session

    def list(self) -> list[KpiDefinition]:
        return list(self.session.scalars(select(KpiDefinition).order_by(KpiDefinition.id)))

    def get(self, kpi_id: int) -> Optional[KpiDefinition]:
        return self.session.get(KpiDefinition, kpi_id)

    def create(self, name: str, formula: str, format: str = "money", description: Optional[str] = None) -> KpiDefinition:
        kpi = KpiDefinition(name=name.strip(), formula=formula.strip(), format=format, description=description)
        self.session.add(kpi)
        self.session.flush()
        return kpi

    def update(self, kpi: KpiDefinition, name: str, formula: str, format: str, description: Optional[str]) -> KpiDefinition:
        kpi.name, kpi.formula, kpi.format, kpi.description = name.strip(), formula.strip(), format, description
        self.session.flush()
        return kpi

    def delete(self, kpi: KpiDefinition) -> None:
        self.session.delete(kpi)
        self.session.flush()

    def seed_defaults(self) -> None:
        settings = AppSettingRepository(self.session)
        if settings.get(_SEEDED_KEY):
            return
        if not self.list():
            for name, formula, fmt, description in DEFAULT_KPIS:
                self.create(name, formula, fmt, description)
        settings.set(_SEEDED_KEY, "1")
