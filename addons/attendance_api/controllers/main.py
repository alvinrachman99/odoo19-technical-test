import json
import logging
import math
import re
from datetime import date, datetime, time, timedelta, timezone

from odoo import http
from odoo.exceptions import AccessError, ValidationError
from odoo.http import request

_logger = logging.getLogger(__name__)

# API keys with no scope (the ones created from the user preferences) are
# accepted, as well as keys generated with this specific scope, which can then
# not be used for XML-RPC/JSON-RPC.
API_KEY_SCOPE = 'attendance_api'

BEARER_RE = re.compile(r'^bearer\s+(\S+)\s*$', re.IGNORECASE)
DATE_ONLY_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')

TIPE_ALIASES = {
    'check_in': 'check_in',
    'check in': 'check_in',
    'checkin': 'check_in',
    'check_out': 'check_out',
    'check out': 'check_out',
    'checkout': 'check_out',
}
REQUIRED_FIELDS = ('nama', 'tanggal', 'tipe', 'longitude', 'latitude')


class ApiError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _json(code, message, **extra):
    payload = {'code': code, 'message': message, **extra}
    headers = []
    if code == 401:
        headers.append(('WWW-Authenticate', 'Bearer'))
    return request.make_json_response(payload, headers=headers, status=code)


def _parse_datetime(value, field_name, end_of_day=False):
    """Parse a date or datetime string and return a naive UTC datetime.

    Accepted formats: ``YYYY-MM-DD``, ``YYYY-MM-DD HH:MM[:SS]``, ISO 8601 with
    ``T`` and an optional offset or ``Z``. Values without an offset are
    interpreted as UTC. With ``end_of_day``, a date-only value becomes the
    first instant of the next day (used as an exclusive upper bound).
    Returns ``(datetime, is_date_only)``.
    """
    if not isinstance(value, str) or not value.strip():
        raise ApiError(400, f"'{field_name}' must be a non-empty date string")
    value = value.strip()
    if DATE_ONLY_RE.match(value):
        try:
            day = date.fromisoformat(value)
        except ValueError:
            raise ApiError(400, f"Invalid date for '{field_name}': {value!r}. Expected YYYY-MM-DD") from None
        if end_of_day:
            day += timedelta(days=1)
        return datetime.combine(day, time.min), True
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ApiError(
            400,
            f"Invalid datetime for '{field_name}': {value!r}. "
            "Expected YYYY-MM-DD, YYYY-MM-DD HH:MM:SS or ISO 8601",
        ) from None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed.replace(microsecond=0), False


def _parse_coordinate(value, field_name, bound):
    # bool is a subclass of int: reject it explicitly
    if isinstance(value, bool) or value is None:
        raise ApiError(400, f"'{field_name}' must be a number")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ApiError(400, f"'{field_name}' must be a number") from None
    if not math.isfinite(number) or not -bound <= number <= bound:
        raise ApiError(400, f"'{field_name}' must be between -{bound} and {bound}")
    return number


class AttendanceApiController(http.Controller):

    def _authenticate(self):
        """Validate ``Authorization: Bearer <key>`` against res.users.apikeys
        and switch the request environment to the key owner."""
        if not request.db:
            raise ApiError(503, "No database selected")
        header = request.httprequest.headers.get('Authorization', '')
        match = BEARER_RE.match(header)
        if not match:
            raise ApiError(401, "Missing or malformed Authorization header, expected 'Bearer <api key>'")
        uid = request.env['res.users.apikeys']._check_credentials(scope=API_KEY_SCOPE, key=match.group(1))
        if not uid:
            _logger.info("Attendance API: invalid API key from %s", request.httprequest.remote_addr)
            raise ApiError(401, "Invalid or expired API key")
        request.update_env(user=uid)

    def _handle(self, handler):
        try:
            self._authenticate()
            return handler()
        except ApiError as e:
            return _json(e.code, e.message)
        except AccessError:
            return _json(403, "The API key owner is not allowed to access attendance records")
        except ValidationError as e:
            return _json(400, str(e.args[0]) if e.args else "Validation error")

    @http.route('/api/attendance', type='http', auth='none', methods=['GET'], csrf=False, save_session=False)
    def attendance_list(self, **params):
        return self._handle(lambda: self._attendance_list(params))

    @http.route('/api/attendance', type='http', auth='none', methods=['POST'], csrf=False, save_session=False)
    def attendance_create(self, **params):
        return self._handle(self._attendance_create)

    def _attendance_list(self, params):
        domain = []
        start = end = None
        if params.get('start_date'):
            start, _ = _parse_datetime(params['start_date'], 'start_date')
            domain.append(('tanggal', '>=', start))
        if params.get('end_date'):
            end, date_only = _parse_datetime(params['end_date'], 'end_date', end_of_day=True)
            # a date-only end_date includes the whole day (exclusive upper bound)
            domain.append(('tanggal', '<' if date_only else '<=', end))
        if start and end and start > end:
            raise ApiError(400, "'start_date' must be before or equal to 'end_date'")
        records = request.env['attendance.record'].search(domain, order='tanggal asc, id asc')
        data = []
        for record in records:
            item = record._to_api_dict()
            item.pop('id', None)
            data.append(item)
        return _json(200, "Success", data=data)

    def _attendance_create(self):
        content_type = request.httprequest.mimetype
        if content_type != 'application/json':
            raise ApiError(400, "Content-Type must be application/json")
        try:
            body = json.loads(request.httprequest.get_data(as_text=True) or 'null')
        except ValueError:
            raise ApiError(400, "Request body is not valid JSON") from None
        if not isinstance(body, dict):
            raise ApiError(400, "Request body must be a JSON object")

        missing = [name for name in REQUIRED_FIELDS if body.get(name) in (None, '')]
        if missing:
            raise ApiError(400, f"Missing required field(s): {', '.join(missing)}")
        unknown = sorted(set(body) - set(REQUIRED_FIELDS))
        if unknown:
            raise ApiError(400, f"Unknown field(s): {', '.join(unknown)}")

        nama = body['nama']
        if not isinstance(nama, str) or not nama.strip():
            raise ApiError(400, "'nama' must be a non-empty string")
        tanggal, _ = _parse_datetime(body['tanggal'], 'tanggal')
        tipe = TIPE_ALIASES.get(str(body['tipe']).strip().lower()) if isinstance(body['tipe'], str) else None
        if not tipe:
            raise ApiError(400, "'tipe' must be 'check_in' or 'check_out'")
        values = {
            'nama': nama.strip(),
            'tanggal': tanggal,
            'tipe': tipe,
            'longitude': _parse_coordinate(body['longitude'], 'longitude', 180),
            'latitude': _parse_coordinate(body['latitude'], 'latitude', 90),
        }
        # Savepoint: a constraint error must not leave a half-created record
        # in a transaction that is committed after the 400 response.
        with request.env.cr.savepoint():
            request.env['attendance.record'].create(values)
        return _json(200, "Success")
