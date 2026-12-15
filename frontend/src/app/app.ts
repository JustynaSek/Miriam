import { Component, inject, signal } from '@angular/core';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { SwUpdate } from '@angular/service-worker';

import { InstallPromptService } from './core/install-prompt.service';
import { PushNotificationsService } from './core/push-notifications.service';
import { ReadingProgressService } from './core/reading-progress.service';
import { WelcomeModalComponent } from './shared/welcome-modal/welcome-modal';

const ONBOARDING_DONE_KEY = 'miriam.onboardingDone.v1';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet, RouterLink, RouterLinkActive, WelcomeModalComponent],
  templateUrl: './app.html',
  styleUrl: './app.scss',
})
export class App {
  protected readonly progress = inject(ReadingProgressService);
  protected readonly install = inject(InstallPromptService);
  private readonly router = inject(Router);
  private readonly swUpdate = inject(SwUpdate);
  private readonly push = inject(PushNotificationsService);

  protected readonly updateAvailable = signal(false);
  protected readonly showWelcome = signal(this.shouldShowWelcomeOnStart());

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

  protected openWelcome(): void {
    this.showWelcome.set(true);
  }

  protected closeWelcome(): void {
    this.showWelcome.set(false);
    this.markOnboardingDone();
  }

  protected openRemindersFromWelcome(): void {
    this.closeWelcome();
    void this.router.navigate(['/postep'], { fragment: 'przypomnienia' });
  }

  protected reloadForUpdate(): void {
    window.location.reload();
  }

  private shouldShowWelcomeOnStart(): boolean {
    try {
      if (typeof localStorage === 'undefined') {
        return false;
      }
      return localStorage.getItem(ONBOARDING_DONE_KEY) !== '1';
    } catch {
      return false;
    }
  }

  private markOnboardingDone(): void {
    try {
      if (typeof localStorage !== 'undefined') {
        localStorage.setItem(ONBOARDING_DONE_KEY, '1');
      }
    } catch {
      // Ignore storage access errors in private mode
    }
  }
}
