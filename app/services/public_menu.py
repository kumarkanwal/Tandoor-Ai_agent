from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.public_menu import list_items


async def get_menu(
    db: AsyncSession, branch: str | None, course: str | None
) -> list[dict]:
    items = await list_items(db, branch, course)
    return [
        {
            "id": item.id,
            "name": item.name,
            "menu_code": item.menu_code,
            "price_pkr": item.price_pkr,
            "serves_persons": item.serves_persons,
            "spice_level": item.spice_level,
            "is_vegetarian": item.is_vegetarian,
            "course": item.course,
            "is_featured": item.is_featured,
            "image_url": item.image_url,
        }
        for item in items
    ]
