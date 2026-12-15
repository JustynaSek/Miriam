import { Component, inject, signal } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { SwUpdate } from '@angular/service-worker';

import { InstallPromptService } from './core/install-prompt.service';
import { PushNotificationsService } from './core/push-notifications.service';
import { ReadingProgressService } from './core/reading-progress.service';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet, RouterLink, RouterLinkActive],
  templateUrl: './app.html',
  styleUrl: './app.scss',
})
export class App {
  protected readonly progress = inject(ReadingProgressService);
  protected readonly install = inject(InstallPromptService);
  private readonly swUpdate = inject(SwUpdate);
  private readonly push = inject(PushNotificationsService);

  protected readonly updateAvailable = signal(false);

  constructor() {
    this.push.initAutoSync();

    if (this.swUpdate.isEnabled) {
      this.swUpdate.versionUpdates.subscribe((event) => {
        if (event.type === 'VERSION_READY') {
          this.updateAvailable.set(true);
        }
      });
    }
  }

  protected reloadForUpdate(): void {
    window.location.reload();
  }
}
