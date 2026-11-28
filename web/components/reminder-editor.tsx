"use client";

import Link from "next/link";
import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";

import { apiFetch } from "@/lib/api";
import {
  REMINDER_MAX_COUNT,
  defaultReminderTime,
  isValidReminderTime,
  nextReminderTime,
  type Reminder,
  type ReminderSourceType,
  type RemindersResponse,
} from "@/lib/reminders";

import "@/public/styles/reminders.scss";

interface ReminderEditorProps {
  sourceType: ReminderSourceType;
  sourceId: number | null;
  disabled?: boolean;
  minDate?: string | null;
  maxDate?: string | null;
  defaultCollapsed?: boolean;
  /**
   * Hold alarm changes locally until the parent form's save button calls
   * ``save()``. Used by edit modals that already have a global save action.
   */
  deferSave?: boolean;
}

export interface ReminderEditorHandle {
  save: (sourceId?: number) => Promise<void>;
  isDirty: () => boolean;
}

interface ReminderPatch {
  enabled?: boolean;
}

function reminderKey(value: Pick<Reminder, "reminder_date" | "time_of_day">) {
  return `${value.reminder_date ?? ""}|${value.time_of_day}`;
}

export const ReminderEditor = forwardRef<
  ReminderEditorHandle,
  ReminderEditorProps
>(function ReminderEditor(
  {
    sourceType,
    sourceId,
    disabled = false,
    minDate,
    maxDate,
    defaultCollapsed = false,
    deferSave = false,
  }: ReminderEditorProps,
  ref,
) {
  const [open, setOpen] = useState(!defaultCollapsed);
  const [reminders, setReminders] = useState<Reminder[]>([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [savingId, setSavingId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [newDate, setNewDate] = useState("");
  const [newTime, setNewTime] = useState(defaultReminderTime);
  const canPickDate = sourceType === "task" && Boolean(minDate && maxDate);

  const pendingDeletes = useRef<Set<number>>(new Set());
  const pendingUpdates = useRef<Map<number, ReminderPatch>>(new Map());
  const pendingCreates = useRef<Reminder[]>([]);
  const nextTempId = useRef(-1);
  const loadedKey = useRef<string | null>(null);
  const pendingChangeCount =
    pendingDeletes.current.size +
    pendingUpdates.current.size +
    pendingCreates.current.length;

  const clearPending = useCallback(() => {
    pendingDeletes.current.clear();
    pendingUpdates.current.clear();
    pendingCreates.current = [];
  }, []);

  const hasDuplicate = (
    candidate: Pick<Reminder, "reminder_date" | "time_of_day">,
    ignoreId?: number,
  ) =>
    reminders.some(
      (item) =>
        item.id !== ignoreId &&
        reminderKey(item) === reminderKey(candidate),
    );

  const patchPending = (reminder: Reminder, patch: ReminderPatch) => {
    if (reminder.id < 0) {
      const created = pendingCreates.current.find(
        (item) => item.id === reminder.id,
      );
      if (created) Object.assign(created, patch);
      return;
    }
    pendingUpdates.current.set(reminder.id, {
      ...(pendingUpdates.current.get(reminder.id) ?? {}),
      ...patch,
    });
  };

  const load = useCallback(async () => {
    if (!sourceId) {
      setReminders([]);
      loadedKey.current = null;
      return;
    }
    clearPending();
    setLoading(true);
    try {
      const data = await apiFetch<RemindersResponse>(
        `/api/reminders?source_type=${sourceType}&source_id=${sourceId}`,
      );
      setReminders(data.reminders);
      loadedKey.current = `${sourceType}:${sourceId}`;
    } catch (reason) {
      loadedKey.current = null;
      setError(
        reason instanceof Error
          ? reason.message
          : "알림을 불러오지 못했습니다.",
      );
    } finally {
      setLoading(false);
    }
  }, [clearPending, sourceId, sourceType]);

  const refreshFor = useCallback(
    async (targetSourceId: number) => {
      clearPending();
      setLoading(true);
      try {
        const data = await apiFetch<RemindersResponse>(
          `/api/reminders?source_type=${sourceType}&source_id=${targetSourceId}`,
        );
        setReminders(data.reminders);
        loadedKey.current = `${sourceType}:${targetSourceId}`;
      } catch (reason) {
        loadedKey.current = null;
        setError(
          reason instanceof Error
            ? reason.message
            : "알림을 불러오지 못했습니다.",
        );
      } finally {
        setLoading(false);
      }
    },
    [clearPending, sourceType],
  );

  useEffect(() => {
    if (!open || !sourceId) return;
    const key = `${sourceType}:${sourceId}`;
    if (loadedKey.current === key) return;
    void load();
  }, [load, open, sourceId, sourceType]);

  const handleAdd = async () => {
    if ((!sourceId && !deferSave) || busy || disabled) return;
    if (!isValidReminderTime(newTime)) {
      setError("알림 시각을 입력해주세요.");
      return;
    }
    const reminderDate =
      sourceType === "task" ? (canPickDate ? newDate || null : null) : null;
    if (
      hasDuplicate({
        reminder_date: reminderDate,
        time_of_day: newTime,
      })
    ) {
      setError("이미 같은 시각의 알림이 있습니다.");
      return;
    }

    if (deferSave) {
      const local: Reminder = {
        id: nextTempId.current--,
        source_type: sourceType,
        source_id: sourceId ?? 0,
        reminder_date: reminderDate,
        time_of_day: newTime,
        enabled: true,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      };
      pendingCreates.current.push(local);
      setReminders((previous) => [...previous, local]);
      setNewTime(nextReminderTime(newTime));
      setError(null);
      return;
    }

    setBusy(true);
    setError(null);
    try {
      await apiFetch<Reminder>("/api/reminders", {
        method: "POST",
        body: JSON.stringify({
          source_type: sourceType,
          source_id: sourceId,
          ...(sourceType === "task"
            ? { reminder_date: reminderDate }
            : {}),
          time_of_day: newTime,
        }),
      });
      setNewTime(nextReminderTime(newTime));
      await load();
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "알림을 추가하지 못했습니다.",
      );
    } finally {
      setBusy(false);
    }
  };

  const handleToggle = async (reminder: Reminder) => {
    if (savingId !== null || disabled) return;
    const nextEnabled = !reminder.enabled;
    if (deferSave) {
      setReminders((previous) =>
        previous.map((item) =>
          item.id === reminder.id
            ? { ...item, enabled: nextEnabled }
            : item,
        ),
      );
      patchPending(reminder, { enabled: nextEnabled });
      setError(null);
      return;
    }
    setSavingId(reminder.id);
    setError(null);
    try {
      await apiFetch<Reminder>(`/api/reminders/${reminder.id}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: nextEnabled }),
      });
      await load();
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "알림 상태를 변경하지 못했습니다.",
      );
    } finally {
      setSavingId(null);
    }
  };

  const handleDelete = async (reminder: Reminder) => {
    if (savingId !== null || disabled) return;
    if (deferSave) {
      setReminders((previous) =>
        previous.filter((item) => item.id !== reminder.id),
      );
      if (reminder.id < 0) {
        pendingCreates.current = pendingCreates.current.filter(
          (item) => item.id !== reminder.id,
        );
      } else {
        pendingDeletes.current.add(reminder.id);
        pendingUpdates.current.delete(reminder.id);
      }
      setError(null);
      return;
    }
    if (!window.confirm(`${reminder.time_of_day} 알림을 삭제할까요?`)) {
      return;
    }
    setSavingId(reminder.id);
    setError(null);
    try {
      await apiFetch(`/api/reminders/${reminder.id}`, {
        method: "DELETE",
      });
      await load();
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "알림을 삭제하지 못했습니다.",
      );
    } finally {
      setSavingId(null);
    }
  };

  const savePending = async (targetSourceId?: number) => {
    const targetId = targetSourceId ?? sourceId;
    if (!deferSave || !targetId) return;
    const deletes = Array.from(pendingDeletes.current);
    const updates = Array.from(pendingUpdates.current.entries());
    const creates = [...pendingCreates.current];
    if (deletes.length === 0 && updates.length === 0 && creates.length === 0) {
      return;
    }

    setBusy(true);
    setError(null);
    try {
      for (const reminderId of deletes) {
        await apiFetch(`/api/reminders/${reminderId}`, {
          method: "DELETE",
        });
      }
      for (const [reminderId, patch] of updates) {
        await apiFetch<Reminder>(`/api/reminders/${reminderId}`, {
          method: "PATCH",
          body: JSON.stringify(patch),
        });
      }
      for (const reminder of creates) {
        await apiFetch<Reminder>("/api/reminders", {
          method: "POST",
          body: JSON.stringify({
            source_type: reminder.source_type,
            source_id: targetId,
            ...(reminder.source_type === "task"
              ? { reminder_date: reminder.reminder_date }
              : {}),
            time_of_day: reminder.time_of_day,
            enabled: reminder.enabled,
          }),
        });
      }
      await refreshFor(targetId);
    } catch (reason) {
      const message =
        reason instanceof Error
          ? reason.message
          : "알림을 저장하지 못했습니다.";
      setError(message);
      await refreshFor(targetId);
      throw reason instanceof Error ? reason : new Error(message);
    } finally {
      setBusy(false);
    }
  };

  useImperativeHandle(ref, () => ({
    save: savePending,
    isDirty: () =>
      pendingDeletes.current.size > 0 ||
      pendingUpdates.current.size > 0 ||
      pendingCreates.current.length > 0,
  }));

  if (!sourceId && !deferSave) {
    return (
      <section className="reminder-editor">
        <header className="reminder-editor-header">
          <h3>알림</h3>
        </header>
        <p className="reminder-hint">
          저장한 뒤 다시 열면 알림 시각을 설정할 수 있습니다.
        </p>
      </section>
    );
  }

  return (
    <section className="reminder-editor" aria-label="알림 설정">
      <header className="reminder-editor-header">
        <button
          type="button"
          className="reminder-editor-toggle"
          aria-expanded={open}
          onClick={() => setOpen((previous) => !previous)}
        >
          <span className="reminder-editor-title">알림</span>
          {deferSave && pendingChangeCount > 0 ? (
            <span className="reminder-dirty-badge">저장 전</span>
          ) : null}
          <span className="reminder-editor-meta">
            <span className="reminder-editor-count">
              {open
                ? `${reminders.length}/${REMINDER_MAX_COUNT} · 1분 단위 · 24시간제`
                : reminders.length > 0
                  ? `${reminders.length}개 · 펼치기`
                  : "펼치기"}
            </span>
            <span
              className={`reminder-editor-chevron${open ? " is-open" : ""}`}
              aria-hidden="true"
            >
              ⌄
            </span>
          </span>
        </button>
      </header>

      <div className="reminder-editor-body" hidden={!open}>
        <p className="reminder-hint">
          브라우저 알림 수신은{" "}
          <Link
            href="/admin/connections"
            target="_blank"
            rel="noreferrer"
          >
            알림 관리
          </Link>
          에서 켜고 끌 수 있습니다.
        </p>

        {deferSave ? (
          <p className="reminder-hint is-important">
            변경한 알림은 화면 아래 <strong>저장</strong> 버튼을 눌러야
            반영됩니다.
          </p>
        ) : null}

        <p className="reminder-hint">
          {sourceType === "routine"
            ? "루틴이 예정된 날마다 선택한 시각에 알림이 갑니다. 이미 완료한 날/기간에는 울리지 않습니다."
            : canPickDate
              ? "마감일까지 매일, 또는 날짜를 지정한 경우 그날에만 알림이 갑니다. 날짜를 비우면 매일 울립니다."
              : "등록일 미지정 일정은 날짜를 지정할 수 없고 알림도 발송되지 않습니다."}
          {" "}한국 시간(KST) 기준으로 표시되며, 서버에는 UTC로 환산해
          저장합니다. iPhone은 홈 화면에 추가한 앱에서만 알림을 받을 수
          있습니다.
        </p>

        {error ? <p className="reminder-error">{error}</p> : null}

        {loading ? (
          <p className="reminder-hint">알림을 불러오는 중...</p>
        ) : (
          <>
            <ul className="reminder-list">
              {reminders.length === 0 ? (
                <li className="reminder-empty">설정된 알림이 없습니다.</li>
              ) : (
                reminders.map((reminder) => {
                  return (
                    <li
                      className={`reminder-row${
                        reminder.enabled ? "" : " is-off"
                      }`}
                      key={reminder.id}
                    >
                      <span className="reminder-schedule">
                        {sourceType === "task" ? (
                          <span className="reminder-date-text">
                            {reminder.reminder_date ?? "매일"}
                          </span>
                        ) : null}
                        <span className="reminder-time-text">
                          {reminder.time_of_day}
                        </span>
                      </span>
                      <label className="reminder-toggle">
                        <input
                          type="checkbox"
                          checked={reminder.enabled}
                          disabled={disabled || savingId !== null}
                          onChange={() => void handleToggle(reminder)}
                        />
                        <span>{reminder.enabled ? "사용" : "꺼짐"}</span>
                      </label>
                      <button
                        type="button"
                        className="reminder-remove"
                        aria-label={`${reminder.time_of_day} 알림 삭제`}
                        title="삭제"
                        disabled={disabled || savingId !== null}
                        onClick={() => void handleDelete(reminder)}
                      >
                        삭제
                      </button>
                      {savingId === reminder.id ? (
                        <span className="reminder-saving">저장 중...</span>
                      ) : null}
                    </li>
                  );
                })
              )}
            </ul>

            {reminders.length < REMINDER_MAX_COUNT ? (
              <div className="reminder-add">
                {sourceType === "task" && canPickDate ? (
                  <input
                    type="date"
                    className="reminder-date"
                    value={newDate}
                    min={minDate ?? undefined}
                    max={maxDate ?? undefined}
                    disabled={disabled || busy}
                    aria-label="새 알림 날짜 (비우면 매일)"
                    onChange={(event) => setNewDate(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") {
                        event.preventDefault();
                      }
                    }}
                  />
                ) : null}
                <input
                  type="time"
                  className="reminder-time"
                  value={newTime}
                  step={60}
                  disabled={disabled || busy}
                  aria-label="새 알림 시각"
                  onChange={(event) => setNewTime(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") {
                      event.preventDefault();
                      void handleAdd();
                    }
                  }}
                />
                <button
                  type="button"
                  className="reminder-chip is-primary"
                  disabled={disabled || busy}
                  onClick={() => void handleAdd()}
                >
                  {busy ? "추가 중..." : "알림 추가"}
                </button>
              </div>
            ) : (
              <p className="reminder-hint">
                알림은 최대 {REMINDER_MAX_COUNT}개까지 설정할 수 있습니다.
              </p>
            )}
          </>
        )}
      </div>
    </section>
  );
});
