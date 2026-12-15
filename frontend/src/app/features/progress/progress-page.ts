import { Component, computed, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { catchError, debounceTime, from, of, Subject, switchMap } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { InstallPromptService } from '../../core/install-prompt.service';
import {
  Bulletin,
  DAY_LABELS_PL,
  DayOfWeek,
  formatPolishShortDate,
} from '../../core/models';
import { PushNotificationsService } from '../../core/push-notifications.service';
import { ReadingProgressService } from '../../core/reading-progress.service';

@Component({
  selector: 'app-progress-page',
  standalone: true,
  imports: [FormsModule, RouterLink],
  templateUrl: './progress-page.html',
  styleUrl: './progress-page.scss',
})
export class ProgressPageComponent implements OnInit {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly progress = inject(ReadingProgressService);
  protected readonly push = inject(PushNotificationsService);
  protected readonly install = inject(InstallPromptService);

  protected readonly loading = signal(true);
  protected readonly bulletin = signal<Bulletin | null>(null);

  protected readonly allHours = Array.from({ length: 24 }, (_, hour) => hour);

  protected selectedMorning: number | null = this.progress.morningHour();
  protected selectedEvening: number | null = this.progress.eveningHour();
  protected selectedAngelus: number | null = this.progress.angelusHour();

  private readonly autosave$ = new Subject<{
    morning: number | null;
    evening: number | null;
    angelus: number | null;
  }>();

  protected hasDuplicateHours(): boolean {
    return (
      this.selectedMorning !== null &&
      this.selectedEvening !== null &&
      this.selectedMorning === this.selectedEvening
    );
  }

  protected hasAnyReminderSelected(): boolean {
    return (
      this.selectedMorning !== null ||
      this.selectedEvening !== null ||
      this.selectedAngelus !== null
    );
  }

  protected readonly weeklyReadCount = computed(() => {
    const readings = this.bulletin()?.readings ?? [];
    const readSet = this.progress.readDatesSet();
    return readings.filter((r) => readSet.has(r.reading_date)).length;
  });

  protected readonly weeklyPercent = computed(() => {
    const total = this.bulletin()?.readings.length ?? 0;
    if (total === 0) {
      return 0;
    }
    return Math.round((this.weeklyReadCount() / total) * 100);
  });

  ngOnInit(): void {
    this.push.prefetchVapidKey();

    this.route.fragment
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe((fragment) => {
        if (fragment === 'przypomnienia' && typeof document !== 'undefined') {
          setTimeout(() => {
            document
              .getElementById('przypomnienia')
              ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
          }, 120);
        }
      });

    this.autosave$
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        debounceTime(350),
        switchMap(({ morning, evening, angelus }) =>
          from(this.push.updateHours(morning, evening, angelus)),
        ),
      )
      .subscribe();

    this.api
      .getCurrentBulletin()
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        catchError(() => of(null)),
      )
      .subscribe((data) => {
        this.bulletin.set(data);
        this.loading.set(false);
      });
  }

  protected dayLabel(day: DayOfWeek): string {
    return DAY_LABELS_PL[day];
  }

  protected shortDate(iso: string): string {
    return formatPolishShortDate(iso);
  }

  protected formatHour(hour: number): string {
    return `${hour.toString().padStart(2, '0')}:00`;
  }

  protected onHoursChange(): void {
    if (!this.progress.pushEnabled()) {
      return;
    }
    if (this.hasDuplicateHours() || !this.hasAnyReminderSelected()) {
      this.push.clearFeedback();
      return;
    }
    this.autosave$.next({
      morning: this.selectedMorning,
      evening: this.selectedEvening,
      angelus: this.selectedAngelus,
    });
  }

  protected async enablePush(): Promise<void> {
    await this.push.enableOrUpdate(
      this.selectedMorning,
      this.selectedEvening,
      this.selectedAngelus,
    );
  }

  protected async retryAutosave(): Promise<void> {
    if (this.hasDuplicateHours() || !this.hasAnyReminderSelected()) {
      return;
    }
    await this.push.updateHours(
      this.selectedMorning,
      this.selectedEvening,
      this.selectedAngelus,
    );
  }

  protected async disablePush(): Promise<void> {
    await this.push.disable();
  }
}
