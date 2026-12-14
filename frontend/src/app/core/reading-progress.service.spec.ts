import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { ReadingProgressService } from './reading-progress.service';

describe('ReadingProgressService', () => {
  let service: ReadingProgressService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    service = TestBed.inject(ReadingProgressService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
  });

  it('toggles read dates and persists them in localStorage', () => {
    expect(service.isRead('2026-12-10')).toBeFalse();

    service.toggleRead('2026-12-10');
    expect(service.isRead('2026-12-10')).toBeTrue();
    expect(service.totalReadCount()).toBe(1);
    expect(localStorage.getItem('miriam.readDates.v1')).toContain('2026-12-10');

    service.toggleRead('2026-12-10');
    expect(service.isRead('2026-12-10')).toBeFalse();
    expect(service.totalReadCount()).toBe(0);
  });

  it('syncs read status to backend when push reminders are enabled', () => {
    service.setPushState(true, 8, 20, 12);
    service.setRead('2026-12-10', true);

    const req = httpMock.expectOne(
      `/api/push/subscriptions/${encodeURIComponent(service.deviceId)}/read-status`,
    );
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ read_date: '2026-12-10', is_read: true, kind: 'reading' });
    req.flush({
      device_id: service.deviceId,
      morning_hour: 8,
      evening_hour: 20,
      angelus_hour: 12,
      timezone: 'Europe/Warsaw',
      last_read_date: '2026-12-10',
      last_angelus_date: null,
      is_active: true,
    });
  });

  it('tracks Angelus completion and syncs kind=angelus when push is enabled', () => {
    service.setPushState(true, 14, null, 12);
    service.toggleAngelus('2026-12-09');
    expect(service.isAngelusDone('2026-12-09')).toBeTrue();
    expect(service.totalAngelusCount()).toBe(1);

    const req = httpMock.expectOne(
      `/api/push/subscriptions/${encodeURIComponent(service.deviceId)}/read-status`,
    );
    expect(req.request.body).toEqual({ read_date: '2026-12-09', is_read: true, kind: 'angelus' });
    req.flush({
      device_id: service.deviceId,
      morning_hour: 14,
      evening_hour: null,
      angelus_hour: 12,
      timezone: 'Europe/Warsaw',
      last_read_date: null,
      last_angelus_date: '2026-12-09',
      is_active: true,
    });
  });

  it('adjusts font scale within bounds and toggles theme', () => {
    expect(service.fontSize()).toBe('md');
    service.increaseFontSize();
    expect(service.fontSize()).toBe('lg');
    service.increaseFontSize();
    expect(service.fontSize()).toBe('xl');
    expect(service.canIncreaseFont()).toBeFalse();

    const initialTheme = service.theme();
    service.toggleTheme();
    expect(service.theme()).not.toBe(initialTheme);
  });

  it('stores and clears private local reflection notes by date', () => {
    expect(service.hasNote('2026-12-10')).toBeFalse();
    expect(service.getNote('2026-12-10')).toBe('');

    service.setNote('2026-12-10', 'Moja refleksja z czwartku.');
    expect(service.hasNote('2026-12-10')).toBeTrue();
    expect(service.getNote('2026-12-10')).toBe('Moja refleksja z czwartku.');
    expect(localStorage.getItem('miriam.notes.v1')).toContain('Moja refleksja');

    service.setNote('2026-12-10', '   ');
    expect(service.hasNote('2026-12-10')).toBeFalse();
    expect(service.getNote('2026-12-10')).toBe('');
  });

  it('tracks active snooze until HH:01 and clears it on read or push disable', () => {
    service.setPushState(true, 9, 20, 12);
    service.setSnooze('2026-12-11', 12);

    // Active before 12:01 (e.g. 11:05 and 12:00)
    expect(service.getActiveSnoozeForDate('2026-12-11', new Date(2026, 11, 11, 11, 5))).toEqual({
      date: '2026-12-11',
      hour: 12,
    });
    expect(service.getActiveSnoozeForDate('2026-12-11', new Date(2026, 11, 11, 12, 0))).toEqual({
      date: '2026-12-11',
      hour: 12,
    });

    // Expires once 12:01 arrives so user can snooze again for 13:00
    expect(service.getActiveSnoozeForDate('2026-12-11', new Date(2026, 11, 11, 12, 1))).toBeNull();
    // Different date returns null
    expect(service.getActiveSnoozeForDate('2026-12-12', new Date(2026, 11, 12, 10, 0))).toBeNull();

    // Marking today as read clears stored snooze
    service.setRead('2026-12-11', true);
    const req = httpMock.expectOne(
      `/api/push/subscriptions/${encodeURIComponent(service.deviceId)}/read-status`,
    );
    req.flush({
      device_id: service.deviceId,
      morning_hour: 9,
      evening_hour: 20,
      angelus_hour: 12,
      timezone: 'Europe/Warsaw',
      last_read_date: '2026-12-11',
      last_angelus_date: null,
      is_active: true,
    });
    expect(service.activeSnooze()).toBeNull();
    expect(localStorage.getItem('miriam.snooze.v1')).toBeNull();

    // Disabling push also clears snooze
    service.setSnooze('2026-12-11', 14);
    service.setAngelusSnooze('2026-12-11', 13);
    expect(service.activeSnooze()).not.toBeNull();
    expect(service.activeAngelusSnooze()).not.toBeNull();
    service.setPushState(false, 9, 20, 12);
    expect(service.activeSnooze()).toBeNull();
    expect(service.activeAngelusSnooze()).toBeNull();
  });

  it('tracks Angelus snooze independently and clears it when Angelus is marked done', () => {
    service.setPushState(true, 9, 20, 12);
    service.setSnooze('2026-12-14', 10);
    service.setAngelusSnooze('2026-12-14', 13);

    expect(
      service.getActiveAngelusSnoozeForDate('2026-12-14', new Date(2026, 11, 14, 12, 15)),
    ).toEqual({ date: '2026-12-14', hour: 13 });
    expect(
      service.getActiveAngelusSnoozeForDate('2026-12-14', new Date(2026, 11, 14, 13, 1)),
    ).toBeNull();

    // Marking Angelus done clears Angelus snooze without touching reading snooze
    service.setAngelus('2026-12-14', true);
    const req = httpMock.expectOne(
      `/api/push/subscriptions/${encodeURIComponent(service.deviceId)}/read-status`,
    );
    req.flush({
      device_id: service.deviceId,
      morning_hour: 9,
      evening_hour: 20,
      angelus_hour: 12,
      timezone: 'Europe/Warsaw',
      last_read_date: null,
      last_angelus_date: '2026-12-14',
      is_active: true,
    });
    expect(service.activeAngelusSnooze()).toBeNull();
    expect(service.activeSnooze()).toEqual({ date: '2026-12-14', hour: 10 });
  });
});
