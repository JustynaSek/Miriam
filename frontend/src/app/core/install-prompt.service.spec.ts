import { TestBed } from '@angular/core/testing';

import {
  BeforeInstallPromptEvent,
  detectInstallEnvironment,
  InstallPromptService,
} from './install-prompt.service';

describe('InstallPromptService', () => {
  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({});
  });

  it('detects Messenger/Instagram WebView, iOS, and Android user agents', () => {
    expect(
      detectInstallEnvironment('Mozilla/5.0 (Linux; Android 14; Pixel 8) FBAV/450.0', 5),
    ).toEqual({ isIos: false, isAndroid: true, isInAppBrowser: true });

    expect(
      detectInstallEnvironment('Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X)', 5),
    ).toEqual({ isIos: true, isAndroid: false, isInAppBrowser: false });

    expect(
      detectInstallEnvironment('Mozilla/5.0 (Linux; Android 14; SM-S918B) Chrome/130.0', 5),
    ).toEqual({ isIos: false, isAndroid: true, isInAppBrowser: false });
  });

  it('captures beforeinstallprompt and hides banner after accepted install or dismiss', async () => {
    const service = TestBed.inject(InstallPromptService);

    const fakeEvent = new Event('beforeinstallprompt') as BeforeInstallPromptEvent;
    Object.defineProperty(fakeEvent, 'prompt', {
      value: jasmine.createSpy('prompt').and.resolveTo(undefined),
    });
    Object.defineProperty(fakeEvent, 'userChoice', {
      value: Promise.resolve({ outcome: 'accepted' as const, platform: 'web' }),
    });

    window.dispatchEvent(fakeEvent);
    expect(service.bannerMode()).toBe('native');

    const accepted = await service.promptInstall();
    expect(accepted).toBeTrue();
    expect(service.bannerMode()).toBe('none');
  });

  it('persists dismissal in localStorage', () => {
    const service = TestBed.inject(InstallPromptService);

    const fakeEvent = new Event('beforeinstallprompt') as BeforeInstallPromptEvent;
    window.dispatchEvent(fakeEvent);
    expect(service.bannerMode()).toBe('native');

    service.dismiss();
    expect(service.bannerMode()).toBe('none');
    expect(localStorage.getItem('miriam.installDismissed.v1')).toBe('1');
    // Fallback help card in Progress tab remains available even after dismissing top banner
    expect(service.helpMode()).toBe('native');
  });

  it('hides top banner when app was previously installed, but re-enables if beforeinstallprompt fires', () => {
    localStorage.setItem('miriam.installed.v1', '1');
    const service = TestBed.inject(InstallPromptService);
    expect(service.bannerMode()).toBe('none');

    // If user uninstalled and Chrome emits beforeinstallprompt again, native install returns
    const fakeEvent = new Event('beforeinstallprompt') as BeforeInstallPromptEvent;
    window.dispatchEvent(fakeEvent);
    expect(service.bannerMode()).toBe('native');
    expect(localStorage.getItem('miriam.installed.v1')).toBeNull();
  });
});
