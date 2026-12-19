"""Build plain-text documents (menu, branches, profile) ready to embed."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.profile_reader import read_profile_sections
from app.models import Branch, MenuAvailability, MenuItem, MenuPairing

PROFILE_PATH = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "Urban_Tandoor_Grill_Restaurant_Profile.docx"
)


@dataclass
class DocumentDraft:
    title: str
    document_type: str
    content: str
    source_identifier: str
    branch_id: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


async def _menu_documents(session: AsyncSession) -> list[DocumentDraft]:
    rows = await session.execute(
        select(
            MenuAvailability.menu_item_id, Branch.name, MenuAvailability.is_available
        ).join(Branch, Branch.id == MenuAvailability.branch_id)
    )
    availability: dict[int, list[str]] = {}
    for menu_item_id, branch_name, is_available in rows:
        status = {True: "available", False: "not available"}.get(
            is_available, "unknown"
        )
        availability.setdefault(menu_item_id, []).append(f"{branch_name}: {status}")

    pair_rows = await session.execute(
        select(MenuPairing.menu_item_id, MenuItem.name)
        .join(MenuItem, MenuItem.id == MenuPairing.paired_item_id)
        .where(MenuItem.is_active.is_(True))
        .order_by(MenuPairing.priority, MenuPairing.id)
    )
    pairings: dict[int, list[str]] = {}
    for item_id, name in pair_rows:
        pairings.setdefault(item_id, []).append(name)

    items = await session.scalars(select(MenuItem).where(MenuItem.is_active.is_(True)))
    drafts = []
    for item in items:
        price = (
            f"PKR {item.price_pkr:,.0f}" if item.price_pkr is not None else "not set"
        )
        content = "\n".join(
            [
                f"Menu item: {item.name} ({item.menu_code})",
                f"Category: {item.category or 'Uncategorised'}",
                f"Price: {price}",
                f"Description: {item.description or 'No description'}",
                f"Serves: {item.serves_persons}",
                f"Preparation minutes: {item.prep_time_minutes if item.prep_time_minutes is not None else 'unknown'}",
                f"Course: {item.course or 'unknown'}",
                f"Spice level: {item.spice_level if item.spice_level is not None else 'unknown'}",
                f"Vegetarian: {'yes' if item.is_vegetarian else 'no'}",
                f"Featured: {'yes' if item.is_featured else 'no'}",
                f"Branch availability: {', '.join(availability.get(item.id, [])) or 'unknown'}",
                f"Suggested pairings: {', '.join(pairings.get(item.id, [])) or 'none'}",
            ]
        )
        drafts.append(
            DocumentDraft(
                title=item.name,
                document_type="menu_item",
                content=content,
                source_identifier=f"menu_item:{item.menu_code}",
                metadata={"menu_code": item.menu_code, "category": item.category},
            )
        )
    return drafts


async def _branch_documents(session: AsyncSession) -> list[DocumentDraft]:
    branches = await session.scalars(select(Branch).where(Branch.is_active.is_(True)))
    return [
        DocumentDraft(
            title=f"Branch {b.name}",
            document_type="branch",
            content=(
                f"Branch: {b.name} ({b.branch_code})\n"
                f"Address: {b.address or 'not set'}\n"
                f"Hours: {b.operating_hours or 'not set'}\n"
                f"Tables: {b.table_count}, Seats: {b.seat_capacity}"
            ),
            source_identifier=f"branch:{b.branch_code}",
            branch_id=b.id,
        )
        for b in branches
    ]


def _profile_documents(path: Path = PROFILE_PATH) -> list[DocumentDraft]:
    if not path.exists():
        return []
    return [
        DocumentDraft(
            title=title,
            document_type="profile",
            content=f"{title}\n{text}",
            source_identifier=f"profile:{index}",
        )
        for index, (title, text) in enumerate(read_profile_sections(path))
    ]


async def build_documents(session: AsyncSession) -> list[DocumentDraft]:
    return [
        *await _menu_documents(session),
        *await _branch_documents(session),
        *_profile_documents(),
    ]
