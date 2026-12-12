import { buildAttendanceGreeting, greetingCategory } from '../src/lib/attendanceGreeting.ts';

const cases = [
  ['07:45 early', 7, 45, 0, false, 'early'],
  ['08:00 on time', 8, 0, 0, false, 'ontime'],
  ['08:10 on time', 8, 10, 0, false, 'ontime'],
  ['08:15 on time', 8, 15, 0, false, 'ontime'],
  ['08:15:59 on time', 8, 15, 59, false, 'ontime'],
  ['08:16 late', 8, 16, 0, false, 'late'],
  ['08:16 exempt positive', 8, 16, 0, true, 'ontime'],
];

let failed = 0;
for (const [label, hour, minute, second, exempt, expected] of cases) {
  const actual = greetingCategory(hour, minute, second, exempt);
  const ok = actual === expected;
  if (!ok) failed += 1;
  console.log(`${ok ? 'PASS' : 'FAIL'} ${label}: ${actual}`);
}

// 07:45 Asia/Amman on 12 Dec 2026 is 04:45 UTC.
const early = buildAttendanceGreeting({
  action: 'check_in',
  fixedSchedule: true,
  undertimeExempt: false,
  employeeId: 42,
  checkInUtc: '2026-12-12 04:45:00',
  lang: 'en',
});
const earlyAgain = buildAttendanceGreeting({
  action: 'check_in',
  fixedSchedule: true,
  undertimeExempt: false,
  employeeId: 42,
  checkInUtc: '2026-12-12 04:45:00',
  lang: 'en',
});
const otherEmployee = buildAttendanceGreeting({
  action: 'check_in',
  fixedSchedule: true,
  undertimeExempt: false,
  employeeId: 43,
  checkInUtc: '2026-12-12 04:45:00',
  lang: 'en',
});
const arabic = buildAttendanceGreeting({
  action: 'check_in',
  fixedSchedule: true,
  undertimeExempt: false,
  employeeId: 42,
  checkInUtc: '2026-12-12 04:45:00',
  lang: 'ar',
});
const factory = buildAttendanceGreeting({
  action: 'check_in',
  fixedSchedule: false,
  undertimeExempt: false,
  employeeId: 42,
  checkInUtc: '2026-12-12 04:45:00',
  lang: 'en',
});
const checkout = buildAttendanceGreeting({
  action: 'check_out',
  fixedSchedule: true,
  undertimeExempt: false,
  employeeId: 42,
  checkInUtc: '2026-12-12 04:45:00',
  checkOutUtc: '2026-12-12 14:10:00',
  lang: 'en',
});
const checkoutAgain = buildAttendanceGreeting({
  action: 'check_out',
  fixedSchedule: true,
  undertimeExempt: false,
  employeeId: 42,
  checkInUtc: '2026-12-12 04:45:00',
  checkOutUtc: '2026-12-12 14:10:00',
  lang: 'en',
});
const checkoutArabic = buildAttendanceGreeting({
  action: 'check_out',
  fixedSchedule: true,
  undertimeExempt: false,
  employeeId: 42,
  checkInUtc: '2026-12-12 04:45:00',
  checkOutUtc: '2026-12-12 14:10:00',
  lang: 'ar',
});
const checkoutFactory = buildAttendanceGreeting({
  action: 'check_out',
  fixedSchedule: false,
  undertimeExempt: false,
  employeeId: 42,
  checkOutUtc: '2026-12-12 14:10:00',
  lang: 'en',
});
const lateExempt = buildAttendanceGreeting({
  action: 'check_in',
  fixedSchedule: true,
  undertimeExempt: true,
  employeeId: 42,
  checkInUtc: '2026-12-12 05:16:00',
  lang: 'en',
});

function check(label, ok, detail) {
  if (!ok) failed += 1;
  console.log(`${ok ? 'PASS' : 'FAIL'} ${label}${detail ? `: ${detail}` : ''}`);
}

check('07:45 UTC conversion is early', early?.category === 'early', early?.message);
check('same employee and date keeps the same message', early?.message === earlyAgain?.message, early?.message);
check('Arabic greeting is used for Arabic', /[\u0600-\u06FF]/.test(arabic?.message ?? ''), arabic?.message);
check('factory or flexible employee gets no greeting', factory === null);
check('fixed-schedule check-out gets a kind sentence', checkout?.category === 'checkout' && Boolean(checkout.message), checkout?.message);
check('same check-out keeps the same sentence', checkout?.message === checkoutAgain?.message, checkout?.message);
check('Arabic check-out uses a farewell', /رافقتك السلامة|بالسلامة/.test(checkoutArabic?.message ?? ''), checkoutArabic?.message);
check('factory check-out gets no sentence', checkoutFactory === null);
check('exempt late check-in uses a positive message', lateExempt?.category === 'ontime', lateExempt?.message);
check('another employee can receive a message', Boolean(otherEmployee?.message), otherEmployee?.message);

if (failed) {
  console.error(`${failed} failed`);
  process.exit(1);
}
console.log('all greeting checks passed');
