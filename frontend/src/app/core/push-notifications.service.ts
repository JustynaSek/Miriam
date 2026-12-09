import { inject, Injectable, signal } from '@angular/core';
import { SwPush } from '@angular/service-worker';
import { firstValueFrom } from 'rxjs';

import { ApiService } from './api.service';
import { ReadingProgressService } from './reading-progress.service';

@Injectable({ providedIn: 'root' })
export class PushNotificationsService {
  private readonly swPush = inject(SwPush);
  private readonly api = inject(ApiService);
  private readonly progress = inject(ReadingProgressService);

  readonly isSupported = this.swPush.isEnabled;
  readonly busy = signal(false);
  readonly statusMessage = signal<string | null>(null);
  readonly errorMessage = signal<string | null>(null);

  async enableOrUpdate(
    morningHour: number | null,
    eveningHour: number | null,
    angelusHour: number | null,
  ): Promise<void> {
    this.errorMessage.set(null);
    this.statusMessage.set(null);

    if (!this.isSupported) {
      this.errorMessage.set(
        'Powiadomienia Web Push działają w wersji produkcyjnej PWA (po zainstalowaniu przez HTTPS).',
      );
      return;
    }

    this.busy.set(true);
    try {
      let subscription = await firstValueFrom(this.swPush.subscription);
      if (!subscription) {
        const { public_key } = await firstValueFrom(this.api.getVapidPublicKey());
        subscription = await this.swPush.requestSubscription({
          serverPublicKey: public_key,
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

      this.progress.setPushState(true, morningHour, eveningHour, angelusHour);
      this.statusMessage.set('Przypomnienia zostały zapisane.');
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : 'Nie udało się włączyć powiadomień. Sprawdź uprawnienia przeglądarki.';
      this.errorMessage.set(message);
    } finally {
      this.busy.set(false);
    }
  }

  async disable(): Promise<void> {
    this.errorMessage.set(null);
    this.statusMessage.set(null);
    this.busy.set(true);

    try {
      await firstValueFrom(this.api.deletePushSubscription(this.progress.deviceId)).catch(() => {
        // Subscription might already be absent on the server
      });
      if (this.isSupported) {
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
}
