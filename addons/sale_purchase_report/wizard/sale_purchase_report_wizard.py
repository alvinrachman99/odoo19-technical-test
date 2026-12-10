import base64
import io
from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz
import xlsxwriter

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class SalePurchaseReportWizard(models.TransientModel):
    _name = 'sale.purchase.report.wizard'
    _description = 'Sale & Purchase Product Report Wizard'

    start_date = fields.Date(
        string='Start Date', required=True,
        default=lambda self: fields.Date.context_today(self).replace(day=1),
    )
    end_date = fields.Date(string='End Date', required=True, default=fields.Date.context_today)
    report_file = fields.Binary(string='Report', readonly=True, attachment=False)
    report_filename = fields.Char(string='Filename', readonly=True)

    @api.constrains('start_date', 'end_date')
    def _check_dates(self):
        for wizard in self:
            if wizard.start_date and wizard.end_date and wizard.start_date > wizard.end_date:
                raise ValidationError(self.env._("Start Date must be before or equal to End Date."))

    # ------------------------------------------------------------------
    # Data
    # ------------------------------------------------------------------
    def _get_utc_bounds(self):
        """Convert the date range, expressed in the user's timezone, to naive
        UTC datetimes [start, end) as stored in ``date_order``."""
        self.ensure_one()
        tz = pytz.timezone(self.env.user.tz or self.env.context.get('tz') or 'UTC')

        def to_utc(day):
            return tz.localize(datetime.combine(day, time.min)).astimezone(pytz.utc).replace(tzinfo=None)

        return to_utc(self.start_date), to_utc(self.end_date + timedelta(days=1))

    def _aggregate_lines(self, model_name, state, qty_field):
        """Return {product: (qty in product UoM, subtotal in company currency)}
        for confirmed orders of ``model_name`` in the period."""
        self.ensure_one()
        start, end = self._get_utc_bounds()
        domain = [
            ('order_id.state', '=', state),
            ('order_id.date_order', '>=', start),
            ('order_id.date_order', '<', end),
            ('order_id.company_id', 'in', self.env.companies.ids),
            ('display_type', '=', False),
            ('product_id', '!=', False),
            ('is_downpayment', '=', False),
        ]
        # sudo: the report crosses Sales and Purchase; a sales manager may not
        # have purchase rights. Company scoping is enforced in the domain.
        groups = self.env[model_name].sudo()._read_group(
            domain,
            groupby=['product_id', 'product_uom_id', 'order_id.currency_id', 'order_id.company_id'],
            aggregates=[f'{qty_field}:sum', 'price_subtotal:sum'],
        )
        target_currency = self.env.company.currency_id
        result = defaultdict(lambda: [0.0, 0.0])
        for product, uom, currency, company, qty, subtotal in groups:
            if uom and uom != product.uom_id:
                qty = uom._compute_quantity(qty, product.uom_id, round=False)
            if currency and currency != target_currency:
                subtotal = currency._convert(subtotal, target_currency, company, self.end_date, round=False)
            result[product.sudo(False)][0] += qty
            result[product.sudo(False)][1] += subtotal
        return result

    def _get_report_lines(self):
        """Merge sales and purchase figures per product.

        Average prices are weighted: total untaxed subtotal / total quantity,
        so that a large order weighs more than a small one."""
        self.ensure_one()
        purchases = self._aggregate_lines('purchase.order.line', 'purchase', 'product_qty')
        sales = self._aggregate_lines('sale.order.line', 'sale', 'product_uom_qty')
        products = (
            self.env['product.product'].union(*purchases.keys(), *sales.keys())
            .sorted(lambda p: (p.display_name or '').lower())
        )
        lines = []
        for product in products:
            purchase_qty, purchase_amount = purchases.get(product, (0.0, 0.0))
            sale_qty, sale_amount = sales.get(product, (0.0, 0.0))
            lines.append({
                'product': product,
                'product_name': product.display_name,
                'purchase_qty': purchase_qty,
                'sale_qty': sale_qty,
                'purchase_avg_price': purchase_amount / purchase_qty if purchase_qty else 0.0,
                'sale_avg_price': sale_amount / sale_qty if sale_qty else 0.0,
            })
        return lines

    # ------------------------------------------------------------------
    # Excel
    # ------------------------------------------------------------------
    def _build_xlsx(self, lines):
        self.ensure_one()
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True})
        sheet = workbook.add_worksheet('Sale & Purchase')

        title_fmt = workbook.add_format({'bold': True, 'font_size': 14})
        info_fmt = workbook.add_format({'italic': True})
        header_fmt = workbook.add_format({
            'bold': True, 'align': 'center', 'valign': 'vcenter', 'text_wrap': True,
            'border': 1, 'bg_color': '#D9E1F2',
        })
        text_fmt = workbook.add_format({'border': 1})
        int_fmt = workbook.add_format({'border': 1, 'align': 'center'})
        qty_fmt = workbook.add_format({'border': 1, 'num_format': '#,##0.00'})
        price_fmt = workbook.add_format({'border': 1, 'num_format': '#,##0.00'})

        currency = self.env.company.currency_id
        sheet.write(0, 0, self.env._("Sale & Purchase Product Report"), title_fmt)
        sheet.write(1, 0, self.env._(
            "Period: %(start)s - %(end)s | Company: %(company)s | Currency: %(currency)s",
            start=self.start_date.strftime('%d/%m/%Y'),
            end=self.end_date.strftime('%d/%m/%Y'),
            company=', '.join(self.env.companies.mapped('name')),
            currency=currency.name,
        ), info_fmt)
        sheet.write(2, 0, self.env._(
            "Confirmed orders only. Quantities in product unit of measure; "
            "average prices are weighted (untaxed subtotal / quantity)."
        ), info_fmt)

        headers = [
            self.env._("No."),
            self.env._("Nama Produk"),
            self.env._("Total Quantity Pembelian"),
            self.env._("Total Quantity Penjualan"),
            self.env._("Rata-Rata Harga Pembelian"),
            self.env._("Rata-Rata Harga Penjualan"),
        ]
        header_row = 4
        sheet.set_row(header_row, 32)
        for col, header in enumerate(headers):
            sheet.write(header_row, col, header, header_fmt)

        for index, line in enumerate(lines, start=1):
            row = header_row + index
            sheet.write_number(row, 0, index, int_fmt)
            sheet.write_string(row, 1, line['product_name'], text_fmt)
            sheet.write_number(row, 2, line['purchase_qty'], qty_fmt)
            sheet.write_number(row, 3, line['sale_qty'], qty_fmt)
            sheet.write_number(row, 4, line['purchase_avg_price'], price_fmt)
            sheet.write_number(row, 5, line['sale_avg_price'], price_fmt)

        sheet.set_column(0, 0, 6)
        sheet.set_column(1, 1, 45)
        sheet.set_column(2, 5, 18)
        sheet.freeze_panes(header_row + 1, 0)
        if lines:
            sheet.autofilter(header_row, 0, header_row + len(lines), len(headers) - 1)
        workbook.close()
        return output.getvalue()

    def action_generate_report(self):
        self.ensure_one()
        lines = self._get_report_lines()
        if not lines:
            raise UserError(self.env._(
                "No confirmed sales or purchase orders found between %(start)s and %(end)s.",
                start=self.start_date, end=self.end_date,
            ))
        content = self._build_xlsx(lines)
        self.write({
            'report_file': base64.b64encode(content),
            'report_filename': 'sale_purchase_report_%s_%s.xlsx' % (
                self.start_date.strftime('%Y%m%d'), self.end_date.strftime('%Y%m%d')),
        })
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content?model=%s&id=%s&field=report_file&filename_field=report_filename&download=true'
                   % (self._name, self.id),
            'target': 'self',
        }
