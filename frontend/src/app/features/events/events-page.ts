import { Component, computed, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { catchError, forkJoin, of } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { downloadEventIcs } from '../../core/ics';
import {
  Bulletin,
  CalendarEvent,
  formatPolishDateTime,
  NewsPost,
} from '../../core/models';
import { SafeMarkdownPipe } from '../../core/safe-markdown.pipe';

type EventsTab = 'announcements' | 'calendar';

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

  protected readonly activeTab = signal<EventsTab>('announcements');
  protected readonly loading = signal(true);
  protected readonly events = signal<CalendarEvent[]>([]);
  protected readonly bulletin = signal<Bulletin | null>(null);
  protected readonly newsPosts = signal<NewsPost[]>([]);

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

  protected setTab(tab: EventsTab): void {
    this.activeTab.set(tab);
  }

  protected formatPostDate(iso: string): string {
    return formatPolishDateTime(iso);
  }

  protected addToCalendar(event: CalendarEvent): void {
    downloadEventIcs(event);
  }

  protected load(): void {
    this.loading.set(true);
    forkJoin({
      events: this.api.getCalendar().pipe(catchError(() => of([] as CalendarEvent[]))),
      bulletin: this.api.getCurrentBulletin().pipe(catchError(() => of(null))),
      news: this.api.getNews(10).pipe(catchError(() => of([] as NewsPost[]))),
    })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(({ events, bulletin, news }) => {
        this.events.set(events);
        this.bulletin.set(bulletin);
        this.newsPosts.set(news);
        this.loading.set(false);
      });
  }
}
