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
  PlannerFeedState,
  PlannerTickTickState,
} from "./planner-types";

interface UsePlannerExternalOptions {
  viewMonth: string;
  onError: (message: string | null) => void;
}

export interface ExternalSourcePatch {
  enabled?: boolean;
  color?: string;
}

export function usePlannerExternal({
  viewMonth,
  onError,
}: UsePlannerExternalOptions) {
  const [events, setEvents] = useState<PlannerExternalEvent[]>([]);
  const [sources, setSources] = useState<PlannerExternalSource[]>([]);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [feed, setFeed] = useState<PlannerFeedState | null>(null);
  const [ticktick, setTicktick] = useState<PlannerTickTickState | null>(null);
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

  const loadFeed = useCallback(async () => {
    try {
      const data = await apiFetch<PlannerFeedState>(
        "/api/planner/feed",
        { cache: "no-store" },
      );
      setFeed(data);
    } catch {
      setFeed(null);
    }
  }, []);

  const loadTicktick = useCallback(async () => {
    try {
      const data = await apiFetch<PlannerTickTickState>(
        "/api/planner/ticktick",
        { cache: "no-store" },
      );
      setTicktick(data);
    } catch {
      setTicktick(null);
    }
  }, []);

  const connectTicktick = useCallback(async () => {
    try {
      const data = await apiFetch<{ url: string }>(
        "/api/planner/ticktick/authorize",
        { cache: "no-store" },
      );
      window.location.href = data.url;
    } catch (reason) {
      onError(
        reason instanceof Error
          ? reason.message
          : "TickTick 연결을 시작하지 못했습니다.",
      );
    }
  }, [onError]);

  const disconnectTicktick = useCallback(async () => {
    setSavingKey("ticktick");
    try {
      const data = await apiFetch<PlannerTickTickState>(
        "/api/planner/ticktick",
        { method: "DELETE" },
      );
      setTicktick(data);
      await loadEvents(viewMonth);
      onError(null);
    } catch (reason) {
      onError(
        reason instanceof Error
          ? reason.message
          : "TickTick 연결을 해제하지 못했습니다.",
      );
    } finally {
      setSavingKey(null);
    }
  }, [loadEvents, onError, viewMonth]);

  const syncTicktick = useCallback(async () => {
    setSavingKey("ticktick");
    try {
      const data = await apiFetch<PlannerTickTickState>(
        "/api/planner/ticktick/sync",
        { method: "POST" },
      );
      setTicktick(data);
      await loadEvents(viewMonth);
      onError(null);
    } catch (reason) {
      onError(
        reason instanceof Error
          ? reason.message
          : "TickTick을 동기화하지 못했습니다.",
      );
    } finally {
      setSavingKey(null);
    }
  }, [loadEvents, onError, viewMonth]);

  const enableFeed = useCallback(
    async (rotate: boolean) => {
      setSavingKey("feed");
      try {
        const data = await apiFetch<PlannerFeedState>(
          "/api/planner/feed",
          {
            method: "POST",
            body: JSON.stringify({ rotate }),
          },
        );
        setFeed(data);
        onError(null);
      } catch (reason) {
        onError(
          reason instanceof Error
            ? reason.message
            : "내보내기 주소를 만들지 못했습니다.",
        );
      } finally {
        setSavingKey(null);
      }
    },
    [onError],
  );

  const disableFeed = useCallback(async () => {
    setSavingKey("feed");
    try {
      const data = await apiFetch<PlannerFeedState>(
        "/api/planner/feed",
        { method: "DELETE" },
      );
      setFeed(data);
      onError(null);
    } catch (reason) {
      onError(
        reason instanceof Error
          ? reason.message
          : "내보내기 주소를 끄지 못했습니다.",
      );
    } finally {
      setSavingKey(null);
    }
  }, [onError]);

  const replaceSources = useCallback(
    async (provider: ExternalCalendarProvider, feedUrls: string[]) => {
      const key = `provider:${provider}`;
      setSavingKey(key);
      try {
        const data = await apiFetch<PlannerExternalSourcesResponse>(
          `/api/planner/sources/${provider}`,
          {
            method: "PUT",
            body: JSON.stringify({ feed_urls: feedUrls }),
          },
        );
        setSources(data.sources);
        await loadEvents(viewMonth);
        onError(null);
        return true;
      } catch (reason) {
        onError(
          reason instanceof Error
            ? reason.message
            : "캘린더 주소를 저장하지 못했습니다.",
        );
        return false;
      } finally {
        setSavingKey(null);
      }
    },
    [loadEvents, onError, viewMonth],
  );

  const updateSource = useCallback(
    async (id: number, patch: ExternalSourcePatch) => {
      const key = `id:${id}`;
      setSavingKey(key);
      try {
        const data = await apiFetch<PlannerExternalSourcesResponse>(
          `/api/planner/sources/${id}`,
          {
            method: "PATCH",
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
        setSavingKey(null);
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

  useEffect(() => {
    void loadFeed();
  }, [loadFeed]);

  useEffect(() => {
    void loadTicktick();
  }, [loadTicktick]);

  return {
    externalEvents: events,
    externalSources: sources,
    externalSettingsOpen: settingsOpen,
    setExternalSettingsOpen: setSettingsOpen,
    externalSavingKey: savingKey,
    externalFeed: feed,
    loadExternalEvents: loadEvents,
    replaceExternalSources: replaceSources,
    updateExternalSource: updateSource,
    enableExternalFeed: enableFeed,
    disableExternalFeed: disableFeed,
    ticktick,
    connectTicktick,
    disconnectTicktick,
    syncTicktick,
  };
}
