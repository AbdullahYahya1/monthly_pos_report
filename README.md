# Monthly POS Report (Odoo)

Automated monthly Point of Sale reporting for Odoo: generates aggregated metrics per POS, sends formatted email summaries, and exports Excel files — on a schedule or on demand.

## Features
- Monthly report per POS: orders, sales, costs, profit
- Daily breakdowns for trend analysis
- Payment summary section
- HTML email summary with optional Excel attachment
- One-click manual Excel download
- Optional scheduled job (runs monthly)
- Simple UI and configurable system parameters

## Installation
1. Copy the `monthly_pos_report` module into your Odoo addons path
2. Update apps list and install the module
3. (Optional) Enable the scheduled action from Settings > Technical > Automation > Scheduled Actions

## Configuration
- System parameter `monthly_pos_report.emails` (Settings > Technical > Parameters > System Parameters):
  - Example value: `reports@example.com, ops@example.com`
- In the report form:
  - Choose month and year, or enable custom date range
  - Optionally filter by POS
  - Enable “Send email” and select recipients if desired

## Usage
- From the menu: Point of Sale > التقارير الشهرية > تقرير نقاط البيع الشهري
- Click “توليد التقرير الشهري” to generate
- “تنزيل Excel” becomes available when the report is ready

## Email Privacy
This repository uses placeholder emails like `reports@example.com`. Replace with your organization’s addresses via Odoo system parameters — avoid committing real addresses to version control.

## Tech
- Odoo (models, views, mail)
- Python
- xlsxwriter (Excel export)

## License
LGPL-3


