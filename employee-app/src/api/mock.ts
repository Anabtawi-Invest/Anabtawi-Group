// Demo backend used only when EXPO_PUBLIC_MOCK=1. Lets the UI be reviewed without an Odoo server.
const iso = (offset = 0) => {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};

let checkedIn = false;
let mockOtp = '';
let mockOtpExpiresAt = 0;
const leaves: any[] = [
  { id: 1, name: 'Family trip', type: 'Annual Leave', date_from: iso(12), date_to: iso(16), hour_from: null, hour_to: null, days: 5, state: 'confirm' },
  { id: 2, name: 'Doctor appointment', type: 'Sick Leave', date_from: iso(-6), date_to: iso(-6), hour_from: 10, hour_to: 12, days: 0.25, state: 'validate' },
  { id: 3, name: 'Personal errand', type: 'Annual Leave', date_from: iso(-20), date_to: iso(-19), hour_from: null, hour_to: null, days: 2, state: 'refuse' },
];
let teamLeaves: any[] = [
  { id: 11, employee: 'Rana Haddad', employee_id: 5, type: 'Annual Leave', reason: 'Sister wedding', date_from: iso(8), date_to: iso(10), hour_from: null, hour_to: null, days: 3, state: 'confirm' },
  { id: 12, employee: 'Omar Khalil', employee_id: 6, type: 'Sick Leave', reason: 'Dentist', date_from: iso(2), date_to: iso(2), hour_from: 13, hour_to: 15, days: 0.25, state: 'confirm' },
];
let teamOvertime: any[] = [
  { id: 21, employee: 'Layla Nasser', category: 'Weekend / Weekly Off OT', reason: 'Inventory count', date_from: iso(-1), date_to: iso(-1), hours: 4, state: 'pending' },
];

const ok = (data: any) => ({ status: 'ok', ...data });

export function mockResponse(
  path: string,
  method: string,
  body: any,
  query?: Record<string, string | number | undefined>,
): { status: number; data: any } {
  switch (path) {
    case 'auth/login':
      if (!body?.password) return { status: 401, data: { error: 'access_denied', message: 'Invalid login or password.' } };
      return { status: 200, data: ok({ uid: 7, login: body.login, access_token: 'demo-token' }) };
    case 'app/check_update':
      return { status: 200, data: ok({ latest_version: '2.1.0', min_version: '1.0.0', update_message: 'A new version of the Anabtawi Employee App is available.', download_url: '/anabtawi/mobile/apk/download', force_update: false }) };
    case 'auth/logout':
    case 'auth/change-password':
      return { status: 200, data: ok({}) };
    case 'employee/profile':
      return {
        status: 200,
        data: ok({
          uid: 7, employee_id: 7, login: 'maya@anabtawi.com', name: 'Maya Al-Zoubi', job_title: 'Branch Supervisor (1042)',
          employee_number: '1042', department_name: 'Retail Operations', work_location: 'Amman — Abdoun Branch',
          mobile_phone: '+962 79 555 0142', company_name: 'Anabtawi Group', geo_required: false, allow_remote: false,
          otp_number: mockOtpExpiresAt > Date.now() ? mockOtp : '',
          otp_expires_in_seconds: mockOtpExpiresAt > Date.now() ? Math.max(0, Math.ceil((mockOtpExpiresAt - Date.now()) / 1000)) : 0,
          device: { device_uid: 'x', device_name: 'Maya’s iPhone', platform: 'ios', manufacturer: 'Apple', model_name: 'iPhone 16', app_version: '2.0.0', registered_ip: '', last_ip: '', registered_at: null, last_login: '2026-10-26 06:41:00' },
        }),
      };
    case 'employee/otp/generate': {
      mockOtp = String(10000 + Math.floor(Math.random() * 90000));
      mockOtpExpiresAt = Date.now() + 300_000;
      return { status: 200, data: ok({ otp_number: mockOtp, expires_in_seconds: 300 }) };
    }
    case 'attendance/status':
      return { status: 200, data: ok({ attendance_state: checkedIn ? 'checked_in' : 'checked_out', today_worked_hours: checkedIn ? 0.4 : 5.5, geo_required: false, allow_remote: false, open_attendance_id: checkedIn ? 99 : null }) };
    case 'attendance/action':
      if (typeof localStorage !== 'undefined' && localStorage.getItem('mock_checkin_fail') === '1') {
        return { status: 422, data: { error: 'attendance_rejected', message: 'Check-in was rejected.' } };
      }
      checkedIn = !checkedIn;
      return {
        status: 200,
        data: ok({
          action: checkedIn ? 'check_in' : 'check_out',
          attendance_state: checkedIn ? 'checked_in' : 'checked_out',
          employee_id: 7,
          check_in_utc: checkedIn ? new Date().toISOString().slice(0, 19).replace('T', ' ') : null,
          check_out_utc: checkedIn ? null : new Date().toISOString().slice(0, 19).replace('T', ' '),
          greeting_fixed_schedule: typeof localStorage === 'undefined' || localStorage.getItem('mock_greeting_station') !== 'factory',
          greeting_undertime_exempt: typeof localStorage !== 'undefined' && localStorage.getItem('mock_greeting_exempt') === '1',
        }),
      };
    case 'attendance/history': {
      const all = [
        ...(checkedIn ? [{ id: 99, check_in: `${iso()} 08:02:00`, check_out: null, worked_hours: 0.4 }] : []),
        { id: 98, check_in: `${iso(-1)} 08:05:00`, check_out: `${iso(-1)} 17:12:00`, worked_hours: 8.1 },
        { id: 97, check_in: `${iso(-2)} 07:58:00`, check_out: `${iso(-2)} 16:40:00`, worked_hours: 7.7 },
        { id: 96, check_in: `${iso(-3)} 08:20:00`, check_out: `${iso(-3)} 17:05:00`, worked_hours: 7.75 },
        { id: 95, check_in: `${iso(-4)} 08:10:00`, check_out: `${iso(-4)} 17:00:00`, worked_hours: 7.8 },
        { id: 94, check_in: `${iso(-5)} 08:00:00`, check_out: `${iso(-5)} 16:55:00`, worked_hours: 7.9 },
        { id: 93, check_in: `${iso(-6)} 08:15:00`, check_out: `${iso(-6)} 17:20:00`, worked_hours: 8.0 },
        { id: 92, check_in: `${iso(-7)} 07:50:00`, check_out: `${iso(-7)} 16:30:00`, worked_hours: 7.6 },
        { id: 91, check_in: `${iso(-8)} 08:05:00`, check_out: `${iso(-8)} 17:10:00`, worked_hours: 8.0 },
        { id: 90, check_in: `${iso(-9)} 08:00:00`, check_out: `${iso(-9)} 17:00:00`, worked_hours: 8.0 },
        { id: 89, check_in: `${iso(-10)} 08:22:00`, check_out: `${iso(-10)} 17:05:00`, worked_hours: 7.7 },
        { id: 88, check_in: `${iso(-11)} 08:01:00`, check_out: `${iso(-11)} 16:45:00`, worked_hours: 7.7 },
      ];
      const dateFrom = String(query?.date_from || '');
      const dateTo = String(query?.date_to || '');
      const filtered = all.filter((row) => {
        const day = row.check_in.slice(0, 10);
        if (dateFrom && day < dateFrom) return false;
        if (dateTo && day > dateTo) return false;
        return true;
      });
      const limit = Math.max(1, Math.min(Number(query?.limit ?? 5) || 5, 50));
      const offset = Math.max(0, Number(query?.offset ?? 0) || 0);
      const records = filtered.slice(offset, offset + limit);
      return {
        status: 200,
        data: ok({
          records,
          total: filtered.length,
          limit,
          offset,
          has_more: offset + records.length < filtered.length,
        }),
      };
    }
    case 'leaves/balances':
      return {
        status: 200,
        data: ok({
          leave_types: [
            { id: 1, name: 'Annual Leave', max_leaves: 21, leaves_used: 6, remaining: 15, request_unit: 'half_day', requires_allocation: true, support_document: false },
            { id: 2, name: 'Daily Time Off', max_leaves: 16, leaves_used: 0.6, remaining: 15.4, request_unit: 'hour', requires_allocation: true, support_document: false, limit_enabled: true, max_request: 4, max_request_uom: 'hour' },
            { id: 3, name: 'Unpaid Leave', max_leaves: 0, leaves_used: 0, remaining: 0, request_unit: 'day', requires_allocation: false, support_document: false },
          ],
        }),
      };
    case 'leaves/list':
      return { status: 200, data: ok({ records: leaves }) };
    case 'leaves/create': {
      if (body.holiday_status_id === 2 && !body.request_unit_hours) {
        return { status: 422, data: { error: 'hours_required', message: 'This time off type must be requested in hours.' } };
      }
      const hours = (body.request_hour_to ?? 0) - (body.request_hour_from ?? 0);
      if (body.holiday_status_id === 2 && hours > 4) {
        return { status: 422, data: { error: 'request_limit_exceeded', message: 'This amount is not approved. The maximum for this type is 4 hours.' } };
      }
      leaves.unshift({ id: Date.now(), name: body.name, type: body.holiday_status_id === 2 ? 'Daily Time Off' : 'Annual Leave', date_from: body.request_date_from, date_to: body.request_date_to, hour_from: body.request_hour_from ?? null, hour_to: body.request_hour_to ?? null, days: 1, state: 'confirm' });
      return { status: 201, data: ok({ leave_id: 1, state: 'confirm' }) };
    }
    case 'overtime/categories':
      return { status: 200, data: ok({ categories: [{ id: 1, name: 'Regular Weekday OT' }, { id: 2, name: 'Weekend / Weekly Off OT' }, { id: 3, name: 'Public Holiday OT' }, { id: 4, name: 'Emergency OT' }] }) };
    case 'overtime/list':
      return { status: 200, data: ok({ records: [{ id: 1, name: 'OT', date_from: iso(-3), date_to: iso(-3), hours: 2, state: 'approved' }, { id: 2, name: 'OT', date_from: iso(-9), date_to: iso(-9), hours: 3.5, state: 'pending' }] }) };
    case 'overtime/create':
      return { status: 201, data: ok({ request_id: 1, state: 'pending' }) };
    case 'payslips/list':
      return {
        status: 200,
        data: ok({
          records: [
            { id: 1, number: 'SLIP/0910', name: 'Payslip', date_from: iso(-30).slice(0, 8) + '01', date_to: iso(-30).slice(0, 8) + '30', net_wage: 842.5, basic_wage: 720, state: 'paid' },
            { id: 2, number: 'SLIP/0809', name: 'Payslip', date_from: iso(-60).slice(0, 8) + '01', date_to: iso(-60).slice(0, 8) + '28', net_wage: 838.25, basic_wage: 720, state: 'paid' },
          ],
        }),
      };
    case 'manager/summary':
      return { status: 200, data: ok({ is_manager: true, team_size: 6, pending_leaves: teamLeaves.length, pending_overtime: teamOvertime.length }) };
    case 'manager/leaves/pending':
      return { status: 200, data: ok({ records: teamLeaves }) };
    case 'manager/overtime/pending':
      return { status: 200, data: ok({ records: teamOvertime }) };
    case 'manager/leaves/decision':
      teamLeaves = teamLeaves.filter((x) => x.id !== body.id);
      return { status: 200, data: ok({ state: body.action === 'approve' ? 'validate1' : 'refuse' }) };
    case 'manager/overtime/decision':
      teamOvertime = teamOvertime.filter((x) => x.id !== body.id);
      return { status: 200, data: ok({ state: body.action === 'approve' ? 'approved' : 'refused' }) };
    default:
      return { status: 404, data: { error: 'not_found', message: 'Not found' } };
  }
}
