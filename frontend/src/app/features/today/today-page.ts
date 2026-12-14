import { Component, computed, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { catchError, of, switchMap } from 'rxjs';

import { ApiService } from '../../core/api.service';
import {
  DAY_LABELS_PL,
  formatPolishDate,
  formatPolishShortDate,
  todayLocalIsoDate,
  TodayPayload,
} from '../../core/models';
import { ReadingProgressService } from '../../core/reading-progress.service';
import { SafeMarkdownPipe } from '../../core/safe-markdown.pipe';

@Component({
  selector: 'app-today-page',
  standalone: true,
  imports: [FormsModule, RouterLink, SafeMarkdownPipe],
  templateUrl: './today-page.html',
  styleUrl: './today-page.scss',
})
export class TodayPageComponent implements OnInit {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly progress = inject(ReadingProgressService);

  protected readonly loading = signal(true);
  protected readonly error = signal<string | null>(null);
  protected readonly payload = signal<TodayPayload | null>(null);
  protected readonly requestedQueryDate = signal<string | null>(null);
  protected readonly snoozeBusy = signal(false);
  protected readonly snoozeError = signal<string | null>(null);
  protected readonly now = signal<Date>(new Date());

  protected readonly todayIso = computed(() => todayLocalIsoDate(this.now()));

  protected readonly dayLabel = computed(() => {
    const reading = this.payload()?.reading;
    if (!reading) {
      return '';
    }
    return DAY_LABELS_PL[reading.day_of_week];
  });

  protected readonly formattedRequestedDate = computed(() => {
    const current = this.payload();
    return current ? formatPolishDate(current.requested_date) : '';
  });

  protected readonly isCurrentReadingDone = computed(() => {
    const reading = this.payload()?.reading;
    return reading ? this.progress.isRead(reading.reading_date) : false;
  });

  protected readonly activeSnooze = computed(() =>
    this.progress.getActiveSnoozeForDate(this.todayIso(), this.now()),
  );

  protected readonly activeSnoozeLabel = computed(() => {
    const snooze = this.activeSnooze();
    return snooze ? `${String(snooze.hour).padStart(2, '0')}:00` : null;
  });

  protected readonly isPastLateCutoff = computed(() => this.now().getHours() >= 23);

  protected readonly canSnoozeCurrent = computed(() => {
    const reading = this.payload()?.reading;
    return Boolean(
      reading &&
        reading.reading_date === this.todayIso() &&
        this.progress.pushEnabled() &&
        !this.isCurrentReadingDone() &&
        (this.activeSnooze() !== null || !this.isPastLateCutoff()),
    );
  });

  protected readonly currentNote = computed(() => {
    const reading = this.payload()?.reading;
    return reading ? this.progress.getNote(reading.reading_date) : '';
  });

  protected readonly hasCurrentNote = computed(() => this.currentNote().trim().length > 0);

  ngOnInit(): void {
    const tickClock = () => {
      this.now.set(new Date());
      // If the PWA stayed open in phone memory overnight, reload today's reading automatically
      // so the user doesn't see yesterday's entry (and the snooze button stays visible for today).
      const currentPayload = this.payload();
      if (
        !this.loading() &&
        !this.requestedQueryDate() &&
        currentPayload &&
        currentPayload.requested_date !== this.todayIso()
      ) {
        this.retry();
      }
    };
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
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        switchMap((params) => {
          tickClock();
          const dateParam = params.get('date');
          const snoozeParam = params.get('snooze');
          if (snoozeParam === '1') {
            if (
              this.progress.pushEnabled() &&
              !this.progress.isRead(this.todayIso()) &&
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
          this.requestedQueryDate.set(dateParam);
          this.loading.set(true);
          this.error.set(null);
          return this.api.getToday(dateParam ?? undefined).pipe(
            catchError(() => {
              this.error.set(
                'Nie udało się pobrać dzisiejszego wpisu. Sprawdź połączenie z internetem.',
              );
              return of(null);
            }),
          );
        }),
      )
      .subscribe((data) => {
        this.payload.set(data);
        this.loading.set(false);
      });
  }

  protected retry(): void {
    const dateParam = this.requestedQueryDate();
    this.loading.set(true);
    this.error.set(null);
    this.api
      .getToday(dateParam ?? undefined)
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        catchError(() => {
          this.error.set('Nadal nie można pobrać danych z serwera.');
          return of(null);
        }),
      )
      .subscribe((data) => {
        this.payload.set(data);
        this.loading.set(false);
      });
  }

  protected navigateToDate(targetDate: string | null): void {
    if (!targetDate) {
      return;
    }
    void this.router.navigate(['/'], { queryParams: { date: targetDate } });
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  protected backToToday(): void {
    void this.router.navigate(['/']);
  }

  protected toggleCurrentReading(): void {
    const reading = this.payload()?.reading;
    if (!reading) {
      return;
    }
    this.progress.toggleRead(reading.reading_date);
  }

  protected updateCurrentNote(text: string): void {
    const reading = this.payload()?.reading;
    if (!reading) {
      return;
    }
    this.progress.setNote(reading.reading_date, text);
  }

  protected snoozeOneHour(): void {
    this.now.set(new Date());
    if (this.snoozeBusy() || this.activeSnooze() !== null || this.isPastLateCutoff()) {
      return;
    }
    this.snoozeBusy.set(true);
    this.snoozeError.set(null);
    this.api
      .snoozeReadingReminder(this.progress.deviceId, 1)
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
          this.progress.setSnooze(resp.snooze_date, resp.snooze_hour);
        }
      });
  }

  protected shortDate(isoDate: string): string {
    return formatPolishShortDate(isoDate);
  }
}
