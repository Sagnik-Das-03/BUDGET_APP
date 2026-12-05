from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account
from typing import Optional

# Only the name the default account gets when a profile has none at all;
# after that it is found by its is_default flag, never by this name.
DEFAULT_ACCOUNT_NAME = "Primary"


class AccountRepository:
    def __init__(self, session: Session):
        self.session = session

    def list(self, include_inactive: bool = False) -> list[Account]:
        stmt = select(Account).order_by(Account.name)
        if not include_inactive:
            stmt = stmt.where(Account.is_active.is_(True))
        return list(self.session.scalars(stmt))

    def get_by_name(self, name: str) -> Optional[Account]:
        return self.session.scalar(select(Account).where(Account.name == name))

    def get_or_create(self, name: str, account_type: str = "General") -> Account:
        acct = self.get_by_name(name)
        if acct:
            return acct
        acct = Account(name=name, account_type=account_type, is_active=True)
        self.session.add(acct)
        self.session.flush()
        return acct

    def deactivate(self, account_id: int) -> Optional[Account]:
        acct = self.session.get(Account, account_id)
        if not acct:
            return None
        acct.is_active = False
        self.session.flush()
        return acct

    def default(self) -> Account:
        """The account flagged is_default. A profile from before the flag
        existed has its account named "Primary" flagged once; a profile with
        neither gets a new "Primary"."""
        acct = self.session.scalar(select(Account).where(Account.is_default.is_(True)).order_by(Account.id))
        if acct is None:
            acct = self.get_or_create(DEFAULT_ACCOUNT_NAME, "General")
            acct.is_default = True
            self.session.flush()
        return acct

    def ensure_default(self) -> Account:
        return self.default()

    def set_default(self, acct: Account) -> None:
        for other in self.session.scalars(select(Account).where(Account.is_default.is_(True))):
            other.is_default = False
        acct.is_default = True
        self.session.flush()

    def resolve(self, name: Optional[str]) -> Account:
        """The named account (created if new), or the default when the name is blank."""
        return self.get_or_create(name.strip()) if name and name.strip() else self.default()
