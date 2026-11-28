export interface CalendarAlarm {
  offset: number;
  time: string;
}

export const CALENDAR_ALARM_TIMES = [
  "00:00",
  "07:00",
  "09:00",
  "12:00",
  "18:00",
] as const;

export const CALENDAR_ALARM_OFFSETS: { value: number; label: string }[] = [
  { value: 0, label: "당일" },
  { value: -1, label: "전일" },
];

export const CALENDAR_ALARM_MAX = 10;

export const DEFAULT_CALENDAR_ALARM: CalendarAlarm = {
  offset: 0,
  time: "09:00",
};

export function calendarAlarmOffsetLabel(offset: number) {
  return offset === -1 ? "전일" : "당일";
}

export function calendarAlarmSummary(alarms: CalendarAlarm[]): string {
  if (alarms.length === 0) return "알림 없음";
  return alarms
    .map((alarm) => `${calendarAlarmOffsetLabel(alarm.offset)} ${alarm.time}`)
    .join(" · ");
}
