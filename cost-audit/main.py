# ── Imports ───────────────────────────────────────────────────────────────────
import os                                                               # environment variable access for config
import json                                                             # one-line JSON log entry for the email alert
import logging                                                          # structured logging to stdout (Cloud Logging reads it)
import functions_framework                                              # HTTP handler decorator for Cloud Run deployment

from checks import (                                                    # all seven independent resource-reading functions
    check_artifact_registry,
    check_compute,
    check_vertex,
    check_bigquery,
    check_spend_mtd,
    check_gcs,
    check_cloud_run,
    check_cloud_run_memory_errors,                                      # v4.5.1 lesson: crashing services looked healthy
    check_gbfs_poller,                                                  # poller runaway calls / runtime and silent stop
)
from thresholds import evaluate_thresholds                              # pure threshold evaluation — no GCP calls
from notify import format_alert_message, plain_summary, overall_urgency, send_alert  # Slack message, email summary + tag, Slack delivery

# ── Configuration ─────────────────────────────────────────────────────────────
logging.basicConfig(level=logging.INFO)                                # emit INFO+ to stdout so Cloud Logging picks it up
logger = logging.getLogger(__name__)                                    # module-level logger; name helps filter in Cloud Logging

PROJECT = os.environ.get("GCP_PROJECT", "bike-demand-ml-system")       # GCP project ID; overridable for testing
LOCATION = os.environ.get("GCP_LOCATION", "us-central1")              # GCP region; Cloud Run and Vertex are both us-central1
AR_REPO = os.environ.get("AR_REPO", "bike-demand-repo")                # Artifact Registry repo name
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET_NAME", "cost-audit-slack-webhook")  # Secret Manager secret holding the Slack incoming-webhook URL
DRY_RUN = os.environ.get("DRY_RUN", "").lower() == "true"             # when true: log payload and return, skip Slack POST


def log_for_email(message: str) -> None:                                # one structured log entry, line breaks kept
    """Write one INFO log entry as a JSON line; Cloud Logging stores it as jsonPayload.message with newlines intact."""
    print(json.dumps({"severity": "INFO", "message": message}), flush=True)  # single stdout line; Cloud Run parses JSON


# ── HTTP Handler ──────────────────────────────────────────────────────────────

@functions_framework.http                                               # registers audit() as the HTTP entry point for Cloud Run
def audit(request):
    """Daily cost audit handler. Invoked by Cloud Scheduler once per day.

    Runs all resource checks, evaluates against thresholds, and sends an email
    alert only if at least one threshold is breached. Always returns HTTP 200 so
    Cloud Scheduler does not retry on application-level outcomes.
    """
    logger.info("Cost audit starting")                                  # log the start so Cloud Logging captures execution time

    readings = {}                                                       # accumulate results from each independent check

    # ── Run all checks independently ─────────────────────────────────────────
    for label, fn, args in [                                            # iterate check definitions as (label, function, args tuple)
        ("registry",   check_artifact_registry, (PROJECT, LOCATION, AR_REPO)),
        ("compute",    check_compute,            (PROJECT,)),
        ("vertex",     check_vertex,             (PROJECT, LOCATION)),
        ("bigquery",   check_bigquery,           (PROJECT,)),
        ("spend",      check_spend_mtd,          (PROJECT,)),
        ("gcs",        check_gcs,                (PROJECT,)),
        ("cloud_run",  check_cloud_run,          (PROJECT, LOCATION)),
        ("cloud_run_errors", check_cloud_run_memory_errors, (PROJECT,)),
        ("gbfs_poller", check_gbfs_poller,       (PROJECT,)),
    ]:
        try:
            readings[label] = fn(*args)                                 # call the check function with its arguments
        except Exception as exc:                                        # one failing check must NOT abort the whole audit
            logger.error(f"{label} check failed: {exc}")               # log failure with the label for filtering in Cloud Logging
            readings[label] = {"error": str(exc)}                      # store the error; evaluate_thresholds skips missing keys

    # ── Evaluate thresholds ────────────────────────────────────────────────────
    alerts = evaluate_thresholds(readings)                              # returns [] if all checks are within thresholds
    if not alerts:                                                      # alert-only contract: silent on healthy days
        logger.info("Audit complete: 0 threshold(s) tripped")          # healthy outcome (the email alert ignores 0)
        logger.info("All checks healthy — Slack notification suppressed")
        return ("OK — all checks healthy", 200)                        # 200 so Scheduler marks the job successful

    # ── Log the outcome for the email alert ───────────────────────────────────
    # Cloud Monitoring policy "cost-audit found a problem" matches this entry's
    # jsonPayload.message and copies the count, the [tag] and everything after
    # "|| " into the email. It is written as one JSON line because Cloud Run
    # splits plain log output at every newline, and the summary has several.
    log_for_email(f"Audit complete: {len(alerts)} threshold(s) tripped [{overall_urgency(alerts)}] || {plain_summary(alerts)}")

    # ── Format + deliver ───────────────────────────────────────────────────────
    message = format_alert_message(alerts)                              # convert alert dicts to a Slack-ready string

    if DRY_RUN:                                                         # DRY_RUN=true: log payload, skip Slack POST
        logger.info(f"DRY_RUN=true — would post:\n{message}")          # full payload visible in Cloud Logging for inspection
        return (f"DRY_RUN payload:\n{message}", 200)                   # 200 so Scheduler does not retry

    # ── Fetch Slack webhook URL from Secret Manager ──────────────────────────
    from google.cloud import secretmanager                              # imported here to keep module load lightweight
    sm = secretmanager.SecretManagerServiceClient()                     # uses ADC automatically — SA must have secretAccessor role
    secret_name = f"projects/{PROJECT}/secrets/{WEBHOOK_SECRET}/versions/latest"
    response = sm.access_secret_version(request={"name": secret_name}) # single read; well within 10k/month free tier
    webhook_url = response.payload.data.decode("utf-8").strip()        # strip trailing whitespace/newlines from the webhook URL

    ok = send_alert(message, webhook_url)                              # POST the alert to Slack; non-fatal on failure
    if not ok:
        logger.error("Slack alert failed — check webhook URL in Secret Manager")  # log for debugging; do not raise

    return ("OK — alerts dispatched", 200)                             # always 200; Scheduler must not retry on delivery failure
