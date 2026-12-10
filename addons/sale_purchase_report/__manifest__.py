{
    'name': 'Sale & Purchase Product Report',
    'version': '19.0.1.0.0',
    'summary': 'Excel report of purchased and sold quantities and average prices per product',
    'description': """
Wizard (Sales > Reporting > Sale & Purchase Report) that exports, for a period,
every product found in confirmed sales and/or purchase orders with:
total purchased qty, total sold qty, weighted average purchase price and
weighted average sale price (in the product unit of measure and company currency).
""",
    'category': 'Sales/Sales',
    'author': 'Alvin',
    'license': 'LGPL-3',
    'depends': ['sale_management', 'purchase'],
    'data': [
        'security/ir.model.access.csv',
        'wizard/sale_purchase_report_wizard_views.xml',
    ],
    'installable': True,
    'application': False,
}
