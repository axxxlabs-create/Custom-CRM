# Axxx CRM 1.2.0 — standalone MVP
**Research module** — See [RESEARCH.md](RESEARCH.md) for worker startup, model settings, email and phone alerts.

A runnable local CRM prototype for Freelancer project 40869108. This version uses Python/Flask and SQLite to support the Axxx Labs Termux/Ubuntu workflow. **The original quotation proposed Laravel/PHP and MariaDB; this is an alternative prototype, not that production implementation.**

## Install (Termux / Linux)
Download and unpack the archive. Use a private application directory, not shared storage, for its database and secret.
```bash
unzip AxxxCRM-1.0.0.zip
cd AxxxCRM
bash install.sh
bash manage.sh start
```
Enter your own administrator email and strong password during installation. Open http://127.0.0.1:8780 in your browser. Stop the foreground development server with Ctrl+C. Set PORT=8781 if 8780 is occupied. No shared default credentials or sample client data are shipped.

Requirements: Python 3.10+, venv, pip, SQLite, network access for installing packages. On Termux, `pkg install python unzip`. On Debian/Ubuntu, `sudo apt install python3 python3-venv unzip`.

## Included modules
- Dashboard showing accessible record counts, sales stages, overdue work and administrator activity.
- Customer contacts, company, notes, owner and history.
- Lead pipeline (New, Qualified, Proposal, Won, Lost), estimated currency value and transaction-safe conversion to a customer.
- Customer-linked projects; project-linked tasks with owner and due date.
- Customer-linked support tickets, priorities, status and internal staff replies.
- Module-level role enforcement, staff creation, deactivation, password reset and role changes by admin.
- Search, status filters, CSV export, per-record history, admin audit history, and database backup command.
- Read-only session-authenticated JSON customer API.

## Role matrix
All access is workspace-wide per module; owner assignment is tracking, not per-record authorization.
| Role | Read access | Write access |
|---|---|---|
| Admin | All modules | All modules, staff and deletion |
| Sales | Customers, Leads, Projects | Customers, Leads |
| Marketing | Customers, Leads | Leads |
| Projects | Projects, Tasks | Projects, Tasks |
| Support | Tickets | Tickets |

Project and support staff can choose existing customer names for linked records. Staff with module access can export that module. Only sales/admin can convert leads. Staff replies are internal, not emails to customers.

## Backup & restore
```bash
mkdir -p backups
bash manage.sh backup --output "backups/crm-$(date +%F-%H%M%S).sqlite3"
bash manage.sh reset-password --email admin@example.com
bash manage.sh test
```
Backups contain confidential business information. Keep them private and encrypted at rest. The backup command uses SQLite's backup API and checks integrity; it refuses to overwrite an existing output. To restore, stop the application, preserve the current data/crm.sqlite3 separately, copy the chosen backup into that path, and restart. Keep the secret.key private and preserve it when migrating an installation. Changing it revokes existing sessions. No wipe/reset command is shipped.

## API
Authenticated GET /api/v1/customers and GET /api/v1/customers/<id> return JSON only to a logged-in user with customer read permission. Optional query q filters by text. Unauthenticated requests return 401. This does not yet implement service-to-service integration tokens; do not use session cookies as machine credentials.

## Deployment and limitations
Local demo/MVP, not audited or ready to expose publicly. The installer and foreground launch path target Termux/Ubuntu; executed integration tests were run in Linux/Python 3.12, not Android or a real Ubuntu server. This application uses parameterized values, password hashing, CSRF protection, server-side role checks and SQLite foreign keys. Before any public deployment: configure HTTPS, secure cookies (AXCRM_HTTPS=1), login throttling, staff session revocation, managed secrets, monitoring, tested backups, data retention, and an independent security review. Use a production WSGI server and reverse proxy instead of Flask's development server. Example behind a configured HTTPS proxy: `.venv/bin/gunicorn -b 127.0.0.1:8780 'app:create_app()'`. Set AXCRM_DATA to a private writable directory if needed. AXCRM_SECRET can override generated local secret.

Not included: customer self-service portal, campaign automation, customer email delivery, third-party payment/website integration, machine API authentication, advanced reporting, MariaDB migration or actual Laravel implementation. Scope includes basic CRUD and workflow operations; audit entries record changes, not immutable forensic records. No hosted service has been deployed. Settings forms have been exercised with Flask tests. Visual layout still needs browser verification.

## Tests
Run `bash manage.sh test` after installation. Network and model tests use simulated responses.
