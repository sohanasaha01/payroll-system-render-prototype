# Payroll & Salary Processing System — Prototype

A runnable Flask + SQLite prototype based on the supplied SRS.

## Requirements
- Python 3.10+
- Flask

## Run on Windows PowerShell
```powershell
cd path\to\payroll_system_prototype
py -m pip install -r requirements.txt
py app.py
```
Open http://127.0.0.1:5000

## Demo logins
| Role | Email | Password |
|---|---|---|
| HR_Admin | admin@payroll.demo | Admin@123 |
| Approver | approver@payroll.demo | Approve@123 |
| Employee | employee@payroll.demo | Employee@123 |

A demo employee, salary structure and sample attendance records are seeded on first run. SQLite database `payroll.db` is created automatically.

## Suggested demo sequence
1. Sign in as HR_Admin. Add an employee.
2. Configure the employee's salary structure.
3. Record attendance and overtime entries for a date range.
4. Create a payroll run from Payroll Processing.
5. Sign out and sign in as Approver. Open the Draft run and approve or reject it.
6. Sign in as the employee to view approved payslips. HR_Admin/Approver can export approved payroll reports as CSV and inspect audit logs.

## Prototype calculation assumptions
- Salary components (basic, HRA, allowances and bonus) are treated as monthly values and prorated by payable attendance days divided by calendar days in the selected payroll period.
- Present and Paid Leave count as one payable day; Half-Day counts as 0.5; Absent and unrecorded dates do not count as payable.
- Overtime pay = recorded overtime hours × configured overtime rate.
- PF = prorated basic × configured PF percentage.
- TDS = gross salary × configured TDS percentage.
- These PF/TDS inputs are demonstration settings only. This is **not** a statutory Indian payroll/tax engine. Confirm company policy, statutory rules, rounding and proration before production use.

## Important limitations
This is a functional academic/demo prototype, not a production payroll platform. It does not implement email-based password reset, multi-factor authentication, employee editing/deactivation screens, leave approval, bank transfers, government e-filing, biometric integration, advanced tax slabs, or hardened production security. The demo password reset form directly updates a password and must be replaced with a verified token/email workflow. Change `SECRET_KEY`, use HTTPS, add CSRF protection, enforce secure password policy, and use a production database/backups before deployment. Do not use real employee/payroll data in this demo.
