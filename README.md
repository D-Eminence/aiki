# Aiki

A workspace where you say what you need and an AI helper does it: to-dos, files, chats, routines that run on a schedule,
and Gmail, Google Calendar and Google Drive connections. Anything that leaves the app (an email) waits for the person's OK.

This repository is the whole product: the server, the web app, Docker and Render files, and the tests.

```
server/   FastAPI + PostgreSQL. Accounts, sync, files, the Claude helper, routines, Google, Paystack, email.
web/      The web app. Plain JavaScript in src/js, built into ONE file (dist/aiki.html) by `python build.py`.
          Opened as a plain file it still works as an offline demo; served by the server it is the real app.
e2e/      Browser tests that drive the real server with Claude, Google and Paystack replaced by scripted fakes.
Dockerfile, docker-compose.yml, render.yaml, .env.example
```

## What is real and what has only been tested against stand-ins

Read this before you launch.

| Part | Status |
|---|---|
| Accounts, sign-in, password reset, sessions, workspaces, invitations, roles | Built and tested (server tests and browser tests) |
| Sync between devices, offline editing, live updates, private chats | Built and tested, including two browsers at once |
| Files, uploads, editing, export, delete account | Built and tested |
| Team work: reviews with star ratings, streaks, penalties, files on to-dos, policies to agree to | Built and tested (server tests and a two-person browser test). Penalty amounts in naira are **records only**: Aiki never collects money |
| Team chat | Built and tested (server tests, browser tests with several people) |
| Calls and meetings (audio and video, screen sharing, hands, reactions, chat, notes, recording) | Built and tested with real browsers on this machine using a fake camera and microphone (real WebRTC between three browsers, one a phone-sized screen; ten people on one call with eight of them as stand-ins that send no sound or picture). **Not tested across the real internet, between real phones, on real mobile networks or with a TURN relay.** Some networks need the relay (`CALL_TURN_*`) |
| Meeting invitations by email, guests from outside with a PIN | Built and tested (server tests, and a browser test with a guest on a phone-sized screen, a member and a host) |
| Web push notifications and reminders | Built and tested up to the push service: the message is encrypted and signed as the standards say (the standard's own worked example is a test) and the sending, reminder and opt-out rules are tested. **Delivery through Google's, Apple's and Mozilla's push services was not tested** (this machine cannot reach them) |
| Claude helper with tools (to-dos, files, routines, email drafts) | Built. Tested against a **scripted fake of the Claude API**, not the live one |
| Routines on a schedule, results to Inbox | Built and tested (claiming, no double runs). Real scheduled runs need a Claude key |
| Gmail (send only, after the person approves each email), Calendar (events, read only), Drive (only the files the person picks in Google's file picker) | Built. Tested against a **fake Google**, not the live one. The real Google Picker has never been opened from here, because this workspace cannot reach Google |
| Paystack plans, webhook, cancel | Built. Tested against a **fake Paystack**, not the live one |
| Email (SMTP) | Built. Tested with an in-memory outbox, **not a real mail server** |
| S3 file storage | Written, **not tested against a real bucket** |
| Docker image | Dockerfile steps were reproduced by hand (clean install, production boot, health check). **A real `docker build` was not run** |
| Vercel + Supabase mode | Built and tested against a local stand-in for Vercel's runtime that uses Vercel's own `wait_until` and deadline code and enforces its 4.5 MB limits, with PgBouncer in transaction mode standing in for Supabase's pooler and an S3 emulator for Supabase Storage. **Not yet deployed to a real Vercel or Supabase project** |

The first time you connect each live service, test it end to end yourself: connect a Google account, make a real
Paystack test payment, send a real invitation email. Section "Connect the services" says how.

## Run it on your computer

Docker (easiest):

```bash
cp .env.example .env
# edit .env: set SECRET_KEY (see "Deploy" below) and BASE_URL=http://localhost:8000. Everything else can stay empty for a try-out.
docker compose up --build     # http://localhost:8000
```

Without Docker (needs Python 3.12+):

```bash
cd web && python build.py && cd ..                       # builds web/dist/aiki.html
cd server && python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
export DATABASE_URL=sqlite:///./aiki.db                  # fine for trying it; use PostgreSQL for real
uvicorn aiki.main:app --reload                           # http://localhost:8000
```

With no keys at all the app still works: sign up, to-dos, files, chat with the built-in demo helper. Google, payments and
the AI helper show a plain "not set up yet" message until you add their keys.

## Deploy

**Render:** push this repo to GitHub, then New > Blueprint and pick it. `render.yaml` creates the web service, a PostgreSQL
database and a disk for files. Fill in the secrets it asks for (at least `BASE_URL`). Use your own domain and HTTPS.

**Anywhere with Docker:** build the image, run it with the variables from `.env.example`, point it at a PostgreSQL 14+
database, and put HTTPS in front (Caddy, nginx, a cloud load balancer). The container listens on `$PORT` (8000).
`GET /healthz` is the health check. Database migrations run by themselves on start.

**Vercel + Supabase:** see the next section.

Production rules the server enforces: `ENV=prod` refuses to start without a `SECRET_KEY` of 32+ characters and
without PostgreSQL. On Vercel it also needs S3 storage and a `CRON_SECRET`.

## Deploy on Vercel + Supabase

Vercel runs the server as a Python Function; Supabase provides PostgreSQL and file storage. Everything the app does on
Docker it also does here; what differs underneath:

| On a normal server | On Vercel |
|---|---|
| Helper replies, routine runs and emails run in background threads | They run after the response inside the same invocation, through Vercel's `wait_until`, and must finish within the function's maximum duration (300 s on Hobby, up to 800 s on Pro). A reply that would run longer stops cleanly and says so |
| A scheduler thread checks routines every 20 s | Supabase Cron calls `/api/internal/tick` every 30 s (`deploy/supabase/cron.sql`) |
| Live updates use PostgreSQL `LISTEN` | Each instance checks the change counters of the workspaces its open streams follow, once every 1.5 s. Streams end just before the function's deadline and the browser reconnects |
| Rate limits counted in memory | Counted in the database, shared by every instance |
| Uploads up to `MAX_UPLOAD_MB` in one request | Vercel takes at most 4.5 MB per request, so bigger files go up in 4 MB pieces (automatic) |
| The data export is one zip | Exports bigger than 250 MB come as several zips, each downloaded separately (`EXPORT_PART_MB`) |
| Migrations run on start | The same, on each cold start. A database lock makes sure only one instance applies them |

### 1. Supabase
1. Create a project. Pick the region closest to your users, and put the Vercel function in the same region (step 2).
2. **Database:** Connect > **Transaction pooler** > copy the URI (port 6543). Add `?sslmode=require` at the end. That is
   `DATABASE_URL`. (The direct connection is IPv6 only and Vercel cannot reach it; the session pooler on port 5432 also works.)
3. **Storage:** create a **private** bucket, for example `aiki-files`. Storage > Settings > **S3 connection**: turn it on,
   note the endpoint and region, and create an access key. Those are `S3_ENDPOINT_URL`
   (`https://<project-ref>.storage.supabase.co/storage/v1/s3`), `S3_REGION`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, and the bucket
   name is `S3_BUCKET`. Keep the keys server-side only: they give full access to storage.
4. **Data API:** Aiki does not use Supabase's Data API (PostgREST) or Supabase Auth. Its migrations turn on row level
   security on every table, so the Data API cannot read them; you can also switch the Data API off in the project settings.
   `python -m aiki.check` (step 3) confirms it.

### 2. Vercel
1. Import the repository. Keep the root directory as the repository root: Vercel finds `app.py` (FastAPI) and installs
   `requirements.txt`. `vercel.json` sets the function's maximum duration.
2. Settings > Functions: set the **region** to the one next to your Supabase project. Keep **Fluid compute** on (the default).
3. Environment variables (Production):
   - `ENV=prod`, `SECRET_KEY` (see above), `BASE_URL` (your https address), `DATABASE_URL` (step 1.2)
   - `STORAGE_BACKEND=s3`, `S3_BUCKET`, `S3_REGION`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY` (step 1.3)
   - `CRON_SECRET`: 16+ random characters (`python -c "import secrets;print(secrets.token_urlsafe(32))"`)
   - the service keys you use: `ANTHROPIC_API_KEY`, `GOOGLE_*`, `PAYSTACK_*`, `SMTP_*`, `MAIL_FROM` (section "Connect the services")
4. On the **Pro** plan you can give long helper runs more time: set `"maxDuration": 800` in `vercel.json` and
   `FUNCTION_MAX_SECONDS=800`. The two must match. Note that Vercel's Hobby plan is for non-commercial use; with paid plans
   in Aiki you will likely need Pro. Check Vercel's current terms.
5. Add your domain. Google's redirect URI (`BASE_URL/api/apps/google/callback`) and Paystack's webhook
   (`BASE_URL/api/billing/webhook`) use it, as on any other host.

### 3. Check, deploy, schedule
1. Before the first deploy, on your computer, with the production values in `server/.env`:
   `cd server && python -m aiki.check --migrate`. It creates the tables, checks row level security, and writes, reads and
   deletes a test file in the bucket. Fix anything marked FAIL.
2. Deploy. Open `BASE_URL/healthz`: it should say `{"ok":true,...}`.
3. In Supabase, SQL Editor: paste `deploy/supabase/cron.sql`, replace the two `CHANGE ME` values (your address and
   `CRON_SECRET`), run it. After a minute, `select status_code from net._http_response order by created desc limit 5;`
   should show 200s. Without this job, routines never run.
4. Test end to end: sign up, upload a file over 5 MB, ask a helper something, run a routine now, export your data.

**Live updates and cost.** With `LIVE_UPDATES=sse` (the default) every open tab keeps one streaming request open, renewed
about every five minutes. Fluid compute lets many share one instance, but an instance stays up while any tab is open,
and you pay for that time. `LIVE_UPDATES=poll` switches browsers to asking every 15 s (every 2.5 s while a helper is
replying), which costs far less on a quiet app. Changes still appear; just not instantly.

**`SECRET_KEY`** signs sessions and encrypts the Claude keys and Google tokens stored in the database. Generate it once
(`python -c "import secrets;print(secrets.token_urlsafe(48))"`), keep it safe, and never change it casually: changing it
signs everyone out and makes saved keys and Google connections unreadable (people reconnect).

## Configuration

All settings are environment variables (see `.env.example` for the full list with comments).

| Variable | What it does |
|---|---|
| `ENV` | `prod` for real use. Turns on strict checks and hides the API docs |
| `SECRET_KEY`, `DATABASE_URL`, `BASE_URL` | Required in production. `BASE_URL` is the public https address |
| `ANTHROPIC_API_KEY` | The platform's Claude key. Optional: without it, each workspace can add its own key in Settings |
| `DEFAULT_MODEL` | Model used when a workspace does not choose one. Default `claude-sonnet-5-6` |
| `AI_EFFORT` | How hard Claude Opus, Sonnet and Fable 5 models think before answering: `low`, `medium`, `high`, `xhigh` (default) or `max`. Higher gives better answers, takes longer and costs more |
| `ADMIN_EMAILS` | Who may use `/admin` (comma-separated emails). Empty by default, so `/admin` answers 404 until you set it. `/admin` has its own sign-in (no sign-up) with password reset; the account must have confirmed its address: Google sign-in, the email code, or the password reset link sent to it. See "Admin dashboard and speed" below |
| `LEGAL_NAME`, `LEGAL_CONTACT_EMAIL` | Who runs the service, and the contact address, shown on the `/about`, `/privacy` and `/terms` pages. Defaults `AIKI WORKSPACE` and `aikiworkflow@gmail.com`: set your own if you run your own copy |
| `LANDING_PAGE` | `true` (default) = people who are not signed in see a welcome page at `/`; `/?app=1` always opens the app. `false` = `/` opens the app, as before |
| `PWA` | `true` (default) = people can install Aiki on a phone or computer and open it with no connection. `false` = switches it off and clears it from devices that already have it |
| `ALLOW_OWN_API_KEY` | `false` (default) = people cannot add their own Claude key; the platform key does everything. `true` = workspace owners may add one |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Turns on Gmail, Calendar, Drive and "Continue with Google" |
| `GOOGLE_SIGNIN` | `false` hides "Continue with Google" on the sign-in and sign-up screens. Default `true` |
| `GOOGLE_APPS` | Which Google apps can be connected: any of `gmail`, `gcal`, `gdrive`. Default all three. An app left out shows as "Coming soon" |
| `FREE_FOR_ALL` | `true` (default) = the Free plan has no limits. `false` = the Free limits in `plans.py` apply. Paid plans always keep theirs |
| `GOOGLE_READ_ACCESS` | `false` (default) = Gmail is send-only and Aiki never reads or searches the inbox or the whole Drive, so it asks for no Google "restricted" scope (see below). Drive works through the file picker. `true` = also ask for `gmail.readonly` (email search) and `drive.readonly`; only set it after Google's security assessment, and after adding those two scopes to your consent screen |
| `GOOGLE_DRIVE_ACCESS` | `picked` (default) = only the files the person picks in Google's file picker (`drive.file`). `auto` = the whole Drive read-only while `GOOGLE_READ_ACCESS=true`, otherwise picked. `all` = whole-Drive read-only, ignored when reading is off |
| `GOOGLE_PICKER_KEY` | A browser API key for the Google Picker (not secret; see the Google steps). Without it, picked-file Drive shows as "Coming soon" |
| `GOOGLE_PROJECT_NUMBER` | The Google Cloud project number (digits, not the project id). Leave empty: it is read from the start of `GOOGLE_CLIENT_ID` (`123456789012-abc.apps.googleusercontent.com` gives `123456789012`). Set it only if yours does not start that way |
| `CALLS` | `true` (default) = calls and meetings are on. `false` = the Calls page, call buttons and the call routes switch off (team chat stays on) |
| `CALL_MAX_PEOPLE` | Most people on one call. Default `12`. Everyone sends video to everyone, so past about 12 a phone or home connection runs out |
| `CALL_STUN_URLS` | Comma-separated STUN servers the devices use to find each other. Default is two free Google ones (Google learns the devices' IP addresses; set your own to avoid that) |
| `CALL_TURN_URLS`, `CALL_TURN_USERNAME`, `CALL_TURN_CREDENTIAL` | An optional relay (TURN) for people whose network blocks direct connections (some offices, schools and mobile networks). Leave empty to run without one |
| `CALL_CLOUDFLARE_TURN_KEY_ID`, `CALL_CLOUDFLARE_TURN_SECRET` | Cloudflare's managed relay (the first 1,000 GB a month is free): create a TURN key in the Cloudflare dashboard under Realtime, TURN Server. Aiki asks Cloudflare for logins that expire after a day, so the secret never reaches a browser. Used first when set; `CALL_TURN_*` is the fallback |
| `CALL_TURN_SECRET` | For your own coturn server with `use-auth-secret`: Aiki makes short-lived per-person passwords from this secret instead of using one shared username and password |
| `CALL_RECORDINGS` | `true` (default) = a person on a call can record it (everyone is told). `false` = nobody can |
| `CALL_RECORDING_MAX_MB` | One recording stops at this size. Default `300` |
| `PAYSTACK_SECRET_KEY`, `PAYSTACK_PLAN_PLUS`, `PAYSTACK_PLAN_BUSINESS` | Turns on paid plans |
| `SMTP_*`, `MAIL_FROM` | Email for invitations, password reset, routine results. Without SMTP, the invite dialog shows the link to share by hand |
| `REQUIRE_EMAIL_VERIFICATION` | Make people confirm their email before signing in (needs SMTP). They type a 6-digit code (15 minutes, 5 tries) or click the link in the same email |
| `SIGNUPS_ENABLED` | `false` closes public sign-up (invitations still work) |
| `STORAGE_BACKEND` | `local` (a folder or disk, `STORAGE_DIR`) or `s3` (`S3_*`) |
| `MAX_UPLOAD_MB` | Largest single upload |
| `RUN_SCHEDULER` | Whether this instance runs routines (see Scaling) |

## Connect the services

### Claude (the AI helper)
Two ways, and you can use both:
1. **Platform key.** Set `ANTHROPIC_API_KEY`. Every workspace gets helpers, limited by its plan's daily actions. You pay Anthropic for all of it, so the plan limits are your cost control. With `FREE_FOR_ALL=true` (the default) the Free plan has **no** limit, so set a monthly spend limit in the Anthropic Console and consider `DEFAULT_MODEL=claude-haiku-5-5`.
2. **Their own key (off by default).** With `ALLOW_OWN_API_KEY=true`, a workspace owner can paste a Claude key in Settings > AI helper. It is stored encrypted, never sent back to the browser, and Aiki then applies no daily limit to that workspace. With the default `false`, nobody sees a key field, the server refuses any key it is sent, and a key saved earlier is ignored, so only your platform key is used.

### Google (Gmail, Calendar, Drive)
1. In Google Cloud Console create a project, then APIs and services > enable the Gmail API, Google Calendar API and Google Drive API.
2. OAuth consent screen: add your app name, support email, privacy policy and terms links. Add exactly the scopes the app asks for: `openid`, `email`, `profile`, `gmail.send`, `calendar.events.readonly` and `drive.file`. Add `gmail.readonly` and `drive.readonly` only if you set `GOOGLE_READ_ACCESS=true` (they are restricted: see below).
3. Credentials > Create OAuth client ID > Web application. Add **both** authorised redirect URIs (exactly, with https): `BASE_URL/api/apps/google/callback` (connecting Gmail, Calendar, Drive) and `BASE_URL/api/auth/google/callback` ("Continue with Google").
4. Put the client id and secret in `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.
   **For Drive files people pick** (the lighter way to offer Drive): APIs and services > enable the **Google Picker API**. Credentials > Create credentials > **API key**, then restrict it: API restrictions = Google Picker API only; Website restrictions = `BASE_URL/*` and `https://docs.google.com/*`. Put it in `GOOGLE_PICKER_KEY`. A browser API key is not a secret, but the restrictions are what keep it yours. Nothing else is needed: the project number comes from your client id.
5. Set `GOOGLE_APPS` to the apps whose API you enabled in step 1 (for example `gmail`). The others show as "Coming soon" instead of failing at Google.
6. OAuth consent screen > Audience: **Publish app** (move it from Testing to In production). In Testing mode only the test users you list can sign in or connect, and connections expire after about a week.

**Continue with Google** asks only for `openid email profile`, which need no Google review. It signs people in by their Google account id, and links to an existing Aiki account with the same email only when Google says the email is verified. If that account was never confirmed by email, Aiki removes its password and signs out its other sessions first, so nobody who pre-registered someone else's email keeps access. A person who joined with Google has no password until they set one in Settings > Security.

**Important: Google verification decides how you can launch.** Google sorts scopes into tiers:

| What Aiki asks for | Google's tier | What it needs |
|---|---|---|
| `calendar.events.readonly` (see events only: not your list of calendars or their settings; connections made earlier with `calendar.readonly` keep working) | Sensitive | Google's app verification |
| `gmail.send` (send approved email) | Sensitive | Google's app verification |
| `gmail.readonly` (search and read email; only with `GOOGLE_READ_ACCESS=true`) | **Restricted** | Verification **plus an annual third-party security assessment (CASA)** |
| `drive.file` (only files the person picks in Google's file picker) | Non-sensitive | No scope review by Google |
| `drive.readonly` (find and read the whole Drive, only with `GOOGLE_READ_ACCESS=true` and `GOOGLE_DRIVE_ACCESS=all` or `auto`) | **Restricted** | Verification **plus the same assessment** |

Until Google verifies the app, only people you list as test users can connect (and in "Testing" mode Google expires their
connection after about a week), and everyone else sees an "unverified app" warning. Verification needs a privacy policy, a
public home page, and a demo video of the permissions in use. The security assessment for restricted scopes is the slow and
costly part. Check Google's current rules and prices before you plan a launch date.

That is why the code defaults are **`GOOGLE_READ_ACCESS=false`** and **`GOOGLE_DRIVE_ACCESS=picked`**. With them Aiki asks Google only for the two
sensitive scopes plus the non-sensitive `drive.file`: Gmail is send-only (helpers draft emails, you approve each one, then it is sent; helpers have no
email-search tool), Calendar shows events read only, and Google Drive is **picked files**: the person presses "Choose files" under Apps, Google Drive,
picks files in Google's own picker, and helpers can search and read only those files, never anything else in the Drive. (Without `GOOGLE_PICKER_KEY`
Drive shows as "coming soon".) The `/about`, `/privacy` and `/terms` pages and the connect screens say exactly this, and they are built from the same
settings, so they follow the switches. To offer email search and whole-Drive reading later, set `GOOGLE_READ_ACCESS=true` once you have been through
the assessment and added the two restricted scopes to your consent screen.

**People who connected under the old, broader permission.** A Gmail or Drive connection that still holds `gmail.readonly` or `drive.readonly` while the
server no longer asks for them keeps working for what is allowed (helpers do not use the extra permission), and the Apps page shows **"Reconnect to use the
narrower permission"** on it. Reconnecting first revokes the old token with Google, then sends the person to the consent screen for the narrower permission.
Disconnecting, deleting a workspace and deleting an account also revoke the tokens with Google.

The three settings together for the narrow setup, and what the pages show: `GOOGLE_READ_ACCESS=false`, `GOOGLE_DRIVE_ACCESS=picked`, `LEGAL_NAME=AIKI WORKSPACE`
(plus `LEGAL_CONTACT_EMAIL`). Change the date `UPDATED` in `server/aiki/routers/legal.py` whenever you change what the pages say.

How picked files work, and what to expect:
- Only the person who connected Drive can choose files for that connection. Readable types only: Google Docs, Sheets and Slides, and text, CSV, JSON and Markdown files. At most 20 files per picking session and 100 per connection.
- The picker opens in a full-screen frame inside Aiki (its page, `/drive-picker`, has its own content-security policy listing Google's picker hosts). The server hands it a token that holds only `drive.file`, and checks every picked file with Google before it is stored in `drive_picks`.
- Taking a file off the list stops helpers using it. Google keeps the per-file permission until the person disconnects Drive (or removes Aiki in their Google account), because Google offers no way for an app to withdraw one file.
- Someone who connected the whole Drive earlier sees "Reconnect to use the narrower permission" on Google Drive. Reconnecting revokes the old token and asks for `drive.file` only; then they choose their files.
- If the picker shows a blank frame on your real Google project, open the browser console: it names any host the policy blocked, and the list is `PICKER_CSP` in `server/aiki/routers/apps.py`.

### Paystack (plans, in naira)
1. In Paystack, create two **Plans** (monthly): Plus and Business. The amounts must match `server/aiki/services/plans.py` (default 5,000 and 25,000 naira).
2. Set `PAYSTACK_SECRET_KEY`, `PAYSTACK_PLAN_PLUS` and `PAYSTACK_PLAN_BUSINESS` (the plan codes, `PLN_...`).
3. Settings > API Keys & Webhooks: set the webhook URL to `BASE_URL/api/billing/webhook`. The server checks Paystack's signature and ignores anything unsigned.
4. Test with Paystack's test mode and a test card before going live: buy a plan, check the plan changes, cancel it, check it stays until the period ends.

Prices and limits are only **defaults**. Change them in `server/aiki/services/plans.py` (price, daily actions, routines,
people, apps, storage, and the perk lines shown to customers), keep the Paystack plan amounts in step, and restart.
The perks text should only promise what the code enforces.

### Email
Set the `SMTP_*` variables and `MAIL_FROM` (use an address on a domain you have set up SPF and DKIM for, or mail goes to spam).

### S3 files
Set `STORAGE_BACKEND=s3` and the `S3_*` variables. Any S3-compatible store works through `S3_ENDPOINT_URL`. This is untested against a real bucket, so try an upload, a download and a delete first.

## Install and offline

Aiki is a progressive web app. On Android and desktop Chrome or Edge, Settings > About and the phone menu (More) show **Install Aiki**;
on iPhone and iPad they explain Share > Add to Home Screen. Installed, it opens full screen from the home screen or apps list, at `/?app=1`
(so it skips the welcome page).

- **What is kept on the device.** A service worker (`/sw.js`) keeps the app itself and the Privacy, Terms and About pages. It never keeps
  anything under `/api/`. The app keeps a copy of the open workspace in the browser (IndexedDB), refreshed after every sync, so
  it can open with no connection.
- **Offline.** You can read your to-dos, chats, helpers, routines and inbox and change to-dos, routines and settings. Changes are
  kept as unsent edits and go to the server when the connection returns (the same queue Aiki always used). Things that need the
  server do not work offline: asking a helper, opening a file's contents, connecting an app, billing.
- **Updates.** The app is fetched from the network first, so people get new versions as soon as they are online; the saved copy
  is used when the network fails or takes more than five seconds.
- **Signing out** (or an expired sign-in) removes the saved copy from the device. On a shared computer, always sign out.
- **Off switch.** `PWA=false` removes the manifest and icons. The next time a device opens Aiki while online, the app removes the
  worker, the saved app files and the saved workspace copy from that device (a device that stays offline keeps them until it connects).
- The icons are in `web/src/icons`; `python web/make_icons.py` redraws them if the logo changes.

## Teams: reviews, scores, policies, polls and documents

These work in the online (signed-in) app. The offline single-user mode hides Scores, Policies, Polls and Documents.

- **Assigning.** When someone gives a to-do to another person, the server records who gave it (`assignedBy`). Anyone involved can
  edit it at any stage, with no need to mark it done. Only the person who assigned it, or an admin, can change the assignee, the
  deadline, cancel it or delete it. To-dos you give to a helper or leave unassigned need no review and do not score. To-dos you keep for
  yourself have their own, lighter streak (below).
- **Hand in and review.** The assignee presses **Submit for review** (status *In review*). Only the person who assigned it can finish
  it: they give 1 to 5 stars and a comment (a comment is required below the "done well" rating, or when sending it back for rework).
  If that person has left the workspace, an admin can review. A finished, reviewed to-do is closed; comments and files can still be added.
  The server refuses every other route to *Done* (including the AI helper's `update_todo` tool).
- **Files on to-dos.** Both sides can attach pictures, PDF, CSV, Excel and Word files (`png jpg jpeg gif webp pdf csv xls xlsx doc docx`,
  checked by file signature, not just the name). Attachments are visible to everyone who can see the to-do and are deleted with it.
- **Streaks and points.** A to-do handed in on time (before the end of its due day in the workspace time zone) and rated at or above
  `goodStars` (default 3) earns points equal to the stars and adds 1 to the streak. Agreeing to a policy on time earns 1 point and adds 1.
  A missed deadline, a low rating or a policy not agreed by its deadline sets the streak to 0.
- **Your own to-dos.** A to-do you assigned to yourself, with a due date, counts too: finishing it by the end of its due day gives 1 point
  and adds 1 to the streak (at most 5 points a day, so nobody farms it with throwaway to-dos). If the due day ends with it still open the
  streak goes back to 0 and the record says why. There is no penalty amount, because nobody else is involved, and the workspace penalty
  rules never apply to it. Finishing late changes nothing; a to-do made after its own due date, or reopened after it was done, is never punished.
- **Penalties.** An admin switches each rule on or off in Scores > Penalty rules and sets points off and a naira amount (all off by default;
  a miss still ends the streak). The server applies it by itself (`scoring.run_deadlines`, called by the scheduler tick every minute),
  records it for the person and for whoever assigned the work or published the policy, and tells both in their Inbox. Points never go
  below 0 and the record shows what was really taken. An admin can **waive** a penalty: points and naira come back, the streak does not.
- **Policies.** Admins upload a policy file with an optional "agree by" date. Everyone else (not guests) reads it and presses
  **I have read and agree**; the agreement is stored with the time. Admins see who has and has not agreed and can ask everyone again (new version).
- **Who sees scores.** Each person sees their own score and record; admins see the whole team. The record of a penalty is also visible to
  the person on the other side of it.
- **Leaderboard.** Everyone in the workspace sees everyone's *streak* (never points or penalties, because a penalty takes points off) on
  Scores, ranked, with a tier: Copper from 1, Bronze 3, Silver 7, Gold 15, Diamond 30 (`scoring.TIERS`; the server sends the list, so the
  screen never carries its own copy). Guests are left out.
- **Who sees which to-do.** Owners and admins see all work. Everyone else (members and guests) is only sent the to-dos they are on (assigned
  to them, assigned by them, or added by them), the ones an admin **assigned to everyone** and the ones an admin **pinned**. This is done
  in the server for the snapshot, for incremental pulls (a to-do taken off someone is sent as a delete), for writes (a to-do you cannot
  see is "not found"), for the files attached to it, for the activity log (a member sees only their own entries) and for the helpers'
  tools. A pinned to-do is read-only for people who are not on it; work for everyone can be worked on by all. Only an admin can set
  `everyone` or `pinned`. Work for everyone has no single assignee, so it is never scored.
- **Home alerts.** Today shows a "Needs your attention" card: work given to you with a live countdown to the end of its due day and the
  penalty the workspace rules attach, reviews and policies waiting on you, meetings in the next 24 hours (`calls.upcoming`), live calls and
  unread messages. Reminders (toast, plus a browser pop-up when Aiki is in another tab and Settings > Notifications allows it) come at 3 hours,
  1 hour, 15 minutes and when the deadline passes, once each; a warning bar follows you to other screens while a deadline is under 3 hours
  away. All of this is worked out in the browser, so it only runs while Aiki is open; the server still records the penalty by itself.
- **Your workspaces.** The Spaces page starts with every workspace you belong to, the sidebar's workspace button and switcher menu list them
  too, and each shows a number before you open it: unread Inbox items + unread team chat + open work someone gave you or that was given to
  everyone. The open workspace is counted from what is on screen; the others come from `GET /api/workspace-badges` (counts only, nothing
  from inside them), asked for when you switch, after each sync and every 30 s while Aiki is visible, and only if you have two or more.
- **Invitations waiting for you.** `GET /api/invites/mine` lists open invitations sent to your email address, at the top of the workspace list
  (and in the switcher and phone sheet) with Join and Decline (`POST /api/invites/mine/{id}/accept|decline`). So a workspace you were invited
  to shows up whether you made your account first, signed up without the email link, or used the link. It only answers for a confirmed address
  (someone who signed up with another person's address must not see that person's invitations): an unconfirmed account is told there is an
  invitation and can confirm with a 6-digit code (`POST /api/invites/mine/confirm`, then `/api/auth/verify-code`), or use the emailed link.
- **"A newer version is ready".** The page carries a build id (`BUILD_ID`, a hash of the whole app, filled in by `web/build.py`) and
  `/api/config` reports the id of the copy the server has. A page opened before a deploy, or kept by the offline copy on a slow connection,
  sees the difference and shows a Refresh notice (checked at start-up, when you come back to the tab and every 5 minutes).
- **No example to-dos.** Starting points add example files, folders, spaces, routines and helpers, never to-dos.
- **Data.** Tables `member_stats`, `score_events`, `policy_acks` (migration `0004_team_reviews`; runs at start-up like the others),
  with row-level security on for Supabase. API: `POST /api/w/{id}/todos/{tid}/review`, `POST /policies/{pid}/agree`,
  `POST /policies/{pid}/renew`, `PUT /rules`, `POST /ledger/{eid}/waive`.

### Polls

Anyone who is not a guest can start a poll: a question, an optional description, 2 to 10 options, one choice or several, **named** or
**anonymous**, and an optional closing date. Everyone else in the workspace gets an Inbox item and a "polls to vote on" nudge.

- Votes live in their own table (`poll_votes`, migration `0005_polls`), never in the poll itself, and the server writes them
  (`POST /api/w/{id}/polls/{pid}/vote` with `{"choices": [...]}`; an empty list withdraws), so nobody can vote for somebody else or twice.
  People can change their vote while the poll is open. Guests can read polls but not vote.
- **Results are hidden until you have voted** (so people are not swayed), unless the poll is closed. The person who made the poll and
  admins always see them. An anonymous poll never sends names to anyone, not even the maker.
- Only the maker or an admin can edit, close, reopen or delete a poll. Once votes exist the options, the one-or-several setting and the
  anonymous setting are locked, so a result cannot be changed under people's feet. Deleting a poll deletes its votes.
- A poll closes itself after its closing date (the server checks the date on every read).

### Applications

For grants, programmes and jobs. Paste a form link (or the questions themselves) under **Applications**, for yourself or for your
organisation. A helper fills what your saved answers support, asks you for the rest, and keeps what you tell it for the next form.
You open the filled form, check it and press Submit: **Aiki never submits a form itself**, and it never ticks a declaration or
terms box for you.

- Google Forms can be read straight from a link. For a form on any other website, **Website forms** gives a bookmark called
  **Aiki Fill**: the person clicks it on the form, a small Aiki window drafts the answers, and **Fill the page** puts them in.
  The bookmark reads the questions, not what is typed; it skips password, card and ID-number boxes; and it never presses Submit.
  Forms inside a frame from another site must be opened in their own tab. File uploads and custom drop-down menus are left to the person.
- A filled-form link contains your answers, so keep it private.
- **Share from a phone**: on Android the installed app is in the share list; on iPhone a Shortcut posts to `/api/share` with a
  personal key (only its fingerprint is stored, and it can only add to that person's list). **Add screenshot** does the same from
  inside the app. The AI reads the screenshot, looks for the call's official page and lists it by deadline. Aiki does not store
  the picture; the copy in the phone's gallery stays until the person deletes it. A social-media post link on its own cannot be
  opened, so share a screenshot of the post.
- **Copy for Claude to check** (optional) puts every question and answer on the clipboard for a second reading elsewhere;
  **Paste corrections** brings the changes back.
- **Set up** holds the organisation's name, the email address for each side, and the daily search for new calls (web search on your
  Claude key, so it costs money). The daily search, queued drafts and reply checks run on the scheduled tick
  (`deploy/supabase/cron.sql` on Vercel).
- **Reply tracking** without server access to Gmail: the button of that name gives a Google Apps Script the person pastes into
  their own account (`gmail.readonly` only). It runs hourly, hands likely replies to `/api/mail-in` with that inbox's own key
  (only the fingerprint is stored), and works for up to five inboxes. No Google verification and no server setting is needed.
- **Zoho Mail replies:** **Connect Zoho** in the same box takes a "Self Client" key the person makes at api-console.zoho.com with
  three read permissions, so it needs neither a paid plan's IMAP nor forwarding. The secret and token are stored encrypted, the
  Inbox and Spam are checked every hour on the scheduled tick, and only likely replies are sent to the AI. Nothing is changed in
  the mailbox.
- **Reply tracking** can also be done by the server itself, which reads Gmail, so it works only with `GOOGLE_READ_ACCESS=true` (see "Connect the services": it is a restricted
  Google scope), and each person reconnects Gmail afterwards. A workspace holds one Gmail per person: for a second address, connect
  it in a second workspace and pick it in **Set up**.
- Applications and saved answers are private to the person who made them.

### Documents library

A shared shelf for product and project documentation, in **Documents**. Any non-guest member can add a document: a title, an optional
description, a product or project name to group it under, and a file (`pdf docx doc xlsx xls csv pptx ppt txt md` and pictures, checked by
file signature, up to the usual upload size). Everyone in the workspace can open or download it; PDFs and pictures preview in the app.

- **Versions.** The maker (or an admin) can upload a new version. The old file is kept in the document's history and can still be opened
  or downloaded from **Versions**; the last 50 versions are listed.
- Only the maker or an admin can edit, replace or delete a document; deleting it deletes every version. A file belongs to one document, and
  document files stay out of the general Files page. The files use the same storage and the same chunked upload as everything else.

## Team chat and calls

**Team chat** (the *Team chat* item in the menu). Channels, groups and one-to-one chats between people in the same workspace, text only.
- A **channel** is open to everyone in the workspace (guests can read but not write); an admin starts one. Channels can be archived.
- A **group** is started by any member (the Groups button, then New group) and is either **open** or **private**. An open group has a name and
  an optional topic; anyone in the workspace finds it under Groups and adds themselves (`GET /talk/rooms/browse`, `POST /talk/rooms/{id}/join`),
  and the starter can add people straight away. A private group is only for the people added to it, and looks like a missing group to everyone else.
  The starter (or an admin) can open a private group or close an open one; closing keeps the people who are in it. Guests cannot start, find or join groups.
- A private group and a **one-to-one chat** are private to the people in them. Workspace admins cannot read them (the server enforces this); the
  same goes for an open group they have not joined.
- Unread counts, edit and delete your own messages (the chat shows that a message was edited or deleted), and a chat updates live.

**Calls and meetings** (the *Calls* item). Audio or video, one-to-one or a group, started from a chat or as a meeting you set up for later.
- **Up to 12 people** (`CALL_MAX_PEOPLE`). **Share a screen**, **raise a hand** (the host sees who is waiting, in order, and can lower hands), send **emoji reactions** that float up on your tile,
  **chat inside the call**, and write **notes**.
- **Documented, not cleared.** Every call and meeting keeps a permanent record: who was invited, who joined and left and for how long, the
  notes and the in-call chat. Nobody can edit or delete a record, a note or a message. An admin cannot see a private one-to-one call they were not on.
- **Recording** is opt-in per call: the person who presses Record makes it in their own browser, everyone sees a "Recording" notice, and the
  file is stored with Aiki's other files (so it uses your storage: on Supabase Free that is a small allowance). Only a workspace admin can delete a recording, and
  the record then shows who deleted it and when. A recording made in a background tab can be choppy, because browsers slow hidden tabs.
- **How it works, and its limits.** Sound and picture go straight between people's devices (WebRTC, every person to every other person) and do not pass
  through Aiki, so there is nothing to pay for. Aiki only passes the small setup messages, by short polling (about one request every 1 to 2.5 seconds
  per person on a call, which matters on serverless hosting). The picture is sent smaller as more people join. Some networks block direct connections:
  set up a TURN relay (`CALL_TURN_*`) for those.
- **Sharing a screen.** A *Share* button (on browsers that can share a screen: Chrome, Edge, Firefox and Safari on a computer; most phones cannot start a share but can watch one)
  shows a window, tab or screen to everyone. One person shares at a time (the server enforces it), the host or an admin can stop someone's share, everyone sees the screen big
  with the faces in a strip beside it (under it on a phone), and a recording made during a share has the screen in it. The record notes who shared and for how long. The picture is
  sent sharp but with few frames, and smaller as more people join, because the sharer sends a copy to each person. There is no sound from the shared screen yet, and the
  browser's own screen picker is the only part that is not tested here.
- **Meetings and calendars.** A meeting set up for later has an *Add to Google Calendar* button (a link that opens Google Calendar with the title, time and agenda filled in) and a
  calendar file for Apple, Outlook and others. Neither needs a Google permission. Aiki does not ask how long a meeting is, so the calendar entry is half an hour.
- **Invite by email, and guests from outside.** The host types email addresses in *New meeting* (or later, on the meeting page: *Invite by email*). Someone who is in the
  workspace gets a link and joins with one click, no PIN. Anyone else gets a link (`/#/meet/<meeting>`) and a 6-digit PIN the host can read, copy and renew on the meeting page
  (`POST /calls/{id}/invite`, `/pin`, `/remove`). On that link a guest types a name and the PIN (10 tries per device per 10 minutes, 40 per meeting an hour, so a PIN cannot be guessed),
  waits in a lobby until the host has started the meeting, and joins the same call screen without an account. Their pass (12 hours) works for that one meeting only: they can talk,
  see, chat and raise a hand, but cannot open notes, recordings, the workspace or anything else, and show as "Name (guest)". The host can remove a guest (who cannot get back in with
  that pass); a new PIN stops the old one for new people but does not remove anyone already inside. The PIN is per meeting. A guest can sign in instead if they turn out to be in the workspace.

## Notifications when Aiki is closed (web push)

A person turns it on once per device in *Settings > Notifications > When Aiki is closed* (phone, laptop, any browser that supports it); a *Send a test* button checks it, and signing
out turns it off for that device. It is standard Web Push, written in the server (`services/push.py`, RFC 8291/8292), so there is nothing to install or pay for: the server makes
its own key pair the first time it is needed and keeps it in the database, so **no environment variables or dashboard settings are involved**. Messages only go to addresses of real
push services (Google, Mozilla, Apple, Microsoft); a person keeps at most 8 devices. iPhones and iPads allow it only for Aiki added to the Home Screen (Share, Add to Home Screen).

What arrives, always at once: a new team chat message, work given to you, a meeting invitation, a call or meeting that starts, a new Inbox item. What arrives from time to time
(`services/reminders.py`, run by the scheduler tick, so on Vercel it needs the same Supabase Cron call that runs routines):
- a **morning summary** (about 8 AM their time): to-dos due today, overdue work, work waiting for your review, unread chat, new Inbox items, meetings today. Nothing is sent when there is nothing to say;
- an **afternoon nudge** (about 3 PM) if work due today, overdue, or waiting for your review is still open;
- a heads-up **an hour before** and **10 minutes before** a meeting you are invited to;
- **chat you have not read** after 10 minutes (one reminder an hour at most, however many rooms).
- **application deadlines**: a week, three days and one day before, and on the day.

An application that is waiting on the person (questions to answer, ready to check, to fill in by hand, or a reply that asks for something by a date) is put on their to-do list by itself
(`services/apptodos.py`), with a countdown. It follows the application, is ticked off once it is marked submitted, and is private to that person, admins included. Missing one costs no streak.

Each reminder is recorded (`push_sent`) before it is sent, so it goes out once even with several servers or a late tick. People switch reminders off as a whole or one kind at a time
(`notif.remind`, `remindDigest`, `remindWork`, `remindApply`, `remindMeet`, `remindChat`), the main *Notifications* switch turns everything off, and quiet hours (10 PM to 7 AM) still apply.
Limits: delivery through Google's, Apple's and Mozilla's services cannot be tested from this machine, so the tests check the encrypted message, the signing and the sending rules, and a
browser test signs a device up against a pretend push service. A reminder is only as punctual as the scheduler tick (30 seconds with Supabase Cron).

## Admin dashboard and speed

**`/admin`** is for the people who run Aiki. It has its own sign-in (no sign-up) with "Forgot password?", and three tabs:

- **Overview**: people, active now / today / this week / this month, sign-ups, active and signed-in people by day, week and month, what people
  do most, uptime, API response times and error rate.
- **People**: newest first, search by name or email; switch parts of Aiki off for one person or for everybody, block, or delete an account.
- **System**: the database round trip and migration, which settings are on, content counts, and the speed table for the answering instance.

It shows counts, names and email addresses, never what people wrote or stored, never a token or key. Only the addresses in `ADMIN_EMAILS`
get in, and only once the address is confirmed. Active people and usage are counted from the day this was deployed (`use_days`: person, day,
part of Aiki, how often; `api_hours`: route, hour, speed; `uptime_slots`). Counts are written after a response is sent, and old ones are
removed by the scheduled tick. Uptime is the share of five-minute periods in which `/api/internal/tick` was answered, so it needs the cron
job; for an outside view add an external monitor on `/healthz`.

**Speed.** Every API answer has a `Server-Timing` header (browser Network tab, Timing) with the time spent and the number of database
queries. Each query is one round trip to the database, so when the database is far from the server the number of queries is what
decides how slow a request is. A sign-in check is one query, a workspace check one more. `tests/test_admin_and_speed.py` keeps the
budget. Start-up does not run Alembic when the database is already up to date, and on Vercel it does not scan every message either (the
scheduled tick does that). The app page is sent compressed with an `ETag`, so a return visit is a short 304. The biggest lever you
control is **region**: put the Vercel function region (`regions` in `vercel.json`) in the same region as the Supabase project.

## Scaling

- The web servers are stateless apart from the database and file storage, so you can run more than one.
- Routines are claimed with `FOR UPDATE SKIP LOCKED`, so several instances never run the same routine twice. Running the scheduler on one instance is still simplest (`RUN_SCHEDULER=false` on the others).
- Live updates travel between instances with PostgreSQL `NOTIFY`. Browsers also poll, so a missed nudge only delays an update.
- **The rate limiter is per process** (in memory) unless `RATE_LIMIT_BACKEND=db`, which keeps the counts in the database for every instance (automatic on Vercel). Behind several instances on memory counts, add a shared limit at your proxy or CDN too. The built-in limits are in `server/aiki/routers/auth.py`: sign-up 10 an hour per IP, sign-in 30 per 5 minutes per IP, password reset 8 an hour per IP. Many people behind one shared IP (an office, a school, a mobile carrier) can hit them, so raise them if that is your audience.
- With `local` storage, files live on one disk, which ties you to one instance. Use S3 to scale out.

## Security notes

Done: passwords hashed with Argon2; short-lived session cookies that are `HttpOnly`, `SameSite` and `Secure` on https, with a
rotating refresh token and a custom header required on every write (CSRF); account lockout after repeated bad passwords;
strict Content-Security-Policy (the page's scripts are pinned by hash); `nosniff` and HSTS headers; uploaded files are served
with `nosniff`; only text, images and PDFs open in the browser and everything else downloads; a locked-down
Content-Security-Policy with `sandbox` is added to everything except PDFs; Claude keys and Google tokens
encrypted at rest; private chats and drafts visible only to their owner, enforced on the server; every workspace route
checks membership and role on the server, never in the browser.

Not done, and worth knowing:
- No virus scanning of uploads.
- No two-factor sign-in.
- The rate limiter is per process (above).
- No admin dashboard. Use SQL, or add one.
- Back up the PostgreSQL database and the file storage yourself, and test a restore.

## Legal text you must provide

Aiki serves a public About page and **draft** Terms of Service and Privacy Policy at `/about`, `/terms` and `/privacy` (plain server-rendered HTML that link to each other, each with a "Last updated" date; source: `server/aiki/routers/legal.py`),
written from what the code does: Anthropic, Google, Supabase, Vercel, Brevo and Paystack as service providers, Google data used
only for the features people ask for (with the Google "Limited Use" statement), account deletion, and the Nigeria Data Protection
Act 2023. They are linked from the sign-in and sign-up screens and from Settings > About. Set `LEGAL_NAME` and
`LEGAL_CONTACT_EMAIL` so they show who runs the service and how to reach you. Google needs these links on the OAuth consent
screen (Branding page: home page `/about`, privacy policy `/privacy`, terms `/terms`) before it lets you publish the app. They are drafts: read them, change anything that is not true for your
business (the governing law is Nigeria), and get a lawyer to review them.

## Tests

```bash
cd server && pip install -r requirements-dev.txt
export DATABASE_URL=postgresql://USER@localhost:5432/aiki_test   # a throwaway database: tests wipe it
python -m pytest                                                 # ~300 tests: auth, sync, files, helper, follow-up, routines, Google, Google sign-in, email codes, billing, team reviews, policies, polls and documents, Drive picked files, team chat, calls, starter templates, going back from Google

cd web && python build.py                                        # offline-app tests: python test/t1.py ... t12_templates.py

pip install playwright && playwright install chromium            # browser tests of the whole product
cd e2e && python serve.py &                                      # real server, fake Claude/Google/Paystack, port 8765
for t in t1_core t2_apps t3_files t4_people t5_billing t6_routines t7_account t8_mobile t16_team t17_polls_docs t18_drive_picker t19_back_home t20_talk t21_calls t22_big_call t23_screenshare t31_meeting_guest_push t41_applications t42_apfill t43_apshare t44_apinbox t45_apzoho; do python $t.py; done
# t41_applications.py, t42_apfill.py and t43_apshare.py need a server started with GOOGLE_READ_ACCESS=true; t9_bare.py needs a server with no keys at all and ALLOW_OWN_API_KEY=true; t10_noread.py needs one started with GOOGLE_READ_ACCESS=false;
# t12_email_code.py needs one started with REQUIRE_EMAIL_VERIFICATION=true. t15_pwa.py checks install and offline; t16_team.py runs two people through assigning, files, review, streaks, penalties and policies; t17_polls_docs.py covers your own streak, polls and the documents library; t18_drive_picker.py needs a server started with `GOOGLE_READ_ACCESS=false GOOGLE_PICKER_KEY=AIzaSyE2eKey GOOGLE_PROJECT_NUMBER=123456789012` and walks Drive through choosing, using and removing files with a fake picker; t19_back_home.py covers going Back after Google sign-up and the way home; t20_talk.py covers team chat; t21_calls.py runs three real browsers (one a phone) through a call with fake camera and microphone, checking real sound and picture, hands, reactions, chat, notes, recording and the call record; t22_big_call.py puts ten people on one call; t23_screenshare.py has three real browsers share a screen (a moving picture drawn on a canvas stands in for the browser's own screen picker);
# fit_audit.py opens every screen at ten device sizes and reports anything cut off or too small to tap (add `quick` for four sizes). (The launcher runs with FREE_FOR_ALL=false so the plan-limit tests apply.)
# Point a test at another server with AIKI_URL=http://localhost:8766
```
Vercel mode: `tests/test_vercel.py` (part of `pytest`) runs the app through `tests/vercel_sim.py`, a stand-in for Vercel's
runtime built on Vercel's own `wait_until` and deadline code that also enforces the 4.5 MB request and response limits.
The browser tests run against it too: start the server with `VERCEL_SIM=1 python serve.py` (add `LIVE_UPDATES=poll` to
test polling, `E2E_APP_DB=` to connect through a pooler, `STORAGE_BACKEND=s3` and `S3_*` for a bucket).

`serve.py` drops and recreates the `aiki_e2e` database each time it starts (set `E2E_DB`, `PORT`). If Chrome is installed
somewhere else, set `CHROME=/path/to/chrome`. The browser tests need the server's `web/dist/aiki.html`, so run `python build.py` first.

## How it fits together

- The browser keeps a full local copy of the workspace and edits it instantly. A small sync engine compares it with the last
  copy the server confirmed and sends only the differences (`web/src/js/02-sync.js`). The server stores everything in one
  generic `entities` table (`server/aiki/models.py`) and hands out a change counter, so each device asks "what changed since N".
- Edits to the same item from two devices merge field by field; unsent local edits are never overwritten by a pull.
- Chat messages are written by the server when the AI helper is on, so a helper keeps working after you close the tab.
- The helper (`server/aiki/services/agent.py`) calls Claude with tools that act on the workspace and respects plan limits.
  `request_email_approval` only drafts; sending is a separate action the person takes, through Gmail.
- Migrations are in `server/migrations` (Alembic). A test fails if `models.py` and the migrations disagree.
