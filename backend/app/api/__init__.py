from fastapi import APIRouter, Depends
from app.api.authz import authorize
from app.api.projects import router as projects_router
from app.api.repositories import router as repositories_router
from app.api.users import router as users_router
from app.api.tasks import router as tasks_router
from app.api.commits import router as commits_router
from app.api.reconciliations import router as reconciliations_router
from app.api.hooks import router as hooks_router
from app.api.events import router as events_router
from app.api.prd import router as prd_router, standalone_router as standalone_prd_router
from app.api.activity import router as activity_router
from app.api.jobs import router as jobs_router
from app.api.system import router as system_router
from app.api.decisions import router as decisions_router
from app.api.ai import router as ai_router
from app.api.documents import router as documents_router
from app.api.understanding import router as understanding_router
from app.api.planning import router as planning_router
from app.api.calibration import router as calibration_router
from app.api.auth import router as auth_router
from app.api.collab import router as collab_router
from app.api.contact import router as contact_router

api_router = APIRouter(prefix="/api/v1", dependencies=[Depends(authorize)])

api_router.include_router(auth_router)
api_router.include_router(contact_router)
api_router.include_router(projects_router)
api_router.include_router(repositories_router)
api_router.include_router(users_router)
api_router.include_router(tasks_router)
api_router.include_router(commits_router)
api_router.include_router(reconciliations_router)
api_router.include_router(hooks_router)
api_router.include_router(events_router)
api_router.include_router(prd_router)
api_router.include_router(standalone_prd_router)
api_router.include_router(activity_router)
api_router.include_router(jobs_router)
api_router.include_router(system_router)
api_router.include_router(decisions_router)
api_router.include_router(ai_router)
api_router.include_router(documents_router)
api_router.include_router(understanding_router)
api_router.include_router(planning_router)
api_router.include_router(calibration_router)
api_router.include_router(collab_router)

__all__ = ["api_router"]
