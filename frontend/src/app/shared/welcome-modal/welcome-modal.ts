import { Component, HostListener, output } from '@angular/core';

@Component({
  selector: 'app-welcome-modal',
  standalone: true,
  templateUrl: './welcome-modal.html',
  styleUrl: './welcome-modal.scss',
})
export class WelcomeModalComponent {
  readonly closed = output<void>();
  readonly navigate = output<string>();

  @HostListener('document:keydown.escape')
  protected onEscape(): void {
    this.closed.emit();
  }

  protected onBackdropClick(event: MouseEvent): void {
    if (event.target === event.currentTarget) {
      this.closed.emit();
    }
  }

  protected go(path: string): void {
    this.navigate.emit(path);
  }
}
