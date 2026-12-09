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
    expect(navLabels).toEqual(['Dzisiaj', 'Anioł Pański', 'Ogłoszenia', 'Kontakt', 'Postęp']);
  });
});
