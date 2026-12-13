"use client";

import { useEffect, useState } from "react";

import { formatDateTime } from "@/lib/datetime";

import type {
  ExternalCalendarProvider,
  PlannerExternalSource,
  PlannerFeedState,
  PlannerTickTickState,
} from "./planner-types";

interface PlannerExternalSourcesProps {
  sources: PlannerExternalSource[];
  feed: PlannerFeedState | null;
  ticktick: PlannerTickTickState | null;
  savingKey: string | null;
  onClose: () => void;
  onSave: (
    provider: ExternalCalendarProvider,
    feedUrls: string[],
  ) => Promise<boolean>;
  onToggleHoliday: (enabled: boolean) => void;
  onEnableFeed: (rotate: boolean) => void;
  onDisableFeed: () => void;
  onConnectTicktick: () => void;
  onDisconnectTicktick: () => void;
  onSyncTicktick: () => void;
}

const HELP_TEXT: Record<string, string> = {
  google:
    "구글 캘린더 → 설정 → 내 캘린더 → 캘린더 통합 → 'iCal 형식의 비공개 주소'를 캘린더마다 한 줄씩 붙여넣으세요.",
};

const FEED_PROVIDERS: ExternalCalendarProvider[] = ["google"];

const PROVIDER_LABELS: Record<string, string> = {
  google: "구글 캘린더",
  holiday: "대한민국 공휴일",
};

function urlsOf(
  sources: PlannerExternalSource[],
  provider: ExternalCalendarProvider,
) {
  return sources
    .filter((source) => source.provider === provider)
    .map((source) => source.feed_url ?? "")
    .filter((url) => url.length > 0);
}

export function PlannerExternalSources({
  sources,
  feed,
  ticktick,
  savingKey,
  onClose,
  onSave,
  onToggleHoliday,
  onEnableFeed,
  onDisableFeed,
  onConnectTicktick,
  onDisconnectTicktick,
  onSyncTicktick,
}: PlannerExternalSourcesProps) {
  const [drafts, setDrafts] = useState<Record<string, string[]>>({});
  const [origin, setOrigin] = useState("");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setOrigin(window.location.origin);
  }, []);

  const feedUrl =
    feed?.enabled && feed.token && origin
      ? `${origin}/api/planner/feed/${feed.token}.ics`
      : "";
  const savingFeed = savingKey === "feed";

  useEffect(() => {
    setDrafts({
      google: urlsOf(sources, "google"),
    });
  }, [sources]);

  const holiday = sources.find(
    (source) => source.provider === "holiday",
  );

  const statusFor = (provider: ExternalCalendarProvider) => {
    const owned = sources.filter(
      (source) => source.provider === provider,
    );
    if (owned.length === 0) return null;
    const error = owned.find((source) => source.last_error);
    if (error) {
      return (
        <span className="is-error">
          {error.name}: {error.last_error}
        </span>
      );
    }
    const synced = owned
      .map((source) => source.last_synced_at)
      .filter((value): value is string => Boolean(value))
      .sort()
      .at(-1);
    return synced
      ? `마지막 동기화 ${formatDateTime(synced)}`
      : "아직 동기화하지 않았습니다.";
  };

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

        <section className="planner-external-card is-export">
          <div className="planner-external-head">
            <strong>내 부록 내보내기</strong>
            <span className="planner-external-count">.ics</span>
          </div>
          <p className="planner-external-help">
            이 주소를 TickTick·구글 캘린더에 구독하면 부록의 일정과
            기념일이 따라갑니다. 주소를 아는 사람은 누구나 읽을 수
            있으니 공유하지 마세요.
          </p>
          {feedUrl ? (
            <>
              <div className="planner-external-url-row">
                <input
                  type="text"
                  readOnly
                  value={feedUrl}
                  aria-label="부록 내보내기 주소"
                  onFocus={(event) => event.currentTarget.select()}
                />
                <button
                  type="button"
                  className="planner-text-button"
                  onClick={() => {
                    void navigator.clipboard
                      ?.writeText(feedUrl)
                      .then(() => {
                        setCopied(true);
                        window.setTimeout(() => setCopied(false), 1500);
                      })
                      .catch(() => setCopied(false));
                  }}
                >
                  {copied ? "복사됨" : "복사"}
                </button>
              </div>
              <div className="planner-external-actions">
                <p className="planner-external-status">
                  {feed?.last_used_at
                    ? `마지막 접근 ${formatDateTime(feed.last_used_at)}`
                    : "아직 접근한 적이 없습니다."}
                </p>
                <span className="planner-external-actions-buttons">
                  <button
                    type="button"
                    className="planner-text-button"
                    disabled={savingFeed}
                    onClick={() => onEnableFeed(true)}
                  >
                    재발급
                  </button>
                  <button
                    type="button"
                    className="planner-text-button is-danger"
                    disabled={savingFeed}
                    onClick={onDisableFeed}
                  >
                    사용 안 함
                  </button>
                </span>
              </div>
            </>
          ) : (
            <div className="planner-external-actions">
              <button
                type="button"
                className="planner-text-button is-accent"
                disabled={savingFeed}
                onClick={() => onEnableFeed(false)}
              >
                {savingFeed ? "만드는 중…" : "주소 만들기"}
              </button>
            </div>
          )}
        </section>

        {FEED_PROVIDERS.map((provider) => {
          const rows = drafts[provider] ?? [];
          const saved = urlsOf(sources, provider);
          const saving = savingKey === `provider:${provider}`;
          const dirty =
            rows.filter((url) => url.trim().length > 0).join("\n").trim() !==
            saved.join("\n").trim();
          return (
            <section className="planner-external-card" key={provider}>
              <div className="planner-external-head">
                <span
                  className="planner-external-dot"
                  style={{
                    backgroundColor:
                      sources.find(
                        (source) => source.provider === provider,
                      )?.color ?? "var(--theme-main)",
                  }}
                />
                <strong>{PROVIDER_LABELS[provider]}</strong>
                <span className="planner-external-count">
                  {saved.length}
                </span>
              </div>
              <p className="planner-external-help">
                {HELP_TEXT[provider]}
              </p>

              <div className="planner-external-urls">
                {rows.length === 0 ? (
                  <p className="planner-external-empty">
                    아직 추가한 주소가 없습니다.
                  </p>
                ) : null}
                {rows.map((url, index) => (
                  <div
                    className="planner-external-url-row"
                    key={`${provider}-${index}`}
                  >
                    <input
                      type="url"
                      inputMode="url"
                      value={url}
                      placeholder="https://…/basic.ics"
                      aria-label={`${PROVIDER_LABELS[provider]} 주소 ${index + 1}`}
                      onChange={(event) =>
                        setDrafts((previous) => {
                          const next = [...(previous[provider] ?? [])];
                          next[index] = event.target.value;
                          return { ...previous, [provider]: next };
                        })
                      }
                    />
                    <button
                      type="button"
                      className="planner-external-remove"
                      aria-label="이 주소 삭제"
                      onClick={() =>
                        setDrafts((previous) => ({
                          ...previous,
                          [provider]: (previous[provider] ?? []).filter(
                            (_, rowIndex) => rowIndex !== index,
                          ),
                        }))
                      }
                    >
                      ×
                    </button>
                  </div>
                ))}
              </div>

              <div className="planner-external-actions">
                <button
                  type="button"
                  className="planner-text-button"
                  onClick={() =>
                    setDrafts((previous) => ({
                      ...previous,
                      [provider]: [...(previous[provider] ?? []), ""],
                    }))
                  }
                >
                  + 주소 추가
                </button>
                <button
                  type="button"
                  className="planner-text-button is-accent"
                  disabled={saving || !dirty}
                  onClick={() =>
                    void onSave(
                      provider,
                      (drafts[provider] ?? []).filter(
                        (url) => url.trim().length > 0,
                      ),
                    )
                  }
                >
                  {saving ? "저장 중…" : "저장"}
                </button>
              </div>

              {statusFor(provider) ? (
                <p className="planner-external-status">
                  {statusFor(provider)}
                </p>
              ) : null}
            </section>
          );
        })}

        <section className="planner-external-card">
          <div className="planner-external-head">
            <span
              className="planner-external-dot"
              style={{ backgroundColor: "#4772fa" }}
            />
            <strong>TickTick</strong>
            <span className="planner-external-count">
              {ticktick?.connected ? "연결됨" : "미연결"}
            </span>
          </div>
          <p className="planner-external-help">
            TickTick Open API로 연결해 완료하지 않은 할 일만
            가져옵니다. TickTick의 iCal 피드는 완료 여부를 알려주지
            않아서 API를 사용합니다.
          </p>
          {!ticktick?.configured ? (
            <p className="planner-external-status">
              서버에 TICKTICK_CLIENT_ID와 TICKTICK_CLIENT_SECRET을
              설정하면 연결할 수 있습니다.
            </p>
          ) : ticktick.connected ? (
            <>
              <p className="planner-external-status">
                {ticktick.last_error ? (
                  <span className="is-error">{ticktick.last_error}</span>
                ) : ticktick.last_synced_at ? (
                  `마지막 동기화 ${formatDateTime(
                    ticktick.last_synced_at,
                  )}`
                ) : (
                  "아직 동기화하지 않았습니다."
                )}
              </p>
              <div className="planner-external-actions">
                <span />
                <span className="planner-external-actions-buttons">
                  <button
                    type="button"
                    className="planner-text-button"
                    disabled={savingKey === "ticktick"}
                    onClick={onSyncTicktick}
                  >
                    {savingKey === "ticktick"
                      ? "동기화 중…"
                      : "지금 동기화"}
                  </button>
                  <button
                    type="button"
                    className="planner-text-button is-danger"
                    disabled={savingKey === "ticktick"}
                    onClick={onDisconnectTicktick}
                  >
                    연결 해제
                  </button>
                </span>
              </div>
            </>
          ) : (
            <div className="planner-external-actions">
              <button
                type="button"
                className="planner-text-button is-accent"
                onClick={onConnectTicktick}
              >
                TickTick 연결
              </button>
            </div>
          )}
        </section>

        {holiday ? (
          <section className="planner-external-card">
            <div className="planner-external-head">
              <span
                className="planner-external-dot"
                style={{
                  backgroundColor:
                    holiday.color ?? "var(--theme-main)",
                }}
              />
              <strong>{holiday.name}</strong>
              <label className="planner-external-toggle">
                <input
                  type="checkbox"
                  checked={holiday.enabled}
                  disabled={savingKey === `id:${holiday.id}`}
                  onChange={(event) =>
                    onToggleHoliday(event.target.checked)
                  }
                />
                <span>{holiday.enabled ? "켜짐" : "꺼짐"}</span>
              </label>
            </div>
            <p className="planner-external-help">
              한국천문연구원 특일 정보에서 법정·대체 공휴일을
              가져옵니다. 관보 공포 전에는 다음 연도 일부가 비어 있을 수
              있습니다.
            </p>
            <p className="planner-external-status">
              {holiday.last_error ? (
                <span className="is-error">{holiday.last_error}</span>
              ) : holiday.last_synced_at ? (
                `마지막 동기화 ${formatDateTime(holiday.last_synced_at)}`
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
