import csv
import io
import json
import logging
import os
import re
import warnings

from odoo import api, fields, models
from odoo.modules.module import get_module_path
from odoo.tools.cloc import Cloc

_logger = logging.getLogger(__name__)

ODOO_AUTHOR = re.compile(r"(odoo|openerp)(,? (s\.?a\.?|inc\.?))?\.?", re.I)
OCA_AUTHOR = re.compile(r"odoo community association|\boca\b", re.I)
# Publishers of the Odoo app store, recognised by their author name.
PUBLISHERS = (
    'cybrosys', 'webkul', 'browseinfo', 'softhealer', 'emipro', 'synconics', 'kanak infosystems', 'odoo mates',
    'muk it', 'ksolves', 'faotools', 'odootools', 'bizople', 'droggol', 'devintelle', 'probuse', 'techultra',
    'serpent consulting', 'terabits', 'pragmatic techsoft',
)
# Modules delivered with Odoo under another author, besides most localisations (l10n_*).
ODOO_OTHER_AUTHOR = ('l10n_fr_fec', 'payment_sips')
# The status words of an English export of Apps, whatever the language of the user.
STATES = {'installed': 'Installed', 'to upgrade': 'To be upgraded', 'to remove': 'To be removed'}
EXTENSIONS = {
    '.py': 'lines_python', '.xml': 'lines_xml', '.js': 'lines_js', '.css': 'lines_css', '.scss': 'lines_css',
}

PORTS_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'ports.json')
# How the port status is written in the copied list, in English whatever the language of the user.
PORT_WORDS = {
    'published': 'published',
    'renamed': 'published as',
    'in_odoo': 'now part of',
    'not_yet': 'not yet published, last for',
    'no_data': 'not in the data',
}


def read_ports():
    """The embedded data on community modules. See tools/refresh_ports.py in the repository."""
    with open(PORTS_FILE, encoding='utf8') as file:
        return json.load(file)


def port_status(name, ports):
    """Whether a community module is published for the target version: (status, detail).

    The detail is the new name, the Odoo module it is now part of, or the last version it is published for.
    """
    versions = ports['published'].get(name)  # one bit per version, the first one for ports['first']
    if versions is None:
        return 'no_data', False
    if versions >> (ports['target'] - ports['first']) & 1:
        return 'published', False
    if name in ports['renamed']:
        return 'renamed', ports['renamed'][name]
    if name in ports['in_odoo']:
        return 'in_odoo', ports['in_odoo'][name]
    return 'not_yet', '%s.0' % (ports['first'] + versions.bit_length() - 1) if versions else False


def count_module(path):
    """Lines of code per field of EXTENSIONS as "odoo-bin cloc" counts them, and whether every file was counted.

    Files are only read, never run. Unlike the command, a link that leaves the module is not followed.
    """
    root = os.path.realpath(path)
    skipped, unreadable = set(), []
    for folder, _folders, files in os.walk(root, onerror=unreadable.append):
        for name in files:
            file_path = os.path.join(folder, name)
            target = os.path.realpath(file_path)
            if not target.startswith(root + os.sep) or not os.path.isfile(target):
                skipped.add(file_path)
            elif not os.access(target, os.R_OK):
                skipped.add(file_path)
                unreadable.append(file_path)
    counts, cloc = dict.fromkeys(EXTENSIONS.values(), 0), Cloc()
    try:
        with warnings.catch_warnings():  # about the code that is read
            warnings.simplefilter('ignore')
            cloc.count_path(root, exclude=skipped)
    except Exception:
        _logger.warning('Upgrade Module List: the lines of %s could not be counted', root, exc_info=True)
        return counts, False
    for files in cloc.modules.values():
        for file_path, (lines, _total) in files.items():
            counts[EXTENSIONS[os.path.splitext(file_path)[1].lower()]] += lines
    return counts, not cloc.errors and not unreadable


class UpgradeCheck(models.TransientModel):
    _name = 'upgrade.check'
    _description = 'Upgrade Module List'

    name = fields.Char(default='Upgrade Module List', readonly=True)
    line_ids = fields.One2many('upgrade.check.line', 'check_id', readonly=True)
    unknown_ids = fields.One2many('upgrade.check.line', 'check_id', domain=[('kind', '=', 'unknown')], readonly=True)
    publisher_ids = fields.One2many('upgrade.check.line', 'check_id', domain=[('kind', '=', 'publisher')], readonly=True)
    oca_ids = fields.One2many('upgrade.check.line', 'check_id', domain=[('kind', '=', 'oca')], readonly=True)
    standard_ids = fields.One2many('upgrade.check.line', 'check_id', domain=[('kind', '=', 'standard')], readonly=True)
    unknown_count = fields.Integer('Unknown or your own', readonly=True)
    publisher_count = fields.Integer('Other publishers', readonly=True)
    oca_count = fields.Integer('Odoo Community Association', readonly=True)
    standard_count = fields.Integer('Standard Odoo', readonly=True)
    non_standard_count = fields.Integer('Non-standard modules', readonly=True)
    lines_total = fields.Integer('Lines of code in these modules', readonly=True)
    not_yet_count = fields.Integer('Community modules not yet published for Odoo 20', readonly=True)
    ports_date = fields.Date('Community packages on pypi.org, read on', readonly=True)
    module_list = fields.Text('List', readonly=True)
    price_page = fields.Selection(
        [('en', 'English'), ('fr', 'French'), ('de', 'German')], 'Language of the pages', readonly=True)

    @api.model
    def action_open(self):
        check = self.create(self._prepare_check())
        return {
            'type': 'ir.actions.act_window',
            'name': check.name,
            'res_model': self._name,
            'res_id': check.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }

    @api.model
    def _prepare_check(self):
        modules = self._installed_modules()
        odoo_folders = self._odoo_folders()
        ports = read_ports()
        lines = [self._prepare_line(module, odoo_folders, ports) for module in modules]
        kinds = [line['kind'] for line in lines]
        language = (self.env.context.get('lang') or self.env.user.lang or 'en')[:2]
        return {
            'line_ids': [(0, 0, line) for line in lines],
            'unknown_count': kinds.count('unknown'),
            'publisher_count': kinds.count('publisher'),
            'oca_count': kinds.count('oca'),
            'standard_count': kinds.count('standard'),
            'non_standard_count': len(kinds) - kinds.count('standard'),
            'lines_total': sum(line.get('lines_total', 0) for line in lines),
            'not_yet_count': len([line for line in lines if line.get('port_status') == 'not_yet']),
            'ports_date': ports['checked'],
            'module_list': self._format_list(lines),
            'price_page': language if language in ('fr', 'de') else 'en',
        }

    @api.model
    def _installed_modules(self):
        # This module is left out: it is not part of what an upgrade has to carry over.
        return self.env['ir.module.module'].search(
            [('state', 'in', list(STATES)), ('name', '!=', 'upgrade_check')], order='name')

    @api.model
    def _module_folder(self, name):
        path = get_module_path(name, display_warning=False)
        return path if path and os.path.isdir(path) else False

    @api.model
    def _odoo_folders(self):
        """The folders that hold Odoo's own Community and Enterprise modules."""
        paths = [get_module_path(name, display_warning=False) for name in ('base', 'web', 'web_enterprise')]
        return {os.path.dirname(os.path.realpath(path)) for path in paths if path}

    @api.model
    def _prepare_line(self, module, odoo_folders, ports):
        path = self._module_folder(module.name)
        kind = self._get_kind(module, path, odoo_folders)
        line = {
            'kind': kind,
            'name': module.name,
            'label': module.shortdesc,
            'author': ' '.join((module.author or '').split()),
            'version': module.latest_version,
            'state': module.state,
        }
        if kind == 'standard':
            return line
        if kind == 'oca':
            line['port_status'], line['port_detail'] = port_status(module.name, ports)
        if not path:
            return dict(line, note='no_folder')
        counts, complete = count_module(path)
        return dict(line, lines_total=sum(counts.values()), note=False if complete else 'uncounted', **counts)

    @api.model
    def _get_kind(self, module, path, odoo_folders):
        name, author = module.name, (module.author or '').strip()
        if name == 'studio_customization':
            return 'unknown'
        with_odoo = path and os.path.dirname(os.path.realpath(path)) in odoo_folders
        if with_odoo and name in ODOO_OTHER_AUTHOR:
            return 'standard'
        if OCA_AUTHOR.search(author):
            return 'oca'
        if ODOO_AUTHOR.fullmatch(author):
            return 'standard'
        if with_odoo and (name.startswith('l10n_') or re.search('odoo|openerp', author, re.I)):
            return 'standard'
        if any(publisher in author.lower() for publisher in PUBLISHERS):
            return 'publisher'
        # A price in the manifest is there for the app store.
        if path and self.env['ir.module.module'].get_module_info(name).get('price'):
            return 'publisher'
        return 'unknown'

    @api.model
    def _format_list(self, lines):
        output = io.StringIO()
        writer = csv.writer(output, delimiter=';', lineterminator='\n')
        writer.writerow(['Technical Name', 'Author', 'Installed Version', 'Status', 'Kind', 'Lines',
                         'Odoo 20'])
        for line in lines:
            port = PORT_WORDS.get(line.get('port_status'), '')
            if line.get('port_detail'):
                port = '%s %s' % (port, line['port_detail'])
            elif line.get('port_status') == 'not_yet':
                port = 'not yet published'
            writer.writerow([line['name'], line['author'], line['version'] or '', STATES[line['state']], line['kind'],
                             line.get('lines_total', ''), port])
        return output.getvalue().strip()


class UpgradeCheckLine(models.TransientModel):
    _name = 'upgrade.check.line'
    _description = 'Upgrade Module List Line'
    _order = 'name'

    check_id = fields.Many2one('upgrade.check', required=True, ondelete='cascade')
    kind = fields.Selection([
        ('unknown', 'Unknown or your own'),
        ('publisher', 'Other publishers'),
        ('oca', 'Odoo Community Association'),
        ('standard', 'Standard Odoo'),
    ], required=True)
    name = fields.Char('Technical Name')
    label = fields.Char('Module')
    author = fields.Char()
    version = fields.Char('Installed Version')
    state = fields.Char('Status')
    lines_python = fields.Integer('Python')
    lines_xml = fields.Integer('XML')
    lines_js = fields.Integer('JavaScript')
    lines_css = fields.Integer('CSS')
    lines_total = fields.Integer('Lines')
    port_status = fields.Selection([
        ('published', 'Published'),
        ('renamed', 'Renamed'),
        ('in_odoo', 'Now part of Odoo'),
        ('not_yet', 'Not yet published'),
        ('no_data', 'Not in the data'),
    ], 'Odoo 20')
    port_detail = fields.Char('Detail')
    note = fields.Selection([
        ('no_folder', 'No folder on disk, not counted'),
        ('uncounted', 'Some files could not be counted'),
    ])
