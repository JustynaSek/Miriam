import { provideHttpClient } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { SwUpdate } from '@angular/service-worker';
import { EMPTY } from 'rxjs';

import { App } from './app';

describe('App', () => {
  beforeEach(async () => {
    localStorage.clear();
    await TestBed.configureTestingModule({
      imports: [App],
      providers: [
        provideRouter([]),
        provideHttpClient(),
        {
          provide: SwUpdate,
          useValue: { isEnabled: false, versionUpdates: EMPTY },
        },
      ],
    }).compileComponents();
  });

  it('should create the app shell with brand and 5 navigation tabs', () => {
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();

    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.querySelector('.brand__title')?.textContent).toContain('Biuletyn Miriam');

    const navLabels = Array.from(compiled.querySelectorAll('.bottom-nav__item span')).map((el) =>
      el.textContent?.trim(),
    );
    expect(navLabels).toEqual(['Dzisiaj', 'Anioł Pański', 'Ogłoszenia', 'Kontakt', 'Powiadomienia']);
  });

  it('shows the welcome guide once on first visit and lets the user reopen it via ?', () => {
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();

    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.querySelector('app-welcome-modal')).not.toBeNull();
    expect(compiled.textContent).toContain('Witaj w Biuletynie Miriam');
    expect(compiled.textContent).not.toContain('bez zakładania konta');

    const closeBtn = compiled.querySelector('.modal-close') as HTMLButtonElement;
    closeBtn.click();
    fixture.detectChanges();

    expect(compiled.querySelector('app-welcome-modal')).toBeNull();
    expect(localStorage.getItem('miriam.onboardingDone.v1')).toBe('1');

    const helpBtn = compiled.querySelector(
      'button[aria-label="Przewodnik po aplikacji"]',
    ) as HTMLButtonElement;
    helpBtn.click();
    fixture.detectChanges();

    expect(compiled.querySelector('app-welcome-modal')).not.toBeNull();

    // Clicking a guide link closes the modal cleanly
    const guideLinks = compiled.querySelectorAll('app-welcome-modal .guide-link');
    expect(guideLinks.length).toBe(4);
    (guideLinks[1] as HTMLButtonElement).click();
    fixture.detectChanges();
    expect(compiled.querySelector('app-welcome-modal')).toBeNull();

    // Discreet prayer ministry icon is present in topbar
    expect(
      compiled.querySelector('a[aria-label="Diakonia modlitewna — modlitwa miesiąca"]'),
    ).not.toBeNull();
  });
});
