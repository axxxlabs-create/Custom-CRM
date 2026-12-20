# AxxxCRM Research 1.1.0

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
