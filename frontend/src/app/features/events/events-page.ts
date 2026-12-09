import { Component, computed, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { catchError, forkJoin, of } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { Bulletin, CalendarEvent } from '../../core/models';
import { SafeMarkdownPipe } from '../../core/safe-markdown.pipe';

@Component({
  selector: 'app-events-page',
  standalone: true,
  imports: [SafeMarkdownPipe],
  templateUrl: './events-page.html',
  styleUrl: './events-page.scss',
})
export class EventsPageComponent implements OnInit {
  private readonly api = inject(ApiService);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly loading = signal(true);
  protected readonly events = signal<CalendarEvent[]>([]);
  protected readonly bulletin = signal<Bulletin | null>(null);

  protected readonly closestEvent = computed(() => {
    const list = this.events();
    return list.find((ev) => ev.is_closest) ?? list[0] ?? null;
  });

  protected readonly remainingEvents = computed(() => {
    const closest = this.closestEvent();
    return this.events().filter((ev) => ev !== closest);
  });

  ngOnInit(): void {
    this.load();
  }

  protected load(): void {
    this.loading.set(true);
    forkJoin({
      events: this.api.getCalendar().pipe(catchError(() => of([] as CalendarEvent[]))),
      bulletin: this.api.getCurrentBulletin().pipe(catchError(() => of(null))),
    })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(({ events, bulletin }) => {
        this.events.set(events);
        this.bulletin.set(bulletin);
        this.loading.set(false);
      });
  }
}
