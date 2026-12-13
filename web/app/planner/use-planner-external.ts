"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { apiFetch } from "@/lib/api";

import {
  monthCells,
  sortExternalEvents,
} from "./planner-utils";
import type {
  ExternalCalendarProvider,
  PlannerExternalEvent,
  PlannerExternalEventsResponse,
  PlannerExternalSource,
  PlannerExternalSourcesResponse,
} from "./planner-types";

interface UsePlannerExternalOptions {
  viewMonth: string;
  onError: (message: string | null) => void;
}

export interface ExternalSourcePatch {
  feed_url?: string;
  enabled?: boolean;
}

export function usePlannerExternal({
  viewMonth,
  onError,
}: UsePlannerExternalOptions) {
  const [events, setEvents] = useState<PlannerExternalEvent[]>([]);
  const [sources, setSources] = useState<PlannerExternalSource[]>([]);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [savingProvider, setSavingProvider] =
    useState<ExternalCalendarProvider | null>(null);
  const requestRef = useRef(0);

  const loadEvents = useCallback(
    async (monthKey: string) => {
      const requestId = ++requestRef.current;
      const cells = monthCells(monthKey);
      const start = cells[0].date;
      const end = cells[cells.length - 1].date;
      try {
        const data = await apiFetch<PlannerExternalEventsResponse>(
          `/api/planner/external?start=${start}&end=${end}`,
          { cache: "no-store" },
        );
        if (requestId !== requestRef.current) return;
        setEvents(sortExternalEvents(data.events));
      } catch (reason) {
        if (requestId !== requestRef.current) return;
        onError(
          reason instanceof Error
            ? reason.message
            : "외부 캘린더를 불러오지 못했습니다.",
        );
      }
    },
    [onError],
  );

  const loadSources = useCallback(async () => {
    try {
      const data = await apiFetch<PlannerExternalSourcesResponse>(
        "/api/planner/sources",
        { cache: "no-store" },
      );
      setSources(data.sources);
    } catch (reason) {
      onError(
        reason instanceof Error
          ? reason.message
          : "외부 캘린더 설정을 불러오지 못했습니다.",
      );
    }
  }, [onError]);

  const saveSource = useCallback(
    async (
      provider: ExternalCalendarProvider,
      patch: ExternalSourcePatch,
    ) => {
      setSavingProvider(provider);
      try {
        const data = await apiFetch<PlannerExternalSourcesResponse>(
          `/api/planner/sources/${provider}`,
          {
            method: "PUT",
            body: JSON.stringify(patch),
          },
        );
        setSources(data.sources);
        await loadEvents(viewMonth);
        onError(null);
      } catch (reason) {
        onError(
          reason instanceof Error
            ? reason.message
            : "외부 캘린더 설정을 저장하지 못했습니다.",
        );
      } finally {
        setSavingProvider(null);
      }
    },
    [loadEvents, onError, viewMonth],
  );

  const removeSource = useCallback(
    async (provider: ExternalCalendarProvider) => {
      setSavingProvider(provider);
      try {
        const data = await apiFetch<PlannerExternalSourcesResponse>(
          `/api/planner/sources/${provider}`,
          { method: "DELETE" },
        );
        setSources(data.sources);
        await loadEvents(viewMonth);
        onError(null);
      } catch (reason) {
        onError(
          reason instanceof Error
            ? reason.message
            : "외부 캘린더를 삭제하지 못했습니다.",
        );
      } finally {
        setSavingProvider(null);
      }
    },
    [loadEvents, onError, viewMonth],
  );

  useEffect(() => {
    void loadEvents(viewMonth);
  }, [loadEvents, viewMonth]);

  useEffect(() => {
    void loadSources();
  }, [loadSources]);

  return {
    externalEvents: events,
    externalSources: sources,
    externalSettingsOpen: settingsOpen,
    setExternalSettingsOpen: setSettingsOpen,
    externalSavingProvider: savingProvider,
    loadExternalEvents: loadEvents,
    saveExternalSource: saveSource,
    removeExternalSource: removeSource,
  };
}
