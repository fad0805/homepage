"""Inspect the API container's daily security event logs.

There is intentionally no admin page for security logs; operators read the
JSON Lines files directly or use this small filter CLI on the server:

    bin/security-log --days 1
    bin/security-log --date 2026-12-17 --event login_failed
    bin/security-log --severity high --json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from core.config import SECURITY_LOG_DIR

LOG_PREFIX = "security-"
LOG_SUFFIX = ".jsonl"
SEVERITY_RANK = {"info": 0, "warning": 1, "high": 2, "critical": 3}


def parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "날짜는 YYYY-MM-DD 형식이어야 합니다."
        ) from exc


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="security-log",
        description="보안 이벤트 로그(JSON Lines)를 조회합니다.",
    )
    parser.add_argument(
        "--date",
        type=parse_date,
        help="특정 날짜(UTC)의 로그만 조회합니다. (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--since",
        type=parse_date,
        help="지정한 날짜(UTC) 이상의 로그만 조회합니다. (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--days",
        type=int,
        help="오늘(UTC)을 포함해 최근 N일의 로그만 조회합니다.",
    )
    parser.add_argument(
        "--event",
        action="append",
        default=[],
        help="이벤트 이름으로 필터링합니다. 여러 번 지정할 수 있습니다.",
    )
    parser.add_argument(
        "--severity",
        choices=tuple(SEVERITY_RANK),
        help="지정한 심각도 이상의 이벤트만 조회합니다.",
    )
    parser.add_argument(
        "--ip",
        help="IP 주소에 지정한 문자열이 포함된 이벤트만 조회합니다.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=200,
        help="마지막 N개만 표시합니다. (기본: 200)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="표 형식 대신 원본 JSON Lines로 출력합니다.",
    )
    return parser.parse_args()


def iter_log_files(log_dir: Path):
    try:
        entries = sorted(log_dir.iterdir(), key=lambda item: item.name)
    except FileNotFoundError:
        return
    except OSError as exc:
        print(f"로그 디렉터리를 읽지 못했습니다: {exc}", file=sys.stderr)
        return

    for entry in entries:
        if not entry.is_file():
            continue
        if not (
            entry.name.startswith(LOG_PREFIX)
            and entry.name.endswith(LOG_SUFFIX)
        ):
            continue
        date_part = entry.name[len(LOG_PREFIX) : -len(LOG_SUFFIX)]
        try:
            file_date = date.fromisoformat(date_part)
        except ValueError:
            continue
        yield file_date, entry


def _matches(record: dict, args: argparse.Namespace) -> bool:
    if args.event and record.get("event") not in set(args.event):
        return False
    if args.severity:
        rank = SEVERITY_RANK.get(str(record.get("severity")), -1)
        if rank < SEVERITY_RANK[args.severity]:
            return False
    if args.ip and args.ip not in str(record.get("ip") or ""):
        return False
    return True


def _format_record(record: dict) -> str:
    timestamp = str(record.get("timestamp") or "")
    timestamp = timestamp[:23].replace("T", " ")
    severity = str(record.get("severity") or "").upper()
    event = str(record.get("event") or "")
    ip = str(record.get("ip") or "")
    method = str(record.get("method") or "")
    target = f"{method} {record.get('path') or ''}".strip()
    query = str(record.get("query") or "")
    if query:
        target = f"{target}?{query}"
    if len(target) > 180:
        target = target[:179] + "…"

    parts = [
        timestamp,
        f"{severity:<8}",
        f"{event:<20}",
        f"{ip:<15}",
        target,
    ]
    user = record.get("user")
    if user:
        parts.append(f"user={user}")
    detail = record.get("detail")
    if detail:
        parts.append(f"({detail})")
    return "  ".join(parts)


def main() -> int:
    args = parse_args()
    if args.days is not None and args.days < 1:
        print("--days는 1 이상이어야 합니다.", file=sys.stderr)
        return 2
    if args.limit < 1:
        print("--limit은 1 이상이어야 합니다.", file=sys.stderr)
        return 2

    today = datetime.now(timezone.utc).date()
    since_date = args.since
    if args.days is not None:
        days_since = today - timedelta(days=args.days - 1)
        since_date = max(since_date, days_since) if since_date else days_since

    matched: deque[dict] = deque(maxlen=args.limit)
    for file_date, path in iter_log_files(SECURITY_LOG_DIR):
        if args.date is not None and file_date != args.date:
            continue
        if since_date is not None and file_date < since_date:
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            print(f"{path.name}을 읽지 못했습니다: {exc}", file=sys.stderr)
            continue
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(record, dict):
                continue
            if _matches(record, args):
                matched.append(record)

    if not matched:
        print("일치하는 보안 로그가 없습니다.", file=sys.stderr)
        return 0

    for record in matched:
        if args.json:
            print(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
        else:
            print(_format_record(record))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
