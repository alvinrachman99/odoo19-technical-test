from odoo import api, fields, models
from odoo.exceptions import ValidationError


class AttendanceRecord(models.Model):
    _name = 'attendance.record'
    _description = 'Attendance Record'
    _order = 'tanggal desc, id desc'
    _rec_name = 'nama'

    nama = fields.Char(string='Nama', required=True)
    # Datetime fields are always stored in UTC (naive) by the ORM.
    tanggal = fields.Datetime(string='Tanggal', required=True, default=fields.Datetime.now, index=True)
    tipe = fields.Selection(
        [('check_in', 'Check In'), ('check_out', 'Check Out')],
        string='Tipe', required=True, default='check_in',
    )
    longitude = fields.Float(string='Longitude', digits=(10, 7))
    latitude = fields.Float(string='Latitude', digits=(10, 7))

    @api.constrains('longitude', 'latitude')
    def _check_coordinates(self):
        for record in self:
            if not -180.0 <= record.longitude <= 180.0:
                raise ValidationError(self.env._("Longitude must be between -180 and 180."))
            if not -90.0 <= record.latitude <= 90.0:
                raise ValidationError(self.env._("Latitude must be between -90 and 90."))

    def _to_api_dict(self):
        """Serialize a record for the REST API (dates in UTC, ISO 8601)."""
        self.ensure_one()
        return {
            'id': self.id,
            'nama': self.nama,
            'tanggal': self.tanggal.strftime('%Y-%m-%dT%H:%M:%SZ') if self.tanggal else None,
            'tipe': self.tipe,
            'longitude': self.longitude,
            'latitude': self.latitude,
        }
