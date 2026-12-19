import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { signal } from '@angular/core';
import { fakeAsync, TestBed, tick } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { PushNotificationsService } from '../../core/push-notifications.service';
import { ReadingProgressService } from '../../core/reading-progress.service';
import { ProgressPageComponent } from './progress-page';

class MockPushNotificationsService {
  readonly isIos = false;
  readonly isStandalone = true;
  readonly requiresIosHomeScreenInstall = false;
  readonly isSupported = true;
  readonly busy = signal(false);
  readonly customBusy = signal(false);
  readonly saveState = signal<'idle' | 'saving' | 'saved' | 'error'>('idle');
  readonly statusMessage = signal<string | null>(null);
  readonly errorMessage = signal<string | null>(null);
  readonly customErrorMessage = signal<string | null>(null);

  prefetchVapidKey = jasmine.createSpy('prefetchVapidKey');
  loadCustomReminders = jasmine.createSpy('loadCustomReminders').and.resolveTo(undefined);
  clearFeedback = jasmine.createSpy('clearFeedback');
  enableOrUpdate = jasmine.createSpy('enableOrUpdate').and.resolveTo(undefined);
  updateHours = jasmine.createSpy('updateHours').and.resolveTo(true);
  addCustomReminder = jasmine
    .createSpy('addCustomReminder')
    .and.callFake(async (label: string, hour: number) => ({ id: 1, label, hour }));
  updateCustomReminderHour = jasmine.createSpy('updateCustomReminderHour').and.resolveTo(true);
  deleteCustomReminder = jasmine.createSpy('deleteCustomReminder').and.resolveTo(true);
  disable = jasmine.createSpy('disable').and.resolveTo(undefined);
}

describe('ProgressPageComponent', () => {
  let httpMock: HttpTestingController;
  let progress: ReadingProgressService;
  let pushMock: MockPushNotificationsService;

  beforeEach(() => {
    localStorage.clear();
    pushMock = new MockPushNotificationsService();

    TestBed.configureTestingModule({
      imports: [ProgressPageComponent],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideRouter([]),
        { provide: PushNotificationsService, useValue: pushMock },
      ],
    });

    httpMock = TestBed.inject(HttpTestingController);
    progress = TestBed.inject(ReadingProgressService);
  });

  afterEach(() => {
    httpMock.verify();
  });

  it('autosaves changed hours with debounce when push is enabled and hides Save button', fakeAsync(() => {
    progress.setPushState(true, 9, 20, 12);

    const fixture = TestBed.createComponent(ProgressPageComponent);
    fixture.detectChanges();
    httpMock.expectOne('/api/bulletins/current').flush(null);
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).not.toContain('Zapisz godziny');
    expect(text).toContain('Wyłącz powiadomienia');

    const comp = fixture.componentInstance as unknown as {
      selectedMorning: number | null;
      selectedEvening: number | null;
      onHoursChange: () => void;
    };

    // Rapid consecutive edits collapse into a single debounced updateHours call
    comp.selectedMorning = 10;
    comp.onHoursChange();
    tick(200);
    comp.selectedMorning = 11;
    comp.onHoursChange();
    tick(350);

    expect(pushMock.updateHours).toHaveBeenCalledTimes(1);
    expect(pushMock.updateHours).toHaveBeenCalledWith(11, 20, 12);

    // Duplicate hours must NOT trigger autosave
    pushMock.updateHours.calls.reset();
    comp.selectedEvening = 11;
    comp.onHoursChange();
    tick(400);

    expect(pushMock.updateHours).not.toHaveBeenCalled();
    expect(pushMock.clearFeedback).toHaveBeenCalled();
  }));

  it('does not autosave while push is disabled and shows Enable button', fakeAsync(() => {
    progress.setPushState(false, 8, 20, 12);

    const fixture = TestBed.createComponent(ProgressPageComponent);
    fixture.detectChanges();
    httpMock.expectOne('/api/bulletins/current').flush(null);
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('Włącz powiadomienia');

    const comp = fixture.componentInstance as unknown as {
      selectedMorning: number | null;
      onHoursChange: () => void;
    };
    comp.selectedMorning = 14;
    comp.onHoursChange();
    tick(400);

    expect(pushMock.updateHours).not.toHaveBeenCalled();
  }));

  it('allows adding a preset or custom daily prayer reminder', fakeAsync(() => {
    progress.setPushState(true, 8, 20, 12);

    const fixture = TestBed.createComponent(ProgressPageComponent);
    fixture.detectChanges();
    httpMock.expectOne('/api/bulletins/current').flush(null);
    fixture.detectChanges();

    const comp = fixture.componentInstance as unknown as {
      openAddCustomForm: () => void;
      selectPreset: (preset: string) => void;
      customHourInput: number;
      submitCustomReminder: () => Promise<void>;
    };

    comp.openAddCustomForm();
    comp.selectPreset('Litania Loretańska');
    comp.customHourInput = 15;
    void comp.submitCustomReminder();
    tick();

    expect(pushMock.addCustomReminder).toHaveBeenCalledWith('Litania Loretańska', 15);
  }));
});
