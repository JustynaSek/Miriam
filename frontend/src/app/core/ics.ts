import { CalendarEvent } from './models';

const TABOR_LOCATION = 'Dom Diecezjalny „Tabor”, ul. Połonińska 25, Rzeszów';

function escapeIcsText(value: string): string {
  return value
    .replaceAll('\\', '\\\\')
    .replaceAll('\r\n', '\\n')
    .replaceAll('\n', '\\n')
    .replaceAll(',', '\\,')
    .replaceAll(';', '\\;');
}

function pad2(n: number): string {
  return String(n).padStart(2, '0');
}

function nextIsoDateCompact(isoDate: string): string {
  const [y, m, d] = isoDate.split('-').map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + 1));
  return `${dt.getUTCFullYear()}${pad2(dt.getUTCMonth() + 1)}${pad2(dt.getUTCDate())}`;
}

interface ParsedTimeWindow {
  startHour: number;
  startMinute: number;
  endHour: number;
  endMinute: number;
}

function parseTimeWindow(details: string): ParsedTimeWindow | null {
  if (!details) {
    return null;
  }

  // Range e.g. "w godz. 17.00-18.00" or "godz. 18:00 - 20:30"
  const rangeMatch = details.match(
    /godz\.?\s*(\d{1,2})[:.](\d{2})\s*[-–—]\s*(\d{1,2})[:.](\d{2})/i,
  );
  if (rangeMatch) {
    return {
      startHour: Number(rangeMatch[1]),
      startMinute: Number(rangeMatch[2]),
      endHour: Number(rangeMatch[3]),
      endMinute: Number(rangeMatch[4]),
    };
  }

  // Single start time e.g. "godz. 18.00 konferencja" -> default 2h duration
  const singleMatch = details.match(/godz\.?\s*(\d{1,2})[:.](\d{2})/i);
  if (singleMatch) {
    const startHour = Number(singleMatch[1]);
    const startMinute = Number(singleMatch[2]);
    const endHour = Math.min(23, startHour + 2);
    return { startHour, startMinute, endHour, endMinute: startMinute };
  }

  return null;
}

/**
 * Build an RFC 5545 `.ics` calendar file for a community event.
 * Parses start/end hours from `details` when available, otherwise creates an all-day event.
 */
export function buildCalendarEventIcs(event: CalendarEvent, now: Date = new Date()): string {
  const compactDate = event.event_date.replaceAll('-', '');
  const dtStamp =
    `${now.getUTCFullYear()}${pad2(now.getUTCMonth() + 1)}${pad2(now.getUTCDate())}` +
    `T${pad2(now.getUTCHours())}${pad2(now.getUTCMinutes())}${pad2(now.getUTCSeconds())}Z`;

  const slug = event.title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
    .slice(0, 32);
  const uid = `miriam-${compactDate}-${slug || 'event'}@miriam.rzeszow.pl`;

  const timeWindow = parseTimeWindow(event.details);
  const lines: string[] = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//Biuletyn Miriam//Rzeszow//PL',
    'CALSCALE:GREGORIAN',
    'BEGIN:VEVENT',
    `UID:${uid}`,
    `DTSTAMP:${dtStamp}`,
  ];

  if (timeWindow) {
    const start = `${compactDate}T${pad2(timeWindow.startHour)}${pad2(timeWindow.startMinute)}00`;
    const end = `${compactDate}T${pad2(timeWindow.endHour)}${pad2(timeWindow.endMinute)}00`;
    lines.push(`DTSTART;TZID=Europe/Warsaw:${start}`);
    lines.push(`DTEND;TZID=Europe/Warsaw:${end}`);
  } else {
    lines.push(`DTSTART;VALUE=DATE:${compactDate}`);
    lines.push(`DTEND;VALUE=DATE:${nextIsoDateCompact(event.event_date)}`);
  }

  lines.push(`SUMMARY:${escapeIcsText(event.title)}`);
  if (event.details) {
    lines.push(`DESCRIPTION:${escapeIcsText(event.details)}`);
  }
  if (/tabor|salka|aula|budynk/i.test(event.details)) {
    lines.push(`LOCATION:${escapeIcsText(TABOR_LOCATION)}`);
  }

  lines.push('END:VEVENT', 'END:VCALENDAR', '');
  return lines.join('\r\n');
}

export function downloadEventIcs(event: CalendarEvent): void {
  const content = buildCalendarEventIcs(event);
  const blob = new Blob([content], { type: 'text/calendar;charset=utf-8' });
  const url = URL.createObjectURL(blob);

  const link = document.createElement('a');
  link.href = url;
  link.download = `miriam-${event.event_date}.ics`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  // Delay revoking blob URL so iOS Safari finishes handing the .ics file to Apple Calendar
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
