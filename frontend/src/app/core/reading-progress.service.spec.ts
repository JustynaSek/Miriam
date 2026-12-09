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
    service.setPushState(true, 8, 20);
    service.setRead('2026-12-10', true);

    const req = httpMock.expectOne(
      `/api/push/subscriptions/${encodeURIComponent(service.deviceId)}/read-status`,
    );
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ read_date: '2026-12-10', is_read: true });
    req.flush({
      device_id: service.deviceId,
      morning_hour: 8,
      evening_hour: 20,
      timezone: 'Europe/Warsaw',
      last_read_date: '2026-12-10',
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
});
