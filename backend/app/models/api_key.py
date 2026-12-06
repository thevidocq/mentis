import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, String, Table, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedMixin, IdMixin

# Customers a tenant key may use (none for platform keys and for keys on all the creator's customers).
api_key_tenants = Table(
    "api_key_tenants",
    Base.metadata,
    Column("api_key_id", Uuid, ForeignKey("api_keys.id", ondelete="CASCADE"), primary_key=True),
    Column("tenant_id", Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True, index=True),
)


class ApiKey(IdMixin, CreatedMixin, Base):
    """A key for another product (SOAR, ticketing, document sync) to use Mentis (since 0.11.0).

    A key acts for the person who created it and never has more: a tenant key (Tenant Admin) only
    on the customers ticked for it that its creator still has, a platform key (Super Admin) only on
    platform operations. The token is shown once; only its SHA-256 is stored.
    """

    __tablename__ = "api_keys"

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    # The token is "mts_<prefix>.<secret>": the prefix finds the row, the hash proves the secret.
    prefix: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    secret_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # "tenant" | "platform"
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    scopes: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    all_tenants: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    tenants: Mapped[list["Tenant"]] = relationship(secondary=api_key_tenants, lazy="selectin", order_by="Tenant.name")  # noqa: F821
    allowed_ips: Mapped[list] = mapped_column(JSON, default=list, nullable=False)  # networks; empty = any
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_ip: Mapped[str | None] = mapped_column(String(64))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)

    @property
    def tenant_ids(self) -> set[uuid.UUID]:
        return {t.id for t in self.tenants}
