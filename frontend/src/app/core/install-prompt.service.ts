import { computed, Injectable, signal } from '@angular/core';

const DISMISSED_KEY = 'miriam.installDismissed.v1';
const INSTALLED_KEY = 'miriam.installed.v1';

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
  private readonly everInstalled = signal<boolean>(
    this.standalone() || this.loadFlag(INSTALLED_KEY),
  );
  private readonly dismissed = signal<boolean>(this.loadFlag(DISMISSED_KEY));
  private readonly deferredPrompt = signal<BeforeInstallPromptEvent | null>(null);
  readonly installing = signal(false);

  /**
   * Mode for the dismissible top banner. Hidden if running in standalone mode,
   * previously launched from a home-screen icon, or dismissed by the user.
   */
  readonly bannerMode = computed<InstallBannerMode>(() => {
    if (this.standalone() || this.dismissed()) {
      return 'none';
    }
    if (this.deferredPrompt() !== null) {
      return 'native';
    }
    if (this.everInstalled()) {
      return 'none';
    }
    return this.manualMode();
  });

  /**
   * Mode for the permanent fallback install card in the Progress tab (ignores dismissal,
   * hidden only when currently running as an installed standalone app).
   */
  readonly helpMode = computed<InstallBannerMode>(() => {
    if (this.standalone()) {
      return 'none';
    }
    if (this.deferredPrompt() !== null) {
      return 'native';
    }
    return this.manualMode();
  });

  constructor() {
    if (this.standalone()) {
      this.saveFlag(INSTALLED_KEY);
    }
    if (typeof window === 'undefined') {
      return;
    }

    window.addEventListener('beforeinstallprompt', (event) => {
      event.preventDefault();
      // Browser confirmed the app is currently installable (e.g. after uninstall)
      this.everInstalled.set(false);
      this.removeFlag(INSTALLED_KEY);
      this.deferredPrompt.set(event as BeforeInstallPromptEvent);
    });

    window.addEventListener('appinstalled', () => {
      this.deferredPrompt.set(null);
      this.standalone.set(true);
      this.everInstalled.set(true);
      this.saveFlag(INSTALLED_KEY);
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
        this.everInstalled.set(true);
        this.saveFlag(INSTALLED_KEY);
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
    this.saveFlag(DISMISSED_KEY);
  }

  private manualMode(): InstallBannerMode {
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
  }

  private loadFlag(key: string): boolean {
    try {
      return typeof localStorage !== 'undefined' && localStorage.getItem(key) === '1';
    } catch {
      return false;
    }
  }

  private saveFlag(key: string): void {
    try {
      if (typeof localStorage !== 'undefined') {
        localStorage.setItem(key, '1');
      }
    } catch {
      // Ignore private-mode storage errors
    }
  }

  private removeFlag(key: string): void {
    try {
      if (typeof localStorage !== 'undefined') {
        localStorage.removeItem(key);
      }
    } catch {
      // Ignore storage access errors
    }
  }
}
