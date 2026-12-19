export type DayOfWeek =
  | 'czwartek'
  | 'piatek'
  | 'sobota'
  | 'niedziela'
  | 'poniedzialek'
  | 'wtorek';

export type BulletinKind = 'formation' | 'announcements_only';
export type TodayStatus = 'reading' | 'wednesday_meeting' | 'announcements_only' | 'no_data';
export type ReadStatusKind = 'reading' | 'angelus' | 'monthly_prayer';
export type FontSizeScale = 'sm' | 'md' | 'lg' | 'xl';
export type ThemeMode = 'light' | 'dark';

export const DAY_LABELS_PL: Record<DayOfWeek, string> = {
  czwartek: 'Czwartek',
  piatek: 'Piątek',
  sobota: 'Sobota',
  niedziela: 'Niedziela',
  poniedzialek: 'Poniedziałek',
  wtorek: 'Wtorek',
};

export interface DailyReading {
  day_of_week: DayOfWeek;
  reading_date: string;
  title: string;
  motto_quote: string | null;
  scripture_reference: string | null;
  scripture_text: string | null;
  body_markdown: string;
  reflection_questions: string[];
}

export interface Announcement {
  order: number;
  title: string;
  body_markdown: string;
  links: string[];
}

export interface Bulletin {
  issue_number: number;
  issue_date: string;
  kind: BulletinKind;
  pdf_url: string;
  intro_title: string | null;
  pastor_intro: string | null;
  readings: DailyReading[];
  announcements: Announcement[];
  validation_warnings: string[];
}

export interface CalendarEvent {
  event_date: string;
  raw_date: string;
  title: string;
  details: string;
  is_closest: boolean;
}

export interface NewsPost {
  wp_id: number;
  published_at: string;
  title: string;
  excerpt: string;
  url: string;
}

export interface CommunityLeader {
  role: string;
  name: string;
  phone: string | null;
  email: string | null;
}

export interface MinistryAnimator {
  ministry: string;
  animator: string;
}

export interface CommunityInfo {
  meeting_place: string | null;
  prayer_emergency_sms_number: string | null;
  prayer_emergency_rules: string[];
  community_email: string | null;
  website_url: string | null;
  facebook_url: string | null;
  intercessory_prayer_url: string;
  editor_name: string | null;
  leaders: CommunityLeader[];
  ministries: MinistryAnimator[];
  source_issue_number: number | null;
}

export interface TodayPayload {
  requested_date: string;
  status: TodayStatus;
  bulletin_issue_number: number | null;
  bulletin_pdf_url: string | null;
  reading: DailyReading | null;
  previous_reading_date: string | null;
  next_reading_date: string | null;
  pastor_intro_title: string | null;
  pastor_intro: string | null;
  next_meeting: CalendarEvent | null;
  announcements: Announcement[];
}

export interface PushSubscriptionPayload {
  endpoint: string;
  keys: {
    p256dh: string;
    auth: string;
  };
  morning_hour: number | null;
  evening_hour: number | null;
  angelus_hour: number | null;
  monthly_prayer_hour?: number | null;
  timezone: string;
}

export interface PushSubscriptionInfo {
  device_id: string;
  morning_hour: number | null;
  evening_hour: number | null;
  angelus_hour: number | null;
  monthly_prayer_hour?: number | null;
  timezone: string;
  last_read_date: string | null;
  last_angelus_date: string | null;
  last_monthly_prayer_date?: string | null;
  is_active: boolean;
}

export interface MonthlyPrayer {
  month_key: string;
  month_label: string;
  title: string;
  intention: string | null;
  body_markdown: string;
  closing_invocation: string | null;
}

export interface CustomPushReminder {
  id: number;
  label: string;
  hour: number;
}

export const CUSTOM_REMINDER_PRESETS: readonly string[] = [
  'Dziesiątek Różańca',
  'Litania Loretańska',
];

export const MAX_CUSTOM_REMINDERS = 5;

const PL_DATE_FORMATTER = new Intl.DateTimeFormat('pl-PL', {
  weekday: 'long',
  day: 'numeric',
  month: 'long',
  year: 'numeric',
});

const PL_SHORT_DATE_FORMATTER = new Intl.DateTimeFormat('pl-PL', {
  day: 'numeric',
  month: 'short',
});

export function formatPolishDate(isoDate: string): string {
  const [year, month, day] = isoDate.split('-').map(Number);
  if (!year || !month || !day) {
    return isoDate;
  }
  const formatted = PL_DATE_FORMATTER.format(new Date(year, month - 1, day));
  return formatted.charAt(0).toUpperCase() + formatted.slice(1);
}

export function formatPolishShortDate(isoDate: string): string {
  const [year, month, day] = isoDate.split('-').map(Number);
  if (!year || !month || !day) {
    return isoDate;
  }
  return PL_SHORT_DATE_FORMATTER.format(new Date(year, month - 1, day));
}

export function todayLocalIsoDate(now: Date = new Date()): string {
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function formatPolishDateTime(isoDateTime: string): string {
  const parsed = new Date(isoDateTime);
  if (Number.isNaN(parsed.getTime())) {
    return isoDateTime;
  }
  return new Intl.DateTimeFormat('pl-PL', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  }).format(parsed);
}

export function cleanPhoneDigits(phone: string): string {
  return phone.replace(/[^\d+]/g, '');
}
