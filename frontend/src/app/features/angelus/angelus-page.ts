import { Component, computed, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { catchError, of } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { formatPolishDate, todayLocalIsoDate } from '../../core/models';
import { ReadingProgressService } from '../../core/reading-progress.service';

type PrayerMode = 'angelus' | 'regina';

@Component({
  selector: 'app-angelus-page',
  standalone: true,
  imports: [RouterLink],
  templateUrl: './angelus-page.html',
  styleUrl: './angelus-page.scss',
})
export class AngelusPageComponent implements OnInit {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly progress = inject(ReadingProgressService);

  protected readonly now = signal<Date>(new Date());
  protected readonly todayIso = computed(() => todayLocalIsoDate(this.now()));
  protected readonly todayLabel = computed(() => formatPolishDate(this.todayIso()));
  protected readonly mode = signal<PrayerMode>('angelus');
  protected readonly showFullHailMary = signal(true);
  protected readonly snoozeBusy = signal(false);
  protected readonly snoozeError = signal<string | null>(null);

  protected readonly isDoneToday = computed(() => this.progress.isAngelusDone(this.todayIso()));

  protected readonly activeSnooze = computed(() =>
    this.progress.getActiveAngelusSnoozeForDate(this.todayIso(), this.now()),
  );

  protected readonly activeSnoozeLabel = computed(() => {
    const snooze = this.activeSnooze();
    return snooze ? `${String(snooze.hour).padStart(2, '0')}:00` : null;
  });

  protected readonly isPastLateCutoff = computed(() => this.now().getHours() >= 23);

  protected readonly canSnoozeToday = computed(
    () =>
      this.progress.pushEnabled() &&
      !this.isDoneToday() &&
      (this.activeSnooze() !== null || !this.isPastLateCutoff()),
  );

  ngOnInit(): void {
    const tickClock = () => this.now.set(new Date());
    const intervalId = setInterval(tickClock, 30_000);
    const onVisibilityChange = () => {
      if (typeof document !== 'undefined' && document.visibilityState === 'visible') {
        tickClock();
      }
    };
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', onVisibilityChange);
    }
    this.destroyRef.onDestroy(() => {
      clearInterval(intervalId);
      if (typeof document !== 'undefined') {
        document.removeEventListener('visibilitychange', onVisibilityChange);
      }
    });

    this.route.queryParamMap
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe((params) => {
        tickClock();
        if (params.get('snooze') === '1') {
          if (
            this.progress.pushEnabled() &&
            !this.isDoneToday() &&
            !this.activeSnooze() &&
            !this.isPastLateCutoff()
          ) {
            this.snoozeOneHour();
          }
          void this.router.navigate([], {
            queryParams: { snooze: null },
            queryParamsHandling: 'merge',
            replaceUrl: true,
          });
        }
      });
  }

  protected setMode(nextMode: PrayerMode): void {
    this.mode.set(nextMode);
  }

  protected toggleToday(): void {
    this.now.set(new Date());
    this.progress.toggleAngelus(this.todayIso());
  }

  protected snoozeOneHour(): void {
    this.now.set(new Date());
    if (this.snoozeBusy() || this.activeSnooze() !== null || this.isPastLateCutoff()) {
      return;
    }
    this.snoozeBusy.set(true);
    this.snoozeError.set(null);
    this.api
      .snoozeReadingReminder(this.progress.deviceId, 1, 'angelus')
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        catchError((err: { error?: { detail?: string } }) => {
          const detail = typeof err?.error?.detail === 'string' ? err.error.detail : null;
          this.snoozeError.set(
            detail || 'Nie udało się przesunąć przypomnienia. Spróbuj ponownie.',
          );
          return of(null);
        }),
      )
      .subscribe((resp) => {
        this.snoozeBusy.set(false);
        if (resp) {
          this.now.set(new Date());
          this.progress.setAngelusSnooze(resp.snooze_date, resp.snooze_hour);
        }
      });
  }
}
