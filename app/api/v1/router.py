from fastapi import APIRouter, Depends

from app.api.v1.routes.admin import router as admin_router
from app.api.v1.routes.admin_panel import router as panel_router
from app.api.v1.routes.branches import router as branches_router
from app.api.v1.routes.chat import router as chat_router
from app.api.v1.routes.chat_sessions import router as chat_sessions_router
from app.api.v1.routes.ingredients import router as ingredients_router
from app.api.v1.routes.menu import router as menu_router
from app.api.v1.routes.menu_availability import router as menu_availability_router
from app.api.v1.routes.menu_items import router as menu_items_router
from app.api.v1.routes.orders import router as orders_router
from app.api.v1.routes.recipe_items import router as recipe_items_router
from app.api.v1.routes.staff_auth import router as auth_router
from app.api.v1.routes.staff_workflows import router as staff_workflows_router
from app.api.v1.routes.suppliers import router as suppliers_router
from app.dependencies.admin import require_admin_for_writes

router = APIRouter(prefix="/api/v1")
router.include_router(branches_router, dependencies=[Depends(require_admin_for_writes)])
router.include_router(
    suppliers_router, dependencies=[Depends(require_admin_for_writes)]
)
router.include_router(
    ingredients_router, dependencies=[Depends(require_admin_for_writes)]
)
router.include_router(
    menu_items_router, dependencies=[Depends(require_admin_for_writes)]
)
router.include_router(
    menu_availability_router, dependencies=[Depends(require_admin_for_writes)]
)
router.include_router(
    recipe_items_router, dependencies=[Depends(require_admin_for_writes)]
)
router.include_router(chat_router)
router.include_router(chat_sessions_router)
router.include_router(orders_router)
router.include_router(menu_router)
router.include_router(staff_workflows_router)
router.include_router(admin_router)

router.include_router(auth_router)
router.include_router(panel_router)
