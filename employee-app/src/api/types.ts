export type DeviceInfo = {
  device_uid: string;
  device_name: string;
  platform: string;
  manufacturer: string;
  model_name: string;
  app_version: string;
  registered_ip: string;
  last_ip: string;
  registered_at: string | null;
  last_login: string | null;
};

export type Profile = {
  uid: number;
  employee_id: number;
  login: string;
  name: string;
  job_title: string;
  employee_number: string;
  department_name: string;
  work_location: string;
  mobile_phone: string;
  company_name: string;
  geo_required: boolean;
  allow_remote: boolean;
  otp_number: string;
  otp_expires_in_seconds: number;
  device: DeviceInfo;
};

export type AttendanceStatus = {
  attendance_state: 'checked_in' | 'checked_out' | string;
  today_worked_hours: number;
  geo_required: boolean;
  allow_remote: boolean;
  open_attendance_id: number | null;
};

export type AttendanceRecord = {
  id: number;
  check_in: string | null;
  check_out: string | null;
  worked_hours: number;
};

export type LeaveBalance = {
  id: number;
  name: string;
  max_leaves: number;
  leaves_used: number;
  remaining: number;
  request_unit: 'day' | 'half_day' | 'hour' | string;
  requires_allocation: boolean;
  /** When true, the employee must attach a supporting document. */
  support_document?: boolean;
  limit_enabled?: boolean;
  max_request?: number | null;
  max_request_uom?: 'hour' | 'day' | string;
};

export type LeaveRecord = {
  id: number;
  name: string;
  type: string;
  date_from: string | null;
  date_to: string | null;
  hour_from: number | null;
  hour_to: number | null;
  days: number;
  state: 'draft' | 'confirm' | 'validate1' | 'validate' | 'refuse' | 'cancel' | string;
};

export type OvertimeCategory = { id: number; name: string };

export type OvertimeRecord = {
  id: number;
  name: string;
  date_from: string | null;
  date_to: string | null;
  hours: number;
  state: 'new' | 'pending' | 'approved' | 'refused' | 'cancel' | string;
};

export type Payslip = {
  id: number;
  number: string;
  name: string;
  date_from: string | null;
  date_to: string | null;
  net_wage: number;
  basic_wage: number;
  state: string;
};

export type LeaveCreate = {
  holiday_status_id: number;
  request_date_from: string;
  request_date_to: string;
  name: string;
  request_unit_hours?: boolean;
  request_hour_from?: number;
  request_hour_to?: number;
  request_unit_half?: boolean;
  request_date_from_period?: 'am' | 'pm';
  attachment?: {
    name: string;
    mimetype: string;
    datas: string;
  };
};

export type OvertimeCreate = {
  category_id: number;
  date_from: string;
  date_to: string;
  hours: number;
  reason: string;
};

export type ManagerSummary = {
  is_manager: boolean;
  team_size: number;
  pending_leaves: number;
  pending_overtime: number;
  pending_advances?: number;
};

export type AdvanceRecord = {
  id: number;
  name: string;
  employee: string;
  employee_id: number | null;
  amount: number;
  reason: string;
  state: string;
  currency: string;
  input_type_id: number | null;
  input_type: string;
  duration_type: string;
  monthly_amount: number;
  total_amount: number;
  date_start: string | null;
  salary_attachment_id: number | null;
};

export type AdvanceInputType = {
  id: number;
  name: string;
  code: string;
};

export type TeamLeave = {
  id: number;
  employee: string;
  employee_id: number;
  type: string;
  reason: string;
  date_from: string | null;
  date_to: string | null;
  hour_from: number | null;
  hour_to: number | null;
  days: number;
  state: string;
  validation_type?: string;
  manager_id?: number | null;
  manager?: string;
  leave_manager_id?: number | null;
  leave_manager?: string;
  first_approver_id?: number | null;
  first_approver?: string;
  second_approver_id?: number | null;
  second_approver?: string;
};

export type TeamOvertime = {
  id: number;
  employee: string;
  category: string;
  reason: string;
  date_from: string | null;
  date_to: string | null;
  hours: number;
  state: string;
};

export type UpdateInfo = {
  latest_version: string;
  min_version: string;
  update_message: string;
  download_url: string;
  force_update: boolean;
};

export type HrMessageRecord = {
  id: number;
  body: string;
  state: string;
  hr_responsible: string;
  create_date: string | null;
  author?: string;
  author_id?: number | null;
  is_mine?: boolean;
  channel_id?: number | null;
  has_attachment?: boolean;
  attachments?: { id: number; name: string; mimetype: string }[];
};
