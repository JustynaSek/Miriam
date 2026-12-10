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

  protected readonly currentNote = computed(() => {
    const reading = this.payload()?.reading;
    return reading ? this.progress.getNote(reading.reading_date) : '';
  });

  protected readonly hasCurrentNote = computed(() => this.currentNote().trim().length > 0);

  ngOnInit(): void {
    this.route.queryParamMap
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        switchMap((params) => {
          const dateParam = params.get('date');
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

  protected shortDate(isoDate: string): string {
    return formatPolishShortDate(isoDate);
  }
}
