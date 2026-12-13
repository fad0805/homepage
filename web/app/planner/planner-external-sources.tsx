"use client";

import { useState } from "react";

import { formatDateTime } from "@/lib/datetime";

import type {
  ExternalCalendarProvider,
  PlannerExternalSource,
} from "./planner-types";

interface PlannerExternalSourcesProps {
  sources: PlannerExternalSource[];
  savingProvider: ExternalCalendarProvider | null;
  onClose: () => void;
  onSave: (
    provider: ExternalCalendarProvider,
    patch: { feed_url?: string; enabled?: boolean },
  ) => void;
  onRemove: (provider: ExternalCalendarProvider) => void;
}

const HELP_TEXT: Record<string, string> = {
  google:
    "구글 캘린더 → 설정 → 내 캘린더 → 캘린더 통합 → 'iCal 형식의 비공개 주소'를 복사하세요.",
  ticktick:
    "TickTick → 설정 → 연동 및 가져오기 → Others → Subscribe to TickTick → URL을 켜고 리스트를 고른 뒤 복사하세요.",
};

const FEED_PROVIDERS: ExternalCalendarProvider[] = ["google", "ticktick"];

export function PlannerExternalSources({
  sources,
  savingProvider,
  onClose,
  onSave,
  onRemove,
}: PlannerExternalSourcesProps) {
  const [drafts, setDrafts] = useState<Record<string, string>>({});

  const byProvider = new Map(
    sources.map((source) => [source.provider, source]),
  );

  return (
    <div
      className="planner-modal-overlay is-task"
      role="presentation"
      onClick={onClose}
    >
      <div
        className="planner-modal planner-task-modal planner-external-modal"
        role="dialog"
        aria-modal="true"
        aria-label="외부 캘린더 설정"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="planner-external-top">
          <h2>외부 캘린더</h2>
          <button
            type="button"
            className="planner-text-button"
            onClick={onClose}
          >
            닫기
          </button>
        </div>
        <p className="planner-external-note">
          읽기 전용으로 가져옵니다. 원본에서 고친 내용이 15분 안에
          반영됩니다.
        </p>

        {FEED_PROVIDERS.map((provider) => {
          const source = byProvider.get(provider);
          const saving = savingProvider === provider;
          const draft = drafts[provider] ?? "";
          return (
            <section className="planner-external-card" key={provider}>
              <div className="planner-external-head">
                <span
                  className="planner-external-dot"
                  style={{
                    backgroundColor:
                      source?.color ?? "var(--theme-main)",
                  }}
                />
                <strong>{source?.name ?? provider}</strong>
                <label className="planner-external-toggle">
                  <input
                    type="checkbox"
                    checked={source?.enabled ?? false}
                    disabled={saving || !source?.feed_url_set}
                    onChange={(event) =>
                      onSave(provider, {
                        enabled: event.target.checked,
                      })
                    }
                  />
                  <span>{source?.enabled ? "켜짐" : "꺼짐"}</span>
                </label>
              </div>
              <p className="planner-external-help">
                {HELP_TEXT[provider]}
              </p>
              <div className="planner-external-input-row">
                <input
                  type="url"
                  inputMode="url"
                  value={draft}
                  placeholder={
                    source?.feed_url_preview
                      ? `저장됨 ${source.feed_url_preview} · 새 주소로 교체`
                      : "https://…/basic.ics"
                  }
                  onChange={(event) =>
                    setDrafts((previous) => ({
                      ...previous,
                      [provider]: event.target.value,
                    }))
                  }
                />
                <button
                  type="button"
                  className="planner-text-button"
                  disabled={saving || draft.trim().length === 0}
                  onClick={() => {
                    onSave(provider, { feed_url: draft.trim() });
                    setDrafts((previous) => ({
                      ...previous,
                      [provider]: "",
                    }));
                  }}
                >
                  {saving ? "저장 중…" : "저장"}
                </button>
                {source?.feed_url_set ? (
                  <button
                    type="button"
                    className="planner-text-button is-danger"
                    disabled={saving}
                    onClick={() => onRemove(provider)}
                  >
                    삭제
                  </button>
                ) : null}
              </div>
              <p className="planner-external-status">
                {source?.last_error ? (
                  <span className="is-error">{source.last_error}</span>
                ) : source?.last_synced_at ? (
                  `마지막 동기화 ${formatDateTime(source.last_synced_at)}`
                ) : (
                  "아직 동기화하지 않았습니다."
                )}
              </p>
            </section>
          );
        })}

        {byProvider.get("holiday") ? (
          <section className="planner-external-card">
            <div className="planner-external-head">
              <span
                className="planner-external-dot"
                style={{
                  backgroundColor:
                    byProvider.get("holiday")?.color ??
                    "var(--theme-main)",
                }}
              />
              <strong>
                {byProvider.get("holiday")?.name ?? "대한민국 공휴일"}
              </strong>
              <label className="planner-external-toggle">
                <input
                  type="checkbox"
                  checked={byProvider.get("holiday")?.enabled ?? false}
                  disabled={savingProvider === "holiday"}
                  onChange={(event) =>
                    onSave("holiday", {
                      enabled: event.target.checked,
                    })
                  }
                />
                <span>
                  {byProvider.get("holiday")?.enabled ? "켜짐" : "꺼짐"}
                </span>
              </label>
            </div>
            <p className="planner-external-help">
              한국천문연구원 특일 정보에서 법정·대체 공휴일을
              가져옵니다. 관보 공포 전에는 다음 연도 일부가 비어 있을 수
              있습니다.
            </p>
            <p className="planner-external-status">
              {byProvider.get("holiday")?.last_error ? (
                <span className="is-error">
                  {byProvider.get("holiday")?.last_error}
                </span>
              ) : byProvider.get("holiday")?.last_synced_at ? (
                `마지막 동기화 ${formatDateTime(
                  byProvider.get("holiday")?.last_synced_at ?? null,
                )}`
              ) : (
                "아직 동기화하지 않았습니다."
              )}
            </p>
          </section>
        ) : (
          <p className="planner-external-status">
            공휴일을 쓰려면 API 서버에 KASI_SERVICE_KEY를 설정하세요.
          </p>
        )}
      </div>
    </div>
  );
}
