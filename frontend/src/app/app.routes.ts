import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    loadComponent: () =>
      import('./features/today/today-page').then((m) => m.TodayPageComponent),
    title: 'Dzisiaj · Biuletyn Miriam',
  },
  {
    path: 'aniol-panski',
    loadComponent: () =>
      import('./features/angelus/angelus-page').then((m) => m.AngelusPageComponent),
    title: 'Anioł Pański · Biuletyn Miriam',
  },
  {
    path: 'ogloszenia',
    loadComponent: () =>
      import('./features/events/events-page').then((m) => m.EventsPageComponent),
    title: 'Ogłoszenia i spotkania · Biuletyn Miriam',
  },
  {
    path: 'spotkania',
    redirectTo: 'ogloszenia',
    pathMatch: 'full',
  },
  {
    path: 'kontakt',
    loadComponent: () =>
      import('./features/contact/contact-page').then((m) => m.ContactPageComponent),
    title: 'Kontakt i Pogotowie · Biuletyn Miriam',
  },
  {
    path: 'diakonia-modlitewna',
    loadComponent: () =>
      import('./features/monthly-prayer/monthly-prayer-page').then(
        (m) => m.MonthlyPrayerPageComponent,
      ),
    title: 'Diakonia modlitewna · Biuletyn Miriam',
  },
  {
    path: 'powiadomienia',
    loadComponent: () =>
      import('./features/progress/progress-page').then((m) => m.ProgressPageComponent),
    title: 'Powiadomienia i postęp · Biuletyn Miriam',
  },
  {
    path: 'postep',
    redirectTo: 'powiadomienia',
    pathMatch: 'full',
  },
  {
    path: '**',
    redirectTo: '',
  },
];
