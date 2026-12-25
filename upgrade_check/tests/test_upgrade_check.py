import csv
import os
import tempfile
from urllib.parse import parse_qsl, urlsplit

from lxml import etree

from odoo import release
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, tagged

from ..models.upgrade_check import count_module, port_status, read_ports


@tagged('post_install', '-at_install')
class TestUpgradeCheck(TransactionCase):

    def test_count_module(self):
        with tempfile.TemporaryDirectory() as parent:
            root, outside = os.path.join(parent, 'module'), os.path.join(parent, 'outside')
            files = {
                (root, 'a.py'): 'one = 1\n\n# comment\ntwo = 2  # counted\n',
                (root, 'models/b.py'): 'three = 3',
                (root, 'views/c.xml'): '<odoo>\n\n    <!-- a\n    comment -->\n</odoo>\n',
                (root, 'static/src/d.js'): '// comment\none();\n/* two\nlines */\ntwo();\n',
                (root, 'static/lib/e.js'): 'left_out\n',
                (root, 'lib/f.py'): 'counted = 4\n',
                (root, 'tests/g.py'): 'left_out\n',
                (root, '__manifest__.py'): "{'demo': ['demo/j.xml']}\n",
                (root, 'demo/j.xml'): '<odoo/>\n',
                (root, 'static/src/k.css'): 'a {\n  top: 0;\n}\n',
                (root, 'static/src/l.scss'): '// comment\nb {}\n',
                (root, 'migrations/1.0/post.py'): 'left_out\n',
                (root, 'static/tests/i.js'): 'left_out\n',
                (root, 'empty/__init__.py'): '',
                (root, 'readme.txt'): 'left_out\n',
                (outside, 'h.py'): 'left_out\n',
            }
            for (base, name), content in files.items():
                path = os.path.join(base, name)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, 'w') as file:
                    file.write(content)
            os.symlink(outside, os.path.join(root, 'linked'))
            os.symlink(os.path.join(outside, 'h.py'), os.path.join(root, 'linked.py'))
            css = 0 if release.version_info[0] == 14 else 4  # not counted by "odoo-bin cloc" on 14.0
            self.assertEqual(
                count_module(root), ({'lines_python': 4, 'lines_xml': 2, 'lines_js': 2, 'lines_css': css}, True))
            with open(os.path.join(root, 'broken.py'), 'w') as file:
                file.write('def (:\n')
            self.assertFalse(count_module(root)[1])

    def test_port_status(self):
        ports = {'first': 14, 'target': 20, 'renamed': {'old': 'new'}, 'in_odoo': {'merged': 'account'},
                 'published': {'ready': 0b1000001, 'old': 1, 'merged': 3, 'waiting': 0b10100, 'before_14': 0}}
        self.assertEqual(port_status('ready', ports), ('published', False))
        self.assertEqual(port_status('old', ports), ('renamed', 'new'))
        self.assertEqual(port_status('merged', ports), ('in_odoo', 'account'))
        self.assertEqual(port_status('waiting', ports), ('not_yet', '18.0'))
        self.assertEqual(port_status('before_14', ports), ('not_yet', False))
        self.assertEqual(port_status('other', ports), ('no_data', False))
        self.assertEqual(read_ports()['target'], 20)

    def test_list(self):
        check = self.env['upgrade.check'].browse(self.env['upgrade.check'].action_open()['res_id'])
        rows = list(csv.DictReader(check.module_list.splitlines(), delimiter=';'))
        installed = self.env['ir.module.module'].search([('state', '=', 'installed'), ('name', '!=', 'upgrade_check')])
        self.assertEqual({row['Technical Name'] for row in rows}, set(installed.mapped('name')))
        self.assertEqual({row['Kind'] for row in rows if row['Technical Name'] in ('base', 'web')}, {'standard'})
        self.assertEqual(check.non_standard_count + check.standard_count, len(rows))
        self.assertEqual(check.lines_total, sum(check.line_ids.mapped('lines_total')))

    def test_price_links(self):
        """ The address holds the origin and the Odoo version, and nothing else. No referrer is sent. """
        view = etree.fromstring(self.env.ref('upgrade_check.upgrade_check_view_form').arch)
        links = [a for a in view.iter('a') if 'utm_' in a.get('href')]
        version = '%s.0' % release.version_info[0]
        self.assertEqual({a.get('href').partition('?')[0] for a in links}, {
            'https://moutarde.ch/odoo-upgrade-price', 'https://moutarde.ch/prix-mise-a-niveau-odoo',
            'https://moutarde.ch/de/odoo-upgrade-preis'})
        for link in links:
            self.assertEqual(
                parse_qsl(urlsplit(link.get('href')).query, keep_blank_values=True),
                [('utm_source', 'odoo-module'), ('utm_content', version)])
            self.assertEqual((urlsplit(link.get('href')).fragment, link.get('rel')), ('', 'noopener noreferrer'))

    def test_check_links(self):
        """ The addresses of the browser check hold nothing about this server """
        view = etree.fromstring(self.env.ref('upgrade_check.upgrade_check_view_form').arch)
        links = [a for a in view.iter('a') if a.get('href') != '#' and 'utm_' not in a.get('href')]
        self.assertEqual({(a.get('href'), a.get('rel')) for a in links}, {
            ('https://moutarde.ch/' + page, 'noopener noreferrer')
            for page in ('odoo-module-check', 'verifier-modules-odoo', 'de/odoo-module-pruefen')})

    def test_administrators_only(self):
        user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Employee', 'login': 'upgrade_check_employee'})
        with self.assertRaises(AccessError):
            self.env['upgrade.check'].with_user(user).action_open()
