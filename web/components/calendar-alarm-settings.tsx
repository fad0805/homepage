"use client";

import {
  CALENDAR_ALARM_MAX,
  CALENDAR_ALARM_OFFSETS,
  CALENDAR_ALARM_TIMES,
  DEFAULT_CALENDAR_ALARM,
  type CalendarAlarm,
} from "@/lib/calendar-alarms";

import "@/public/styles/calendar-alarms.scss";

interface CalendarAlarmSettingsProps {
  alarms: CalendarAlarm[];
  onChange: (alarms: CalendarAlarm[]) => void;
  disabled?: boolean;
}

export function CalendarAlarmSettings({
  alarms,
  onChange,
  disabled = false,
}: CalendarAlarmSettingsProps) {
  const update = (index: number, patch: Partial<CalendarAlarm>) => {
    onChange(
      alarms.map((alarm, alarmIndex) =>
        alarmIndex === index ? { ...alarm, ...patch } : alarm,
      ),
    );
  };

  return (
    <div className="calendar-alarm-settings">
      {alarms.length === 0 ? (
        <p className="calendar-alarm-empty">설정된 알림이 없습니다.</p>
      ) : (
        alarms.map((alarm, index) => (
          <div className="calendar-alarm-row" key={index}>
            <select
              value={alarm.offset}
              disabled={disabled}
              aria-label="알림 날짜"
              onChange={(event) =>
                update(index, { offset: Number(event.target.value) })
              }
            >
              {CALENDAR_ALARM_OFFSETS.map((option) => (
                <option value={option.value} key={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <select
              value={alarm.time}
              disabled={disabled}
              aria-label="알림 시각"
              onChange={(event) =>
                update(index, { time: event.target.value })
              }
            >
              {CALENDAR_ALARM_TIMES.map((time) => (
                <option value={time} key={time}>
                  {time}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="calendar-alarm-remove"
              disabled={disabled}
              aria-label="알림 삭제"
              onClick={() =>
                onChange(alarms.filter((_, alarmIndex) => alarmIndex !== index))
              }
            >
              삭제
            </button>
          </div>
        ))
      )}
      {alarms.length < CALENDAR_ALARM_MAX ? (
        <button
          type="button"
          className="calendar-alarm-add"
          disabled={disabled}
          onClick={() => onChange([...alarms, { ...DEFAULT_CALENDAR_ALARM }])}
        >
          + 알림 추가
        </button>
      ) : null}
    </div>
  );
}
