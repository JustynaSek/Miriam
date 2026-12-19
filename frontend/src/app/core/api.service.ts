import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { environment } from '../../environments/environment';
import {
  Bulletin,
  CalendarEvent,
  CommunityInfo,
  CustomPushReminder,
  MonthlyPrayer,
  NewsPost,
  PushSubscriptionInfo,
  PushSubscriptionPayload,
  ReadStatusKind,
  TodayPayload,
} from './models';

@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = environment.apiBaseUrl.replace(/\/$/, '');

  getToday(targetDate?: string): Observable<TodayPayload> {
    let params = new HttpParams();
    if (targetDate) {
      params = params.set('date', targetDate);
    }
    return this.http.get<TodayPayload>(`${this.baseUrl}/api/today`, { params });
  }

  getCurrentBulletin(): Observable<Bulletin> {
    return this.http.get<Bulletin>(`${this.baseUrl}/api/bulletins/current`);
  }

  getCalendar(fromDate?: string): Observable<CalendarEvent[]> {
    let params = new HttpParams();
    if (fromDate) {
      params = params.set('from_date', fromDate);
    }
    return this.http.get<CalendarEvent[]>(`${this.baseUrl}/api/calendar`, { params });
  }

  getNews(limit = 10): Observable<NewsPost[]> {
    const params = new HttpParams().set('limit', String(limit));
    return this.http.get<NewsPost[]>(`${this.baseUrl}/api/news`, { params });
  }

  getContact(): Observable<CommunityInfo> {
    return this.http.get<CommunityInfo>(`${this.baseUrl}/api/contact`);
  }

  getMonthlyPrayer(): Observable<MonthlyPrayer> {
    return this.http.get<MonthlyPrayer>(`${this.baseUrl}/api/monthly-prayer`);
  }

  getVapidPublicKey(): Observable<{ public_key: string }> {
    return this.http.get<{ public_key: string }>(`${this.baseUrl}/api/push/vapid-public-key`);
  }

  getPushSubscription(deviceId: string): Observable<PushSubscriptionInfo> {
    return this.http.get<PushSubscriptionInfo>(
      `${this.baseUrl}/api/push/subscriptions/${encodeURIComponent(deviceId)}`,
    );
  }

  upsertPushSubscription(
    deviceId: string,
    payload: PushSubscriptionPayload,
  ): Observable<PushSubscriptionInfo> {
    return this.http.put<PushSubscriptionInfo>(
      `${this.baseUrl}/api/push/subscriptions/${encodeURIComponent(deviceId)}`,
      payload,
    );
  }

  deletePushSubscription(deviceId: string): Observable<void> {
    return this.http.delete<void>(
      `${this.baseUrl}/api/push/subscriptions/${encodeURIComponent(deviceId)}`,
    );
  }

  updateReadStatus(
    deviceId: string,
    readDate: string,
    isRead: boolean,
    kind: ReadStatusKind = 'reading',
  ): Observable<PushSubscriptionInfo> {
    return this.http.post<PushSubscriptionInfo>(
      `${this.baseUrl}/api/push/subscriptions/${encodeURIComponent(deviceId)}/read-status`,
      { read_date: readDate, is_read: isRead, kind },
    );
  }

  snoozeReadingReminder(
    deviceId: string,
    hours = 1,
    kind: ReadStatusKind = 'reading',
  ): Observable<{ snooze_date: string; snooze_hour: number; kind: ReadStatusKind }> {
    return this.http.post<{ snooze_date: string; snooze_hour: number; kind: ReadStatusKind }>(
      `${this.baseUrl}/api/push/subscriptions/${encodeURIComponent(deviceId)}/snooze`,
      { hours, kind },
    );
  }

  getCustomReminders(deviceId: string): Observable<CustomPushReminder[]> {
    return this.http.get<CustomPushReminder[]>(
      `${this.baseUrl}/api/push/subscriptions/${encodeURIComponent(deviceId)}/custom-reminders`,
    );
  }

  createCustomReminder(
    deviceId: string,
    label: string,
    hour: number,
  ): Observable<CustomPushReminder> {
    return this.http.post<CustomPushReminder>(
      `${this.baseUrl}/api/push/subscriptions/${encodeURIComponent(deviceId)}/custom-reminders`,
      { label, hour },
    );
  }

  updateCustomReminder(
    deviceId: string,
    reminderId: number,
    patch: { label?: string; hour?: number },
  ): Observable<CustomPushReminder> {
    return this.http.patch<CustomPushReminder>(
      `${this.baseUrl}/api/push/subscriptions/${encodeURIComponent(deviceId)}/custom-reminders/${reminderId}`,
      patch,
    );
  }

  deleteCustomReminder(deviceId: string, reminderId: number): Observable<void> {
    return this.http.delete<void>(
      `${this.baseUrl}/api/push/subscriptions/${encodeURIComponent(deviceId)}/custom-reminders/${reminderId}`,
    );
  }
}
