import { api } from './client';
import type {
  AdvanceInputType,
  AdvanceRecord,
  AttendanceRecord,
  AttendanceStatus,
  HrMessageRecord,
  LeaveBalance,
  LeaveCreate,
  LeaveRecord,
  ManagerSummary,
  OvertimeCategory,
  OvertimeCreate,
  OvertimeRecord,
  Payslip,
  Profile,
  TeamLeave,
  TeamOvertime,
  UpdateInfo,
} from './types';

export const Api = {
  login: (body: {
    login: string;
    password: string;
    device_uid: string;
    device_name: string;
    platform: string;
    manufacturer: string;
    model_name: string;
    app_version: string;
  }) => api<{ status: string; uid: number; login: string; access_token: string }>('auth/login', { method: 'POST', body, auth: false }),
  logout: () => api<{ status: string }>('auth/logout', { method: 'POST' }),
  changePassword: (body: { current_password: string; new_password: string; confirm_password: string }) =>
    api<{ status: string }>('auth/change-password', { method: 'POST', body }),

  profile: () => api<Profile>('employee/profile'),
  generateOtp: () => api<{ otp_number: string; expires_in_seconds: number }>('employee/otp/generate', { method: 'POST' }),

  attendanceStatus: () => api<AttendanceStatus>('attendance/status'),
  attendanceHistory: (query?: {
    limit?: number;
    offset?: number;
    date_from?: string;
    date_to?: string;
  }) =>
    api<{
      records: AttendanceRecord[];
      total: number;
      limit: number;
      offset: number;
      has_more: boolean;
    }>('attendance/history', { query }),
  attendanceAction: (body: { latitude?: number; longitude?: number; accuracy?: number }) =>
    api<{
      action: 'check_in' | 'check_out';
      attendance_state: string;
      employee_id?: number;
      check_in_utc?: string | null;
      check_out_utc?: string | null;
      greeting_fixed_schedule?: boolean;
      greeting_undertime_exempt?: boolean;
    }>('attendance/action', { method: 'POST', body }),

  leaveBalances: () => api<{ leave_types: LeaveBalance[] }>('leaves/balances'),
  leaveList: () => api<{ records: LeaveRecord[] }>('leaves/list'),
  leaveCreate: (body: LeaveCreate) =>
    api<{ leave_id: number; state: string }>('leaves/create', { method: 'POST', body, timeoutMs: 60000 }),

  overtimeCategories: () => api<{ categories: OvertimeCategory[] }>('overtime/categories'),
  overtimeList: () => api<{ records: OvertimeRecord[] }>('overtime/list'),
  overtimeCreate: (body: OvertimeCreate) => api<{ request_id: number; state: string }>('overtime/create', { method: 'POST', body }),

  payslips: () => api<{ records: Payslip[] }>('payslips/list'),

  managerSummary: () => api<ManagerSummary>('manager/summary'),
  managerLeaves: () => api<{ records: TeamLeave[] }>('manager/leaves/pending'),
  managerOvertime: () => api<{ records: TeamOvertime[] }>('manager/overtime/pending'),
  managerAdvances: () => api<{ records: AdvanceRecord[] }>('manager/advances/pending'),
  decideLeave: (body: { id: number; action: 'approve' | 'refuse'; reason?: string }) =>
    api<{ state: string }>('manager/leaves/decision', { method: 'POST', body }),
  decideOvertime: (body: { id: number; action: 'approve' | 'refuse'; reason?: string }) =>
    api<{ state: string }>('manager/overtime/decision', { method: 'POST', body }),
  decideAdvance: (body: {
    id: number;
    action: 'approve' | 'refuse';
  }) => api<{ state: string; record: AdvanceRecord }>('manager/advances/decision', { method: 'POST', body }),

  advanceList: () => api<{ records: AdvanceRecord[] }>('advance/list'),
  advanceCreate: (body: {
    amount: number;
    reason: string;
    duration_type: 'one' | 'limited' | 'unlimited';
    monthly_amount: number;
    total_amount?: number;
    date_start: string;
  }) =>
    api<{ request_id: number; state: string; record: AdvanceRecord }>('advance/create', { method: 'POST', body }),
  advanceInputTypes: () => api<{ records: AdvanceInputType[] }>('advance/input-types'),

  hrMessageList: () =>
    api<{ records: HrMessageRecord[]; channel_id?: number | null; hr_responsible?: string }>('hr-messages/list'),
  hrMessageCreate: (body: {
    body: string;
    attachment?: { name: string; mimetype: string; datas: string };
  }) =>
    api<{ message_id: number; channel_id?: number; record: HrMessageRecord }>('hr-messages/create', {
      method: 'POST',
      body,
      timeoutMs: 60000,
    }),

  checkUpdate: () => api<UpdateInfo>('app/check_update', { auth: false }),
};
