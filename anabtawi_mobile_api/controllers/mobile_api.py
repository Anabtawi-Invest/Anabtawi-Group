import base64
import logging
import os
import re
from datetime import datetime, time
from html import escape as html_escape

import pytz
from markupsafe import Markup

from odoo import _, fields, http
from odoo.exceptions import AccessDenied, UserError, ValidationError
from odoo.http import content_disposition, request


_logger = logging.getLogger(__name__)


def _json(data, status=200):
    return request.make_json_response(data, status=status)


def _error(code, message, status=400):
    return _json({"error": code, "message": message}, status=status)



def _client_ip():
    forwarded = request.httprequest.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",", 1)[0].strip()
    return request.httprequest.environ.get("REMOTE_ADDR", "") or ""

def _parse_bearer(value):
    parts = (value or "").strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip() or None


def _payload():
    try:
        if request.httprequest.is_json:
            return request.get_json_data() or {}
    except Exception:
        pass
    return dict(request.params or {})


def _as_float(value):
    try:
        if value in (None, False, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


_MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024


def _parse_attachment_payload(data):
    """Return (name, mimetype, b64_datas) or (None, None, None) if empty."""
    raw = data.get("attachment") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        return None, None, None
    name = (raw.get("name") or "").strip()
    datas = raw.get("datas") or ""
    if isinstance(datas, bytes):
        datas = datas.decode("ascii", errors="ignore")
    datas = str(datas).strip()
    if not name and not datas:
        return None, None, None
    if datas.startswith("data:") and "," in datas:
        datas = datas.split(",", 1)[1]
    datas = re.sub(r"\s+", "", datas)
    mimetype = (raw.get("mimetype") or "application/octet-stream").strip() or "application/octet-stream"
    return name or None, mimetype, datas or None


def _decoded_attachment_bytes(att_datas):
    """Validate base64 payload; return (clean_b64, raw_bytes) or raise ValueError."""
    try:
        raw_bytes = base64.b64decode(att_datas)
    except Exception as exc:
        raise ValueError("invalid") from exc
    if not raw_bytes:
        raise ValueError("empty")
    if len(raw_bytes) > _MAX_ATTACHMENT_BYTES:
        raise ValueError("too_large")
    return base64.b64encode(raw_bytes).decode("ascii"), raw_bytes


class AnabtawiMobileAPI(http.Controller):
    def _client_ip(self):
        headers = request.httprequest.headers
        forwarded_for = headers.get("X-Forwarded-For") or ""
        if forwarded_for:
            return forwarded_for.split(",", 1)[0].strip()
        return request.httprequest.environ.get("REMOTE_ADDR", "")

    def _safe_has_group(self, user, group_xmlid):
        try:
            return bool(user.sudo().with_context(lang="en_US").has_group(group_xmlid))
        except Exception:
            return False

    def _eligible_mobile_user(self, user):
        """Allow Employee App login for any active Odoo user linked to an active employee.

        This check applies only to Employee App API login. It does not override or
        restrict normal Odoo backend (/odoo, /web/login) access from multiple devices.
        """
        if not user or not user.active:
            return False
        employee = request.env["hr.employee"].sudo().search([
            ("user_id", "=", user.id),
            ("active", "=", True),
        ], limit=1)
        return bool(employee)

    @http.route(
        "/anabtawi/mobile/auth/login",
        type="http", auth="public", methods=["POST"], csrf=False,
    )
    def mobile_login(self, **kwargs):
        try:
            payload = request.get_json_data() if request.httprequest.is_json else {}
        except Exception:
            payload = {}
        if not payload:
            payload = {
                "login": request.params.get("login"),
                "password": request.params.get("password"),
                "device_uid": request.params.get("device_uid"),
                "device_name": request.params.get("device_name"),
                "platform": request.params.get("platform"),
                "manufacturer": request.params.get("manufacturer"),
                "model_name": request.params.get("model_name"),
                "app_version": request.params.get("app_version"),
                "ip_address": request.params.get("ip_address"),
            }
        if not payload and kwargs:
            payload = {k: v for k, v in kwargs.items() if v is not False}

        login_name = (payload.get("login") or "").strip()
        password = payload.get("password") or ""
        device_uid = (payload.get("device_uid") or "").strip()
        device_name = (payload.get("device_name") or "").strip()
        platform = (payload.get("platform") or "").strip()
        manufacturer = (payload.get("manufacturer") or "").strip()
        model_name = (payload.get("model_name") or "").strip()
        app_version = (payload.get("app_version") or "").strip()
        ip_address = (payload.get("ip_address") or self._client_ip() or "").strip()

        _logger.info(
            "Employee App login request received: login=%s device_uid=%s device_name=%s ip=%s has_json=%s",
            login_name,
            device_uid,
            device_name,
            ip_address,
            bool(request.httprequest.is_json),
        )

        if not login_name or not password:
            _logger.warning("Mobile login rejected: missing login/password login=%s", login_name)
            return request.make_json_response(
                {"error": "invalid_request", "message": _("login and password are required.")},
                status=400,
            )
        if not device_uid:
            _logger.warning("Mobile login rejected: missing device_uid login=%s", login_name)
            return request.make_json_response(
                {"error": "invalid_request", "message": _("device_uid is required.")},
                status=400,
            )

        wsgienv = {
            "interactive": False,
            "base_location": request.httprequest.url_root.rstrip("/"),
            "HTTP_HOST": request.httprequest.environ.get("HTTP_HOST", ""),
            "REMOTE_ADDR": request.httprequest.environ.get("REMOTE_ADDR", ""),
        }
        credential = {"type": "password", "login": login_name, "password": password}
        try:
            auth_info = request.env["res.users"].sudo().authenticate(credential, wsgienv)
        except AccessDenied:
            _logger.warning("Mobile login access denied: login=%s", login_name)
            return request.make_json_response(
                {"error": "access_denied", "message": _("Invalid login or password.")},
                status=401,
            )

        uid = auth_info["uid"]
        user = request.env["res.users"].sudo().browse(uid)
        if not self._eligible_mobile_user(user):
            _logger.warning("Mobile login forbidden by group eligibility: user_id=%s login=%s", user.id, login_name)
            return request.make_json_response(
                {"error": "forbidden", "message": _("This user cannot use the mobile login.")},
                status=403,
            )

        try:
            token_info = request.env["anabtawi.mobile.device"].register_or_refresh_login(
                user, device_uid, device_name, ip_address=ip_address, platform=platform, manufacturer=manufacturer, model_name=model_name, app_version=app_version
            )
        except UserError as e:
            _logger.warning(
                "Mobile login rejected by device policy: user_id=%s login=%s device_uid=%s reason=%s",
                user.id,
                login_name,
                device_uid,
                e.args[0] if e.args else "unknown",
                )
            return request.make_json_response(
                {"error": "DEVICE_ALREADY_REGISTERED", "message": e.args[0]},
                status=403,
            )

        _logger.info("Mobile login success: user_id=%s login=%s device_uid=%s", user.id, login_name, device_uid)
        return request.make_json_response({
            "status": "ok",
            "uid": user.id,
            "login": user.login,
            "access_token": token_info["access_token"],
        }, status=200)

    @http.route(
        "/anabtawi/mobile/auth/me",
        type="http", auth="public", methods=["GET", "POST"], csrf=False,
    )
    def mobile_me(self, **kwargs):
        auth_header = request.httprequest.headers.get("Authorization", "")
        plain = _parse_bearer(auth_header)
        user = request.env["anabtawi.mobile.device"].authenticate_bearer_token(plain, ip_address=self._client_ip()) if plain else request.env["res.users"]

        if not user:
            return request.make_json_response(
                {"error": "unauthorized", "message": _("Invalid or missing token.")},
                status=401,
            )

        u = user.with_user(user)
        return request.make_json_response({
            "status": "ok",
            "uid": user.id,
            "login": user.login,
            "is_portal": bool(u.has_group("base.group_portal")),
            "is_internal": bool(u.has_group("base.group_user")),
        }, status=200)

    @http.route(
        "/anabtawi/mobile/ping",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def mobile_ping(self, **kwargs):
        auth_header = request.httprequest.headers.get("Authorization", "")
        plain = _parse_bearer(auth_header)
        user = request.env["anabtawi.mobile.device"].authenticate_bearer_token(plain, ip_address=self._client_ip()) if plain else request.env["res.users"]
        if not user:
            return request.make_json_response({"error": "unauthorized"}, status=401)
        return request.make_json_response({
            "status": "ok",
            "message": "authenticated",
            "uid": user.id,
        }, status=200)

    def _authenticated_user(self):
        token = _parse_bearer(request.httprequest.headers.get("Authorization"))
        if not token:
            return None, None, _error("unauthorized", _("Authentication is required."), 401)
        user = request.env["anabtawi.mobile.device"].authenticate_bearer_token(token, ip_address=self._client_ip())
        if not user:
            return None, token, _error("session_expired", _("Your session has expired."), 401)
        return user, token, None

    def _employee(self, user):
        return request.env["hr.employee"].sudo().search([
            ("user_id", "=", user.id),
            ("active", "=", True),
        ], limit=1)

    def _require_employee(self):
        user, token, error = self._authenticated_user()
        if error:
            return None, None, None, error
        employee = self._employee(user)
        if not employee:
            return None, user, token, _error(
                "employee_not_found", _("No active employee is linked to this user."), 404
            )
        return employee, user, token, None


    @http.route(
        "/anabtawi/mobile/auth/change-password",
        type="http", auth="public", methods=["POST"], csrf=False,
    )
    def change_password(self, **kwargs):
        user, _token, error = self._authenticated_user()
        if error:
            return error
        data = _payload()
        current_password = data.get("current_password") or data.get("old_password") or ""
        new_password = data.get("new_password") or ""
        confirm_password = data.get("confirm_password") or ""

        if not current_password or not new_password or not confirm_password:
            return _error("invalid_request", _("Current password, new password, and confirmation are required."), 400)
        if new_password != confirm_password:
            return _error("password_mismatch", _("The new password and confirmation do not match."), 422)
        if len(new_password) < 8:
            return _error("weak_password", _("The new password must be at least 8 characters."), 422)
        if current_password == new_password:
            return _error("same_password", _("The new password must be different from the current password."), 422)

        wsgienv = {
            "interactive": False,
            "base_location": request.httprequest.url_root.rstrip("/"),
            "HTTP_HOST": request.httprequest.environ.get("HTTP_HOST", ""),
            "REMOTE_ADDR": request.httprequest.environ.get("REMOTE_ADDR", ""),
        }
        credential = {"type": "password", "login": user.login, "password": current_password}
        try:
            auth_info = request.env["res.users"].sudo().authenticate(credential, wsgienv)
        except AccessDenied:
            return _error("invalid_current_password", _("The current password is incorrect."), 401)
        except Exception:
            _logger.exception("Password verification failed for user_id=%s", user.id)
            return _error("server_error", _("The current password could not be verified."), 500)

        if not auth_info or auth_info.get("uid") != user.id:
            return _error("invalid_current_password", _("The current password is incorrect."), 401)

        try:
            user.sudo().write({"password": new_password})
        except Exception:
            _logger.exception("Password update failed for user_id=%s", user.id)
            return _error("server_error", _("The password could not be changed."), 500)

        return _json({"status": "ok", "success": True, "message": _("Password changed successfully.")}, 200)

    @http.route(
        "/anabtawi/mobile/auth/logout",
        type="http", auth="public", methods=["POST"], csrf=False,
    )
    def logout(self, **kwargs):
        user, token, error = self._authenticated_user()
        if error:
            return error
        request.env["anabtawi.mobile.device"].revoke_bearer_token(token)
        return _json({"status": "ok", "uid": user.id})

    @http.route(
        "/anabtawi/mobile/employee/profile",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def employee_profile(self, **kwargs):
        employee, user, _token, error = self._require_employee()
        if error:
            return error
        work_location = employee.work_location_id
        otp_number = ""
        otp_expires_at = None
        otp_expires_in_seconds = 0
        now = fields.Datetime.now()
        if "employee_password" in employee._fields and employee.employee_password:
            expires_at = employee.employee_password_expires_at if "employee_password_expires_at" in employee._fields else False
            if not expires_at or expires_at > now:
                otp_number = str(employee.employee_password)
                otp_expires_at = fields.Datetime.to_string(expires_at) if expires_at else None
                if expires_at:
                    otp_expires_in_seconds = max(0, int((expires_at - now).total_seconds()))
        if not otp_number:
            for field_name in ("otp_number", "employee_otp", "otp", "pin"):
                if field_name in employee._fields and employee[field_name]:
                    otp_number = str(employee[field_name])
                    break
        job_title = (employee.job_title or "").strip()
        emp_num = ""
        for fn in ("employee_number", "registration_number", "barcode"):
            if fn in employee._fields and employee[fn]:
                emp_num = str(employee[fn]).strip()
                break
        full_job_title = f"{job_title} ({emp_num})" if (job_title and emp_num) else (job_title or (f"({emp_num})" if emp_num else ""))

        return _json({
            "status": "ok",
            "uid": user.id,
            "employee_id": employee.id,
            "login": user.login,
            "name": employee.name,
            "job_title": full_job_title,
            "employee_number": emp_num,
            "department_name": employee.department_id.name if employee.department_id else "",
            "work_location": work_location.name if work_location else "",
            "mobile_phone": employee.mobile_phone or "",
            "otp_number": otp_number,
            "employee_otp": otp_number,
            "otp_source": "employee_request.hr.employee.employee_password" if "employee_password" in employee._fields else "hr.employee",
            "otp_expires_at": otp_expires_at,
            "otp_expires_in_seconds": otp_expires_in_seconds,
            "company_name": employee.company_id.name,
            "geo_required": employee._is_portal_geo_tracking_required(),
            "allow_remote": bool(employee.allow_remote_attendance),
            "device": {
                "device_uid": employee.employee_app_device_uid or "",
                "device_name": employee.employee_app_device_name or "",
                "platform": employee.employee_app_platform or "",
                "manufacturer": employee.employee_app_manufacturer or "",
                "model_name": employee.employee_app_model_name or "",
                "app_version": employee.employee_app_version or "",
                "registered_ip": employee.employee_app_registered_ip or "",
                "last_ip": employee.employee_app_last_ip or "",
                "registered_at": fields.Datetime.to_string(employee.employee_app_registered_at) if employee.employee_app_registered_at else None,
                "last_login": fields.Datetime.to_string(employee.employee_app_last_login) if employee.employee_app_last_login else None,
            },
        })

    @http.route(
        "/anabtawi/mobile/employee/otp/generate",
        type="http", auth="public", methods=["POST"], csrf=False,
    )
    def employee_generate_otp(self, **kwargs):
        employee, user, _token, error = self._require_employee()
        if error:
            return error
        if "employee_password" not in employee._fields or not hasattr(employee, "action_generate_employee_portal_otp"):
            return _error("otp_not_available", _("Employee OTP is not installed."), 501)
        try:
            result = employee.action_generate_employee_portal_otp()
        except UserError as exc:
            return _error("otp_not_available", str(exc), 422)
        otp = str(result.get("otp_number") or result.get("employee_otp") or "")
        if not otp:
            return _error("otp_not_ready", _("Could not generate a code. Please try again."), 500)
        return _json({
            "status": "ok",
            "success": True,
            "uid": user.id,
            "employee_id": employee.id,
            "employee_otp": otp,
            "otp_number": otp,
            "otp_expires_at": result.get("otp_expires_at"),
            "expires_in_seconds": int(result.get("expires_in_seconds") or 300),
            "generation_disabled": False,
            "message": _("A new code was generated."),
        })

    def _employee_tzinfo(self, employee):
        try:
            return pytz.timezone(self._employee_timezone_name(employee))
        except pytz.UnknownTimeZoneError:
            return pytz.UTC

    def _today_bounds_utc(self, employee):
        timezone = self._employee_tzinfo(employee)
        today = datetime.now(timezone).date()
        start = timezone.localize(datetime.combine(today, time.min)).astimezone(pytz.UTC)
        end = timezone.localize(datetime.combine(today, time.max)).astimezone(pytz.UTC)
        return start.replace(tzinfo=None), end.replace(tzinfo=None)

    def _date_bounds_utc(self, employee, date_from=None, date_to=None):
        """Convert local calendar dates to naive UTC datetimes for check_in filtering."""
        timezone = self._employee_tzinfo(employee)
        start = end = None
        if date_from:
            start = timezone.localize(datetime.combine(date_from, time.min)).astimezone(pytz.UTC).replace(tzinfo=None)
        if date_to:
            end = timezone.localize(datetime.combine(date_to, time.max)).astimezone(pytz.UTC).replace(tzinfo=None)
        return start, end


    def _employee_timezone_name(self, employee):
        """Return the timezone used for Employee App display times.

        Odoo stores attendance datetimes in UTC. The backend UI converts them
        using the user's/employee's timezone, so the API must return the same
        local display value to avoid the PWA showing UTC as local time.
        """
        tz_name = False
        try:
            if hasattr(employee, "_get_attendance_timezone"):
                tz_name = employee._get_attendance_timezone()
        except Exception:
            tz_name = False
        tz_name = tz_name or employee.tz or employee.user_id.tz or request.env.user.tz or "UTC"
        try:
            pytz.timezone(tz_name)
        except pytz.UnknownTimeZoneError:
            tz_name = "UTC"
        return tz_name

    def _datetime_to_employee_local(self, employee, value):
        """Convert an Odoo UTC datetime to the employee local display string."""
        if not value:
            return None
        dt_value = fields.Datetime.to_datetime(value)
        if not dt_value:
            return None
        if dt_value.tzinfo is None:
            dt_value = pytz.UTC.localize(dt_value)
        timezone = pytz.timezone(self._employee_timezone_name(employee))
        local_dt = dt_value.astimezone(timezone)
        return local_dt.strftime("%Y-%m-%d %H:%M:%S")

    def _datetime_to_utc_string(self, value):
        if not value:
            return None
        return fields.Datetime.to_string(value)

    @http.route(
        "/anabtawi/mobile/attendance/status",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def attendance_status(self, **kwargs):
        employee, _user, _token, error = self._require_employee()
        if error:
            return error
        start_utc, end_utc = self._today_bounds_utc(employee)
        records = request.env["hr.attendance"].sudo().search([
            ("employee_id", "=", employee.id),
            ("check_in", ">=", start_utc),
            ("check_in", "<=", end_utc),
        ])
        open_attendance = records.filtered(lambda attendance: not attendance.check_out)[:1]
        if not open_attendance:
            open_attendance = request.env["hr.attendance"].sudo().search([
                ("employee_id", "=", employee.id),
                ("check_out", "=", False),
            ], limit=1)
        return _json({
            "status": "ok",
            "attendance_state": employee.attendance_state,
            "today_worked_hours": round(sum(records.mapped("worked_hours")), 2),
            "geo_required": employee._is_portal_geo_tracking_required(),
            "allow_remote": bool(employee.allow_remote_attendance),
            "open_attendance_id": open_attendance.id or None,
        })

    @http.route(
        "/anabtawi/mobile/attendance/action",
        type="http", auth="public", methods=["POST"], csrf=False,
    )
    def attendance_action(self, **kwargs):
        employee, _user, _token, error = self._require_employee()
        if error:
            return error
        data = _payload()
        latitude = _as_float(data.get("latitude"))
        longitude = _as_float(data.get("longitude"))
        accuracy = _as_float(data.get("accuracy"))
        geo_information = None
        if latitude is not None and longitude is not None:
            if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                return _error("invalid_location", _("Invalid GPS coordinates."), 422)
            # Odoo prefixes every geo_information key with in_/out_ on hr.attendance,
            # so only pass fields that exist on hr.attendance (latitude, longitude).
            geo_information = {"latitude": latitude, "longitude": longitude}

        lock_acquired = False
        try:
            employee._acquire_portal_attendance_action_lock(lock_minutes=10)
            lock_acquired = True
            attendance = employee._attendance_action_change(geo_information=geo_information)
        except (UserError, ValidationError) as exc:
            if lock_acquired:
                employee._release_portal_attendance_action_lock()
            message = exc.args[0] if exc.args else str(exc)
            code = "attendance_locked" if "10" in message or "wait" in message.lower() else "attendance_rejected"
            return _error(code, message, 429 if code == "attendance_locked" else 422)
        except Exception:
            if lock_acquired:
                employee._release_portal_attendance_action_lock()
            _logger.exception("Mobile attendance failed for employee_id=%s", employee.id)
            return _error("server_error", _("Attendance could not be saved."), 500)

        employee.invalidate_recordset(["attendance_state"])
        greeting_fixed_schedule = False
        greeting_undertime_exempt = False
        if hasattr(employee, "_pfr_is_fixed_schedule"):
            greeting_fixed_schedule = bool(employee._pfr_is_fixed_schedule())
        if hasattr(employee, "is_manager_exempt"):
            greeting_undertime_exempt = bool(employee.is_manager_exempt())
        elif "pfr_attendance_exempt" in employee._fields:
            greeting_undertime_exempt = bool(employee.pfr_attendance_exempt)
        return _json({
            "status": "ok",
            "action": "check_in" if employee.attendance_state == "checked_in" else "check_out",
            "attendance_state": employee.attendance_state,
            "timezone": self._employee_timezone_name(employee),
            "check_in": self._datetime_to_employee_local(employee, attendance.check_in),
            "check_out": self._datetime_to_employee_local(employee, attendance.check_out),
            "check_in_utc": self._datetime_to_utc_string(attendance.check_in),
            "check_out_utc": self._datetime_to_utc_string(attendance.check_out),
            "worked_hours": round(attendance.worked_hours or 0.0, 2),
            "employee_id": employee.id,
            "greeting_fixed_schedule": greeting_fixed_schedule,
            "greeting_undertime_exempt": greeting_undertime_exempt,
        })

    @http.route(
        "/anabtawi/mobile/attendance/history",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def attendance_history(self, **kwargs):
        employee, _user, _token, error = self._require_employee()
        if error:
            return error
        data = _payload()
        try:
            limit = int(kwargs.get("limit") or data.get("limit") or 5)
            offset = int(kwargs.get("offset") or data.get("offset") or 0)
        except (TypeError, ValueError):
            return _error("invalid_request", _("Invalid page parameters."), 422)
        limit = max(1, min(limit, 50))
        offset = max(0, offset)

        date_from = date_to = None
        raw_from = (kwargs.get("date_from") or data.get("date_from") or "").strip()
        raw_to = (kwargs.get("date_to") or data.get("date_to") or "").strip()
        try:
            if raw_from:
                date_from = fields.Date.to_date(raw_from)
            if raw_to:
                date_to = fields.Date.to_date(raw_to)
        except (TypeError, ValueError):
            return _error("invalid_dates", _("Use YYYY-MM-DD for the date filter."), 422)
        if date_from and date_to and date_to < date_from:
            return _error("invalid_dates", _("The end date must be on or after the start date."), 422)

        domain = [("employee_id", "=", employee.id)]
        start_utc, end_utc = self._date_bounds_utc(employee, date_from, date_to)
        if start_utc:
            domain.append(("check_in", ">=", start_utc))
        if end_utc:
            domain.append(("check_in", "<=", end_utc))

        Attendance = request.env["hr.attendance"].sudo()
        total = Attendance.search_count(domain)
        records = Attendance.search(domain, order="check_in desc", limit=limit, offset=offset)
        return _json({
            "status": "ok",
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(records) < total,
            "records": [{
                "id": record.id,
                "timezone": self._employee_timezone_name(employee),
                "check_in": self._datetime_to_employee_local(employee, record.check_in),
                "check_out": self._datetime_to_employee_local(employee, record.check_out),
                "check_in_utc": self._datetime_to_utc_string(record.check_in),
                "check_out_utc": self._datetime_to_utc_string(record.check_out),
                "worked_hours": round(record.worked_hours or 0.0, 2),
            } for record in records],
        })

    def _eligible_leave_types(self, employee):
        """Types from Time Off > Employee App settings that this employee can request."""
        return request.env["res.company"].sudo()._anabtawi_leave_types_for_employee(employee)

    @http.route(
        "/anabtawi/mobile/leaves/balances",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def leave_balances(self, **kwargs):
        employee, _user, _token, error = self._require_employee()
        if error:
            return error
        leave_types = self._eligible_leave_types(employee)
        allocation_rows = (
            leave_types.get_allocation_data(employee).get(employee, [])
            if leave_types and hasattr(leave_types, "get_allocation_data")
            else []
        )
        allocation_by_id = {row[3]: row[1] for row in allocation_rows}

        def _leave_type_payload(leave_type):
            requires_allocation = bool(leave_type.requires_allocation)
            limit_enabled = bool(leave_type.employee_app_limit_enabled)
            max_request = leave_type.employee_app_max_request or 0.0
            payload = {
                "id": leave_type.id,
                "name": leave_type.name,
                "request_unit": leave_type.request_unit,
                "requires_allocation": requires_allocation,
                "support_document": bool(leave_type.support_document),
                "limit_enabled": limit_enabled,
                "max_request": round(max_request, 2) if limit_enabled and max_request > 0 else None,
                "max_request_uom": "hour" if leave_type.request_unit == "hour" else "day",
            }
            if requires_allocation:
                allocation = allocation_by_id.get(leave_type.id, {})
                payload.update({
                    "max_leaves": round(allocation.get("max_leaves", 0.0), 2),
                    "leaves_used": round(allocation.get("leaves_taken", 0.0), 2),
                    "remaining": round(allocation.get("virtual_remaining_leaves", 0.0), 2),
                })
            else:
                payload.update({
                    "max_leaves": None,
                    "leaves_used": None,
                    "remaining": None,
                })
            return payload

        return _json({"status": "ok", "leave_types": [
            _leave_type_payload(leave_type) for leave_type in leave_types
        ]})

    @http.route(
        "/anabtawi/mobile/leaves/create",
        type="http", auth="public", methods=["POST"], csrf=False,
    )
    def leave_create(self, **kwargs):
        employee, _user, _token, error = self._require_employee()
        if error:
            return error
        data = _payload()
        try:
            type_id = int(data.get("holiday_status_id") or 0)
            date_from = fields.Date.to_date(data.get("request_date_from"))
            date_to = fields.Date.to_date(data.get("request_date_to"))
        except (TypeError, ValueError):
            return _error("invalid_request", _("Valid leave type and dates are required."), 422)
        if not date_from or not date_to or date_to < date_from:
            return _error("invalid_dates", _("The end date must be on or after the start date."), 422)
        leave_type = self._eligible_leave_types(employee).filtered(lambda item: item.id == type_id)
        if not leave_type:
            return _error("invalid_leave_type", _("This time off type is not available."), 422)
        reason = (data.get("name") or "").strip()
        if not reason:
            return _error("invalid_request", _("A reason is required."), 422)

        vals = {
            "employee_id": employee.id,
            "holiday_status_id": leave_type.id,
            "request_date_from": date_from,
            "request_date_to": date_to,
            "name": reason,
        }
        if leave_type.request_unit == "hour" and not bool(data.get("request_unit_hours")):
            return _error(
                "hours_required",
                _("This time off type must be requested in hours."),
                422,
            )
        if bool(data.get("request_unit_hours")):
            hour_from = _as_float(data.get("request_hour_from"))
            hour_to = _as_float(data.get("request_hour_to"))
            if leave_type.request_unit != "hour":
                return _error(
                    "hourly_leave_type_required",
                    _("This time off type must use the Hours request unit."),
                    422,
                )
            if date_from != date_to:
                return _error("invalid_hourly_leave", _("An hourly request must use one date."), 422)
            if hour_from is None or hour_to is None or hour_from < 0 or hour_to > 24 or hour_to <= hour_from:
                return _error(
                    "invalid_leave_time",
                    _("Enter a valid start and end time; the end must be after the start."),
                    422,
                )
            vals.update({
                "request_unit_hours": True,
                "request_hour_from": hour_from,
                "request_hour_to": hour_to,
            })
        if bool(data.get("request_unit_half")):
            if date_from != date_to:
                return _error("invalid_half_day", _("A half-day request must use one date."), 422)
            vals.update({
                "request_unit_half": True,
                "request_date_from_period": data.get("request_date_from_period") if data.get("request_date_from_period") in ("am", "pm") else "am",
            })

        if leave_type.employee_app_limit_enabled and (leave_type.employee_app_max_request or 0.0) > 0:
            max_request = leave_type.employee_app_max_request
            if bool(data.get("request_unit_hours")):
                requested_amount = (_as_float(data.get("request_hour_to")) or 0.0) - (
                    _as_float(data.get("request_hour_from")) or 0.0
                )
                unit_label = _("hours")
            elif bool(data.get("request_unit_half")):
                requested_amount = 0.5
                unit_label = _("days")
            else:
                requested_amount = (date_to - date_from).days + 1
                unit_label = _("days")
            if requested_amount > max_request:
                return _error(
                    "request_limit_exceeded",
                    _(
                        "This amount is not approved. The maximum for this type is %(max)s %(unit)s.",
                        max=max_request,
                        unit=unit_label,
                    ),
                    422,
                )

        att_name, att_mimetype, att_datas = _parse_attachment_payload(data)
        requires_document = bool(leave_type.support_document)
        if requires_document and (not att_name or not att_datas):
            return _error(
                "attachment_required",
                _("A supporting document is required for this time off type."),
                422,
            )
        if att_datas:
            try:
                att_datas, _raw = _decoded_attachment_bytes(att_datas)
            except ValueError as exc:
                code = str(exc)
                if code == "too_large":
                    return _error(
                        "attachment_too_large",
                        _("The supporting document must be 10 MB or smaller."),
                        422,
                    )
                return _error(
                    "attachment_required" if requires_document else "invalid_attachment",
                    _("A supporting document is required for this time off type.")
                    if requires_document
                    else _("The supporting document could not be read."),
                    422,
                )
            if not att_name:
                att_name = "supporting_document"

        try:
            with request.env.cr.savepoint():
                leave = request.env["hr.leave"].sudo().with_company(employee.company_id).create(vals)
                if att_datas:
                    request.env["ir.attachment"].sudo().create({
                        "name": att_name,
                        "datas": att_datas,
                        "res_model": "hr.leave",
                        "res_id": leave.id,
                        "type": "binary",
                        "mimetype": att_mimetype or "application/octet-stream",
                    })
        except (UserError, ValidationError) as exc:
            return _error("validation_error", exc.args[0] if exc.args else str(exc), 422)
        except Exception:
            _logger.exception("Mobile leave creation failed for employee_id=%s", employee.id)
            return _error("server_error", _("The time off request could not be saved."), 500)
        return _json({"status": "ok", "leave_id": leave.id, "state": leave.state}, 201)

    @http.route(
        "/anabtawi/mobile/leaves/list",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def leave_list(self, **kwargs):
        employee, _user, _token, error = self._require_employee()
        if error:
            return error
        leaves = request.env["hr.leave"].sudo().search(
            [("employee_id", "=", employee.id)], order="request_date_from desc, id desc", limit=30
        )
        return _json({"status": "ok", "records": [{
            "id": leave.id,
            "name": leave.name or "",
            "type": leave.holiday_status_id.name,
            "date_from": fields.Date.to_string(leave.request_date_from) if leave.request_date_from else None,
            "date_to": fields.Date.to_string(leave.request_date_to) if leave.request_date_to else None,
            "hour_from": round(leave.request_hour_from, 4) if leave.request_unit_hours else None,
            "hour_to": round(leave.request_hour_to, 4) if leave.request_unit_hours else None,
            "days": round(leave.number_of_days or 0.0, 2),
            "state": leave.state,
        } for leave in leaves]})

    def _ensure_default_overtime_categories(self, employee):
        """Create/read the standard Employee App overtime categories.

        The PWA depends on /anabtawi/mobile/overtime/categories returning real
        approval.category records. Some databases do not have the categories
        created yet, so the API safely creates them when the overtime bridge
        fields are available. This is limited to approval.category only and does
        not change normal Odoo login/session behavior.
        """
        Category = request.env["approval.category"].sudo()
        if "is_overtime_category" not in Category._fields:
            _logger.warning("Overtime category field is_overtime_category is missing on approval.category")
            return Category.browse()

        default_categories = [
            ("Regular Weekday OT", 10),
            ("Weekend / Weekly Off OT", 20),
            ("Public Holiday OT", 30),
            ("Emergency OT", 40),
        ]

        created_or_found = Category.browse()
        for name, sequence in default_categories:
            domain = [
                ("name", "=", name),
                ("is_overtime_category", "=", True),
            ]
            if "company_id" in Category._fields:
                domain.append(("company_id", "in", [False, employee.company_id.id]))

            category = Category.search(domain, limit=1)
            if not category:
                vals = {
                    "name": name,
                    "is_overtime_category": True,
                }
                if "sequence" in Category._fields:
                    vals["sequence"] = sequence
                if "company_id" in Category._fields and employee.company_id:
                    vals["company_id"] = employee.company_id.id

                # Optional metadata fields used by some overtime bridge versions.
                if "overtime_multiplier" in Category._fields:
                    vals["overtime_multiplier"] = 1.25 if name == "Regular Weekday OT" else 1.5
                if "overtime_rate" in Category._fields:
                    vals["overtime_rate"] = 1.25 if name == "Regular Weekday OT" else 1.5
                if "description" in Category._fields:
                    vals["description"] = _("Employee App overtime category")

                try:
                    category = Category.create(vals)
                    _logger.info("Created Employee App overtime category: %s", name)
                except Exception:
                    _logger.exception("Could not create Employee App overtime category: %s", name)
                    continue
            created_or_found |= category
        return created_or_found

    def _overtime_categories(self, employee):
        Category = request.env["approval.category"].sudo()
        domain = []
        if "is_overtime_category" in Category._fields:
            domain.append(("is_overtime_category", "=", True))
        else:
            # Fallback only for very old/partial bridge deployments.
            domain = ["|", "|", ("name", "ilike", "overtime"), ("name", "ilike", "OT"), ("name", "ilike", "اضافي")]

        if "company_id" in Category._fields:
            domain.append(("company_id", "in", [False, employee.company_id.id]))

        categories = Category.search(domain, order="sequence, id" if "sequence" in Category._fields else "id")
        if not categories:
            categories = self._ensure_default_overtime_categories(employee)
        return categories

    @http.route(
        "/anabtawi/mobile/overtime/categories",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def overtime_categories(self, **kwargs):
        employee, _user, _token, error = self._require_employee()
        if error:
            return error
        categories = self._overtime_categories(employee)
        return _json({"status": "ok", "categories": [
            {"id": category.id, "name": category.name} for category in categories
        ]})

    @http.route(
        "/anabtawi/mobile/overtime/create",
        type="http", auth="public", methods=["POST"], csrf=False,
    )
    def overtime_create(self, **kwargs):
        employee, user, _token, error = self._require_employee()
        if error:
            return error
        data = _payload()
        try:
            category_id = int(data.get("category_id") or 0)
            date_from = fields.Date.to_date(data.get("date_from"))
            date_to = fields.Date.to_date(data.get("date_to"))
            quantity = float(data.get("hours") or data.get("planned_hours") or 0)
        except (TypeError, ValueError):
            return _error("invalid_request", _("Valid category, dates, and hours are required."), 422)
        category = self._overtime_categories(employee).filtered(lambda item: item.id == category_id)
        if not category:
            return _error("invalid_category", _("This overtime category is not available."), 422)
        if not date_from or not date_to or date_to < date_from or quantity <= 0:
            return _error("invalid_request", _("Check the overtime dates and requested hours."), 422)
        reason = (data.get("reason") or "").strip()
        if not reason:
            return _error("invalid_request", _("A reason is required."), 422)
        vals = {
            "name": _("Overtime request — %(employee)s", employee=employee.name),
            "category_id": category.id,
            "request_owner_id": user.id,
            "company_id": employee.company_id.id,
            "overtime_employee_id": employee.id,
            "overtime_date_from": date_from,
            "overtime_date_to": date_to,
            "quantity": quantity,
            "date": date_from,
            "date_start": datetime.combine(date_from, time.min),
            "date_end": datetime.combine(date_to, time.max),
        }
        Approval = request.env["approval.request"].sudo()
        if "reason" in Approval._fields:
            vals["reason"] = reason
        try:
            with request.env.cr.savepoint():
                approval = Approval.create(vals)
                approval.action_confirm()
        except (UserError, ValidationError) as exc:
            return _error("validation_error", exc.args[0] if exc.args else str(exc), 422)
        except Exception:
            _logger.exception("Mobile overtime creation failed for employee_id=%s", employee.id)
            return _error("server_error", _("The overtime request could not be saved."), 500)
        return _json({
            "status": "ok",
            "request_id": approval.id,
            "state": approval.request_status,
        }, 201)

    @http.route(
        "/anabtawi/mobile/overtime/list",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def overtime_list(self, **kwargs):
        employee, user, _token, error = self._require_employee()
        if error:
            return error
        approvals = request.env["approval.request"].sudo().search([
            ("request_owner_id", "=", user.id),
            ("is_overtime_category", "=", True),
            ("overtime_employee_id", "=", employee.id),
        ], order="create_date desc, id desc", limit=30)
        return _json({"status": "ok", "records": [{
            "id": approval.id,
            "name": approval.name,
            "date_from": fields.Date.to_string(approval.overtime_date_from) if approval.overtime_date_from else None,
            "date_to": fields.Date.to_string(approval.overtime_date_to) if approval.overtime_date_to else None,
            "hours": approval.quantity,
            "state": approval.request_status,
        } for approval in approvals]})

    def _team_employee_ids(self, manager):
        return request.env["hr.employee"].sudo().search([("parent_id", "=", manager.id)]).ids

    def _is_time_off_officer(self, user):
        return self._safe_has_group(user, "hr_holidays.group_hr_holidays_user")

    def _is_time_off_full_approver(self, user):
        """Group that bypasses Manager (parent_id) and can approve every leave step."""
        return self._safe_has_group(user, "anabtawi_mobile_api.group_time_off_full_approver")

    def _leave_validation_type(self, leave):
        leave_type = leave.holiday_status_id
        if not leave_type:
            return ""
        if "leave_validation_type" in leave_type._fields:
            return leave_type.leave_validation_type or ""
        if "validation_type" in leave_type._fields:
            return leave_type.validation_type or ""
        return ""

    def _pending_leave_domain_for_user(self, user):
        """Next actor for Time off in the app (Extra Hours-style Manager first).

        confirm + manager/both → only employee.parent_id (same as Extra Hours manager_id).
        confirm + hr → Time Off Officers.
        validate1 + both → the employee's HR Responsible (hr_responsible_id).
        Time Off Full Approver → all pending confirm/validate1 (no Manager gate).
        """
        if self._is_time_off_full_approver(user):
            return [("state", "in", ["confirm", "validate1"])]
        manager_branch = [
            "&", "&",
            ("state", "=", "confirm"),
            ("employee_id.parent_id.user_id", "=", user.id),
            ("holiday_status_id.leave_validation_type", "in", ["manager", "both"]),
        ]
        hr_second_branch = [
            "&", "&",
            ("state", "=", "validate1"),
            ("employee_id.hr_responsible_id", "=", user.id),
            ("holiday_status_id.leave_validation_type", "=", "both"),
        ]
        if not self._is_time_off_officer(user):
            return ["|"] + manager_branch + hr_second_branch
        return [
            "|", "|",
            "&", "&",
            ("state", "=", "confirm"),
            ("employee_id.parent_id.user_id", "=", user.id),
            ("holiday_status_id.leave_validation_type", "in", ["manager", "both"]),
            "&",
            ("state", "=", "confirm"),
            ("holiday_status_id.leave_validation_type", "=", "hr"),
            "&", "&",
            ("state", "=", "validate1"),
            ("employee_id.hr_responsible_id", "=", user.id),
            ("holiday_status_id.leave_validation_type", "=", "both"),
        ]

    def _pending_leaves_for_user(self, user, limit=50):
        return request.env["hr.leave"].sudo().search(
            self._pending_leave_domain_for_user(user),
            order="request_date_from desc, id desc",
            limit=limit,
        )

    def _is_leave_line_manager(self, user, leave):
        parent = leave.employee_id.parent_id
        return bool(parent and parent.user_id and parent.user_id.id == user.id)

    def _is_leave_hr_responsible(self, user, leave):
        responsible = leave.sudo().employee_id.hr_responsible_id
        return bool(responsible and responsible.id == user.id)

    def _user_can_act_on_leave(self, user, leave):
        if not leave or leave.state not in ("confirm", "validate1"):
            return False
        if self._is_time_off_full_approver(user):
            return True
        vtype = self._leave_validation_type(leave)
        is_officer = self._is_time_off_officer(user)
        is_parent = self._is_leave_line_manager(user, leave)
        if leave.state == "confirm":
            if vtype in ("manager", "both"):
                return is_parent
            if vtype == "hr":
                return is_officer
            return is_parent or is_officer
        if leave.state == "validate1":
            return vtype == "both" and self._is_leave_hr_responsible(user, leave)
        return False

    def _approver_employee(self, user):
        return request.env["hr.employee"].sudo().search([("user_id", "=", user.id)], limit=1)

    def _apply_leave_parent_approve(self, leave, user, manager_employee):
        """First app approve by parent_id; advances Odoo even if leave_manager_id differs."""
        vtype = self._leave_validation_type(leave)
        try:
            leave.with_user(user).with_company(leave.company_id).action_approve()
            return leave
        except (UserError, ValidationError, AccessDenied):
            _logger.info(
                "Parent leave approve via rights failed leave_id=%s; applying Manager gate fallback",
                leave.id,
            )
        leave = leave.sudo().with_company(leave.company_id)
        if vtype == "both":
            leave.write({"state": "validate1", "first_approver_id": manager_employee.id})
            if hasattr(leave, "activity_update"):
                leave.activity_update()
            return leave
        leave.write({"first_approver_id": manager_employee.id})
        if hasattr(leave, "_action_validate"):
            leave._action_validate(check_state=False)
        else:
            leave.write({"state": "validate"})
        return leave

    def _apply_leave_hr_responsible_approve(self, leave, user):
        """Second approval by the employee's HR Responsible, even without Time Off Officer rights."""
        actor = self._approver_employee(user)
        try:
            working = leave.with_user(user).with_company(leave.company_id)
            working.action_approve()
            working.invalidate_recordset(["state"])
            return working
        except (UserError, ValidationError, AccessDenied):
            _logger.info(
                "HR Responsible leave approve via rights failed leave_id=%s; applying second approval",
                leave.id,
            )
        leave = leave.sudo().with_company(leave.company_id)
        if leave.state == "validate1":
            if hasattr(leave, "_action_validate"):
                leave._action_validate(check_state=False)
            else:
                vals = {"state": "validate"}
                if actor:
                    vals["second_approver_id"] = actor.id
                leave.write(vals)
            if hasattr(leave, "activity_update"):
                leave.activity_update()
        return leave

    def _apply_leave_hr_responsible_refuse(self, leave, user, reason):
        """Refuse a second-approval leave as the employee's HR Responsible."""
        actor = self._approver_employee(user)
        try:
            leave_user = leave.with_user(user).with_company(leave.company_id)
            if reason and "report_note" in leave_user._fields:
                leave_user.write({"report_note": reason})
            leave_user.action_refuse()
            return
        except (UserError, ValidationError, AccessDenied):
            _logger.info(
                "HR Responsible leave refuse via rights failed leave_id=%s; applying refuse",
                leave.id,
            )
        vals = {"state": "refuse"}
        if actor:
            vals["second_approver_id"] = actor.id
        if reason and "report_note" in leave._fields:
            vals["report_note"] = reason
        leave.sudo().write(vals)

    def _apply_leave_full_approver_approve(self, leave, user):
        """Full Approver: complete every remaining leave step without Manager gate."""
        actor = self._approver_employee(user)
        try:
            working = leave.with_user(user).with_company(leave.company_id)
            working.action_approve()
            working.invalidate_recordset(["state"])
            if working.state == "validate1":
                working.action_approve()
            return working
        except (UserError, ValidationError, AccessDenied):
            _logger.info(
                "Full Approver leave approve via rights failed leave_id=%s; applying sudo full validate",
                leave.id,
            )
        leave = leave.sudo().with_company(leave.company_id)
        if leave.state == "confirm" and self._leave_validation_type(leave) == "both" and actor:
            leave.write({"state": "validate1", "first_approver_id": actor.id})
        if leave.state in ("confirm", "validate1"):
            if leave.state == "confirm" and actor and "first_approver_id" in leave._fields:
                leave.write({"first_approver_id": actor.id})
            if hasattr(leave, "_action_validate"):
                leave._action_validate(check_state=False)
            else:
                vals = {"state": "validate"}
                if actor and self._leave_validation_type(leave) == "both":
                    vals["second_approver_id"] = actor.id
                leave.write(vals)
        return leave

    def _leave_team_payload(self, leave):
        parent = leave.employee_id.parent_id
        leave_manager = leave.employee_id.leave_manager_id
        first = leave.first_approver_id
        second = leave.second_approver_id
        return {
            "id": leave.id,
            "employee": leave.employee_id.name or "",
            "employee_id": leave.employee_id.id,
            "type": leave.holiday_status_id.name or "",
            "reason": leave.name or "",
            "date_from": fields.Date.to_string(leave.request_date_from) if leave.request_date_from else None,
            "date_to": fields.Date.to_string(leave.request_date_to) if leave.request_date_to else None,
            "hour_from": round(leave.request_hour_from, 4) if leave.request_unit_hours else None,
            "hour_to": round(leave.request_hour_to, 4) if leave.request_unit_hours else None,
            "days": round(leave.number_of_days or 0.0, 2),
            "state": leave.state,
            "validation_type": self._leave_validation_type(leave),
            "manager_id": parent.id if parent else None,
            "manager": parent.name if parent else "",
            "leave_manager_id": leave_manager.id if leave_manager else None,
            "leave_manager": leave_manager.name if leave_manager else "",
            "first_approver_id": first.id if first else None,
            "first_approver": first.name if first else "",
            "second_approver_id": second.id if second else None,
            "second_approver": second.name if second else "",
        }

    def _extra_hours_payload(self, approval):
        hours = approval.extra_hours or 0.0
        minutes_total = int(round(abs(hours) * 60))
        return {
            "id": approval.id,
            "employee_id": approval.employee_id.id,
            "employee_name": approval.employee_id.name or "",
            "employee": approval.employee_id.name or "",
            "category": _("Extra hours"),
            "reason": "",
            "date": fields.Date.to_string(approval.date) if approval.date else None,
            "date_from": fields.Date.to_string(approval.date) if approval.date else None,
            "date_to": fields.Date.to_string(approval.date) if approval.date else None,
            "extra_hours": round(hours, 4),
            "extra_hours_display": "%02d:%02d" % (minutes_total // 60, minutes_total % 60),
            "hours": round(hours, 4),
            "state": approval.state,
        }

    @http.route(
        "/anabtawi/mobile/manager/summary",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def manager_summary(self, **kwargs):
        employee, user, _token, error = self._require_employee()
        if error:
            return error
        team_ids = self._team_employee_ids(employee)
        pending_leaves = request.env["hr.leave"].sudo().search_count(
            self._pending_leave_domain_for_user(user)
        )
        pending_extra = 0
        if "hr.attendance.extra.hours.approval" in request.env:
            pending_extra = request.env["hr.attendance.extra.hours.approval"].sudo().search_count(
                [
                    ("manager_id", "=", employee.id),
                    ("state", "=", "waiting"),
                ]
            )
        is_officer = self._is_time_off_officer(user)
        is_full_approver = self._is_time_off_full_approver(user)
        pending_advances = self._pending_advance_count_for_user(user)
        is_manager = (
            bool(team_ids)
            or pending_extra > 0
            or pending_leaves > 0
            or pending_advances > 0
            or is_officer
            or is_full_approver
            or self._user_is_advance_approver(user)
        )
        return _json({
            "status": "ok",
            "is_manager": is_manager,
            "team_size": len(team_ids),
            "pending_leaves": pending_leaves,
            "pending_overtime": pending_extra,
            "pending_extra_hours": pending_extra,
            "pending_advances": pending_advances,
        })

    @http.route(
        "/anabtawi/mobile/manager/leaves/pending",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def manager_leaves_pending(self, **kwargs):
        _employee, user, _token, error = self._require_employee()
        if error:
            return error
        leaves = self._pending_leaves_for_user(user)
        return _json({
            "status": "ok",
            "records": [self._leave_team_payload(leave) for leave in leaves],
        })

    @http.route(
        "/anabtawi/mobile/manager/leaves/decision",
        type="http", auth="public", methods=["POST"], csrf=False,
    )
    def manager_leaves_decision(self, **kwargs):
        _employee, user, _token, error = self._require_employee()
        if error:
            return error
        data = _payload()
        try:
            leave_id = int(data.get("id") or 0)
        except (TypeError, ValueError):
            return _error("invalid_request", _("A valid leave request is required."), 422)
        action = (data.get("action") or "").strip()
        if action not in ("approve", "refuse"):
            return _error("invalid_request", _("Choose approve or refuse."), 422)
        leave = request.env["hr.leave"].sudo().browse(leave_id).exists()
        if not leave or not self._user_can_act_on_leave(user, leave):
            return _error("not_found", _("This leave request is not assigned to you."), 404)
        if leave.state not in ("confirm", "validate1"):
            return _error("already_handled", _("This request was already handled."), 409)
        try:
            vtype = self._leave_validation_type(leave)
            is_full = self._is_time_off_full_approver(user)
            is_parent_first = (
                not is_full
                and leave.state == "confirm"
                and vtype in ("manager", "both")
                and self._is_leave_line_manager(user, leave)
            )
            is_hr_second = (
                not is_full
                and leave.state == "validate1"
                and vtype == "both"
                and self._is_leave_hr_responsible(user, leave)
            )
            if action == "approve" and is_full:
                leave = self._apply_leave_full_approver_approve(leave, user)
            elif action == "refuse" and is_full:
                reason = (data.get("reason") or "").strip()
                try:
                    leave_user = leave.with_user(user).with_company(leave.company_id)
                    if reason and "report_note" in leave_user._fields:
                        leave_user.write({"report_note": reason})
                    leave_user.action_refuse()
                except (UserError, ValidationError, AccessDenied):
                    vals = {"state": "refuse"}
                    if reason and "report_note" in leave._fields:
                        vals["report_note"] = reason
                    leave.sudo().write(vals)
            elif action == "approve" and is_parent_first:
                leave = self._apply_leave_parent_approve(leave, user, leave.employee_id.parent_id)
            elif action == "refuse" and is_parent_first:
                reason = (data.get("reason") or "").strip()
                try:
                    leave_user = leave.with_user(user).with_company(leave.company_id)
                    if reason and "report_note" in leave_user._fields:
                        leave_user.write({"report_note": reason})
                    leave_user.action_refuse()
                except (UserError, ValidationError, AccessDenied):
                    vals = {"state": "refuse", "first_approver_id": leave.employee_id.parent_id.id}
                    if reason and "report_note" in leave._fields:
                        vals["report_note"] = reason
                    leave.sudo().write(vals)
            elif action == "approve" and is_hr_second:
                leave = self._apply_leave_hr_responsible_approve(leave, user)
            elif action == "refuse" and is_hr_second:
                self._apply_leave_hr_responsible_refuse(leave, user, (data.get("reason") or "").strip())
                leave.invalidate_recordset(["state"])
            else:
                leave = leave.with_user(user).with_company(leave.company_id)
                if action == "approve":
                    if hasattr(leave, "action_approve"):
                        leave.action_approve()
                    elif hasattr(leave, "action_validate"):
                        leave.action_validate()
                    else:
                        leave.write({"state": "validate"})
                else:
                    reason = (data.get("reason") or "").strip()
                    if reason and "report_note" in leave._fields:
                        leave.write({"report_note": reason})
                    elif reason and leave.name:
                        leave.write({"name": "%s\n[%s] %s" % (leave.name, _("Refuse reason"), reason)})
                    if hasattr(leave, "action_refuse"):
                        leave.action_refuse()
                    else:
                        leave.write({"state": "refuse"})
        except (UserError, ValidationError) as exc:
            return _error("validation_error", exc.args[0] if exc.args else str(exc), 422)
        except Exception:
            _logger.exception("Manager leave decision failed leave_id=%s action=%s", leave_id, action)
            return _error("server_error", _("The leave decision could not be saved."), 500)
        return _json({"status": "ok", "state": leave.state})

    @http.route(
        "/anabtawi/mobile/manager/overtime/pending",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def manager_overtime_pending(self, **kwargs):
        """Compatibility alias: team Extra Hours waiting for manager approval."""
        return self.extra_hours_pending(**kwargs)

    @http.route(
        "/anabtawi/mobile/manager/overtime/decision",
        type="http", auth="public", methods=["POST"], csrf=False,
    )
    def manager_overtime_decision(self, **kwargs):
        """Compatibility alias for Extra Hours decide using action approve/refuse."""
        employee, user, _token, error = self._require_employee()
        if error:
            return error
        data = _payload()
        try:
            approval_id = int(data.get("id") or 0)
        except (TypeError, ValueError):
            return _error("invalid_request", _("A valid request is required."), 422)
        action = (data.get("action") or data.get("decision") or "").strip()
        decision = "approve" if action == "approve" else "refuse" if action == "refuse" else ""
        if decision not in ("approve", "refuse"):
            return _error("invalid_request", _("Choose approve or refuse."), 422)
        approval = request.env["hr.attendance.extra.hours.approval"].sudo().browse(approval_id).exists()
        if not approval or approval.manager_id != employee:
            return _error("not_found", _("This extra hours request is not assigned to you."), 404)
        try:
            approval._decide("approved" if decision == "approve" else "refused", user)
        except (UserError, ValidationError) as exc:
            return _error("validation_error", exc.args[0] if exc.args else str(exc), 422)
        return _json({"status": "ok", "state": approval.state, "record": self._extra_hours_payload(approval)})

    @http.route(
        "/anabtawi/mobile/extra-hours/pending",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def extra_hours_pending(self, **kwargs):
        employee, _user, _token, error = self._require_employee()
        if error:
            return error
        data = _payload()
        employee_name = (kwargs.get("employee") or data.get("employee") or "").strip()
        domain = [
            ("manager_id", "=", employee.id),
            ("state", "=", "waiting"),
        ]
        if employee_name:
            domain.append(("employee_id.name", "ilike", employee_name))
        approvals = request.env["hr.attendance.extra.hours.approval"].sudo().search(
            domain,
            order="date desc, id desc",
            limit=50,
        )
        return _json({
            "status": "ok",
            "records": [self._extra_hours_payload(approval) for approval in approvals],
        })

    @http.route(
        "/anabtawi/mobile/extra-hours/decide",
        type="http", auth="public", methods=["POST"], csrf=False,
    )
    def extra_hours_decide(self, **kwargs):
        employee, user, _token, error = self._require_employee()
        if error:
            return error
        data = _payload()
        try:
            approval_id = int(data.get("id") or 0)
        except (TypeError, ValueError):
            return _error("invalid_request", _("A valid request is required."), 422)
        decision = (data.get("decision") or "").strip()
        if decision not in ("approve", "refuse"):
            return _error("invalid_request", _("Choose approve or refuse."), 422)
        approval = request.env["hr.attendance.extra.hours.approval"].sudo().browse(approval_id).exists()
        if not approval or approval.manager_id != employee:
            return _error("not_found", _("This extra hours request is not assigned to you."), 404)
        try:
            approval._decide("approved" if decision == "approve" else "refused", user)
        except (UserError, ValidationError) as exc:
            return _error("validation_error", exc.args[0] if exc.args else str(exc), 422)
        return _json({"status": "ok", "record": self._extra_hours_payload(approval)})

    @http.route(
            "/anabtawi/mobile/payslips/list",
            type="http", auth="public", methods=["GET"], csrf=False,
        )
    def payslip_list(self, **kwargs):
        employee, _user, _token, error = self._require_employee()
        if error:
            return error

        records = request.env["hr.payslip"].sudo().search(
            [
                ("employee_id", "=", employee.id),
                ("state", "in", ["validated", "paid"]),
            ],
            order="date_to desc, id desc",
            limit=50,
        )

        return _json({
            "status": "ok",
            "records": [
                {
                    "id": payslip.id,
                    "number": payslip.name or f"PAY/{payslip.id}",
                    "name": payslip.name or _("Payslip"),
                    "date_from": fields.Date.to_string(payslip.date_from) if payslip.date_from else None,
                    "date_to": fields.Date.to_string(payslip.date_to) if payslip.date_to else None,
                    "net_wage": round(payslip.net_wage or 0.0, 2) if hasattr(payslip, "net_wage") else 0.0,
                    "basic_wage": round(payslip.basic_wage or 0.0, 2) if hasattr(payslip, "basic_wage") else 0.0,
                    "state": payslip.state,
                }
                for payslip in records
            ],
        })

    @http.route(
            "/anabtawi/mobile/payslips/download",
            type="http", auth="public", methods=["GET"], csrf=False,
        )
    def payslip_download(self, **kwargs):
        employee, _user, _token, error = self._require_employee()
        if error:
            return error

        data = _payload()
        try:
            payslip_id = int(kwargs.get("id") or data.get("id") or 0)
        except (TypeError, ValueError):
            return _error("invalid_request", _("Valid payslip ID is required."), 400)

        if not payslip_id:
            return _error("invalid_request", _("Valid payslip ID is required."), 400)

        payslip = request.env["hr.payslip"].sudo().search(
            [
                ("id", "=", payslip_id),
                ("employee_id", "=", employee.id),
                ("state", "in", ["validated", "paid"]),
            ],
            limit=1,
        )

        if not payslip:
            return _error("not_found", _("Payslip not found or access denied."), 404)

        # Odoo 19: dotted strings are resolved via env.ref(). Using the QWeb template
        # xmlid (hr_payroll.report_payslip) hits ir.ui.view and PDF render fails.
        # Pass the ir.actions.report id (or action xmlid) instead.
        report = request.env.ref("hr_payroll.action_report_payslip", raise_if_not_found=False)
        if not report:
            report = request.env["ir.actions.report"].sudo().search(
                [("model", "=", "hr.payslip"), ("report_type", "=", "qweb-pdf")],
                order="id",
                limit=1,
            )
        if not report:
            return _error("pdf_failed", _("Payslip PDF report is not available."), 500)

        try:
            pdf_content, _format = report.sudo()._render_qweb_pdf(report.id, [payslip.id])
        except Exception:
            _logger.exception("Failed to render PDF for payslip_id=%s report_id=%s", payslip.id, report.id)
            return _error("pdf_failed", _("Could not generate payslip PDF."), 500)

        if not pdf_content:
            return _error("pdf_failed", _("Could not generate payslip PDF."), 500)

        filename = "Payslip_%s.pdf" % (payslip.name or payslip.id)
        headers = [
            ("Content-Type", "application/pdf"),
            ("Content-Disposition", content_disposition(filename)),
            ("Content-Length", str(len(pdf_content))),
        ]
        return request.make_response(pdf_content, headers=headers)

    def _employee_advance_available(self):
        return (
            "approval.request" in request.env
            and "advance_employee_id" in request.env["approval.request"]._fields
        )

    def _ensure_employee_advance_category(self, employee):
        Category = request.env["approval.category"].sudo()
        if "approval_type" not in Category._fields:
            return Category.browse()
        domain = [
            ("approval_type", "=", "employee_advance"),
            ("active", "=", True),
        ]
        if "company_id" in Category._fields and employee.company_id:
            domain.append(("company_id", "in", [False, employee.company_id.id]))
        category = Category.search(domain, limit=1)
        if category:
            return category
        if hasattr(Category, "_ensure_employee_advance_categories"):
            Category._ensure_employee_advance_categories(
                companies=employee.company_id if employee.company_id else None
            )
            return Category.search(domain, limit=1)
        return Category.browse()

    def _advance_payload(self, approval):
        currency = approval.company_id.currency_id if approval.company_id else False
        return {
            "id": approval.id,
            "name": approval.name or "",
            "employee": approval.advance_employee_id.name if approval.advance_employee_id else (
                approval.request_owner_id.name if approval.request_owner_id else ""
            ),
            "employee_id": approval.advance_employee_id.id if approval.advance_employee_id else None,
            "amount": round(approval.amount or 0.0, 3),
            "reason": approval.advance_reason or "",
            "state": approval.request_status,
            "currency": currency.name if currency else "",
            "input_type_id": approval.advance_input_type_id.id if approval.advance_input_type_id else None,
            "input_type": approval.advance_input_type_id.name if approval.advance_input_type_id else "",
            "duration_type": approval.advance_duration_type or "",
            "monthly_amount": round(approval.advance_monthly_amount or 0.0, 3),
            "total_amount": round(approval.advance_total_amount or 0.0, 3),
            "date_start": fields.Date.to_string(approval.advance_date_start) if approval.advance_date_start else None,
            "salary_attachment_id": approval.advance_salary_attachment_id.id if approval.advance_salary_attachment_id else None,
        }

    def _pending_advance_request_ids_for_user(self, user):
        """Requests where THIS user's own approver line is still waiting.

        Matching user_id and status separately on approver_ids can keep showing a
        request after the current user already approved (another approver still pending).
        """
        if not self._employee_advance_available():
            return []
        Approver = request.env["approval.approver"].sudo()
        return Approver.search(
            [
                ("user_id", "=", user.id),
                ("status", "in", ["new", "pending"]),
                ("request_id.approval_type", "=", "employee_advance"),
                ("request_id.request_status", "=", "pending"),
            ]
        ).mapped("request_id").ids

    def _user_is_advance_approver(self, user):
        return bool(self._pending_advance_request_ids_for_user(user))

    def _pending_advance_count_for_user(self, user):
        return len(self._pending_advance_request_ids_for_user(user))

    def _pending_advances_for_user(self, user, limit=50):
        if not self._employee_advance_available():
            return request.env["approval.request"]
        ids = self._pending_advance_request_ids_for_user(user)
        if not ids:
            return request.env["approval.request"]
        return request.env["approval.request"].sudo().search(
            [("id", "in", ids)],
            order="id desc",
            limit=limit,
        )

    def _user_can_act_on_advance(self, user, approval):
        if not approval or not approval._is_employee_advance():
            return False
        if approval.request_status != "pending":
            return False
        return bool(
            approval.approver_ids.filtered(
                lambda a: a.user_id.id == user.id and a.status in ("new", "pending")
            )
        )

    def _default_advance_input_type(self):
        """Salary Advances (SALADV) — fixed default for Employee App approvals."""
        if "hr.payslip.input.type" not in request.env:
            return request.env["hr.payslip.input.type"]
        InputType = request.env["hr.payslip.input.type"].sudo()
        input_type = InputType.search(
            [("code", "=", "com_lon"), ("available_in_attachments", "=", True)],
            limit=1,
        )
        if not input_type:
            input_type = InputType.search([("code", "=", "com_lon")], limit=1)
        if not input_type:
            input_type = InputType.search([("name", "ilike", "company loan")], limit=1)
        return input_type

    def _write_advance_salary_fields(self, approval, data):
        vals = {}
        if "input_type_id" in data and data.get("input_type_id") not in (None, ""):
            try:
                vals["advance_input_type_id"] = int(data.get("input_type_id"))
            except (TypeError, ValueError) as exc:
                raise UserError(_("A valid salary input type is required.")) from exc
        elif not approval.advance_input_type_id:
            default_type = self._default_advance_input_type()
            if default_type:
                vals["advance_input_type_id"] = default_type.id
        if data.get("duration_type") in ("one", "limited", "unlimited"):
            vals["advance_duration_type"] = data.get("duration_type")
        monthly = _as_float(data.get("monthly_amount"))
        if monthly is not None:
            vals["advance_monthly_amount"] = monthly
        total = _as_float(data.get("total_amount"))
        if total is not None:
            vals["advance_total_amount"] = total
        date_start = (data.get("date_start") or "").strip()
        if date_start:
            vals["advance_date_start"] = date_start
        if vals:
            approval.sudo().write(vals)

    @http.route(
        "/anabtawi/mobile/advance/list",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def advance_list(self, **kwargs):
        employee, user, _token, error = self._require_employee()
        if error:
            return error
        if not self._employee_advance_available():
            return _json({"status": "ok", "records": []})
        Approval = request.env["approval.request"].sudo()
        approvals = Approval.search(
            [
                ("approval_type", "=", "employee_advance"),
                "|",
                ("advance_employee_id", "=", employee.id),
                ("request_owner_id", "=", user.id),
            ],
            order="id desc",
            limit=50,
        )
        return _json({
            "status": "ok",
            "records": [self._advance_payload(item) for item in approvals],
        })

    @http.route(
        "/anabtawi/mobile/advance/create",
        type="http", auth="public", methods=["POST"], csrf=False,
    )
    def advance_create(self, **kwargs):
        employee, user, _token, error = self._require_employee()
        if error:
            return error
        if not self._employee_advance_available():
            return _error("unavailable", _("Loan is not installed on this database."), 503)
        data = _payload()
        amount = _as_float(data.get("amount"))
        reason = (data.get("reason") or "").strip()
        duration_type = (data.get("duration_type") or "").strip()
        monthly = _as_float(data.get("monthly_amount"))
        date_start = (data.get("date_start") or "").strip()
        if amount is None or amount <= 0:
            return _error("invalid_request", _("Enter a requested amount greater than zero."), 422)
        if not reason:
            return _error("invalid_request", _("A reason is required."), 422)
        if duration_type not in ("one", "limited", "unlimited"):
            return _error("invalid_request", _("Choose a loan duration."), 422)
        if monthly is None or monthly <= 0:
            return _error("invalid_request", _("Enter a monthly amount greater than zero."), 422)
        if not date_start:
            return _error("invalid_request", _("A start date is required."), 422)
        # Limited loans: total amount is always the requested amount.
        if duration_type == "limited" and monthly > amount:
            return _error(
                "invalid_request",
                _("Monthly amount cannot be greater than the requested amount."),
                422,
            )
        category = self._ensure_employee_advance_category(employee)
        if not category:
            return _error("unavailable", _("Loan approval type is not configured."), 503)
        default_type = self._default_advance_input_type()
        vals = {
            "name": _("Loan — %s") % (employee.name or user.name),
            "category_id": category.id,
            "request_owner_id": user.id,
            "company_id": employee.company_id.id or category.company_id.id,
            "amount": amount,
            "advance_employee_id": employee.id,
            "advance_reason": reason,
            "advance_duration_type": duration_type,
            "advance_monthly_amount": monthly,
            "advance_date_start": date_start,
        }
        if default_type:
            vals["advance_input_type_id"] = default_type.id
        if duration_type == "limited":
            vals["advance_total_amount"] = amount
        Approval = request.env["approval.request"].sudo()
        try:
            with request.env.cr.savepoint():
                approval = Approval.create(vals)
                approval.action_confirm()
        except (UserError, ValidationError) as exc:
            return _error("validation_error", exc.args[0] if exc.args else str(exc), 422)
        except Exception:
            _logger.exception("Employee advance create failed employee_id=%s", employee.id)
            return _error("server_error", _("The loan request could not be created."), 500)
        return _json({
            "status": "ok",
            "request_id": approval.id,
            "state": approval.request_status,
            "record": self._advance_payload(approval),
        }, 201)

    @http.route(
        "/anabtawi/mobile/advance/input-types",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def advance_input_types(self, **kwargs):
        _employee, _user, _token, error = self._require_employee()
        if error:
            return error
        if "hr.payslip.input.type" not in request.env:
            return _json({"status": "ok", "records": []})
        InputType = request.env["hr.payslip.input.type"].sudo()
        domain = []
        if "available_in_attachments" in InputType._fields:
            domain.append(("available_in_attachments", "=", True))
        records = InputType.search(domain, order="name")
        return _json({
            "status": "ok",
            "records": [{"id": item.id, "name": item.name or "", "code": item.code or ""} for item in records],
        })

    @http.route(
        "/anabtawi/mobile/manager/advances/pending",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def manager_advances_pending(self, **kwargs):
        _employee, user, _token, error = self._require_employee()
        if error:
            return error
        advances = self._pending_advances_for_user(user)
        return _json({
            "status": "ok",
            "records": [self._advance_payload(item) for item in advances],
        })

    @http.route(
        "/anabtawi/mobile/manager/advances/decision",
        type="http", auth="public", methods=["POST"], csrf=False,
    )
    def manager_advances_decision(self, **kwargs):
        _employee, user, _token, error = self._require_employee()
        if error:
            return error
        if not self._employee_advance_available():
            return _error("unavailable", _("Loan is not installed on this database."), 503)
        data = _payload()
        try:
            approval_id = int(data.get("id") or 0)
        except (TypeError, ValueError):
            return _error("invalid_request", _("A valid advance request is required."), 422)
        action = (data.get("action") or "").strip()
        if action not in ("approve", "refuse"):
            return _error("invalid_request", _("Choose approve or refuse."), 422)
        approval = request.env["approval.request"].sudo().browse(approval_id).exists()
        if not approval or not self._user_can_act_on_advance(user, approval):
            return _error("not_found", _("This advance request is not assigned to you."), 404)
        try:
            # Loan salary fields are set by the employee on create; managers only decide.
            approval = approval.with_user(user)
            if action == "approve":
                approval.action_approve()
            else:
                if hasattr(approval, "action_refuse"):
                    approval.action_refuse()
                else:
                    approval.write({"request_status": "refused"})
        except (UserError, ValidationError) as exc:
            return _error("validation_error", exc.args[0] if exc.args else str(exc), 422)
        except Exception:
            _logger.exception("Manager advance decision failed id=%s action=%s", approval_id, action)
            return _error("server_error", _("The loan decision could not be saved."), 500)
        return _json({
            "status": "ok",
            "state": approval.request_status,
            "record": self._advance_payload(approval.sudo()),
        })

    @http.route(
            "/anabtawi/mobile/app/check_update",
            type="http", auth="public", methods=["GET"], csrf=False, sitemap=False,
        )
    def check_app_update(self, **kwargs):
        config = request.env["ir.config_parameter"].sudo()
        latest_version = config.get_param("anabtawi_mobile.latest_version")
        if not latest_version:
            config.set_param("anabtawi_mobile.latest_version", "1.2.0")
            latest_version = "1.2.0"

        min_version = config.get_param("anabtawi_mobile.min_version", "1.0.0")
        update_message = config.get_param(
            "anabtawi_mobile.update_message",
            _("A new version of the Anabtawi Employee App (v1.2.0) with Payslip support is available. Please update to continue.")
        )
        download_url = config.get_param(
            "anabtawi_mobile.download_url",
            "/anabtawi/mobile/apk/download"
        )
        force_update = config.get_param("anabtawi_mobile.force_update", "False").lower() in ("true", "1", "yes")

        return _json({
            "status": "ok",
            "latest_version": latest_version,
            "min_version": min_version,
            "update_message": update_message,
            "download_url": download_url,
            "force_update": force_update,
        })

    def _employee_messages_available(self):
        Channel = request.env.get("discuss.channel")
        if Channel is None:
            return False
        return hasattr(Channel, "_anabtawi_get_or_create_employee_hr_channel")

    def _employee_hr_channel(self, employee, create=False):
        Channel = request.env["discuss.channel"].sudo()
        if create:
            return Channel._anabtawi_get_or_create_employee_hr_channel(employee)
        return Channel.search([
            ("channel_type", "=", "employee_hr"),
            ("employee_id", "=", employee.id),
        ], limit=1)

    def _mail_message_attachments(self, mail_message):
        return request.env["ir.attachment"].sudo().search([
            ("res_model", "=", "mail.message"),
            ("res_id", "=", mail_message.id),
        ])

    def _strip_html_to_text(self, html_value):
        raw = html_value or ""
        text = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
        text = re.sub(r"</p\s*>", "\n", text, flags=re.I)
        text = re.sub(r"<[^>]+>", "", text)
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    def _parse_hr_message_body(self, plain_body):
        """Strip legacy leading 'Category: Name' line from older posts."""
        text = (plain_body or "").strip()
        match = re.match(r"^Category:\s*.+\s*\n+([\s\S]*)$", text, flags=re.I)
        if match:
            return match.group(1).strip()
        return text

    def _discuss_message_payload(self, mail_message, employee):
        plain = self._strip_html_to_text(mail_message.body)
        body = self._parse_hr_message_body(plain) or plain
        author_partner = mail_message.author_id
        employee_partner = employee.user_id.partner_id if employee.user_id else False
        is_mine = bool(author_partner and employee_partner and author_partner.id == employee_partner.id)
        attachments = self._mail_message_attachments(mail_message)
        hr_user = employee.hr_responsible_id
        return {
            "id": mail_message.id,
            "body": body,
            "state": "read" if not is_mine else "new",
            "hr_responsible": hr_user.name if hr_user else "",
            "create_date": fields.Datetime.to_string(mail_message.date or mail_message.create_date),
            "author": author_partner.name if author_partner else "",
            "author_id": author_partner.id if author_partner else None,
            "is_mine": is_mine,
            "channel_id": mail_message.res_id if mail_message.model == "discuss.channel" else None,
            "has_attachment": bool(attachments),
            "attachments": [
                {
                    "id": item.id,
                    "name": item.name or "",
                    "mimetype": item.mimetype or "",
                }
                for item in attachments
            ],
        }

    @http.route(
        "/anabtawi/mobile/hr-messages/categories",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def hr_message_categories(self, **kwargs):
        """Categories retired; keep route for older app builds."""
        _employee, _user, _token, error = self._require_employee()
        if error:
            return error
        return _json({"status": "ok", "records": []})

    @http.route(
        "/anabtawi/mobile/hr-messages/list",
        type="http", auth="public", methods=["GET"], csrf=False,
    )
    def hr_message_list(self, **kwargs):
        employee, user, _token, error = self._require_employee()
        if error:
            return error
        if not self._employee_messages_available():
            return _error("unavailable", _("Employees Messages is not installed on this database."), 503)
        channel = self._employee_hr_channel(employee, create=False)
        if not channel:
            return _json({
                "status": "ok",
                "channel_id": None,
                "hr_responsible": employee.hr_responsible_id.name if employee.hr_responsible_id else "",
                "records": [],
            })
        MailMessage = request.env["mail.message"].sudo()
        messages = MailMessage.search([
            ("model", "=", "discuss.channel"),
            ("res_id", "=", channel.id),
            ("message_type", "in", ["comment", "email"]),
        ], order="date asc, id asc", limit=200)
        return _json({
            "status": "ok",
            "channel_id": channel.id,
            "hr_responsible": employee.hr_responsible_id.name if employee.hr_responsible_id else "",
            "records": [self._discuss_message_payload(item, employee) for item in messages],
        })

    @http.route(
        "/anabtawi/mobile/hr-messages/create",
        type="http", auth="public", methods=["POST"], csrf=False,
    )
    def hr_message_create(self, **kwargs):
        employee, user, _token, error = self._require_employee()
        if error:
            return error
        if not self._employee_messages_available():
            return _error("unavailable", _("Employees Messages is not installed on this database."), 503)
        data = _payload()
        body = (data.get("body") or "").strip()
        if not body:
            return _error("invalid_request", _("Please write a message."), 422)
        if not employee.sudo().hr_responsible_id:
            return _error(
                "invalid_request",
                _("No HR Responsible is set on your employee profile. Contact HR."),
                422,
            )
        att_name, att_mimetype, att_datas = _parse_attachment_payload(data)
        if att_datas:
            try:
                att_datas, _raw = _decoded_attachment_bytes(att_datas)
            except ValueError as exc:
                if str(exc) == "too_large":
                    return _error(
                        "attachment_too_large",
                        _("The attachment must be 10 MB or smaller."),
                        422,
                    )
                return _error("invalid_attachment", _("The attachment could not be read."), 422)
            if not att_name:
                att_name = "attachment"

        try:
            with request.env.cr.savepoint():
                channel = self._employee_hr_channel(employee, create=True)
                attachment_ids = []
                if att_datas:
                    attachment = request.env["ir.attachment"].sudo().create({
                        "name": att_name,
                        "datas": att_datas,
                        "res_model": "discuss.channel",
                        "res_id": channel.id,
                        "type": "binary",
                        "mimetype": att_mimetype or "application/octet-stream",
                    })
                    attachment_ids = [attachment.id]
                # Post with the employee partner as author (works for portal users).
                body_html = Markup("<br/>").join(
                    html_escape(line) for line in body.split("\n")
                )
                post_body = Markup("<p>%s</p>") % body_html
                mail_message = channel.sudo().message_post(
                    body=post_body,
                    message_type="comment",
                    subtype_xmlid="mail.mt_comment",
                    author_id=user.partner_id.id,
                    attachment_ids=attachment_ids,
                )
                # Re-link attachments onto the mail.message for chatter/download.
                if attachment_ids:
                    request.env["ir.attachment"].sudo().browse(attachment_ids).write({
                        "res_model": "mail.message",
                        "res_id": mail_message.id,
                    })
        except (UserError, ValidationError) as exc:
            return _error("validation_error", exc.args[0] if exc.args else str(exc), 422)
        except Exception:
            _logger.exception("HR message create failed employee_id=%s", employee.id)
            return _error("server_error", _("The message could not be sent."), 500)
        return _json({
            "status": "ok",
            "message_id": mail_message.id,
            "channel_id": channel.id,
            "record": self._discuss_message_payload(mail_message, employee),
        }, 201)

    @http.route(
            "/anabtawi/mobile/apk/download",
            type="http", auth="public", methods=["GET"], csrf=False, sitemap=False,
        )
    def apk_download(self, **kwargs):
        module_path = os.path.dirname(os.path.dirname(__file__))
        apk_path = os.path.join(module_path, "static", "apk", "employee_app_latest.apk")
        if not os.path.exists(apk_path):
            return request.make_response("APK file not found on server.", status=404)

        with open(apk_path, "rb") as file:
            apk_bytes = file.read()

        filename = "Employee-App-v1.2.0-with-payslip.apk"
        headers = [
            ("Content-Type", "application/vnd.android.package-archive"),
            ("Content-Disposition", f'attachment; filename="{filename}"'),
            ("Content-Length", str(len(apk_bytes))),
            ("Cache-Control", "no-cache"),
        ]
        return request.make_response(apk_bytes, headers=headers)

    @http.route(["/pwa", "/mobile/app"], type="http", auth="public", csrf=False)
    def pwa_index(self, **kwargs):
        pwa_path = os.path.join(os.path.dirname(__file__), "../static/pwa/index.html")
        if os.path.exists(pwa_path):
            with open(pwa_path, "r", encoding="utf-8") as f:
                content = f.read()
            return request.make_response(content, [("Content-Type", "text/html; charset=utf-8")])
        return _error("not_found", _("PWA application files not found."), 404)
