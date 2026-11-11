"""Idempotent seed: inserts missing config keys and the system_state row.

Usage: uv run python -m app.seed
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config_seed import CONFIG_SEED
from app.models import AuditLog, ConfigRegistry, Profile, SystemState


def seed(session: Session) -> int:
    """Insert missing rows; returns the number of config keys added. Never edits existing values."""
    if session.get(Profile, "default") is None:
        session.add(
            Profile(
                id="default",
                name="Default Paper Profile",
                starting_capital_paise=10000000,  # ₹1,00,000 (O-3)
                mode="PAPER",
                is_active=True,
                description="Primary INR 1,00,000 paper trading portfolio",
            )
        )
    if session.get(Profile, "live_pilot") is None:
        session.add(
            Profile(
                id="live_pilot",
                name="Live Sized Paper Profile",
                starting_capital_paise=2500000,  # ₹25,000 shadow pilot
                mode="PAPER",
                is_active=True,
                description="Staged live pilot capital size for shadow execution",
            )
        )

    existing = set(session.scalars(select(ConfigRegistry.key)))
    added = 0
    for spec in CONFIG_SEED:
        if spec["key"] in existing:
            continue
        session.add(ConfigRegistry(value=spec["default"], version=1, updated_by="seed", **spec))
        session.add(
            AuditLog(actor="system", action="config.seed", target=spec["key"],
                     after=spec["default"])
        )
        added += 1
    if session.get(SystemState, 1) is None:
        session.add(SystemState(id=1, mode="PAPER", halted=False))
    session.commit()
    return added


if __name__ == "__main__":
    from app.db import get_sessionmaker

    with get_sessionmaker()() as s:
        print(f"config keys added: {seed(s)}")

