"""Planner CRUD package."""
from .colors import (
    get_colors,
    save_color,
    reorder_colors,
    update_color,
    delete_color,
)

from .tasks import (
    get_tasks,
    create_task,
    update_task,
    complete_task,
    deactivate_task,
    trash_task,
    restore_task,
    delete_task_permanently,
    maintain_tasks,
)

from .events import (
    create_completed_record,
    get_events,
)

from .external import (
    delete_source,
    get_external_events,
    get_sources,
    replace_sources,
    update_source,
)

from .ticktick import (
    collect_events as collect_ticktick_events,
    create_oauth_state as create_ticktick_state,
    disconnect as disconnect_ticktick,
    get_state as get_ticktick_state,
    read_oauth_state as read_ticktick_state,
    store_tokens as store_ticktick_tokens,
    sync_now as sync_ticktick_now,
)

from .feed import (
    build_feed,
    disable_feed,
    enable_feed,
    get_feed_state,
    resolve_feed_token,
)

from .search import (
    search_planner,
)

from .previews import (
    get_event_preview,
)

__all__ = [
    "get_colors",
    "save_color",
    "reorder_colors",
    "update_color",
    "delete_color",
    "get_tasks",
    "create_task",
    "update_task",
    "complete_task",
    "create_completed_record",
    "deactivate_task",
    "trash_task",
    "restore_task",
    "delete_task_permanently",
    "get_events",
    "search_planner",
    "get_event_preview",
    "get_sources",
    "replace_sources",
    "update_source",
    "delete_source",
    "get_external_events",
    "get_feed_state",
    "enable_feed",
    "disable_feed",
    "resolve_feed_token",
    "build_feed",
    "get_ticktick_state",
    "create_ticktick_state",
    "read_ticktick_state",
    "store_ticktick_tokens",
    "disconnect_ticktick",
    "sync_ticktick_now",
    "collect_ticktick_events",
    "maintain_tasks",
]
