{
    'name': 'Attendance API',
    'version': '19.0.1.0.0',
    'summary': 'Attendance records exposed through a REST API secured by API keys',
    'description': """
Attendance records (name, datetime, check in/out, coordinates) with a JSON REST API:

* GET  /api/attendance?start_date=&end_date=
* POST /api/attendance

Authentication: ``Authorization: Bearer <API key>`` using the standard
Odoo user API keys (Preferences > Account Security > New API Key).
""",
    'category': 'Human Resources',
    'author': 'Alvin',
    'license': 'LGPL-3',
    'depends': ['base'],
    'data': [
        'security/ir.model.access.csv',
        'views/attendance_record_views.xml',
    ],
    'installable': True,
    'application': True,
}
