"""TickTick Open API client.

TickTick's iCal feed never says whether a task is finished, so the planner
uses the official API instead and only imports tasks whose ``status`` is 0.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import httpx

from core.config import (
    TICKTICK_CLIENT_ID,
    TICKTICK_CLIENT_SECRET,
)

KST = ZoneInfo("Asia/Seoul")

AUTHORIZE_URL = "https://ticktick.com/oauth/authorize"
TOKEN_URL = "https://ticktick.com/oauth/token"
API_BASE = "https://api.ticktick.com/open/v1"
SCOPE = "tasks:read"
COLOR = "#4772fa"
LABEL = "TickTick"
REQUEST_TIMEOUT = 15.0
DEFAULT_DURATION = timedelta(minutes=30)
MAX_TASKS = 2000


class TickTickError(RuntimeError):
    """A TickTick request failed."""


class TickTickAuthError(TickTickError):
    """The access token is missing or no longer valid."""


def is_configured() -> bool:
    return bool(TICKTICK_CLIENT_ID and TICKTICK_CLIENT_SECRET)


def build_authorize_url(state: str, redirect_uri: str) -> str:
    if not is_configured():
        raise TickTickError("TickTick 연결이 설정되지 않았습니다.")
    query = urlencode(
        {
            "client_id": TICKTICK_CLIENT_ID,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPE,
            "state": state,
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


def _utc_naive_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _token_result(payload: object) -> dict:
    if not isinstance(payload, dict):
        raise TickTickError("TickTick 인증 응답을 읽지 못했습니다.")
    access_token = str(payload.get("access_token") or "").strip()
    if not access_token:
        raise TickTickError("TickTick 인증에 실패했습니다.")
    expires_in = payload.get("expires_in")
    expires_at = None
    try:
        if expires_in:
            expires_at = _utc_naive_now() + timedelta(
                seconds=int(expires_in)
            )
    except (TypeError, ValueError):
        expires_at = None
    return {
        "access_token": access_token,
        "refresh_token": (
            str(payload.get("refresh_token") or "").strip() or None
        ),
        "expires_at": expires_at,
        "scope": str(payload.get("scope") or SCOPE)[:64],
    }


def _token_request(data: dict) -> dict:
    if not is_configured():
        raise TickTickError("TickTick 연결이 설정되지 않았습니다.")
    try:
        with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
            response = client.post(
                TOKEN_URL,
                data=data,
                auth=(TICKTICK_CLIENT_ID, TICKTICK_CLIENT_SECRET),
                headers={"Accept": "application/json"},
            )
    except httpx.HTTPError as exc:
        raise TickTickError(
            "TickTick 인증 서버에 연결하지 못했습니다."
        ) from exc
    if response.status_code >= 400:
        raise TickTickError(
            f"TickTick 인증에 실패했습니다 (HTTP {response.status_code})."
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise TickTickError("TickTick 인증 응답을 읽지 못했습니다.") from exc
    return _token_result(payload)


def exchange_code(code: str, redirect_uri: str) -> dict:
    return _token_request(
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "scope": SCOPE,
        }
    )


def refresh_tokens(refresh_token: str) -> dict:
    return _token_request(
        {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "scope": SCOPE,
        }
    )


def _api_get(access_token: str, path: str) -> object:
    try:
        with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
            response = client.get(
                f"{API_BASE}{path}",
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Accept": "application/json",
                },
            )
    except httpx.HTTPError as exc:
        raise TickTickError("TickTick에 연결하지 못했습니다.") from exc
    if response.status_code in (401, 403):
        raise TickTickAuthError("TickTick 인증이 만료되었습니다.")
    if response.status_code >= 400:
        raise TickTickError(
            f"TickTick 요청이 실패했습니다 (HTTP {response.status_code})."
        )
    try:
        return response.json()
    except ValueError as exc:
        raise TickTickError("TickTick 응답을 읽지 못했습니다.") from exc


def fetch_projects(access_token: str) -> list[dict]:
    payload = _api_get(access_token, "/project")
    if not isinstance(payload, list):
        return []
    return [item for item in payload if isinstance(item, dict)]


def fetch_project_tasks(access_token: str, project_id: str) -> list[dict]:
    """List a project's tasks.

    The Open API has no plain "list tasks" route; ``/project/{id}/data``
    returns the project together with its tasks.
    """
    payload = _api_get(access_token, f"/project/{project_id}/data")
    if not isinstance(payload, dict):
        return []
    tasks = payload.get("tasks")
    if not isinstance(tasks, list):
        return []
    return [item for item in tasks if isinstance(item, dict)]


def _parse_datetime(value: object, tz_name: str | None) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        return parsed
    try:
        zone = ZoneInfo(tz_name or "Asia/Seoul")
    except Exception:  # noqa: BLE001 - unknown zone falls back to KST
        zone = KST
    return parsed.replace(tzinfo=zone)


def _as_kst(value: datetime) -> datetime:
    return value.astimezone(KST)


def normalize_task(task: dict, project_name: str) -> dict | None:
    """Convert one open TickTick task into a planner event."""
    try:
        status = int(task.get("status") or 0)
    except (TypeError, ValueError):
        status = 0
    if status != 0:
        return None
    if task.get("deleted"):
        return None

    title = str(task.get("title") or "").strip()
    if not title:
        return None
    tz_name = str(task.get("timeZone") or "").strip() or None
    start = _parse_datetime(task.get("startDate"), tz_name)
    due = _parse_datetime(task.get("dueDate"), tz_name)
    anchor = start or due
    if anchor is None:
        return None
    if due is None:
        due = anchor
    if start is None:
        start = due

    if bool(task.get("isAllDay")):
        start_day = _as_kst(start).date()
        end_day = _as_kst(due).date()
        if end_day < start_day:
            end_day = start_day
        starts_at = start_day.isoformat()
        ends_at = end_day.isoformat()
        all_day = True
    else:
        if due <= start:
            due = start + DEFAULT_DURATION
        starts_at = _as_kst(start).isoformat()
        ends_at = _as_kst(due).isoformat()
        all_day = False

    task_id = str(task.get("id") or "").strip()
    if not task_id:
        task_id = f"{project_name}:{title}:{starts_at}"
    return {
        "id": f"ticktick:{task_id}:{starts_at}",
        "provider": "ticktick",
        "source_name": project_name or LABEL,
        "color": COLOR,
        "title": title[:255],
        "start": starts_at,
        "end": ends_at,
        "all_day": all_day,
        "location": None,
    }


def collect_active_events(access_token: str) -> list[dict]:
    """Return every open task of every project as planner events."""
    events: list[dict] = []
    for project in fetch_projects(access_token):
        project_id = str(project.get("id") or "").strip()
        if not project_id:
            continue
        name = str(project.get("name") or "").strip() or LABEL
        try:
            tasks = fetch_project_tasks(access_token, project_id)
        except TickTickAuthError:
            raise
        except TickTickError:
            # A project deleted or unshared mid-sync must not hide the rest.
            continue
        for task in tasks:
            event = normalize_task(task, name)
            if event is not None:
                events.append(event)
            if len(events) >= MAX_TASKS:
                break
        if len(events) >= MAX_TASKS:
            break
    return events


def events_between(
    events: list[dict],
    start: date,
    end: date,
) -> list[dict]:
    selected: list[dict] = []
    for event in events:
        day = str(event.get("start") or "")[:10]
        if not day:
            continue
        if start.isoformat() <= day <= end.isoformat():
            selected.append(event)
    return selected


def encode_cache(events: list[dict]) -> str:
    return json.dumps(events, ensure_ascii=False)


def decode_cache(text: str | None) -> list[dict]:
    if not text:
        return []
    try:
        payload = json.loads(text)
    except ValueError:
        return []
    if not isinstance(payload, list):
        return []
    return [item for item in payload if isinstance(item, dict)]
