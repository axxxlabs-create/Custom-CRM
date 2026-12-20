# AxxxCRM Research 1.2.0

## 1.2.0 administrator quick start

Sign in as an administrator and open **Research settings** at /research/settings. Research and monitoring remain available to the existing roles. Only admins can change configuration, send tests or view test history.

1. Start the CRM and worker as described below. Worker status shows the last check-in. Refresh the page to update it. A time shown here does not guarantee that the process is still running.
2. Enter a complete chat completions URL, such as http://127.0.0.1:11434/v1/chat/completions for an appropriately configured local service. Choose evaluator and optional guide identifiers available on that service. Save, then test both models. This makes two model calls with synthetic data and may cost money. The guide must return a JSON index and the evaluator must return valid JSON with an exact evidence quote and score. The test does not rate model quality.
3. Configure a single email destination with implicit TLS (normally 465), or an HTTPS ntfy server root, private topic and token. Save each group. Explicitly confirm a test before sending. Confirm actual receipt yourself. Tests are synchronous in the web process. A network timeout may take a minute per model call.
4. Add an approved public page in Research. Under Scrapers & schedules edit the page, objective, terms, hourly interval, extra pages and alert threshold. Save first. The page test fetches robots.txt and the initial page only, without AI or notifications. It skips pages requiring more than 15 seconds of crawl delay. Preview lists three estimated UTC starts, assuming the worker runs on time. A paused source stays paused. The first scheduled check after editing is one interval away. Use Queue now in Research for an immediate worker check. Tests never bypass robots.txt.
5. Check the latest eight test results. The worker reads saved groups each pass. A pass already in progress can finish using previous settings. Tests do not depend on an active worker.

### Credentials and upgrades
Keep this local prototype on loopback. Grant admin access only to trusted operators who may configure outbound connections. Saving replaces all environment defaults for that group. Blank secret fields preserve previously saved values at the same endpoint. Re-enter credentials after changing host, SMTP port or login. Disable retains the saved values and overrides environment settings. Forget deletes the group and restores environment defaults, which may reactivate delivery. Existing environment-only settings continue working in the worker. Save settings in the UI to enable interactive provider tests.

The private file beside the database (normally data/crm.providers.json) holds plaintext credentials with owner-only permissions (0600). Keep the directory private. SQLite backups exclude the settings file. Back it up separately with encryption or re-enter credentials after a restore. Test history and audit entries omit secret fields. Queued messages for a changed or disabled destination and old 1.1.0 pending alerts with no destination fingerprint are marked Held when checked. They are not sent automatically.

**Upgrade from 1.1.0** — stop the worker and CRM. Use bash manage.sh backup --output /absolute/new/backup.sqlite3 from the old installation. Keep a separate copy of the old data folder. Extract this release into a new directory. Copy the private data folder including secret.key into the new AxxxCRM directory, or point AXCRM_DATA to the existing directory in both terminals. Run the following inside the new AxxxCRM directory without running init again.

    python3 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt
    bash manage.sh test
    bash manage.sh start

In a second terminal run bash manage.sh research. Startup adds the settings status and test tables automatically. Check /health for 1.2.0 and review saved sources. For rollback stop both processes and restore the pre-upgrade data with the previous release.


## Start
For a fresh installation unpack the ZIP into a new directory, enter AxxxCRM and run:

    bash install.sh
    bash manage.sh start

Open http://127.0.0.1:8780 and sign in as admin. In a second terminal in the same directory, run:

    bash manage.sh research

Keep both terminals running. The worker checks for due work every 30 seconds. On Android, battery management may suspend it. For an always-on Linux installation run the worker as a supervised service under the same account as the CRM, or schedule once per minute using the absolute path:
    
    * * * * * /bin/bash /absolute/path/AxxxCRM/manage.sh research --once

Use one scheduler. A file lock prevents simultaneous workers. Stopping the worker stops future alerts and scans. If upgrading from 1.0.0, back up first, stop the old server and copy its private data directory (including secret.key) into the new folder. Use python3 -m venv .venv then .venv/bin/python -m pip install -r requirements.txt and bash manage.sh start. Skip install.sh for an initialized database. New tables are created automatically. Use the same AXCRM_DATA path in both terminals if set.

## Configure
Open Research → Add a source. Supply a final HTTPS page you are permitted to monitor. Never use URLs containing tokens or personal data. The worker requests robots.txt, then downloads static HTML or text without login, redirects, script execution or cookies. A missing robots.txt (404) allows scanning. Other HTTP errors stop the scan. Up to three extra links are chosen from the first 20 eligible same-host links among 200 anchors. Each response is capped at one million bytes. The first 40,000 visible characters drive change detection. The worker waits at least two seconds between pages in a watch. Avoid overlapping watches against one site.

Choose 1–720 hours, 0–3 extra pages and an alert threshold of 0–100. Queue now also resumes paused sources. Pause and add a replacement to change settings. Queued work runs on the next pass. A pause does not recall pending notifications. Dashboard lists three recent results and Research shows the latest 100. SQLite keeps older data until manually archived. Admin, sales and marketing share all research. Only admins configure or create review tasks. A project must exist first.

## Suggested research questions
These are hypotheses for project 40869108. No customer survey responses were available. Choose actual approved public service pages or public product documentation as sources.
- Booking: Is availability and total cost clear before sign-in? Keywords: availability, price, cancellation. Test a shorter booking flow and measure completed bookings per start.
- CRM: Can sales see the next action and owner without opening multiple records? Keywords: owner, follow-up, pipeline. Compare time to assign a lead.
- Support: Does the queue make high-priority requests visible? Keywords: priority, overdue, assignment. Track time to first response.

## Optional AI and delivery
By default only keyword matching and dashboard reporting run. Store worker settings outside the project. Copy worker.example to ~/.axcrm-research, set chmod 600, edit privately and uncomment the desired groups. Load only a file you control:

    set -a
    . "$HOME/.axcrm-research"
    set +a
    bash manage.sh research

Use an OpenAI-compatible chat completions endpoint with JSON-capable models. Local loopback HTTP and remote HTTPS are supported. The guide ranks links, and the evaluator returns a score, observation, exact quote and proposed test. The model receives your question, terms, excerpts and link candidates. It has no tools or CRM access. Up to five model calls per watch per scan, including unchanged pages, can incur fees. Short or invented quotes and provider failures trigger keyword fallback. Keyword score is the percentage of distinct comma-separated terms present as substrings. Neither score estimates factual certainty. Quotes are checked against normalized text, not independently fact-checked. Read the source before creating a task. No changes are automatically deployed.

Configure a single SMTP over TLS recipient and/or subscribe in the ntfy mobile app to your private authenticated topic on the same server. The server must accept JSON at its root. Alerts include source URL, excerpts, summary and suggestion. Use restricted topics and trusted providers. Do not send sensitive content. Test with a harmless permitted page and threshold 0. Check the Research delivery status and actual inbox/device. Only newly recorded versions generate notifications. Each channel retries independently up to five attempts. Sent means accepted by the provider. A crash during delivery can repeat a message.

Troubleshooting: Waiting for worker means no completed check yet. Check source means a network, parsing or HTTP error. Use the final page URL and confirm the page permits the bot. An unchanged page is recorded once per source and URL. To re-evaluate unchanged content with changed settings, pause and create a new watch. No external services are provisioned by this package.
