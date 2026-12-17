import { Component, computed, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { catchError, debounceTime, from, of, Subject, switchMap } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { formatPolishDate, MonthlyPrayer, todayLocalIsoDate } from '../../core/models';
import { PushNotificationsService } from '../../core/push-notifications.service';
import { ReadingProgressService } from '../../core/reading-progress.service';
import { SafeMarkdownPipe } from '../../core/safe-markdown.pipe';

const FALLBACK_MONTHLY_PRAYER: MonthlyPrayer = {
  month_key: '2026-12',
  month_label: 'Grudzień 2026',
  title: 'Modlitwa do Maryi Niepokalanie Poczętej',
  intention: null,
  body_markdown:
    'Maryjo Niepokalanie Poczęta, razem z Tobą uwielbiam miłosiernego Boga, ' +
    'który od pierwszej chwili Twojego istnienia zachował Cię od grzechu pierworodnego ' +
    'i obdarzył pełnią łaski.\n\n' +
    'Niech Święty Początek Twojego życia będzie dla mnie znakiem darmowej miłości Boga ' +
    'i zwycięstwa dobra nad złem.\n\n' +
    'Maryjo, Jutrzenko zbawienia, wspieraj mnie w dążeniu do świętości. ' +
    'Pomagaj mi otwierać się na działanie Ducha Świętego. ' +
    'Ucz mnie bezgranicznego zaufania w moc Chrystusowego Odkupienia.\n\n' +
    'Niech każdego dnia pociąga mnie przykład Twojego pięknego życia, ' +
    'abym coraz bardziej stawał się święty i nieskalany przed Obliczem Pana. Amen.',
  closing_invocation:
    'Niepokalane Poczęcie Maryi Dziewicy,\nniech nam będzie zbawieniem i obroną!',
};

@Component({
  selector: 'app-monthly-prayer-page',
  standalone: true,
  imports: [FormsModule, SafeMarkdownPipe],
  templateUrl: './monthly-prayer-page.html',
  styleUrl: './monthly-prayer-page.scss',
})
export class MonthlyPrayerPageComponent implements OnInit {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly progress = inject(ReadingProgressService);
  protected readonly push = inject(PushNotificationsService);

  protected readonly now = signal<Date>(new Date());
  protected readonly todayIso = computed(() => todayLocalIsoDate(this.now()));
  protected readonly todayLabel = computed(() => formatPolishDate(this.todayIso()));
  protected readonly prayer = signal<MonthlyPrayer>(FALLBACK_MONTHLY_PRAYER);
  protected readonly snoozeBusy = signal(false);
  protected readonly snoozeError = signal<string | null>(null);
  protected readonly reminderSaved = signal<string | null>(null);

  protected readonly allHours = Array.from({ length: 24 }, (_, hour) => hour);
  protected selectedHour: number | null = this.progress.monthlyPrayerHour();

  private readonly autosave$ = new Subject<number | null>();

  protected readonly isDoneToday = computed(() =>
    this.progress.isMonthlyPrayerDone(this.todayIso()),
  );

  protected readonly activeSnooze = computed(() =>
    this.progress.getActiveMonthlyPrayerSnoozeForDate(this.todayIso(), this.now()),
  );

  protected readonly activeSnoozeLabel = computed(() => {
    const snooze = this.activeSnooze();
    return snooze ? `${String(snooze.hour).padStart(2, '0')}:00` : null;
  });

  protected readonly isPastLateCutoff = computed(() => this.now().getHours() >= 23);

  protected readonly canSnoozeToday = computed(
    () =>
      this.progress.pushEnabled() &&
      this.progress.monthlyPrayerHour() !== null &&
      !this.isDoneToday() &&
      (this.activeSnooze() !== null || !this.isPastLateCutoff()),
  );

  ngOnInit(): void {
    this.push.prefetchVapidKey();

    this.api
      .getMonthlyPrayer()
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        catchError(() => of(FALLBACK_MONTHLY_PRAYER)),
      )
      .subscribe((data) => this.prayer.set(data));

    this.autosave$
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        debounceTime(350),
        switchMap((hour) => from(this.push.setMonthlyPrayerReminder(hour))),
      )
      .subscribe((ok) => {
        if (ok) {
          this.reminderSaved.set(
            this.selectedHour === null
              ? 'Przypomnienie wyłączone.'
              : `Przypomnienie ustawione na ${this.formatHour(this.selectedHour)}.`,
          );
        }
      });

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

  protected formatHour(hour: number): string {
    return `${hour.toString().padStart(2, '0')}:00`;
  }

  protected toggleToday(): void {
    this.now.set(new Date());
    this.progress.toggleMonthlyPrayer(this.todayIso());
  }

  protected onHourChange(): void {
    this.reminderSaved.set(null);
    if (this.progress.pushEnabled()) {
      this.autosave$.next(this.selectedHour);
    }
  }

  protected async enableMonthlyReminder(): Promise<void> {
    if (this.selectedHour === null) {
      return;
    }
    this.reminderSaved.set(null);
    const ok = await this.push.setMonthlyPrayerReminder(this.selectedHour);
    if (ok) {
      this.reminderSaved.set(
        `Przypomnienie włączone na ${this.formatHour(this.selectedHour)}.`,
      );
    }
  }

  protected snoozeOneHour(): void {
    this.now.set(new Date());
    if (this.snoozeBusy() || this.activeSnooze() !== null || this.isPastLateCutoff()) {
      return;
    }
    this.snoozeBusy.set(true);
    this.snoozeError.set(null);
    this.api
      .snoozeReadingReminder(this.progress.deviceId, 1, 'monthly_prayer')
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
          this.progress.setMonthlyPrayerSnooze(resp.snooze_date, resp.snooze_hour);
        }
      });
  }
}
