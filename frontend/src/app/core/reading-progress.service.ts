import { computed, effect, inject, Injectable, signal } from '@angular/core';
import { catchError, EMPTY } from 'rxjs';

import { ApiService } from './api.service';
import { CustomPushReminder, FontSizeScale, ThemeMode, todayLocalIsoDate } from './models';

const STORAGE_KEYS = {
  readDates: 'miriam.readDates.v1',
  angelusDates: 'miriam.angelusDates.v1',
  monthlyPrayerDates: 'miriam.monthlyPrayerDates.v1',
  notes: 'miriam.notes.v1',
  theme: 'miriam.theme.v1',
  fontSize: 'miriam.fontSize.v1',
  deviceId: 'miriam.deviceId.v1',
  pushPrefs: 'miriam.pushPrefs.v1',
  customReminders: 'miriam.customReminders.v1',
  snooze: 'miriam.snooze.v1',
  angelusSnooze: 'miriam.angelusSnooze.v1',
  monthlyPrayerSnooze: 'miriam.monthlyPrayerSnooze.v1',
} as const;

const FONT_SCALES: readonly FontSizeScale[] = ['sm', 'md', 'lg', 'xl'];

export interface StoredSnooze {
  date: string;
  hour: number;
}

interface StoredPushPrefs {
  enabled: boolean;
  morningHour: number | null;
  eveningHour: number | null;
  angelusHour: number | null;
  monthlyPrayerHour: number | null;
}

@Injectable({ providedIn: 'root' })
export class ReadingProgressService {
  private readonly api = inject(ApiService);

  private readonly _readDates = signal<readonly string[]>(this.loadDateList(STORAGE_KEYS.readDates));
  readonly readDates = this._readDates.asReadonly();
  readonly readDatesSet = computed(() => new Set(this._readDates()));
  readonly totalReadCount = computed(() => this._readDates().length);

  private readonly _angelusDates = signal<readonly string[]>(
    this.loadDateList(STORAGE_KEYS.angelusDates),
  );
  readonly angelusDates = this._angelusDates.asReadonly();
  readonly angelusDatesSet = computed(() => new Set(this._angelusDates()));
  readonly totalAngelusCount = computed(() => this._angelusDates().length);

  private readonly _monthlyPrayerDates = signal<readonly string[]>(
    this.loadDateList(STORAGE_KEYS.monthlyPrayerDates),
  );
  readonly monthlyPrayerDates = this._monthlyPrayerDates.asReadonly();
  readonly monthlyPrayerDatesSet = computed(() => new Set(this._monthlyPrayerDates()));

  private readonly _notes = signal<Readonly<Record<string, string>>>(this.loadNotes());
  readonly notes = this._notes.asReadonly();

  readonly theme = signal<ThemeMode>(this.loadTheme());
  readonly fontSize = signal<FontSizeScale>(this.loadFontSize());
  readonly canDecreaseFont = computed(() => FONT_SCALES.indexOf(this.fontSize()) > 0);
  readonly canIncreaseFont = computed(
    () => FONT_SCALES.indexOf(this.fontSize()) < FONT_SCALES.length - 1,
  );

  readonly deviceId: string = this.loadOrCreateDeviceId();

  private readonly initialPush = this.loadPushPrefs();
  readonly pushEnabled = signal<boolean>(this.initialPush.enabled);
  readonly morningHour = signal<number | null>(this.initialPush.morningHour);
  readonly eveningHour = signal<number | null>(this.initialPush.eveningHour);
  readonly angelusHour = signal<number | null>(this.initialPush.angelusHour);
  readonly monthlyPrayerHour = signal<number | null>(this.initialPush.monthlyPrayerHour);

  private readonly _customReminders = signal<readonly CustomPushReminder[]>(
    this.loadCustomReminders(),
  );
  readonly customReminders = this._customReminders.asReadonly();

  private readonly _activeSnooze = signal<StoredSnooze | null>(this.loadSnooze(STORAGE_KEYS.snooze));
  readonly activeSnooze = this._activeSnooze.asReadonly();

  private readonly _activeAngelusSnooze = signal<StoredSnooze | null>(
    this.loadSnooze(STORAGE_KEYS.angelusSnooze),
  );
  readonly activeAngelusSnooze = this._activeAngelusSnooze.asReadonly();

  private readonly _activeMonthlyPrayerSnooze = signal<StoredSnooze | null>(
    this.loadSnooze(STORAGE_KEYS.monthlyPrayerSnooze),
  );
  readonly activeMonthlyPrayerSnooze = this._activeMonthlyPrayerSnooze.asReadonly();

  constructor() {
    effect(() => {
      const currentTheme = this.theme();
      if (typeof document !== 'undefined') {
        document.documentElement.dataset['theme'] = currentTheme;
      }
      this.safeSetItem(STORAGE_KEYS.theme, currentTheme);
    });

    effect(() => {
      const currentSize = this.fontSize();
      if (typeof document !== 'undefined') {
        document.documentElement.dataset['fontSize'] = currentSize;
      }
      this.safeSetItem(STORAGE_KEYS.fontSize, currentSize);
    });

    effect(() => {
      const prefs: StoredPushPrefs = {
        enabled: this.pushEnabled(),
        morningHour: this.morningHour(),
        eveningHour: this.eveningHour(),
        angelusHour: this.angelusHour(),
        monthlyPrayerHour: this.monthlyPrayerHour(),
      };
      this.safeSetItem(STORAGE_KEYS.pushPrefs, JSON.stringify(prefs));
    });
  }

  isRead(dateIso: string): boolean {
    return this.readDatesSet().has(dateIso);
  }

  toggleRead(dateIso: string): boolean {
    const nextState = !this.isRead(dateIso);
    this.setRead(dateIso, nextState);
    return nextState;
  }

  setRead(dateIso: string, isRead: boolean): void {
    const current = new Set(this._readDates());
    if (isRead) {
      current.add(dateIso);
    } else {
      current.delete(dateIso);
    }
    const sorted = Array.from(current).sort();
    this._readDates.set(sorted);
    this.safeSetItem(STORAGE_KEYS.readDates, JSON.stringify(sorted));

    if (isRead && this._activeSnooze()?.date === dateIso) {
      this.clearSnooze();
    }

    if (this.pushEnabled()) {
      this.api
        .updateReadStatus(this.deviceId, dateIso, isRead, 'reading')
        .pipe(catchError(() => EMPTY))
        .subscribe();
    }
  }

  isAngelusDone(dateIso: string): boolean {
    return this.angelusDatesSet().has(dateIso);
  }

  toggleAngelus(dateIso: string): boolean {
    const nextState = !this.isAngelusDone(dateIso);
    this.setAngelus(dateIso, nextState);
    return nextState;
  }

  setAngelus(dateIso: string, isDone: boolean): void {
    const current = new Set(this._angelusDates());
    if (isDone) {
      current.add(dateIso);
    } else {
      current.delete(dateIso);
    }
    const sorted = Array.from(current).sort();
    this._angelusDates.set(sorted);
    this.safeSetItem(STORAGE_KEYS.angelusDates, JSON.stringify(sorted));

    if (isDone && this._activeAngelusSnooze()?.date === dateIso) {
      this.clearAngelusSnooze();
    }

    if (this.pushEnabled()) {
      this.api
        .updateReadStatus(this.deviceId, dateIso, isDone, 'angelus')
        .pipe(catchError(() => EMPTY))
        .subscribe();
    }
  }

  isMonthlyPrayerDone(dateIso: string): boolean {
    return this.monthlyPrayerDatesSet().has(dateIso);
  }

  toggleMonthlyPrayer(dateIso: string): boolean {
    const nextState = !this.isMonthlyPrayerDone(dateIso);
    this.setMonthlyPrayer(dateIso, nextState);
    return nextState;
  }

  setMonthlyPrayer(dateIso: string, isDone: boolean): void {
    const current = new Set(this._monthlyPrayerDates());
    if (isDone) {
      current.add(dateIso);
    } else {
      current.delete(dateIso);
    }
    const sorted = Array.from(current).sort();
    this._monthlyPrayerDates.set(sorted);
    this.safeSetItem(STORAGE_KEYS.monthlyPrayerDates, JSON.stringify(sorted));

    if (isDone && this._activeMonthlyPrayerSnooze()?.date === dateIso) {
      this.clearMonthlyPrayerSnooze();
    }

    if (this.pushEnabled()) {
      this.api
        .updateReadStatus(this.deviceId, dateIso, isDone, 'monthly_prayer')
        .pipe(catchError(() => EMPTY))
        .subscribe();
    }
  }

  getNote(dateIso: string): string {
    return this._notes()[dateIso] ?? '';
  }

  hasNote(dateIso: string): boolean {
    return this.getNote(dateIso).trim().length > 0;
  }

  setNote(dateIso: string, text: string): void {
    const next: Record<string, string> = { ...this._notes() };
    if (text.trim().length === 0) {
      delete next[dateIso];
    } else {
      next[dateIso] = text;
    }
    this._notes.set(next);
    this.safeSetItem(STORAGE_KEYS.notes, JSON.stringify(next));
  }

  toggleTheme(): void {
    this.theme.update((mode) => (mode === 'light' ? 'dark' : 'light'));
  }

  increaseFontSize(): void {
    const idx = FONT_SCALES.indexOf(this.fontSize());
    if (idx < FONT_SCALES.length - 1) {
      this.fontSize.set(FONT_SCALES[idx + 1]);
    }
  }

  decreaseFontSize(): void {
    const idx = FONT_SCALES.indexOf(this.fontSize());
    if (idx > 0) {
      this.fontSize.set(FONT_SCALES[idx - 1]);
    }
  }

  setPushState(
    enabled: boolean,
    morningHour: number | null,
    eveningHour: number | null,
    angelusHour: number | null,
  ): void {
    this.pushEnabled.set(enabled);
    this.morningHour.set(morningHour);
    this.eveningHour.set(eveningHour);
    this.angelusHour.set(angelusHour);
    if (!enabled) {
      this.clearSnooze();
      this.clearAngelusSnooze();
      this.clearMonthlyPrayerSnooze();
      this.monthlyPrayerHour.set(null);
      this.setCustomReminders([]);
    }
  }

  setCustomReminders(reminders: readonly CustomPushReminder[]): void {
    const sorted = [...reminders].sort((a, b) => a.hour - b.hour || a.id - b.id);
    this._customReminders.set(sorted);
    this.safeSetItem(STORAGE_KEYS.customReminders, JSON.stringify(sorted));
  }

  upsertCustomReminderLocal(reminder: CustomPushReminder): void {
    const next = this._customReminders().filter((item) => item.id !== reminder.id);
    next.push(reminder);
    this.setCustomReminders(next);
  }

  removeCustomReminderLocal(reminderId: number): void {
    this.setCustomReminders(this._customReminders().filter((item) => item.id !== reminderId));
  }

  setMonthlyPrayerHour(hour: number | null): void {
    this.monthlyPrayerHour.set(hour);
    if (hour === null) {
      this.clearMonthlyPrayerSnooze();
    }
  }

  setSnooze(dateIso: string, hour: number): void {
    const snooze: StoredSnooze = { date: dateIso, hour };
    this._activeSnooze.set(snooze);
    this.safeSetItem(STORAGE_KEYS.snooze, JSON.stringify(snooze));
  }

  clearSnooze(): void {
    this._activeSnooze.set(null);
    this.safeRemoveItem(STORAGE_KEYS.snooze);
  }

  setAngelusSnooze(dateIso: string, hour: number): void {
    const snooze: StoredSnooze = { date: dateIso, hour };
    this._activeAngelusSnooze.set(snooze);
    this.safeSetItem(STORAGE_KEYS.angelusSnooze, JSON.stringify(snooze));
  }

  clearAngelusSnooze(): void {
    this._activeAngelusSnooze.set(null);
    this.safeRemoveItem(STORAGE_KEYS.angelusSnooze);
  }

  setMonthlyPrayerSnooze(dateIso: string, hour: number): void {
    const snooze: StoredSnooze = { date: dateIso, hour };
    this._activeMonthlyPrayerSnooze.set(snooze);
    this.safeSetItem(STORAGE_KEYS.monthlyPrayerSnooze, JSON.stringify(snooze));
  }

  clearMonthlyPrayerSnooze(): void {
    this._activeMonthlyPrayerSnooze.set(null);
    this.safeRemoveItem(STORAGE_KEYS.monthlyPrayerSnooze);
  }

  /**
   * Return the stored snooze only if it is still pending for `dateIso` at `now`.
   * Automatically expires once the snoozed hour starts (HH:01, right after hourly dispatch).
   */
  getActiveSnoozeForDate(dateIso: string, now: Date = new Date()): StoredSnooze | null {
    return this.evaluateActiveSnooze(this._activeSnooze(), dateIso, now);
  }

  getActiveAngelusSnoozeForDate(dateIso: string, now: Date = new Date()): StoredSnooze | null {
    return this.evaluateActiveSnooze(this._activeAngelusSnooze(), dateIso, now);
  }

  getActiveMonthlyPrayerSnoozeForDate(
    dateIso: string,
    now: Date = new Date(),
  ): StoredSnooze | null {
    return this.evaluateActiveSnooze(this._activeMonthlyPrayerSnooze(), dateIso, now);
  }

  private evaluateActiveSnooze(
    snooze: StoredSnooze | null,
    dateIso: string,
    now: Date,
  ): StoredSnooze | null {
    if (!snooze || snooze.date !== dateIso) {
      return null;
    }
    if (todayLocalIsoDate(now) !== dateIso) {
      return null;
    }
    const h = now.getHours();
    const m = now.getMinutes();
    if (h > snooze.hour || (h === snooze.hour && m >= 1)) {
      return null;
    }
    return snooze;
  }

  private loadDateList(key: string): string[] {
    const raw = this.safeGetItem(key);
    if (!raw) {
      return [];
    }
    try {
      const parsed: unknown = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        return parsed.filter((item): item is string => typeof item === 'string').sort();
      }
    } catch {
      // Ignore malformed storage values
    }
    return [];
  }

  private loadNotes(): Record<string, string> {
    const raw = this.safeGetItem(STORAGE_KEYS.notes);
    if (!raw) {
      return {};
    }
    try {
      const parsed: unknown = JSON.parse(raw);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        const cleaned: Record<string, string> = {};
        for (const [key, val] of Object.entries(parsed)) {
          if (typeof val === 'string' && val.trim().length > 0) {
            cleaned[key] = val;
          }
        }
        return cleaned;
      }
    } catch {
      // Ignore malformed storage values
    }
    return {};
  }

  private loadTheme(): ThemeMode {
    const stored = this.safeGetItem(STORAGE_KEYS.theme);
    if (stored === 'dark' || stored === 'light') {
      return stored;
    }
    if (typeof window !== 'undefined' && window.matchMedia?.('(prefers-color-scheme: dark)').matches) {
      return 'dark';
    }
    return 'light';
  }

  private loadFontSize(): FontSizeScale {
    const stored = this.safeGetItem(STORAGE_KEYS.fontSize);
    if (stored && FONT_SCALES.includes(stored as FontSizeScale)) {
      return stored as FontSizeScale;
    }
    return 'md';
  }

  private loadPushPrefs(): StoredPushPrefs {
    const raw = this.safeGetItem(STORAGE_KEYS.pushPrefs);
    if (raw) {
      try {
        const parsed = JSON.parse(raw) as Partial<StoredPushPrefs>;
        return {
          enabled: Boolean(parsed.enabled),
          morningHour: typeof parsed.morningHour === 'number' ? parsed.morningHour : null,
          eveningHour: typeof parsed.eveningHour === 'number' ? parsed.eveningHour : null,
          angelusHour:
            parsed.angelusHour === undefined
              ? 12
              : typeof parsed.angelusHour === 'number'
                ? parsed.angelusHour
                : null,
          monthlyPrayerHour:
            typeof parsed.monthlyPrayerHour === 'number' ? parsed.monthlyPrayerHour : null,
        };
      } catch {
        // Fall through to defaults
      }
    }
    return {
      enabled: false,
      morningHour: 8,
      eveningHour: 20,
      angelusHour: 12,
      monthlyPrayerHour: null,
    };
  }

  private loadOrCreateDeviceId(): string {
    const existing = this.safeGetItem(STORAGE_KEYS.deviceId);
    if (existing && existing.length >= 8) {
      return existing;
    }
    const generated =
      typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID()
        : `miriam-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
    this.safeSetItem(STORAGE_KEYS.deviceId, generated);
    return generated;
  }

  private loadSnooze(storageKey: string): StoredSnooze | null {
    const raw = this.safeGetItem(storageKey);
    if (!raw) {
      return null;
    }
    try {
      const parsed = JSON.parse(raw) as Partial<StoredSnooze>;
      if (
        typeof parsed.date === 'string' &&
        typeof parsed.hour === 'number' &&
        parsed.hour >= 0 &&
        parsed.hour <= 23
      ) {
        return { date: parsed.date, hour: parsed.hour };
      }
    } catch {
      // Ignore malformed storage values
    }
    return null;
  }

  private loadCustomReminders(): CustomPushReminder[] {
    const raw = this.safeGetItem(STORAGE_KEYS.customReminders);
    if (!raw) {
      return [];
    }
    try {
      const parsed: unknown = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        return parsed
          .filter(
            (item): item is CustomPushReminder =>
              Boolean(item) &&
              typeof item === 'object' &&
              typeof (item as CustomPushReminder).id === 'number' &&
              typeof (item as CustomPushReminder).label === 'string' &&
              typeof (item as CustomPushReminder).hour === 'number',
          )
          .sort((a, b) => a.hour - b.hour || a.id - b.id);
      }
    } catch {
      // Ignore malformed storage values
    }
    return [];
  }

  private safeGetItem(key: string): string | null {
    try {
      return typeof localStorage !== 'undefined' ? localStorage.getItem(key) : null;
    } catch {
      return null;
    }
  }

  private safeSetItem(key: string, value: string): void {
    try {
      if (typeof localStorage !== 'undefined') {
        localStorage.setItem(key, value);
      }
    } catch {
      // Storage quota or private mode
    }
  }

  private safeRemoveItem(key: string): void {
    try {
      if (typeof localStorage !== 'undefined') {
        localStorage.removeItem(key);
      }
    } catch {
      // Ignore storage access errors
    }
  }
}
