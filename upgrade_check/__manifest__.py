{
    'name': 'Upgrade Module List',
    'summary': 'Installed modules by publisher, their lines of code, and which community modules are published for Odoo 20',
    'version': '15.0.1.1.0',
    'category': 'Technical',
    'author': 'Moutarde Digital SA',
    'website': 'https://moutarde.ch',
    'license': 'LGPL-3',
    'depends': ['base', 'web'],
    'data': [
        'security/ir.model.access.csv',
        'views/upgrade_check_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'upgrade_check/static/src/js/copy_list.js',
        ],
    },
    'images': ['static/description/main_screenshot.png', 'static/description/totals.png'],
    'application': True,
}
