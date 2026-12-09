import { Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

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
export class AngelusPageComponent {
  protected readonly progress = inject(ReadingProgressService);

  protected readonly todayIso = todayLocalIsoDate();
  protected readonly todayLabel = formatPolishDate(this.todayIso);
  protected readonly mode = signal<PrayerMode>('angelus');
  protected readonly showFullHailMary = signal(true);

  protected readonly isDoneToday = computed(() => this.progress.isAngelusDone(this.todayIso));

  protected setMode(nextMode: PrayerMode): void {
    this.mode.set(nextMode);
  }

  protected toggleToday(): void {
    this.progress.toggleAngelus(this.todayIso);
  }
}
