import { useState, type FormEventHandler, type ReactNode } from "react";

import { CalendarAlarmSettings } from "@/components/calendar-alarm-settings";
import {
  DEFAULT_CALENDAR_ALARM,
  type CalendarAlarm,
} from "@/lib/calendar-alarms";

import type {
  CalendarModalTab,
  PlannerDateMarker,
  PlannerDateMarkerIntervalInput,
  PlannerDateMarkerIntervalUnit,
  PlannerSpecialDate,
} from "./planner-types";
import { formatDateOnly, specialDdayLabel } from "./planner-utils";

interface PlannerSpecialModalProps {
  tab: CalendarModalTab;  onTabChange: (tab: CalendarModalTab) => void;

  specialTitle: string;
  specialMonth: number;
  specialDay: number;
  specialNotify: boolean;
  specialAlarms: CalendarAlarm[];
  specialDates: PlannerSpecialDate[];
  editingSpecial: PlannerSpecialDate | null;
  editingSpecialId: number | null;
  specialSaving: boolean;
  onSpecialTitleChange: (title: string) => void;
  onSpecialMonthChange: (month: number) => void;
  onSpecialDayChange: (day: number) => void;
  onSpecialNotifyChange: (notify: boolean) => void;
  onSpecialAlarmsChange: (alarms: CalendarAlarm[]) => void;
  onSubmitSpecial: FormEventHandler<HTMLFormElement>;
  onDeleteSpecial: (item: PlannerSpecialDate) => void;
  onResetSpecial: () => void;
  onStartEditSpecial: (item: PlannerSpecialDate) => void;
  onToggleSpecialNotify: (
    item: PlannerSpecialDate,
    notify: boolean,
  ) => void;

  ddayCount: number;
  filteredDdays: PlannerDateMarker[];
  markerTitle: string;
  markerMemo: string;
  markerDate: string;
  markerIsDday: boolean;
  markerPinned: boolean;
  markerIntervals: PlannerDateMarkerIntervalInput[];
  markerBaseNotify: boolean;
  markerBaseAlarms: CalendarAlarm[];
  editingMarker: PlannerDateMarker | null;
  editingMarkerId: number | null;
  markerSaving: boolean;
  markerSearch: string;
  onMarkerTitleChange: (title: string) => void;
  onMarkerMemoChange: (memo: string) => void;
  onMarkerDateChange: (date: string) => void;
  onMarkerIsDdayChange: (isDday: boolean) => void;
  onMarkerPinnedChange: (pinned: boolean) => void;
  onMarkerBaseNotifyChange: (notify: boolean) => void;
  onMarkerBaseAlarmsChange: (alarms: CalendarAlarm[]) => void;
  onAddMarkerInterval: () => void;
  onMarkerIntervalChange: (
    index: number,
    patch: Partial<PlannerDateMarkerIntervalInput>,
  ) => void;
  onRemoveMarkerInterval: (index: number) => void;
  onMarkerSearchChange: (value: string) => void;
  onSubmitMarker: FormEventHandler<HTMLFormElement>;
  onDeleteMarker: (item: PlannerDateMarker) => void;
  onResetMarker: () => void;
  onStartEditMarker: (item: PlannerDateMarker) => void;
  onToggleMarkerPin: (item: PlannerDateMarker) => void;

  onClose: () => void;
}

interface CollapsibleSectionProps {
  title: string;
  count: number;
  defaultOpen?: boolean;
  children: ReactNode;
}

function CollapsibleSection({
  title,
  count,
  defaultOpen = false,
  children,
}: CollapsibleSectionProps) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <section className={`planner-special-collapsible${open ? " is-open" : ""}`}>
      <button
        type="button"
        className="planner-special-collapsible-toggle"
        aria-expanded={open}
        onClick={() => setOpen((previous) => !previous)}
      >
        <span>
          {title} <span className="planner-special-collapsible-count">({count})</span>
        </span>
        <span
          className="planner-special-collapsible-chevron"
          aria-hidden="true"
        >
          ⌄
        </span>
      </button>
      {open ? (
        <div className="planner-special-collapsible-body">{children}</div>
      ) : null}
    </section>
  );
}

export function PlannerSpecialModal({
  tab,
  onTabChange,
  specialTitle,
  specialMonth,
  specialDay,
  specialNotify,
  specialAlarms,
  specialDates,
  editingSpecial,
  editingSpecialId,
  specialSaving,
  onSpecialTitleChange,
  onSpecialMonthChange,
  onSpecialDayChange,
  onSpecialNotifyChange,
  onSpecialAlarmsChange,
  onSubmitSpecial,
  onDeleteSpecial,
  onResetSpecial,
  onStartEditSpecial,
  onToggleSpecialNotify,
  ddayCount,
  filteredDdays,
  markerTitle,
  markerMemo,
  markerDate,
  markerIsDday,
  markerPinned,
  markerIntervals,
  markerBaseNotify,
  markerBaseAlarms,
  editingMarker,
  editingMarkerId,
  markerSaving,
  markerSearch,
  onMarkerTitleChange,
  onMarkerMemoChange,
  onMarkerDateChange,
  onMarkerIsDdayChange,
  onMarkerPinnedChange,
  onMarkerBaseNotifyChange,
  onMarkerBaseAlarmsChange,
  onAddMarkerInterval,
  onMarkerIntervalChange,
  onRemoveMarkerInterval,
  onMarkerSearchChange,
  onSubmitMarker,
  onDeleteMarker,
  onResetMarker,
  onStartEditMarker,
  onToggleMarkerPin,
  onClose,
}: PlannerSpecialModalProps) {
  return (
    <div
      className="planner-modal-overlay is-task"
      role="presentation"
      onClick={onClose}
    >
      <div
        className="planner-modal planner-task-modal planner-special-modal planner-date-marker-modal"
        role="dialog"
        aria-modal="true"
        aria-label="기념일과 마커 관리"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="planner-special-modal-top">
          <button
            type="button"
            className="planner-text-button"
            onClick={onClose}
          >
            닫기
          </button>
        </div>

        <div className="planner-special-tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "yearly"}
            className={tab === "yearly" ? "is-active" : ""}
            onClick={() => onTabChange("yearly")}
          >
            기념일
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "marker" || tab === "dday"}
            className={
              tab === "marker" || tab === "dday" ? "is-active" : ""
            }
            onClick={() => onTabChange("marker")}
          >
            마커
          </button>
        </div>

        {tab === "yearly" ? (
          <>
          <form className="planner-form is-modal" onSubmit={onSubmitSpecial}>
            <label>
              <span>이름</span>
              <input
                type="text"
                value={specialTitle}
                maxLength={255}
                required
                placeholder="생일, 기념일"
                onChange={(event) =>
                  onSpecialTitleChange(event.target.value)
                }
              />
            </label>
            <div className="planner-date-row">
              <label>
                <span>월</span>
                <select
                  value={specialMonth}
                  onChange={(event) =>
                    onSpecialMonthChange(Number(event.target.value))
                  }
                >
                  {Array.from({ length: 12 }, (_, index) => (
                    <option value={index + 1} key={index + 1}>
                      {index + 1}월
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>일</span>
                <input
                  type="number"
                  min={1}
                  max={31}
                  value={specialDay}
                  onChange={(event) =>
                    onSpecialDayChange(Number(event.target.value))
                  }
                />
              </label>
            </div>
            <label className="planner-checkbox">
              <input
                type="checkbox"
                checked={specialNotify}
                disabled={specialSaving}
                onChange={(event) => {
                  onSpecialNotifyChange(event.target.checked);
                  if (
                    event.target.checked &&
                    specialAlarms.length === 0
                  ) {
                    onSpecialAlarmsChange([
                      { ...DEFAULT_CALENDAR_ALARM },
                    ]);
                  }
                }}
              />
              <span>알림</span>
            </label>
            {specialNotify ? (
              <CalendarAlarmSettings
                alarms={specialAlarms}
                onChange={onSpecialAlarmsChange}
                disabled={specialSaving}
              />
            ) : null}
            <div className="planner-form-actions">
              {editingSpecial !== null ? (
                <button
                  type="button"
                  className="planner-text-button is-danger planner-special-delete"
                  disabled={specialSaving}
                  onClick={() => void onDeleteSpecial(editingSpecial)}
                >
                  삭제
                </button>
              ) : null}
              {editingSpecialId !== null ? (
                <button
                  type="button"
                  className="planner-text-button"
                  onClick={onResetSpecial}
                >
                  새로 등록
                </button>
              ) : null}
              <button
                type="submit"
                className="planner-primary"
                disabled={specialSaving || !specialTitle.trim()}
              >
                {specialSaving
                  ? "저장 중..."
                  : editingSpecialId !== null
                    ? "수정 저장"
                    : "등록"}
              </button>
            </div>
          </form>
          <CollapsibleSection
            title="기념일 목록"
            count={specialDates.length}
          >
            <div className="planner-special-list">
              {specialDates.length === 0 ? (
                <p className="planner-empty">
                  아직 등록된 기념일이 없습니다.
                </p>
              ) : (
                specialDates.map((item) => (
                  <div className="planner-special-item" key={item.id}>
                    <button
                      type="button"
                      className="planner-special-main"
                      onClick={() => onStartEditSpecial(item)}
                    >
                      <strong>{item.title}</strong>
                      <span>
                        {item.month}월 {item.day}일
                      </span>
                    </button>
                    <label className="planner-checkbox planner-special-notify">
                      <input
                        type="checkbox"
                        checked={item.notify}
                        disabled={specialSaving}
                        onChange={(event) =>
                          onToggleSpecialNotify(
                            item,
                            event.target.checked,
                          )
                        }
                      />
                      <span>
                        {item.notify ? "알림 켜짐" : "알림 꺼짐"}
                      </span>
                    </label>
                  </div>
                ))
              )}
            </div>
          </CollapsibleSection>
          </>
        ) : (
          <>
          <form className="planner-form is-modal" onSubmit={onSubmitMarker}>
            <label>
              <span>이름</span>
              <input
                type="text"
                value={markerTitle}
                maxLength={255}
                required
                placeholder="첫 글자는 마커로 캘린더에 표시됩니다"
                onChange={(event) =>
                  onMarkerTitleChange(event.target.value)
                }
              />
            </label>
            <label>
              <span>날짜</span>
              <input
                type="date"
                value={markerDate}
                required
                onChange={(event) =>
                  onMarkerDateChange(event.target.value)
                }
              />
            </label>
            {markerIsDday && markerDate ? (
              <p className="planner-marker-dday-preview">
                저장한 날짜 기준 {specialDdayLabel(markerDate)}
              </p>
            ) : null}
            <label>
              <span>메모</span>
              <textarea
                value={markerMemo}
                rows={3}
                maxLength={4000}
                placeholder="메모를 남겨두세요."
                onChange={(event) =>
                  onMarkerMemoChange(event.target.value)
                }
              />
            </label>
            <label className="planner-checkbox planner-special-pin">
              <input
                type="checkbox"
                checked={markerIsDday}
                onChange={(event) =>
                  onMarkerIsDdayChange(event.target.checked)
                }
              />
              <span>디데이로 설정</span>
            </label>
            {markerIsDday ? (
              <>
                <label className="planner-checkbox planner-special-pin">
                  <input
                    type="checkbox"
                    checked={markerPinned}
                    onChange={(event) =>
                      onMarkerPinnedChange(event.target.checked)
                    }
                  />
                  <span>날짜 상세에 D+ 카운트로 고정 표시</span>
                </label>
                <label className="planner-checkbox planner-special-pin">
                  <input
                    type="checkbox"
                    checked={markerBaseNotify}
                    disabled={markerSaving}
                    onChange={(event) => {
                      onMarkerBaseNotifyChange(event.target.checked);
                      if (
                        event.target.checked &&
                        markerBaseAlarms.length === 0
                      ) {
                        onMarkerBaseAlarmsChange([
                          { ...DEFAULT_CALENDAR_ALARM },
                        ]);
                      }
                    }}
                  />
                  <span>원래 날짜 알림</span>
                </label>
                {markerBaseNotify ? (
                  <CalendarAlarmSettings
                    alarms={markerBaseAlarms}
                    onChange={onMarkerBaseAlarmsChange}
                    disabled={markerSaving}
                  />
                ) : null}
                <div className="planner-marker-intervals">
                  <span className="planner-marker-intervals-label">
                    달력 표시 간격
                  </span>
                  {markerIntervals.length > 0 ? (
                    <div className="planner-marker-interval-list">
                      {markerIntervals.map((interval, index) => (
                        <div
                          className="planner-marker-interval-item"
                          key={index}
                        >
                          <div className="planner-marker-interval-row">
                            <input
                              type="number"
                              min={1}
                              max={3650}
                              step={1}
                              value={interval.value}
                              placeholder={
                                interval.unit === "year" ? "1" : "100"
                              }
                              aria-label="달력 표시 간격 값"
                              onChange={(event) =>
                                onMarkerIntervalChange(index, {
                                  value: event.target.value,
                                })
                              }
                            />
                            <select
                              value={interval.unit}
                              aria-label="달력 표시 간격 단위"
                              onChange={(event) =>
                                onMarkerIntervalChange(index, {
                                  unit: event.target
                                    .value as PlannerDateMarkerIntervalUnit,
                                })
                              }
                            >
                              <option value="day">일마다</option>
                              <option value="year">년마다</option>
                            </select>
                            <label className="planner-checkbox planner-marker-notify">
                              <input
                                type="checkbox"
                                checked={interval.notify}
                                disabled={markerSaving}
                                onChange={(event) => {
                                  onMarkerIntervalChange(index, {
                                    notify: event.target.checked,
                                    alarms:
                                      event.target.checked &&
                                      interval.alarms.length === 0
                                        ? [{ ...DEFAULT_CALENDAR_ALARM }]
                                        : interval.alarms,
                                  });
                                }}
                              />
                              <span>알림</span>
                            </label>
                            <button
                              type="button"
                              className="planner-text-button is-danger"
                              aria-label="달력 표시 간격 삭제"
                              onClick={() => onRemoveMarkerInterval(index)}
                            >
                              삭제
                            </button>
                          </div>
                          {interval.notify ? (
                            <CalendarAlarmSettings
                              alarms={interval.alarms}
                              onChange={(alarms) =>
                                onMarkerIntervalChange(index, { alarms })
                              }
                              disabled={markerSaving}
                            />
                          ) : null}
                        </div>
                      ))}
                    </div>
                  ) : null}
                  <button
                    type="button"
                    className="planner-text-button planner-marker-interval-add"
                    onClick={onAddMarkerInterval}
                  >
                    + 간격 추가
                  </button>
                  <p className="planner-marker-hint">
                    여러 간격을 추가하면 모두 달력에 표시됩니다. 간격을
                    추가하지 않으면 저장한 날짜에만 표시됩니다.
                  </p>
                </div>
              </>
            ) : null}
            <div className="planner-form-actions">
              {editingMarker !== null ? (
                <button
                  type="button"
                  className="planner-text-button is-danger planner-special-delete"
                  disabled={markerSaving}
                  onClick={() => void onDeleteMarker(editingMarker)}
                >
                  삭제
                </button>
              ) : null}
              {editingMarkerId !== null ? (
                <button
                  type="button"
                  className="planner-text-button"
                  onClick={onResetMarker}
                >
                  새로 등록
                </button>
              ) : null}
              <button
                type="submit"
                className="planner-primary"
                disabled={markerSaving || !markerTitle.trim()}
              >
                {markerSaving
                  ? "저장 중..."
                  : editingMarkerId !== null
                    ? "수정 저장"
                    : "등록"}
              </button>
            </div>
          </form>
          <CollapsibleSection
            title="디데이 목록"
            count={ddayCount}
            defaultOpen={tab === "dday"}
          >
            <input
              type="search"
              className="planner-special-search"
              value={markerSearch}
              placeholder="이름으로 디데이 검색"
              aria-label="디데이 검색"
              onChange={(event) =>
                onMarkerSearchChange(event.target.value)
              }
            />
            <p className="planner-marker-hint">
              마커를 누르면 내용을 수정할 수 있습니다.
            </p>
            <div className="planner-special-list">
              {filteredDdays.length === 0 ? (
                <p className="planner-empty">
                  {ddayCount === 0
                    ? "아직 등록된 디데이가 없습니다."
                    : "검색 결과가 없습니다."}
                </p>
              ) : (
                filteredDdays.map((item) => (
                  <div className="planner-special-item" key={item.id}>
                    <button
                      type="button"
                      className="planner-special-main"
                      onClick={() => onStartEditMarker(item)}
                    >
                      <span className="planner-special-title-row">
                        <span className="planner-special-marker">
                          {item.marker}
                        </span>
                        <strong>{item.title}</strong>
                      </span>
                      <span>
                        {formatDateOnly(item.marker_date)} ·{" "}
                        {specialDdayLabel(item.marker_date)}
                      </span>
                    </button>
                    <button
                      type="button"
                      className={`planner-text-button planner-special-pin-toggle${
                        item.pinned ? " is-active" : ""
                      }`}
                      aria-pressed={item.pinned}
                      disabled={markerSaving}
                      onClick={() => void onToggleMarkerPin(item)}
                    >
                      {item.pinned ? "고정 해제" : "고정"}
                    </button>
                    <button
                      type="button"
                      className="planner-text-button is-danger"
                      disabled={markerSaving}
                      onClick={() => void onDeleteMarker(item)}
                    >
                      삭제
                    </button>
                  </div>
                ))
              )}
            </div>
          </CollapsibleSection>
          </>
        )}
      </div>
    </div>
  );
}
