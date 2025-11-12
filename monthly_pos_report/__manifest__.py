# -*- coding: utf-8 -*-
{
    'name': 'Monthly POS Report',
    'version': '18.0.1.0.0',
    'category': 'Point of Sale',
    'summary': 'Monthly POS totals per POS: orders, cost, sales',
    'description': """
        Generates a monthly report aggregating totals by POS configuration:
        - Total orders
        - Total sales
        - Estimated cost
        Includes UI views and optional scheduled email.
    """,
    'author': 'Your Company',
    'license': 'LGPL-3',
    'website': 'https://www.yourcompany.com',
    'depends': ['point_of_sale', 'mail'],
    'data': [
        'security/ir.model.access.csv',
        'views/monthly_pos_report_views.xml',
        'data/monthly_pos_report_params.xml',
        'data/monthly_scheduled_action.xml',
    ],
    'installable': True,
    'auto_install': False,
    'application': False,
}
