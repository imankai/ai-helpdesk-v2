"""Staff tools.

POST /api/admin/reset-demo   staff only, body {"confirm": "RESET"}: deletes what was created by hand and restores the demo data
                             (demo_reset.py), in one transaction
"""
import logging

from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy.orm import Session

from db import get_db
from demo_reset import reset_demo
from schemas import ResetIn, ResetOut
from security import CurrentUser, require_roles

log = logging.getLogger("helpdesk.admin")
router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.post("/reset-demo", response_model=ResetOut, summary="Reset the demo data (staff)",
             responses={400: {"description": 'Body must be {"confirm": "RESET"}'}, 403: {"description": "Not staff"}})
def reset_demo_data(body: ResetIn | None = Body(None), db: Session = Depends(get_db),
                    user: CurrentUser = Depends(require_roles("staff"))) -> ResetOut:
    if body is None or body.confirm != "RESET":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "confirm_required")
    try:
        out = reset_demo(db)
        db.commit()
    except Exception:
        db.rollback()
        raise
    log.info("demo reset by staff: deleted %s, restored %s, marked %d", out["deleted"], out["restored"], out["marked"])
    return ResetOut(**out)
