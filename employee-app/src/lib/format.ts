/** Parse "YYYY-MM-DD" as a local date (avoids UTC off-by-one). */
export function parseDate(value: string | null | undefined): Date | null {
  if (!value) return null;
  const [y, m, d] = value.slice(0, 10).split('-').map(Number);
  if (!y || !m || !d) return null;
  return new Date(y, m - 1, d);
}

export function toIsoDate(date: Date): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, '0');
  const d = String(date.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function formatDate(value: string | null | undefined, locale: string, opts?: Intl.DateTimeFormatOptions) {
  const date = parseDate(value);
  if (!date) return '';
  return new Intl.DateTimeFormat(locale, opts ?? { day: 'numeric', month: 'short', year: 'numeric' }).format(date);
}

export function formatDateRange(from: string | null, to: string | null, locale: string) {
  if (!from) return '';
  if (!to || from === to) return formatDate(from, locale);
  const a = parseDate(from)!;
  const b = parseDate(to)!;
  const sameYear = a.getFullYear() === b.getFullYear();
  const short = new Intl.DateTimeFormat(locale, sameYear ? { day: 'numeric', month: 'short' } : { day: 'numeric', month: 'short', year: 'numeric' });
  return `${short.format(a)} – ${formatDate(to, locale)}`;
}

/** "2026-10-26 08:12:00" (employee local time) → "08:12" */
export function formatClock(value: string | null | undefined) {
  if (!value) return '';
  const match = value.match(/(\d{2}):(\d{2})/);
  return match ? `${match[1]}:${match[2]}` : '';
}

export function formatDayOfStamp(value: string | null | undefined, locale: string) {
  if (!value) return '';
  return formatDate(value.slice(0, 10), locale, { weekday: 'short', day: 'numeric', month: 'short' });
}

/** 13.5 → "13:30" */
export function hoursToClock(hours: number | null | undefined) {
  if (hours === null || hours === undefined) return '';
  const total = Math.round(hours * 60);
  const h = Math.floor(total / 60) % 24;
  const m = total % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
}

/** 7.25 → "7h 15m" style numbers, locale-aware digits */
export function formatHoursDuration(hours: number, locale: string) {
  const total = Math.round(hours * 60);
  const h = Math.floor(total / 60);
  const m = total % 60;
  const nf = new Intl.NumberFormat(locale);
  return m ? `${nf.format(h)}:${String(m).padStart(2, '0')}` : nf.format(h);
}

export function formatNumber(value: number, locale: string, fractionDigits = 2) {
  return new Intl.NumberFormat(locale, { minimumFractionDigits: fractionDigits, maximumFractionDigits: fractionDigits }).format(value);
}

export function formatPlain(value: number, locale: string) {
  return new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(value);
}

export function periodLabel(from: string | null, to: string | null, locale: string) {
  const d = parseDate(to ?? from);
  if (!d) return '';
  return new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric' }).format(d);
}
