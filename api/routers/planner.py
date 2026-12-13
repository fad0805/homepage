from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from core.external_calendar import MAX_WINDOW_DAYS
from crud.planner import (
    build_feed,
    complete_task,
    create_completed_record,
    create_task,
    deactivate_task,
    delete_color,
    delete_source,
    delete_task_permanently,
    disable_feed,
    enable_feed,
    get_colors,
    get_event_preview,
    get_events,
    get_external_events,
    get_feed_state,
    get_sources,
    get_tasks,
    reorder_colors,
    replace_sources,
    resolve_feed_token,
    restore_task,
    save_color,
    search_planner,
    trash_task,
    update_color,
    update_source,
    update_task,
)
from db.session import get_db
from routers.utils import require_auth
from schemas.planner import (
    PlannerColorCreate,
    PlannerColorRead,
    PlannerColorReorder,
    PlannerColorsResponse,
    PlannerColorUpdate,
    PlannerCompletedCreate,
    PlannerEventPreview,
    PlannerEventRead,
    PlannerEventsResponse,
    PlannerExternalEventsResponse,
    PlannerExternalSourceUpdate,
    PlannerExternalSourcesResponse,
    PlannerExternalSourcesUpdate,
    PlannerFeedEnable,
    PlannerFeedState,
    PlannerSearchResponse,
    PlannerTaskCreate,
    PlannerTaskRead,
    PlannerTasksResponse,
    PlannerTaskUpdate,
)

router = APIRouter()


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@router.get("/colors", response_model=PlannerColorsResponse)
def read_colors(
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return get_colors(db, user.id)


@router.put("/colors/order", response_model=PlannerColorsResponse)
def put_color_order(
    payload: PlannerColorReorder,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return reorder_colors(db, payload, user.id)


@router.post("/colors", response_model=PlannerColorRead)
def post_color(
    payload: PlannerColorCreate,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return save_color(db, payload.color, user.id, payload.name)


@router.patch("/colors/{color_id}", response_model=PlannerColorRead)
def patch_color(
    color_id: int,
    payload: PlannerColorUpdate,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return update_color(db, color_id, payload, user.id)


@router.delete("/colors/{color_id}")
def remove_color(
    color_id: int,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return delete_color(db, color_id, user.id)


@router.get("/search", response_model=PlannerSearchResponse)
def read_search(
    start: date,
    end: date,
    response: Response,
    q: str | None = None,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return search_planner(
        db,
        user.id,
        start_date=start,
        end_date=end,
        query=q,
    )


@router.get("/tasks", response_model=PlannerTasksResponse)
def read_tasks(
    response: Response,
    start: date | None = None,
    end: date | None = None,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return get_tasks(db, user.id, start_date=start, end_date=end)


@router.post("/tasks", response_model=PlannerTaskRead)
def post_task(
    payload: PlannerTaskCreate,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return create_task(db, payload, user.id)


@router.post("/completed", response_model=PlannerEventRead)
def post_completed(
    payload: PlannerCompletedCreate,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return create_completed_record(db, payload, user.id)


@router.patch("/tasks/{task_id}", response_model=PlannerTaskRead)
def patch_task(
    task_id: int,
    payload: PlannerTaskUpdate,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return update_task(db, task_id, payload, user.id)


@router.post("/tasks/{task_id}/complete")
def post_task_complete(
    task_id: int,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return complete_task(db, task_id, user.id)


@router.post("/tasks/{task_id}/deactivate", response_model=PlannerTaskRead)
def post_task_deactivate(
    task_id: int,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return deactivate_task(db, task_id, user.id)


@router.delete("/tasks/{task_id}")
def remove_task(
    task_id: int,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return trash_task(db, task_id, user.id)


@router.post("/tasks/{task_id}/restore", response_model=PlannerTaskRead)
def post_task_restore(
    task_id: int,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return restore_task(db, task_id, user.id)


@router.delete("/tasks/{task_id}/permanent")
def remove_task_permanently(
    task_id: int,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return delete_task_permanently(db, task_id, user.id)


@router.get("/events", response_model=PlannerEventsResponse)
def read_events(
    start: date,
    end: date,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return get_events(
        db,
        user.id,
        start_date=start,
        end_date=end,
    )


@router.get(
    "/events/{event_id}/preview",
    response_model=PlannerEventPreview,
)
def read_event_preview(
    event_id: int,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return get_event_preview(db, event_id, user.id)


@router.get(
    "/sources",
    response_model=PlannerExternalSourcesResponse,
)
def read_calendar_sources(
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return get_sources(db, user.id)


@router.put(
    "/sources/{provider}",
    response_model=PlannerExternalSourcesResponse,
)
def put_calendar_sources(
    provider: str,
    payload: PlannerExternalSourcesUpdate,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return replace_sources(db, provider, payload.feed_urls, user.id)


@router.patch(
    "/sources/{source_id}",
    response_model=PlannerExternalSourcesResponse,
)
def patch_calendar_source(
    source_id: int,
    payload: PlannerExternalSourceUpdate,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return update_source(db, source_id, payload, user.id)


@router.delete(
    "/sources/{source_id}",
    response_model=PlannerExternalSourcesResponse,
)
def remove_calendar_source(
    source_id: int,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return delete_source(db, source_id, user.id)


@router.get(
    "/external",
    response_model=PlannerExternalEventsResponse,
)
def read_external_events(
    start: date,
    end: date,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    if end < start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="종료일이 시작일보다 빠릅니다.",
        )
    if (end - start).days + 1 > MAX_WINDOW_DAYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="한 번에 조회할 수 있는 기간을 넘었습니다.",
        )
    return get_external_events(db, user.id, start, end)


@router.get("/feed", response_model=PlannerFeedState)
def read_feed_state(
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return get_feed_state(db, user.id)


@router.post("/feed", response_model=PlannerFeedState)
def post_feed_state(
    payload: PlannerFeedEnable,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return enable_feed(db, user.id, payload.rotate)


@router.delete("/feed", response_model=PlannerFeedState)
def delete_feed_state(
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    return disable_feed(db, user.id)


@router.get("/feed/{filename}")
def read_public_feed(
    filename: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """Serve the secret iCal feed. The token in the URL is the credential."""
    token = filename[:-4] if filename.endswith(".ics") else filename
    client = request.client.host if request.client else None
    user_id = resolve_feed_token(db, token, client)
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="피드를 찾을 수 없습니다.",
        )
    return Response(
        content=build_feed(db, user_id),
        media_type="text/calendar; charset=utf-8",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": 'inline; filename="planner.ics"',
            "X-Robots-Tag": "noindex, nofollow",
            "Referrer-Policy": "no-referrer",
        },
    )
