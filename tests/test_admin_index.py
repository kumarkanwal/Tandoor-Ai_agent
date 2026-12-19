from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import BackgroundTasks

from app.ai.document_builder import _menu_documents
from app.services import admin_index


async def test_menu_document_includes_current_pairings():
    item = SimpleNamespace(
        id=1,
        name="Biryani",
        menu_code="BIRYANI",
        category="Rice",
        price_pkr=500,
        description=None,
        serves_persons=1,
        prep_time_minutes=20,
        course="main",
        spice_level=2,
        is_vegetarian=False,
        is_featured=True,
    )
    session = SimpleNamespace(
        execute=AsyncMock(side_effect=[[(1, "PECHS", True)], [(1, "Raita")]]),
        scalars=AsyncMock(return_value=[item]),
    )
    docs = await _menu_documents(session)
    assert "Suggested pairings: Raita" in docs[0].content
    assert "PECHS: available" in docs[0].content


async def test_index_tasks_are_queued_for_changed_items():
    db = SimpleNamespace(scalars=AsyncMock(return_value=["BIRYANI"]))
    tasks = BackgroundTasks()
    await admin_index.queue_items(db, tasks, [1, 1])
    assert len(tasks.tasks) == 1
    assert tasks.tasks[0].func is admin_index.reindex
    assert tasks.tasks[0].args == ("BIRYANI",)
