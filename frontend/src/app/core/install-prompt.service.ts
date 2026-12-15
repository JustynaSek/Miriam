import { computed, Injectable, signal } from '@angular/core';

const DISMISSED_KEY = 'miriam.installDismissed.v1';

export type InstallBannerMode = 'native' | 'in_app_browser' | 'ios' | 'android_manual' | 'none';

export interface BeforeInstallPromptEvent extends Event {
  prompt(): Promise<void>;
  readonly userChoice: Promise<{ outcome: 'accepted' | 'dismissed'; platform: string }>;
}

export function detectInstallEnvironment(
  ua: string,
  maxTouchPoints: number,
): { isIos: boolean; isAndroid: boolean; isInAppBrowser: boolean } {
  const isIos = /iPad|iPhone|iPod/i.test(ua) || (/Macintosh/i.test(ua) && maxTouchPoints > 1);
  const isAndroid = /Android/i.test(ua);
  const isInAppBrowser =
    /FBAN|FBAV|Instagram|WhatsApp|Line\/|MicroMessenger|LinkedInApp|; wv\)/i.test(ua);
  return { isIos, isAndroid, isInAppBrowser };
}

function detectStandalone(): boolean {
  if (typeof window === 'undefined') {
    return false;
  }
  const nav = navigator as Navigator & { standalone?: boolean };
  return (
    nav.standalone === true ||
    window.matchMedia?.('(display-mode: standalone)').matches === true
  );
}

@Injectable({ providedIn: 'root' })
export class InstallPromptService {
  private readonly env =
    typeof navigator !== 'undefined'
      ? detectInstallEnvironment(navigator.userAgent || '', navigator.maxTouchPoints || 0)
      : { isIos: false, isAndroid: false, isInAppBrowser: false };

  private readonly standalone = signal<boolean>(detectStandalone());
  private readonly dismissed = signal<boolean>(this.loadDismissed());
  private readonly deferredPrompt = signal<BeforeInstallPromptEvent | null>(null);
  readonly installing = signal(false);

  readonly bannerMode = computed<InstallBannerMode>(() => {
    if (this.standalone() || this.dismissed()) {
      return 'none';
    }
    if (this.deferredPrompt() !== null) {
      return 'native';
    }
    if (this.env.isInAppBrowser) {
      return 'in_app_browser';
    }
    if (this.env.isIos) {
      return 'ios';
    }
    if (this.env.isAndroid) {
      return 'android_manual';
    }
    return 'none';
  });

  constructor() {
    if (typeof window === 'undefined') {
      return;
    }

    window.addEventListener('beforeinstallprompt', (event) => {
      event.preventDefault();
      this.deferredPrompt.set(event as BeforeInstallPromptEvent);
    });

    window.addEventListener('appinstalled', () => {
      this.deferredPrompt.set(null);
      this.standalone.set(true);
    });
  }

  async promptInstall(): Promise<boolean> {
    const promptEvent = this.deferredPrompt();
    if (!promptEvent || this.installing()) {
      return false;
    }
    this.installing.set(true);
    try {
      await promptEvent.prompt();
      const { outcome } = await promptEvent.userChoice;
      this.deferredPrompt.set(null);
      if (outcome === 'accepted') {
        this.standalone.set(true);
        return true;
      }
      return false;
    } catch {
      return false;
    } finally {
      this.installing.set(false);
    }
  }

  dismiss(): void {
    this.dismissed.set(true);
    try {
      if (typeof localStorage !== 'undefined') {
        localStorage.setItem(DISMISSED_KEY, '1');
      }
    } catch {
      // Ignore private-mode storage errors
    }
  }

  private loadDismissed(): boolean {
    try {
      return typeof localStorage !== 'undefined' && localStorage.getItem(DISMISSED_KEY) === '1';
    } catch {
      return false;
    }
  }
}
