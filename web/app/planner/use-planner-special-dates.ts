import {
  useCallback,
  useEffect,
  useState,
  type FormEvent,
} from "react";

import { apiFetch } from "@/lib/api";
import {
  DEFAULT_CALENDAR_ALARM,
  type CalendarAlarm,
} from "@/lib/calendar-alarms";

import type {
  PlannerSpecialDate,
  PlannerSpecialDatesResponse,
} from "./planner-types";

interface UsePlannerSpecialDatesOptions {
  onError: (message: string | null) => void;
}

export function usePlannerSpecialDates({
  onError,
}: UsePlannerSpecialDatesOptions) {
  const [specialDates, setSpecialDates] = useState<PlannerSpecialDate[]>([]);
  const [editingSpecialId, setEditingSpecialId] = useState<number | null>(
    null,
  );
  const [specialTitle, setSpecialTitle] = useState("");
  const [specialMonth, setSpecialMonth] = useState(1);
  const [specialDay, setSpecialDay] = useState(1);
  const [specialNotify, setSpecialNotify] = useState(false);
  const [specialAlarms, setSpecialAlarms] = useState<CalendarAlarm[]>([]);
  const [specialSaving, setSpecialSaving] = useState(false);

  const loadSpecialDates = useCallback(async () => {
    try {
      const data = await apiFetch<PlannerSpecialDatesResponse>(
        "/api/bookmark/special-dates",
        { cache: "no-store" },
      );
      // D-days moved to the date marker table. The anniversary modal only
      // manages yearly entries now.
      setSpecialDates(
        data.special_dates.filter((item) => item.kind === "yearly"),
      );
    } catch (reason) {
      onError(
        reason instanceof Error
          ? reason.message
          : "기념일을 불러오지 못했습니다.",
      );
    }
  }, [onError]);

  useEffect(() => {
    void loadSpecialDates();
  }, [loadSpecialDates]);

  const editingSpecial =
    editingSpecialId === null
      ? null
      : specialDates.find((item) => item.id === editingSpecialId) ??
        null;

  const resetSpecialForm = () => {
    setEditingSpecialId(null);
    setSpecialTitle("");
    setSpecialMonth(1);
    setSpecialDay(1);
    setSpecialNotify(false);
    setSpecialAlarms([]);
  };

  const startEditingSpecial = (item: PlannerSpecialDate) => {
    setEditingSpecialId(item.id);
    setSpecialTitle(item.title);
    setSpecialMonth(item.month ?? 1);
    setSpecialDay(item.day ?? 1);
    setSpecialNotify(item.notify);
    setSpecialAlarms(item.alarms ?? []);
    onError(null);
  };

  const handleSubmitSpecial = async (
    event: FormEvent<HTMLFormElement>,
  ): Promise<boolean> => {
    event.preventDefault();
    if (!specialTitle.trim() || specialSaving) return false;
    setSpecialSaving(true);
    onError(null);
    const payload = {
      title: specialTitle,
      kind: "yearly",
      event_date: null,
      month: specialMonth,
      day: specialDay,
      pinned: false,
      notify: specialNotify,
      alarms: specialAlarms,
    };
    try {
      if (editingSpecialId !== null) {
        await apiFetch<PlannerSpecialDate>(
          `/api/bookmark/special-dates/${editingSpecialId}`,
          {
            method: "PATCH",
            body: JSON.stringify(payload),
          },
        );
      } else {
        await apiFetch<PlannerSpecialDate>(
          "/api/bookmark/special-dates",
          {
            method: "POST",
            body: JSON.stringify(payload),
          },
        );
      }
      await loadSpecialDates();
      resetSpecialForm();
      return true;
    } catch (reason) {
      onError(
        reason instanceof Error
          ? reason.message
          : "기념일을 저장하지 못했습니다.",
      );
      return false;
    } finally {
      setSpecialSaving(false);
    }
  };

  const handleToggleSpecialNotify = async (
    item: PlannerSpecialDate,
    checked: boolean,
  ) => {
    if (specialSaving) return;
    const alarms =
      checked && (item.alarms ?? []).length === 0
        ? [{ ...DEFAULT_CALENDAR_ALARM }]
        : item.alarms ?? [];
    setSpecialSaving(true);
    onError(null);
    try {
      await apiFetch<PlannerSpecialDate>(
        `/api/bookmark/special-dates/${item.id}`,
        {
          method: "PATCH",
          body: JSON.stringify({ notify: checked, alarms }),
        },
      );
      if (editingSpecialId === item.id) {
        setSpecialNotify(checked);
        setSpecialAlarms(alarms);
      }
      await loadSpecialDates();
    } catch (reason) {
      onError(
        reason instanceof Error
          ? reason.message
          : "기념일 알림 설정을 변경하지 못했습니다.",
      );
    } finally {
      setSpecialSaving(false);
    }
  };

  const handleDeleteSpecial = async (item: PlannerSpecialDate) => {    if (specialSaving) return;
    if (
      !window.confirm(
        `"${item.title}" 기념일을 삭제할까요? 과거 달력에서도 사라집니다.`,
      )
    ) {
      return;
    }
    setSpecialSaving(true);
    onError(null);
    try {
      await apiFetch(`/api/bookmark/special-dates/${item.id}`, {
        method: "DELETE",
      });
      if (editingSpecialId === item.id) {
        resetSpecialForm();
      }
      await loadSpecialDates();
    } catch (reason) {
      onError(
        reason instanceof Error
          ? reason.message
          : "기념일을 삭제하지 못했습니다.",
      );
    } finally {
      setSpecialSaving(false);
    }
  };

  return {
    specialDates,
    editingSpecialId,
    specialTitle,
    setSpecialTitle,
    specialMonth,
    setSpecialMonth,
    specialDay,
    setSpecialDay,
    specialNotify,
    setSpecialNotify,
    specialAlarms,
    setSpecialAlarms,
    specialSaving,
    editingSpecial,
    loadSpecialDates,
    resetSpecialForm,
    startEditingSpecial,
    handleSubmitSpecial,
    handleToggleSpecialNotify,
    handleDeleteSpecial,
  };
}
