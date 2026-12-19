import { inject, Injectable, signal } from '@angular/core';
import { SwPush } from '@angular/service-worker';
import { firstValueFrom } from 'rxjs';

import { ApiService } from './api.service';
import { CustomPushReminder } from './models';
import { ReadingProgressService } from './reading-progress.service';

function detectIosDevice(): boolean {
  if (typeof navigator === 'undefined') {
    return false;
  }
  const ua = navigator.userAgent || '';
  if (/iPad|iPhone|iPod/i.test(ua)) {
    return true;
  }
  // iPadOS 13+ reports Macintosh in userAgent but exposes touch points
  return /Macintosh/i.test(ua) && navigator.maxTouchPoints > 1;
}

function detectStandalonePwa(): boolean {
  if (typeof window === 'undefined') {
    return false;
  }
  const nav = navigator as Navigator & { standalone?: boolean };
  return (
    nav.standalone === true ||
    window.matchMedia?.('(display-mode: standalone)').matches === true
  );
}

@Injectable({ providedIn: 'root' })
export class PushNotificationsService {
  private readonly swPush = inject(SwPush, { optional: true });
  private readonly api = inject(ApiService);
  private readonly progress = inject(ReadingProgressService);

  readonly isIos = detectIosDevice();
  readonly isStandalone = detectStandalonePwa();
  readonly requiresIosHomeScreenInstall = this.isIos && !this.isStandalone;
  readonly isSupported =
    Boolean(this.swPush?.isEnabled) &&
    !this.requiresIosHomeScreenInstall &&
    typeof Notification !== 'undefined';

  readonly busy = signal(false);
  readonly customBusy = signal(false);
  readonly saveState = signal<'idle' | 'saving' | 'saved' | 'error'>('idle');
  readonly statusMessage = signal<string | null>(null);
  readonly errorMessage = signal<string | null>(null);
  readonly customErrorMessage = signal<string | null>(null);

  private cachedVapidPublicKey: string | null = null;
  private vapidKeyRequest: Promise<string> | null = null;
  private saveSeq = 0;
  private startupSyncStarted = false;
  private lastSyncedFingerprint: string | null = null;

  /**
   * Silently verify and refresh the browser's PushSubscription on app startup (and on
   * browser subscription rotation) so SW updates never leave the backend with a stale token.
   */
  initAutoSync(): void {
    if (this.startupSyncStarted || !this.isSupported || !this.swPush) {
      return;
    }
    this.startupSyncStarted = true;

    this.swPush.subscription.subscribe((sub) => {
      if (!this.progress.pushEnabled() || Notification.permission !== 'granted') {
        return;
      }
      void this.syncSubscriptionIfNeeded(sub);
    });
  }

  private async syncSubscriptionIfNeeded(currentSub: PushSubscription | null): Promise<void> {
    if (!this.swPush) {
      return;
    }
    try {
      let forceRenew = false;
      try {
        const serverSub = await firstValueFrom(
          this.api.getPushSubscription(this.progress.deviceId),
        );
        if (!serverSub.is_active) {
          forceRenew = true;
        }
      } catch (err: unknown) {
        const status = (err as { status?: number })?.status;
        if (status === 404) {
          forceRenew = true;
        } else {
          // Offline or temporary server error — wait for next launch
          return;
        }
      }

      let subscription = currentSub;
      if (forceRenew && subscription) {
        // Server deactivated old endpoint (e.g. 410 Gone) -> drop stale token & create fresh one
        await this.swPush.unsubscribe().catch(() => {
          // Ignore if already unsubscribed
        });
        subscription = null;
        this.lastSyncedFingerprint = null;
      }

      if (!subscription) {
        const publicKey = await this.getVapidPublicKey();
        subscription = await this.swPush.requestSubscription({
          serverPublicKey: publicKey,
        });
      }

      const json = subscription.toJSON();
      const endpoint = json.endpoint;
      const p256dh = json.keys?.['p256dh'];
      const auth = json.keys?.['auth'];
      if (!endpoint || !p256dh || !auth) {
        return;
      }

      const fingerprint = `${endpoint}|${p256dh}|${auth}`;
      if (!forceRenew && fingerprint === this.lastSyncedFingerprint) {
        return;
      }

      const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'Europe/Warsaw';
      await firstValueFrom(
        this.api.upsertPushSubscription(this.progress.deviceId, {
          endpoint,
          keys: { p256dh, auth },
          morning_hour: this.progress.morningHour(),
          evening_hour: this.progress.eveningHour(),
          angelus_hour: this.progress.angelusHour(),
          monthly_prayer_hour: this.progress.monthlyPrayerHour(),
          timezone,
        }),
      );
      this.lastSyncedFingerprint = fingerprint;
    } catch {
      // Offline or transient failure: keep local prefs untouched and retry on next launch
    }
  }

  clearFeedback(): void {
    this.errorMessage.set(null);
    this.statusMessage.set(null);
    if (this.saveState() !== 'saving') {
      this.saveState.set('idle');
    }
  }

  prefetchVapidKey(): void {
    if (!this.isSupported || this.cachedVapidPublicKey || this.vapidKeyRequest) {
      return;
    }
    this.vapidKeyRequest = firstValueFrom(this.api.getVapidPublicKey())
      .then(({ public_key }) => {
        this.cachedVapidPublicKey = public_key;
        return public_key;
      })
      .catch(() => {
        this.vapidKeyRequest = null;
        return '';
      });
  }

  async enableOrUpdate(
    morningHour: number | null,
    eveningHour: number | null,
    angelusHour: number | null,
  ): Promise<void> {
    this.errorMessage.set(null);
    this.statusMessage.set(null);

    if (this.requiresIosHomeScreenInstall) {
      this.errorMessage.set(
        'Na iPhonie powiadomienia działają dopiero po zainstalowaniu aplikacji: otwórz stronę w Safari, kliknij „Udostępnij” → „Do ekranu początkowego” i uruchom aplikację z nowej ikony.',
      );
      return;
    }

    if (!this.isSupported) {
      this.errorMessage.set(
        'Powiadomienia Web Push działają w wersji produkcyjnej PWA (po zainstalowaniu przez HTTPS).',
      );
      return;
    }

    if (Notification.permission === 'denied') {
      this.errorMessage.set(
        'Powiadomienia są zablokowane dla tej aplikacji. Włącz je w ustawieniach telefonu lub przeglądarki.',
      );
      return;
    }

    this.busy.set(true);
    try {
      // Request permission immediately inside the click gesture (required by iOS Safari)
      if (Notification.permission === 'default') {
        const permission = await Notification.requestPermission();
        if (permission !== 'granted') {
          this.errorMessage.set(
            'Nie udzielono zgody na powiadomienia. Możesz to zmienić w ustawieniach telefonu.',
          );
          return;
        }
      }

      if (!this.swPush) {
        return;
      }
      let subscription = await firstValueFrom(this.swPush.subscription);
      if (!subscription) {
        const publicKey = await this.getVapidPublicKey();
        subscription = await this.swPush.requestSubscription({
          serverPublicKey: publicKey,
        });
      }

      const json = subscription.toJSON();
      const endpoint = json.endpoint;
      const p256dh = json.keys?.['p256dh'];
      const auth = json.keys?.['auth'];

      if (!endpoint || !p256dh || !auth) {
        throw new Error('Przeglądarka zwróciła niekompletną subskrypcję Web Push.');
      }

      const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'Europe/Warsaw';
      await firstValueFrom(
        this.api.upsertPushSubscription(this.progress.deviceId, {
          endpoint,
          keys: { p256dh, auth },
          morning_hour: morningHour,
          evening_hour: eveningHour,
          angelus_hour: angelusHour,
          timezone,
        }),
      );

      this.lastSyncedFingerprint = `${endpoint}|${p256dh}|${auth}`;
      this.progress.setPushState(true, morningHour, eveningHour, angelusHour);
      this.saveState.set('saved');
      this.statusMessage.set('Przypomnienia zostały włączone.');
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : 'Nie udało się włączyć powiadomień. Sprawdź uprawnienia przeglądarki.';
      this.saveState.set('error');
      this.errorMessage.set(message);
    } finally {
      this.busy.set(false);
    }
  }

  /**
   * Silently save updated reminder hours for an already-enabled subscription
   * without disabling form controls or disrupting focus/scroll on mobile.
   */
  async updateHours(
    morningHour: number | null,
    eveningHour: number | null,
    angelusHour: number | null,
  ): Promise<boolean> {
    if (!this.isSupported || !this.swPush || !this.progress.pushEnabled()) {
      return false;
    }

    const seq = ++this.saveSeq;
    this.errorMessage.set(null);
    this.statusMessage.set(null);
    this.saveState.set('saving');

    try {
      let subscription = await firstValueFrom(this.swPush.subscription);
      if (!subscription) {
        const publicKey = await this.getVapidPublicKey();
        subscription = await this.swPush.requestSubscription({
          serverPublicKey: publicKey,
        });
      }

      const json = subscription.toJSON();
      const endpoint = json.endpoint;
      const p256dh = json.keys?.['p256dh'];
      const auth = json.keys?.['auth'];

      if (!endpoint || !p256dh || !auth) {
        throw new Error('Przeglądarka zwróciła niekompletną subskrypcję Web Push.');
      }

      const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'Europe/Warsaw';
      await firstValueFrom(
        this.api.upsertPushSubscription(this.progress.deviceId, {
          endpoint,
          keys: { p256dh, auth },
          morning_hour: morningHour,
          evening_hour: eveningHour,
          angelus_hour: angelusHour,
          timezone,
        }),
      );

      if (seq === this.saveSeq) {
        this.lastSyncedFingerprint = `${endpoint}|${p256dh}|${auth}`;
        this.progress.setPushState(true, morningHour, eveningHour, angelusHour);
        this.saveState.set('saved');
      }
      return true;
    } catch (err) {
      if (seq === this.saveSeq) {
        const message =
          err instanceof Error
            ? err.message
            : 'Nie udało się zapisać nowych godzin. Sprawdź połączenie z internetem.';
        this.saveState.set('error');
        this.errorMessage.set(message);
      }
      return false;
    }
  }

  /**
   * Enable or update the optional daily reminder for the monthly prayer (Diakonia Modlitewna).
   * If main push notifications are not yet enabled, subscribes cleanly inside the user click gesture
   * without turning on reading/Angelus reminders the user didn't ask for.
   */
  async setMonthlyPrayerReminder(hour: number | null): Promise<boolean> {
    this.errorMessage.set(null);
    this.statusMessage.set(null);

    if (this.requiresIosHomeScreenInstall) {
      this.errorMessage.set(
        'Na iPhonie powiadomienia działają dopiero po zainstalowaniu aplikacji: otwórz stronę w Safari, kliknij „Udostępnij” → „Do ekranu początkowego” i uruchom aplikację z nowej ikony.',
      );
      return false;
    }

    if (!this.isSupported || !this.swPush) {
      this.errorMessage.set(
        'Powiadomienia Web Push działają w wersji produkcyjnej PWA (po zainstalowaniu przez HTTPS).',
      );
      return false;
    }

    if (hour === null && !this.progress.pushEnabled()) {
      this.progress.setMonthlyPrayerHour(null);
      return true;
    }

    if (Notification.permission === 'denied') {
      this.errorMessage.set(
        'Powiadomienia są zablokowane dla tej aplikacji. Włącz je w ustawieniach telefonu lub przeglądarki.',
      );
      return false;
    }

    const wasAlreadyEnabled = this.progress.pushEnabled();
    if (!wasAlreadyEnabled) {
      this.busy.set(true);
    }
    this.saveState.set('saving');

    try {
      if (Notification.permission === 'default') {
        const permission = await Notification.requestPermission();
        if (permission !== 'granted') {
          this.saveState.set('error');
          this.errorMessage.set(
            'Nie udzielono zgody na powiadomienia. Możesz to zmienić w ustawieniach telefonu.',
          );
          return false;
        }
      }

      let subscription = await firstValueFrom(this.swPush.subscription);
      if (!subscription) {
        const publicKey = await this.getVapidPublicKey();
        subscription = await this.swPush.requestSubscription({
          serverPublicKey: publicKey,
        });
      }

      const json = subscription.toJSON();
      const endpoint = json.endpoint;
      const p256dh = json.keys?.['p256dh'];
      const auth = json.keys?.['auth'];
      if (!endpoint || !p256dh || !auth) {
        throw new Error('Przeglądarka zwróciła niekompletną subskrypcję Web Push.');
      }

      const morning = wasAlreadyEnabled ? this.progress.morningHour() : null;
      const evening = wasAlreadyEnabled ? this.progress.eveningHour() : null;
      const angelus = wasAlreadyEnabled ? this.progress.angelusHour() : null;
      const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'Europe/Warsaw';

      await firstValueFrom(
        this.api.upsertPushSubscription(this.progress.deviceId, {
          endpoint,
          keys: { p256dh, auth },
          morning_hour: morning,
          evening_hour: evening,
          angelus_hour: angelus,
          monthly_prayer_hour: hour,
          timezone,
        }),
      );

      this.lastSyncedFingerprint = `${endpoint}|${p256dh}|${auth}`;
      if (!wasAlreadyEnabled) {
        this.progress.setPushState(true, morning, evening, angelus);
      }
      this.progress.setMonthlyPrayerHour(hour);
      this.saveState.set('saved');
      return true;
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : 'Nie udało się zapisać przypomnienia. Spróbuj ponownie.';
      this.saveState.set('error');
      this.errorMessage.set(message);
      return false;
    } finally {
      if (!wasAlreadyEnabled) {
        this.busy.set(false);
      }
    }
  }

  async loadCustomReminders(): Promise<void> {
    if (!this.progress.pushEnabled()) {
      return;
    }
    try {
      const reminders = await firstValueFrom(this.api.getCustomReminders(this.progress.deviceId));
      this.progress.setCustomReminders(reminders);
    } catch {
      // Offline or transient error: keep cached reminders visible
    }
  }

  /**
   * Add a custom daily prayer reminder (e.g., Rosary decade, Loreto Litany, or custom text).
   * If Web Push is not yet enabled, subscribes cleanly inside the click gesture without turning on
   * reading/Angelus reminders the user did not select.
   */
  async addCustomReminder(label: string, hour: number): Promise<CustomPushReminder | null> {
    this.customErrorMessage.set(null);

    const cleaned = label.trim().replace(/\s+/g, ' ');
    if (!cleaned) {
      this.customErrorMessage.set('Wpisz nazwę modlitwy lub wybierz jedną z podpowiedzi.');
      return null;
    }

    if (this.requiresIosHomeScreenInstall) {
      this.customErrorMessage.set(
        'Na iPhonie powiadomienia działają dopiero po zainstalowaniu aplikacji: otwórz stronę w Safari, kliknij „Udostępnij” → „Do ekranu początkowego” i uruchom aplikację z nowej ikony.',
      );
      return null;
    }

    if (!this.isSupported || !this.swPush) {
      this.customErrorMessage.set(
        'Powiadomienia Web Push działają w wersji produkcyjnej PWA (po zainstalowaniu przez HTTPS).',
      );
      return null;
    }

    if (Notification.permission === 'denied') {
      this.customErrorMessage.set(
        'Powiadomienia są zablokowane dla tej aplikacji. Włącz je w ustawieniach telefonu lub przeglądarki.',
      );
      return null;
    }

    const wasAlreadyEnabled = this.progress.pushEnabled();
    this.customBusy.set(true);
    this.saveState.set('saving');

    try {
      if (!wasAlreadyEnabled) {
        if (Notification.permission === 'default') {
          const permission = await Notification.requestPermission();
          if (permission !== 'granted') {
            this.saveState.set('error');
            this.customErrorMessage.set(
              'Nie udzielono zgody na powiadomienia. Możesz to zmienić w ustawieniach telefonu.',
            );
            return null;
          }
        }

        let subscription = await firstValueFrom(this.swPush.subscription);
        if (!subscription) {
          const publicKey = await this.getVapidPublicKey();
          subscription = await this.swPush.requestSubscription({
            serverPublicKey: publicKey,
          });
        }

        const json = subscription.toJSON();
        const endpoint = json.endpoint;
        const p256dh = json.keys?.['p256dh'];
        const auth = json.keys?.['auth'];
        if (!endpoint || !p256dh || !auth) {
          throw new Error('Przeglądarka zwróciła niekompletną subskrypcję Web Push.');
        }

        const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'Europe/Warsaw';
        await firstValueFrom(
          this.api.upsertPushSubscription(this.progress.deviceId, {
            endpoint,
            keys: { p256dh, auth },
            morning_hour: null,
            evening_hour: null,
            angelus_hour: null,
            timezone,
          }),
        );

        this.lastSyncedFingerprint = `${endpoint}|${p256dh}|${auth}`;
        this.progress.setPushState(true, null, null, null);
      }

      const created = await firstValueFrom(
        this.api.createCustomReminder(this.progress.deviceId, cleaned, hour),
      );
      this.progress.upsertCustomReminderLocal(created);
      this.saveState.set('saved');
      return created;
    } catch (err: unknown) {
      const detail = (err as { error?: { detail?: string } })?.error?.detail;
      const message =
        typeof detail === 'string' && detail.length > 0
          ? detail
          : err instanceof Error
            ? err.message
            : 'Nie udało się dodać przypomnienia. Spróbuj ponownie.';
      this.saveState.set('error');
      this.customErrorMessage.set(message);
      return null;
    } finally {
      this.customBusy.set(false);
    }
  }

  async updateCustomReminderHour(reminderId: number, hour: number): Promise<boolean> {
    if (!this.progress.pushEnabled()) {
      return false;
    }
    this.customErrorMessage.set(null);
    this.saveState.set('saving');
    try {
      const updated = await firstValueFrom(
        this.api.updateCustomReminder(this.progress.deviceId, reminderId, { hour }),
      );
      this.progress.upsertCustomReminderLocal(updated);
      this.saveState.set('saved');
      return true;
    } catch (err: unknown) {
      const detail = (err as { error?: { detail?: string } })?.error?.detail;
      this.saveState.set('error');
      this.customErrorMessage.set(
        typeof detail === 'string' && detail.length > 0
          ? detail
          : 'Nie udało się zapisać nowej godziny. Sprawdź połączenie z internetem.',
      );
      return false;
    }
  }

  async deleteCustomReminder(reminderId: number): Promise<boolean> {
    if (!this.progress.pushEnabled()) {
      this.progress.removeCustomReminderLocal(reminderId);
      return true;
    }
    this.customErrorMessage.set(null);
    this.customBusy.set(true);
    this.saveState.set('saving');
    try {
      await firstValueFrom(this.api.deleteCustomReminder(this.progress.deviceId, reminderId));
      this.progress.removeCustomReminderLocal(reminderId);
      this.saveState.set('saved');
      return true;
    } catch {
      this.saveState.set('error');
      this.customErrorMessage.set('Nie udało się usunąć przypomnienia. Spróbuj ponownie.');
      return false;
    } finally {
      this.customBusy.set(false);
    }
  }

  async disable(): Promise<void> {
    this.saveSeq++;
    this.lastSyncedFingerprint = null;
    this.errorMessage.set(null);
    this.customErrorMessage.set(null);
    this.statusMessage.set(null);
    this.saveState.set('idle');
    this.busy.set(true);

    try {
      await firstValueFrom(this.api.deletePushSubscription(this.progress.deviceId)).catch(() => {
        // Subscription might already be absent on the server
      });
      if (this.isSupported && this.swPush) {
        await this.swPush.unsubscribe().catch(() => {
          // Ignore if already unsubscribed locally
        });
      }
      this.progress.setPushState(
        false,
        this.progress.morningHour(),
        this.progress.eveningHour(),
        this.progress.angelusHour(),
      );
      this.statusMessage.set('Przypomnienia zostały wyłączone.');
    } finally {
      this.busy.set(false);
    }
  }

  private async getVapidPublicKey(): Promise<string> {
    if (this.cachedVapidPublicKey) {
      return this.cachedVapidPublicKey;
    }
    if (this.vapidKeyRequest) {
      const prefetched = await this.vapidKeyRequest;
      if (prefetched) {
        return prefetched;
      }
    }
    const { public_key } = await firstValueFrom(this.api.getVapidPublicKey());
    this.cachedVapidPublicKey = public_key;
    return public_key;
  }
}
