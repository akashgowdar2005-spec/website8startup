# 80startup Django backend

The Django backend serves the 80startup site and persists startup profiles,
investor interest, mentor offers, and contact enquiries in SQLite. Public
founder submissions stay private until the owner approves them. Approval
immediately publishes the startup and updates its status. Investor and mentor
contact details and pitch decks are private.

## Project layout

- `startup_hub/` contains Django settings, root URLs, and server entry points.
- `enquiries/` contains the Django app, database models, migrations, and the
  founder, owner, and people feature modules.
- `enquiries/templates/enquiries/` contains the public showcase templates.
- `prototypes/assets/` keeps unused standalone CSS and JavaScript files
  separate from the Django site.
- `private_uploads/` stores private founder uploads; `db.sqlite3` stores local
  development data.

## Run locally

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:DJANGO_DEBUG = "true"
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open `http://127.0.0.1:8000/` for the 80startup public showcase. The same site
is also available at `/site/`. The direct owner link is `/owner/login/`.
In VS Code, use **Terminal > Run Build Task** (or press **Ctrl+Shift+B**) and
select **Run Django website** to start the local server. Then open
`http://127.0.0.1:8000/`. Do not use Live Server for this Django template.
Use **Startup Registrations** to review founder applications,
request changes, approve or reject them. Approval publishes automatically;
owner-created profiles also publish when saved. Startup deletion requires
confirmation and removes the public profile, related applications, enquiries,
analytics and uploaded files. Existing unassigned startups remain manageable
by the owner.
`/admin/` remains available as a superuser-only fallback.

Founders register at `/founder/register/`; account creation saves a private
startup draft, signs the founder in and redirects directly to `/founder/`.
Existing founders sign in at `/founder/login/` with their registered email,
password and optional Remember Me session. Forgot-password recovery is at
`/founder/password-reset/`. The private founder dashboard supports drafts,
detailed startup applications, logo and image uploads, a PDF pitch deck,
status tracking, resubmission after change requests, messages and profile
updates. Each founder can only view and edit their own applications. The owner
is the only role that can approve and publish an application. The founder
dashboard reports unique visitors, distinct investor and mentor contacts,
enquiry totals, contact requests, and daily/monthly activity for published
startups. Founders can review and reply to their own investor and mentor
enquiries. Pitch decks and
unpublished images are stored under `private_uploads/` and served through
access-checked views; the public API exposes only approved, published profiles
and their public images.

Investor and mentor accounts are available at `/investor/register/` and
`/mentor/register/`, with separate login and dashboard pages. New account
profiles begin as pending review; owners manage them in
`/owner/investor-registrations/` and `/owner/mentor-registrations/`. The owner
console's **Enquiries** page combines website enquiries, investor offers and
mentor offers, with status, staff assignment, saved replies and email follow-up.
Founders see investor and mentor offers only for startups assigned to them and
can reply from their dashboard. Owner-to-founder status updates and private
messages appear in the founder's Messages inbox.

Opening a published startup profile records one anonymous unique-browser view
per startup per day. The site stores a first-party random cookie and a
server-keyed hash only; it does not store visitor IP addresses. Dashboard
charts use recorded profile views and submitted enquiries, not sample counts.

New owner approvals publish immediately. The publication queue command remains
available for applications that were already approved or scheduled before this
change. To process those scheduled applications and deadline alerts, configure
a host scheduler to run:

```powershell
.\.venv\Scripts\python.exe manage.py process_publication_queue
```

For Windows, create a Task Scheduler task that runs this command every 15
minutes, using the project's root directory as **Start in**. Set
`PUBLICATION_TIME_ZONE`, `PUBLICATION_WORKING_START`,
`PUBLICATION_WORKING_END`, and optional comma-separated ISO dates in
`PUBLICATION_HOLIDAYS` to configure the calendar. Deadline alerts are shown in
the owner dashboard; scheduled publication is processed by the command, not by
a long-running Django web worker.

The API lists public startups at `GET /api/startups/`; startup submissions must
use the authenticated founder portal. Investor offers, mentor offers, and
contact enquiries remain available at `POST /api/investor-offers/`,
`/api/mentor-offers/`, and `/api/enquiries/`. Browser form requests use Django
CSRF protection. Investment submissions are expressions of interest only; this
project does not process payments or execute investments.

In debug mode, password reset emails are written to the console. For SMTP
delivery outside development, configure `DJANGO_EMAIL_HOST`, `DJANGO_EMAIL_PORT`,
`DJANGO_EMAIL_HOST_USER`, `DJANGO_EMAIL_HOST_PASSWORD`, `DJANGO_EMAIL_USE_TLS`,
and `DJANGO_DEFAULT_FROM_EMAIL` in the environment. `DJANGO_EMAIL_BACKEND` can
override Django's debug-console or production-SMTP default.

The initial migration loads five sample startups. Review and replace the sample
profiles with verified information before deployment.

Run tests with `python manage.py test`.

For deployment, set a private `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`,
and `DJANGO_DEBUG=false`. Django refuses to start without an explicit secret
key when debug mode is disabled.
