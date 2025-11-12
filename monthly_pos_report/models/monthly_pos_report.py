# -*- coding: utf-8 -*-
from datetime import datetime, timedelta, time
import pytz
from calendar import monthrange
from odoo import models, fields, api
from odoo.exceptions import UserError
import io
import base64

class MonthlyPosReport(models.Model):
    _name = 'monthly.pos.report'
    _description = 'Monthly POS totals per POS'
    _order = 'year desc, month desc'

    name = fields.Char(string='اسم التقرير', required=True, compute='_compute_name', store=True, readonly=False)
    month = fields.Integer(string='الشهر', required=True, default=lambda self: fields.Date.context_today(self).month)
    year = fields.Integer(string='السنة', required=True, default=lambda self: fields.Date.context_today(self).year)
    use_custom_range = fields.Boolean(string='نطاق مخصص؟', default=False)
    manual_date_from = fields.Date(string='تاريخ البداية (مخصص)')
    manual_date_to = fields.Date(string='تاريخ النهاية (مخصص)')
    pos_config_id = fields.Many2one('pos.config', string='نقطة البيع (اختياري)', help='إذا تم التحديد، سيتم توليد التقرير لنقطة البيع المحددة فقط')
    date_from = fields.Date(string='من تاريخ', compute='_compute_dates', store=True)
    date_to = fields.Date(string='إلى تاريخ', compute='_compute_dates', store=True)
    send_email = fields.Boolean(string='إرسال البريد الإلكتروني', default=True, 
                                 help='إذا كان مفعلاً، سيتم إرسال التقرير بالبريد الإلكتروني بعد التوليد')
    email_partner_ids = fields.Many2many('res.partner', 'monthly_pos_report_partner_rel', 'report_id', 'partner_id', 
                                         string='إرسال البريد الإلكتروني إلى', 
                                         domain=[('email', '!=', False)],
                                         help='إذا تم التحديد، سيتم إرسال التقرير إلى هذه العناوين. إذا لم يتم التحديد، سيتم استخدام العناوين الافتراضية تلقائياً.')
    excel_attachment_id = fields.Many2one('ir.attachment', string='ملف Excel', readonly=True)
    state = fields.Selection([
        ('draft', 'مسودة'),
        ('done', 'مكتمل')
    ], default='draft', required=True)

    line_ids = fields.One2many('monthly.pos.report.line', 'report_id', string='التفاصيل')
    total_orders = fields.Integer(string='إجمالي الطلبات', compute='_compute_totals', store=True)
    total_sales = fields.Float(string='إجمالي المبيعات', compute='_compute_totals', store=True)
    total_cost = fields.Float(string='إجمالي التكلفة', compute='_compute_totals', store=True)
    total_profit = fields.Float(string='إجمالي الربح', compute='_compute_totals', store=True)

    @api.depends('month', 'year', 'use_custom_range', 'manual_date_from', 'manual_date_to', 'date_from', 'date_to', 'pos_config_id')
    def _compute_name(self):
        for rec in self:
            base_name = ""
            pos_suffix = ""

            if rec.pos_config_id:
                pos_suffix = f" - {rec.pos_config_id.name}"

            if rec.use_custom_range and rec.manual_date_from and rec.manual_date_to:
                date_from_str = rec.manual_date_from.strftime('%Y-%m-%d')
                date_to_str = rec.manual_date_to.strftime('%Y-%m-%d')
                base_name = f"تقرير - {date_from_str} إلى {date_to_str}"
            elif rec.month and rec.year:
                base_name = f"تقرير شهري - {rec.year}-{str(rec.month).zfill(2)}"
            elif rec.date_from and rec.date_to:
                date_from_str = rec.date_from.strftime('%Y-%m-%d')
                date_to_str = rec.date_to.strftime('%Y-%m-%d')
                base_name = f"تقرير - {date_from_str} إلى {date_to_str}"
            else:
                today = fields.Date.context_today(self)
                base_name = f"تقرير شهري - {today.strftime('%Y-%m')}"

            rec.name = base_name + pos_suffix

    @api.depends('month', 'year', 'use_custom_range', 'manual_date_from', 'manual_date_to')
    def _compute_dates(self):
        for rec in self:
            if rec.use_custom_range:
                rec.date_from = rec.manual_date_from or False
                rec.date_to = rec.manual_date_to or False
            elif rec.month and rec.year:
                start_date = datetime(rec.year, rec.month, 1).date()
                end_day = monthrange(rec.year, rec.month)[1]
                end_date = datetime(rec.year, rec.month, end_day).date()
                rec.date_from = start_date
                rec.date_to = end_date
            else:
                rec.date_from = False
                rec.date_to = False

    @api.depends('line_ids.orders_count', 'line_ids.total_sales', 'line_ids.total_cost', 'line_ids.profit')
    def _compute_totals(self):
        for rec in self:
            rec.total_orders = sum(line.orders_count for line in rec.line_ids)
            rec.total_sales = sum(line.total_sales for line in rec.line_ids)
            rec.total_cost = sum(line.total_cost for line in rec.line_ids)
            rec.total_profit = sum(line.profit for line in rec.line_ids)

    def _get_pos_sort_key(self, pos_name):
        priority_order = ['هدية', 'نهضة', 'حائل', 'الشفاء', 'الرس']
        name_normalized = (pos_name or '').strip()

        for idx, priority_name in enumerate(priority_order):
            if priority_name in name_normalized:
                return (0, idx)

        return (1, name_normalized)

    def _sort_pos_names(self, pos_names):
        return sorted(pos_names, key=lambda x: self._get_pos_sort_key(x))

    def generate_monthly_report(self):
        try:
            if not self.date_from or not self.date_to:
                raise UserError('يرجى تحديد الشهر والسنة بشكل صحيح')
            user_tz = pytz.timezone(self.env.user.tz or 'UTC')
            start_local = user_tz.localize(datetime.combine(self.date_from, time.min))
            end_local = user_tz.localize(datetime.combine(self.date_to, time.min)) + timedelta(days=1)
            start_dt = start_local.astimezone(pytz.UTC)
            end_dt = end_local.astimezone(pytz.UTC)

            domain = [
                ('date_order', '>=', start_dt),
                ('date_order', '<', end_dt),
                ('state', 'in', ['paid', 'done', 'invoiced'])
            ]
            if self.pos_config_id:
                domain.append(('session_id.config_id', '=', self.pos_config_id.id))

            orders = self.env['pos.order'].search(domain)

            totals_by_config = {}
            daily_by_config = {}
            payments_by_config = {}
            payments_count_by_config = {}
            total_payments_by_config = {}
            for order in orders:
                config = order.session_id.config_id if order.session_id else False
                config_name = config.name if config else 'غير محدد'
                if config_name not in totals_by_config:
                    totals_by_config[config_name] = {
                        'orders_count': 0,
                        'total_sales': 0.0,
                        'total_sales_excl': 0.0,
                        'total_cost': 0.0,
                    }
                if config_name not in daily_by_config:
                    daily_by_config[config_name] = {}
                if config_name not in payments_by_config:
                    payments_by_config[config_name] = {}
                if config_name not in payments_count_by_config:
                    payments_count_by_config[config_name] = {}
                if config_name not in total_payments_by_config:
                    total_payments_by_config[config_name] = 0.0

                order_amount_total = order.amount_total or 0.0

                order_total_payments = 0.0
                order_total_payments_all = 0.0

                totals_by_config[config_name]['orders_count'] += 1
                totals_by_config[config_name]['total_sales'] += order_amount_total

                sales_excl = 0.0
                try:
                    amount_tax = getattr(order, 'amount_tax', None)
                    if amount_tax is not None:
                        sales_excl = order_amount_total - (amount_tax or 0.0)
                    else:
                        line_excl_sum = 0.0
                        for l in order.lines:
                            qty = l.qty or 0.0
                            price_unit = l.price_unit or 0.0
                            line_total = price_unit * qty
                            line_excl_sum += line_total / 1.15
                        sales_excl = line_excl_sum
                except Exception:
                    sales_excl = order_amount_total / 1.15

                totals_by_config[config_name]['total_sales_excl'] += sales_excl

                cost_accumulator = 0.0
                for line in order.lines:
                    qty = line.qty or 0.0
                    cost = getattr(line, 'cost_price', None)
                    if cost is None or cost == 0.0:
                        cost = line.product_id.standard_price or 0.0
                    cost_accumulator += (cost * qty)
                totals_by_config[config_name]['total_cost'] += cost_accumulator

                order_date = order.date_order.date()
                day_bucket = daily_by_config[config_name].setdefault(order_date, {
                    'orders_count': 0,
                    'total_sales': 0.0,
                    'total_sales_excl': 0.0,
                    'total_cost': 0.0,
                })
                day_bucket['orders_count'] += 1
                day_bucket['total_sales'] += order_amount_total
                day_bucket['total_sales_excl'] += sales_excl
                day_bucket['total_cost'] += cost_accumulator

                order_payments = getattr(order, 'payment_ids', None)
                if order_payments is not None:
                    for pay in order_payments:
                        payment_amount = pay.amount or 0.0
                        order_total_payments_all += payment_amount

                        method = getattr(pay, 'payment_method_id', None)
                        if method:
                            method_name = method.name
                            order_total_payments += payment_amount

                            if method_name not in payments_by_config[config_name]:
                                payments_by_config[config_name][method_name] = 0.0
                            payments_by_config[config_name][method_name] += payment_amount

                            if payment_amount > 0:
                                if method_name not in payments_count_by_config[config_name]:
                                    payments_count_by_config[config_name][method_name] = 0
                                payments_count_by_config[config_name][method_name] += 1


                total_payments_by_config[config_name] = total_payments_by_config.get(config_name, 0.0) + order_total_payments

            self.line_ids.unlink()
            for config_name, vals in totals_by_config.items():
                adj_total_sales = (vals['total_sales'] or 0.0)

                adj_total_sales_excl = 0.0
                try:
                    adj_total_sales_excl = adj_total_sales / 1.15
                except Exception:
                    adj_total_sales_excl = adj_total_sales

                self.env['monthly.pos.report.line'].create({
                    'report_id': self.id,
                    'pos_name': config_name,
                    'orders_count': vals['orders_count'],
                    'total_cost': vals['total_cost'],
                    'total_sales': vals['total_sales'],
                    'total_sales_excl': vals['total_sales_excl'],
                    'adj_total_sales': adj_total_sales,
                    'adj_total_sales_excl': adj_total_sales_excl,
                })

            self.state = 'done'

            excel_data = self._generate_excel_monthly_report()
            if excel_data:
                if self.excel_attachment_id:
                    self.excel_attachment_id.unlink()
                attachment = self.env['ir.attachment'].create({
                    'name': f"تقرير_نقاط_البيع_الشهري_{self.year}-{str(self.month).zfill(2)}.xlsx",
                    'type': 'binary',
                    'datas': excel_data,
                    'res_model': self._name,
                    'res_id': self.id,
                    'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                })
                self.excel_attachment_id = attachment.id

            if self.send_email:
                self._send_monthly_report_email(daily_by_config, payments_by_config, payments_count_by_config)
        except Exception as e:
            self.state = 'draft'
            raise

    def _send_monthly_report_email(self, daily_by_config=None, payments_by_config=None, payments_count_by_config=None):
        email_to = self._get_report_email_recipients()
        if not email_to:
            return

        excel_data = None
        if self.excel_attachment_id:
            excel_data = self.excel_attachment_id.datas

        rows = ''
        sorted_lines = sorted(self.line_ids, key=lambda x: self._get_pos_sort_key(x.pos_name))
        for line in sorted_lines:
            rows += f"""
            <tr style="border:1px solid #ddd;">
                <td style="border:1px solid #ddd;padding:8px;">{line.pos_name}</td>
                <td style="border:1px solid #ddd;padding:8px;text-align:center;">{line.orders_count}</td>
                <td style="border:1px solid #ddd;padding:8px;text-align:right;">{line.total_cost:.2f}</td>
                <td style="border:1px solid #ddd;padding:8px;text-align:right;">{line.total_sales:.2f}</td>
                <td style="border:1px solid #ddd;padding:8px;text-align:right;">{line.total_sales_excl:.2f}</td>
                <td style="border:1px solid #ddd;padding:8px;text-align:right;">{line.adj_total_sales:.2f}</td>
                <td style="border:1px solid #ddd;padding:8px;text-align:right;">{line.adj_total_sales_excl:.2f}</td>
                <td style="border:1px solid #ddd;padding:8px;text-align:right;">{line.profit:.2f}</td>
            </tr>
            """

        daily_sections = ''
        if daily_by_config:
            days = []
            cur = self.date_from
            while cur <= self.date_to:
                days.append(cur)
                cur += timedelta(days=1)

            for pos_name in self._sort_pos_names(daily_by_config.keys()):
                daily_rows = ''
                buckets = daily_by_config.get(pos_name, {})
                for day in days:
                    day_data = buckets.get(day, {'orders_count': 0, 'total_sales': 0.0, 'total_sales_excl': 0.0, 'total_cost': 0.0})
                    day_profit = (day_data['total_sales_excl'] or 0.0) - (day_data['total_cost'] or 0.0)
                    daily_rows += f"""
                    <tr style=\"border:1px solid #ddd;\">\n                        <td style=\"border:1px solid #ddd;padding:8px;\">{day.strftime('%Y-%m-%d')}</td>\n                        <td style=\"border:1px solid #ddd;padding:8px;text-align:center;\">{day_data['orders_count']}</td>\n                        <td style=\"border:1px solid #ddd;padding:8px;text-align:right;\">{day_data['total_cost']:.2f}</td>\n                        <td style=\"border:1px solid #ddd;padding:8px;text-align:right;\">{day_data['total_sales']:.2f}</td>\n                        <td style=\"border:1px solid #ddd;padding:8px;text-align:right;\">{day_data['total_sales_excl']:.2f}</td>\n                        <td style=\"border:1px solid #ddd;padding:8px;text-align:right;\">{day_profit:.2f}</td>\n                    </tr>
                    """

                daily_sections += f"""
                <div style=\"margin-top:25px;\">\n                    <h4 style=\"color:#2c5aa0;\">{pos_name} - التفاصيل اليومية</h4>\n                    <table style=\"width:100%;border-collapse:collapse;\">\n                        <thead>\n                            <tr style=\"background:#f2f2f2;\">\n                                <th style=\"border:1px solid #ddd;padding:12px;\">التاريخ</th>\n                                <th style=\"border:1px solid #ddd;padding:12px;\">عدد الطلبات</th>\n                                <th style=\"border:1px solid #ddd;padding:12px;\">إجمالي التكلفة</th>\n                                <th style=\"border:1px solid #ddd;padding:12px;\">إجمالي المبيعات</th>\n                                <th style=\"border:1px solid #ddd;padding:12px;\">المبيعات بدون ضريبة</th>\n                                <th style=\"border:1px solid #ddd;padding:12px;\">الربح</th>\n                            </tr>\n                        </thead>\n                        <tbody>\n                            {daily_rows}\n                        </tbody>\n                    </table>\n                </div>
                """

        body_html = f"""
        <html>
        <head><meta charset="UTF-8"></head>
        <body>
            <h3 style="text-align:center;color:#2c5aa0;">التقرير الشهري لنقاط البيع</h3>
            <p style="text-align:center;">الفترة: {self.date_from} إلى {self.date_to}</p>
            <table style="width:100%;border-collapse:collapse;">
                <thead>
                    <tr style="background:#f2f2f2;">
                        <th style="border:1px solid #ddd;padding:12px;">نقطة البيع</th>
                        <th style="border:1px solid #ddd;padding:12px;">الطلبات</th>
                        <th style="border:1px solid #ddd;padding:12px;">إجمالي التكلفة</th>
                        <th style="border:1px solid #ddd;padding:12px;">إجمالي المبيعات</th>
                        <th style="border:1px solid #ddd;padding:12px;">المبيعات بدون ضريبة</th>
                        <th style="border:1px solid #ddd;padding:12px;">الإجمالي بعد الخصومات (شامل)</th>
                        <th style="border:1px solid #ddd;padding:12px;">الإجمالي بعد الخصومات (بدون)</th>
                        <th style="border:1px solid #ddd;padding:12px;">الربح</th>
                    </tr>
                </thead>
                <tbody>
                    {rows}
                </tbody>
            </table>

            <h3 style="color:#2c5aa0; margin-top:30px;">ملخص المدفوعات لكل نقطة بيع</h3>
            {self._render_payments_sections(payments_by_config, payments_count_by_config)}

            <h3 style="color:#2c5aa0; margin-top:30px;">التفاصيل اليومية لكل نقطة بيع</h3>
            {daily_sections}
        </body>
        </html>
        """

        mail_values = {
            'subject': f"التقرير الشهري لنقاط البيع - {self.year}-{str(self.month).zfill(2)}",
            'body_html': body_html,
            'email_to': email_to,
            'email_from': self.env.user.email or 'noreply@example.com',
            'auto_delete': True,
        }
        mail = self.env['mail.mail'].create(mail_values)
        if self.excel_attachment_id:
            mail.attachment_ids = [(4, self.excel_attachment_id.id)]
        mail.send()

    def _render_payments_sections(self, payments_by_config, payments_count_by_config=None):
        if not payments_by_config:
            return ''
        if payments_count_by_config is None:
            payments_count_by_config = {}
        sections = ''
        for pos_name in self._sort_pos_names(payments_by_config.keys()):
            rows = ''
            methods = payments_by_config.get(pos_name, {})
            payment_counts = payments_count_by_config.get(pos_name, {})
            total_amount = 0.0
            total_count = 0
            for method_name, amount in sorted(methods.items()):
                amount_val = amount or 0.0
                count = payment_counts.get(method_name, 0)
                total_amount += amount_val
                total_count += count
                rows += f"""
                <tr style="border:1px solid #ddd;">
                    <td style="border:1px solid #ddd;padding:8px;">{method_name}</td>
                    <td style="border:1px solid #ddd;padding:8px;text-align:center;">{count}</td>
                    <td style="border:1px solid #ddd;padding:8px;text-align:right;">{amount_val:.2f}</td>
                    </tr>
                """
            rows += f"""
                <tr style="border:2px solid #2c5aa0;background:#f0f7ff;font-weight:bold;">
                    <td style="border:2px solid #2c5aa0;padding:8px;">المجموع</td>
                    <td style="border:2px solid #2c5aa0;padding:8px;text-align:center;">{total_count}</td>
                    <td style="border:2px solid #2c5aa0;padding:8px;text-align:right;">{total_amount:.2f}</td>
                </tr>
                """
            sections += f"""
            <div style="margin-top:15px;">
                <h4 style="color:#2c5aa0;">{pos_name} - المجموع: {total_amount:.2f} ريال</h4>
                <table style="width:60%;border-collapse:collapse;">
                    <thead>
                        <tr style="background:#f2f2f2;">
                            <th style="border:1px solid #ddd;padding:12px;">وسيلة الدفع</th>
                            <th style="border:1px solid #ddd;padding:12px;">عدد المرات</th>
                            <th style="border:1px solid #ddd;padding:12px;">المبلغ</th>
                        </tr>
                    </thead>
                    <tbody>
                        {rows}
                    </tbody>
                </table>
            </div>
            """
        return sections

    def _get_report_email_recipients(self):
        if self.email_partner_ids:
            emails = [partner.email for partner in self.email_partner_ids if partner.email]
            if emails:
                return ','.join(emails)
        icp = self.env['ir.config_parameter'].sudo()
        raw = (icp.get_param('monthly_pos_report.emails') or '').strip()
        if raw:
            for sep in [';', '\n', '\r']:
                raw = raw.replace(sep, ',')
            parts = [p.strip() for p in raw.split(',') if p.strip()]
            if parts:
                return ','.join(parts)
        default_emails = 'reports@example.com, ops@example.com'
        return default_emails

    def action_download_excel(self):
        if not self.excel_attachment_id:
            raise UserError('لا يوجد ملف Excel للتقرير. يرجى توليد التقرير أولاً.')
        return {
            'type': 'ir.actions.act_url',
            'url': f'/web/content/{self.excel_attachment_id.id}?download=true',
            'target': 'self',
        }

    @api.model
    def generate_monthly_report_cron(self):
        today = fields.Date.today()
        prev_month_dt = (today.replace(day=1) - timedelta(days=1))
        report = self.create({
            'month': prev_month_dt.month,
            'year': prev_month_dt.year,
        })
        report.generate_monthly_report()

class MonthlyPosReportLine(models.Model):
    _name = 'monthly.pos.report.line'
    _description = 'Monthly POS report line'

    report_id = fields.Many2one('monthly.pos.report', string='التقرير', required=True, ondelete='cascade')
    pos_name = fields.Char(string='نقطة البيع', required=True)
    orders_count = fields.Integer(string='عدد الطلبات', required=True)
    total_cost = fields.Float(string='إجمالي التكلفة', required=True)
    total_sales = fields.Float(string='إجمالي المبيعات', required=True)
    total_sales_excl = fields.Float(string='إجمالي المبيعات بدون ضريبة', required=True, default=0.0)
    adj_total_sales = fields.Float(string='الإجمالي بعد الخصومات (شامل ضريبة)', required=True, default=0.0)
    adj_total_sales_excl = fields.Float(string='الإجمالي بعد الخصومات (بدون ضريبة)', required=True, default=0.0)
    profit = fields.Float(string='الربح', compute='_compute_profit', store=True)

    @api.depends('total_sales_excl', 'total_cost')
    def _compute_profit(self):
        for rec in self:

            sales = rec.total_sales_excl or 0.0
            cost = rec.total_cost or 0.0
            rec.profit = sales - cost

class MonthlyPosReport(models.Model):
    _inherit = 'monthly.pos.report'

    def _generate_excel_monthly_report(self):
        try:
            output = io.BytesIO()
            import xlsxwriter
            workbook = xlsxwriter.Workbook(output)
            worksheet = workbook.add_worksheet('التقرير الشهري')
            daily_sheet = workbook.add_worksheet('التفاصيل اليومية')
            payments_sheet = workbook.add_worksheet('ملخص المدفوعات')

            header_format = workbook.add_format({
                'bold': True,
                'bg_color': '#2c5aa0',
                'font_color': 'white',
                'align': 'center',
                'border': 1
            })
            cell_format = workbook.add_format({
                'border': 1,
                'align': 'center'
            })
            number_format = workbook.add_format({
                'border': 1,
                'align': 'right',
                'num_format': '#,##0.00'
            })

            worksheet.merge_range('A1:H1', f'التقرير الشهري لنقاط البيع - {self.year}-{str(self.month).zfill(2)}', workbook.add_format({'bold': True, 'font_size': 14, 'align': 'center'}))
            worksheet.write('A2', f'الفترة: {self.date_from} إلى {self.date_to}')

            headers = ['نقطة البيع', 'عدد الطلبات', 'إجمالي التكلفة', 'إجمالي المبيعات', 'المبيعات بدون ضريبة', 'الإجمالي بعد الخصومات (شامل)', 'الإجمالي بعد الخصومات (بدون)', 'الربح']
            for col, header in enumerate(headers):
                worksheet.write(4, col, header, header_format)

            row = 5
            sorted_lines = sorted(self.line_ids, key=lambda x: self._get_pos_sort_key(x.pos_name))
            for line in sorted_lines:
                worksheet.write(row, 0, line.pos_name, cell_format)
                worksheet.write(row, 1, line.orders_count, cell_format)
                worksheet.write(row, 2, line.total_cost, number_format)
                worksheet.write(row, 3, line.total_sales, number_format)
                worksheet.write(row, 4, line.total_sales_excl, number_format)
                worksheet.write(row, 5, line.adj_total_sales, number_format)
                worksheet.write(row, 6, line.adj_total_sales_excl, number_format)
                worksheet.write(row, 7, line.profit, number_format)
                row += 1

            worksheet.set_column('A:A', 30)
            worksheet.set_column('B:H', 18)

            daily_headers = ['نقطة البيع', 'التاريخ', 'عدد الطلبات', 'إجمالي التكلفة', 'إجمالي المبيعات', 'المبيعات بدون ضريبة', 'الربح']
            for col, header in enumerate(daily_headers):
                daily_sheet.write(0, col, header, header_format)

            daily_by_config = {}
            if self.date_from and self.date_to:
                user_tz = pytz.timezone(self.env.user.tz or 'UTC')
                start_local = user_tz.localize(datetime.combine(self.date_from, time.min))
                end_local = user_tz.localize(datetime.combine(self.date_to, time.min)) + timedelta(days=1)
                start_dt = start_local.astimezone(pytz.UTC)
                end_dt = end_local.astimezone(pytz.UTC)
                domain = [
                    ('date_order', '>=', start_dt),
                    ('date_order', '<', end_dt),
                    ('state', 'in', ['paid', 'done', 'invoiced'])
                ]
                if self.pos_config_id:
                    domain.append(('session_id.config_id', '=', self.pos_config_id.id))
                orders = self.env['pos.order'].search(domain)
                for order in orders:
                    config = order.session_id.config_id if order.session_id else False
                    config_name = config.name if config else 'غير محدد'
                    if config_name not in daily_by_config:
                        daily_by_config[config_name] = {}
                    order_date = order.date_order.date()
                    cost_accumulator = 0.0
                    for line in order.lines:
                        qty = line.qty or 0.0
                        cost = getattr(line, 'cost_price', None)
                        if cost is None or cost == 0.0:
                            cost = line.product_id.standard_price or 0.0
                        cost_accumulator += (cost * qty)
                    bucket = daily_by_config[config_name].setdefault(order_date, {
                        'orders_count': 0,
                        'total_sales': 0.0,
                        'total_sales_excl': 0.0,
                        'total_cost': 0.0,
                    })
                    order_amount_total_excel = order.amount_total or 0.0

                    bucket['orders_count'] += 1
                    bucket['total_sales'] += order_amount_total_excel
                    try:
                        amount_tax = getattr(order, 'amount_tax', None)
                        if amount_tax is not None:
                            excl = order_amount_total_excel - (amount_tax or 0.0)
                        else:
                            excl_sum = 0.0
                            for l in order.lines:
                                qty = l.qty or 0.0
                                price_unit = l.price_unit or 0.0
                                price_incl = price_unit * qty
                                excl_sum += price_incl / 1.15
                            excl = excl_sum
                    except Exception:
                        excl = order_amount_total_excel / 1.15
                    bucket['total_sales_excl'] += excl
                    bucket['total_cost'] += cost_accumulator

            daily_row = 1
            if daily_by_config:
                cur = self.date_from
                days = []
                while cur <= self.date_to:
                    days.append(cur)
                    cur += timedelta(days=1)
                for pos_name in self._sort_pos_names(daily_by_config.keys()):
                    buckets = daily_by_config.get(pos_name, {})
                    for day in days:
                        data = buckets.get(day, {'orders_count': 0, 'total_sales': 0.0, 'total_sales_excl': 0.0, 'total_cost': 0.0})
                        profit = (data['total_sales_excl'] or 0.0) - (data['total_cost'] or 0.0)
                        daily_sheet.write(daily_row, 0, pos_name, cell_format)
                        daily_sheet.write(daily_row, 1, day.strftime('%Y-%m-%d'), cell_format)
                        daily_sheet.write(daily_row, 2, data['orders_count'], cell_format)
                        daily_sheet.write(daily_row, 3, data['total_cost'], number_format)
                        daily_sheet.write(daily_row, 4, data['total_sales'], number_format)
                        daily_sheet.write(daily_row, 5, data['total_sales_excl'], number_format)
                        daily_sheet.write(daily_row, 6, profit, number_format)
                        daily_row += 1
            daily_sheet.set_column('A:A', 30)
            daily_sheet.set_column('B:G', 18)

            payments_headers = ['نقطة البيع', 'وسيلة الدفع', 'عدد المرات', 'المبلغ']
            for col, header in enumerate(payments_headers):
                payments_sheet.write(0, col, header, header_format)

            payments_by_config = {}
            payments_count_by_config = {}
            if self.date_from and self.date_to:
                user_tz = pytz.timezone(self.env.user.tz or 'UTC')
                start_local = user_tz.localize(datetime.combine(self.date_from, time.min))
                end_local = user_tz.localize(datetime.combine(self.date_to, time.min)) + timedelta(days=1)
                start_dt = start_local.astimezone(pytz.UTC)
                end_dt = end_local.astimezone(pytz.UTC)
                domain = [
                    ('date_order', '>=', start_dt),
                    ('date_order', '<', end_dt),
                    ('state', 'in', ['paid', 'done', 'invoiced'])
                ]
                if self.pos_config_id:
                    domain.append(('session_id.config_id', '=', self.pos_config_id.id))
                orders = self.env['pos.order'].search(domain)
                for order in orders:
                    config = order.session_id.config_id if order.session_id else False
                    config_name = config.name if config else 'غير محدد'
                    if config_name not in payments_by_config:
                        payments_by_config[config_name] = {}
                    if config_name not in payments_count_by_config:
                        payments_count_by_config[config_name] = {}
                    order_payments = getattr(order, 'payment_ids', None)
                    if order_payments is not None:
                        for pay in order_payments:
                            method = getattr(pay, 'payment_method_id', None)
                            if method:
                                method_name = method.name
                                payment_amount = pay.amount or 0.0
                                if method_name not in payments_by_config[config_name]:
                                    payments_by_config[config_name][method_name] = 0.0
                                payments_by_config[config_name][method_name] += payment_amount

                                if method_name not in payments_count_by_config[config_name]:
                                    payments_count_by_config[config_name][method_name] = 0
                                payments_count_by_config[config_name][method_name] += 1


            payments_row = 1
            total_format = workbook.add_format({
                'border': 1,
                'align': 'center',
                'bold': True,
                'bg_color': '#e6f2ff'
            })
            total_number_format = workbook.add_format({
                'border': 1,
                'align': 'right',
                'num_format': '#,##0.00',
                'bold': True,
                'bg_color': '#e6f2ff'
            })
            total_count_format = workbook.add_format({
                'border': 1,
                'align': 'center',
                'bold': True,
                'bg_color': '#e6f2ff'
            })
            for pos_name in self._sort_pos_names(payments_by_config.keys()):
                pos_total = 0.0
                pos_total_count = 0
                pos_start_row = payments_row
                payment_counts = payments_count_by_config.get(pos_name, {})
                for method_name, amount in sorted(payments_by_config[pos_name].items()):
                    amount_val = amount or 0.0
                    count = payment_counts.get(method_name, 0)
                    pos_total += amount_val
                    pos_total_count += count
                    payments_sheet.write(payments_row, 0, pos_name, cell_format)
                    payments_sheet.write(payments_row, 1, method_name, cell_format)
                    payments_sheet.write(payments_row, 2, count, cell_format)
                    payments_sheet.write(payments_row, 3, amount_val, number_format)
                    payments_row += 1
                payments_sheet.write(payments_row, 0, '', total_format)
                payments_sheet.write(payments_row, 1, 'المجموع', total_format)
                payments_sheet.write(payments_row, 2, pos_total_count, total_count_format)
                payments_sheet.write(payments_row, 3, pos_total, total_number_format)
                payments_row += 1
            payments_sheet.set_column('A:B', 30)
            payments_sheet.set_column('C:C', 15)
            payments_sheet.set_column('D:D', 18)
            workbook.close()
            output.seek(0)
            return base64.b64encode(output.read())
        except Exception:
            return False
