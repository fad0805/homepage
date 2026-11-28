from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

import crud.reminders as crud
from db.session import get_db
from routers.utils import require_auth
from schemas.reminders import (
    ReminderCreate,
    ReminderRead,
    RemindersResponse,
    ReminderSourceType,
    ReminderUpdate,
)

router = APIRouter()


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@router.get("", response_model=RemindersResponse)
def read_reminders(
    source_type: ReminderSourceType,
    source_id: int,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return RemindersResponse(
        reminders=[
            ReminderRead.model_validate(reminder)
            for reminder in crud.list_for_source(
                db,
                user.id,
                source_type,
                source_id,
            )
        ],
    )


@router.post("", response_model=ReminderRead)
def post_reminder(
    payload: ReminderCreate,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return crud.create(db, payload, user.id)


@router.patch("/{reminder_id}", response_model=ReminderRead)
def patch_reminder(
    reminder_id: int,
    payload: ReminderUpdate,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return crud.update(db, reminder_id, payload, user.id)


@router.delete("/{reminder_id}")
def remove_reminder(
    reminder_id: int,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return crud.delete(db, reminder_id, user.id)
