export type ReminderSourceType = "routine" | "task";

export interface Reminder {
  id: number;
  source_type: ReminderSourceType;
  source_id: number;
  reminder_date: string | null;
  time_of_day: string;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface RemindersResponse {
  timezone: string;
  step_minutes: number;
  max_count: number;
  reminders: Reminder[];
}

export const REMINDER_MAX_COUNT = 10;

export function isValidReminderTime(value: string): boolean {
  return /^([01]\d|2[0-3]):([0-5]\d)$/.test(value);
}

export function defaultReminderTime(): string {
  return "09:00";
}

export function nextReminderTime(value: string): string {
  const match = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(value);
  if (!match) return defaultReminderTime();
  const total = Number(match[1]) * 60 + Number(match[2]) + 1;
  if (total >= 24 * 60) return defaultReminderTime();
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(
    total % 60,
  ).padStart(2, "0")}`;
}
