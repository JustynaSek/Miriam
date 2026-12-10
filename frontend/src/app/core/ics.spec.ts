import { buildCalendarEventIcs } from './ics';
import { CalendarEvent } from './models';

describe('buildCalendarEventIcs', () => {
  const fixedNow = new Date('2026-12-09T10:00:00Z');

  it('creates an all-day VEVENT when details contain no hour', () => {
    const event: CalendarEvent = {
      event_date: '2026-12-12',
      raw_date: '12 grudnia 2026',
      title: 'Post Wspólnotowy',
      details: '',
      is_closest: false,
    };

    const ics = buildCalendarEventIcs(event, fixedNow);
    expect(ics).toContain('DTSTART;VALUE=DATE:20261212\r\n');
    expect(ics).toContain('DTEND;VALUE=DATE:20261213\r\n');
    expect(ics).toContain('SUMMARY:Post Wspólnotowy\r\n');
    expect(ics).not.toContain('LOCATION:');
  });

  it('parses explicit time range and detects DD Tabor location', () => {
    const event: CalendarEvent = {
      event_date: '2026-12-16',
      raw_date: '16 grudnia 2026',
      title: 'Posługa modlitwą wstawienniczą',
      details: 'w godz. 17.00-18.00 - salka Miriam w budynku głównym DD Tabor',
      is_closest: false,
    };

    const ics = buildCalendarEventIcs(event, fixedNow);
    expect(ics).toContain('DTSTART;TZID=Europe/Warsaw:20261216T170000\r\n');
    expect(ics).toContain('DTEND;TZID=Europe/Warsaw:20261216T180000\r\n');
    expect(ics).toContain('LOCATION:Dom Diecezjalny');
  });

  it('parses single start time with default 2-hour duration and escapes commas', () => {
    const event: CalendarEvent = {
      event_date: '2026-12-09',
      raw_date: '9 grudnia 2026',
      title: 'Wieczór Charyzmatyczny, Rzeszów',
      details: 'aula w budynku C DD Tabor - godz. 18.00 konferencja',
      is_closest: true,
    };

    const ics = buildCalendarEventIcs(event, fixedNow);
    expect(ics).toContain('DTSTART;TZID=Europe/Warsaw:20261209T180000\r\n');
    expect(ics).toContain('DTEND;TZID=Europe/Warsaw:20261209T200000\r\n');
    expect(ics).toContain('SUMMARY:Wieczór Charyzmatyczny\\, Rzeszów\r\n');
  });
});
