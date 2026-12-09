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
    path: 'spotkania',
    loadComponent: () =>
      import('./features/events/events-page').then((m) => m.EventsPageComponent),
    title: 'Spotkania i ogłoszenia · Biuletyn Miriam',
  },
  {
    path: 'postep',
    loadComponent: () =>
      import('./features/progress/progress-page').then((m) => m.ProgressPageComponent),
    title: 'Postęp i ustawienia · Biuletyn Miriam',
  },
  {
    path: '**',
    redirectTo: '',
  },
];
