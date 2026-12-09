import { Component, computed, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { catchError, of } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { cleanPhoneDigits, CommunityInfo } from '../../core/models';

const MAX_SMS_LENGTH = 160;

@Component({
  selector: 'app-contact-page',
  standalone: true,
  imports: [FormsModule],
  templateUrl: './contact-page.html',
  styleUrl: './contact-page.scss',
})
export class ContactPageComponent implements OnInit {
  private readonly api = inject(ApiService);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly loading = signal(true);
  protected readonly info = signal<CommunityInfo | null>(null);
  protected readonly smsText = signal('');
  protected readonly copied = signal(false);

  protected readonly maxSmsLength = MAX_SMS_LENGTH;
  protected readonly smsLength = computed(() => this.smsText().length);
  protected readonly smsTooLong = computed(() => this.smsLength() > MAX_SMS_LENGTH);

  protected readonly smsHref = computed(() => {
    const rawNumber = this.info()?.prayer_emergency_sms_number;
    if (!rawNumber) {
      return null;
    }
    const digits = cleanPhoneDigits(rawNumber);
    const body = this.smsText().trim();
    if (!body) {
      return `sms:${digits}`;
    }
    return `sms:${digits}?body=${encodeURIComponent(body)}`;
  });

  ngOnInit(): void {
    this.api
      .getContact()
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        catchError(() => of(null)),
      )
      .subscribe((data) => {
        this.info.set(data);
        this.loading.set(false);
      });
  }

  protected phoneHref(phone: string): string {
    return `tel:${cleanPhoneDigits(phone)}`;
  }

  protected async copyEmergencyNumber(): Promise<void> {
    const num = this.info()?.prayer_emergency_sms_number;
    if (!num || typeof navigator === 'undefined' || !navigator.clipboard) {
      return;
    }
    try {
      await navigator.clipboard.writeText(num);
      this.copied.set(true);
      setTimeout(() => this.copied.set(false), 2000);
    } catch {
      // Clipboard unavailable in insecure context
    }
  }
}
