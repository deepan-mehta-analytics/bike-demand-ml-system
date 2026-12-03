# ── Imports ───────────────────────────────────────────────────────────────────
import pytest                                                           # test framework
from thresholds import evaluate_thresholds                              # module under test


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture                                                         # pytest manages lifecycle — fresh dict per test call
def healthy_readings():                                                 # all readings within limits — used across multiple tests
    """Return a readings dict where every check is within threshold."""
    return {
        "registry": {"pkg_versions": {"bike-demand-api": 3}, "total_gb": 2.0},
        "compute": {"running_vms": []},
        "vertex": {"endpoints": []},
        "bigquery": {"total_gb": 1.0},
        "gcs": {"bucket_sizes": {"bike-demand-staging": 0.5}},
        "cloud_run": {"services": [
            {"name": "bike-demand-api", "min_instances": 0},
            {"name": "cost-audit", "min_instances": 0},
            # NB: only 2 of 3 allowlisted services present — unknown-service test
            # checks that unknown names trip an alert, not that known ones are present
        ]},
        "spend": {"mtd_cost_inr": 100.0},
    }


# ── Alert-only contract ────────────────────────────────────────────────────────

def test_healthy_readings_produce_no_alerts(healthy_readings):          # pytest injects the fixture dict
    """Core contract: no alerts when all readings are within thresholds."""
    alerts = evaluate_thresholds(healthy_readings)                      # fixture value passed directly, no call needed
    assert alerts == [], f"Expected no alerts, got: {alerts}"


# ── Registry checks ────────────────────────────────────────────────────────────

def test_registry_version_count_trips_alert(healthy_readings):          # pytest injects the fixture dict
    """Alert fires when a package has more versions than the limit."""
    healthy_readings["registry"]["pkg_versions"]["bike-demand-api"] = 8   # one over the portfolio-mode limit of 7
    alerts = evaluate_thresholds(healthy_readings)                      # fixture value mutated then evaluated
    assert any(a["check"] == "registry_versions" for a in alerts)

def test_registry_total_size_trips_alert(healthy_readings):             # pytest injects the fixture dict
    """Alert fires when total repo size exceeds portfolio-mode 3 GB target."""
    healthy_readings["registry"]["total_gb"] = 3.1                     # just over the 3 GB limit
    alerts = evaluate_thresholds(healthy_readings)                      # fixture value mutated then evaluated
    assert any(a["check"] == "registry_size" for a in alerts)


# ── Compute check ──────────────────────────────────────────────────────────────

def test_running_vm_trips_alert(healthy_readings):                      # pytest injects the fixture dict
    """Alert fires when any VM is running (expected = 0)."""
    healthy_readings["compute"]["running_vms"] = ["instance-leftover"]  # unexpected VM present
    alerts = evaluate_thresholds(healthy_readings)                      # fixture value mutated then evaluated
    assert any(a["check"] == "compute_vms" for a in alerts)


# ── Vertex check ───────────────────────────────────────────────────────────────

def test_vertex_endpoint_trips_alert(healthy_readings):                 # pytest injects the fixture dict
    """Alert fires when any Vertex endpoint is active."""
    healthy_readings["vertex"]["endpoints"] = [{"name": "projects/p/locations/l/endpoints/123"}]
    alerts = evaluate_thresholds(healthy_readings)                      # fixture value mutated then evaluated
    assert any(a["check"] == "vertex_endpoints" for a in alerts)


# ── BigQuery check ─────────────────────────────────────────────────────────────

def test_bigquery_size_trips_alert(healthy_readings):                   # pytest injects the fixture dict
    """Alert fires when total BQ storage exceeds 8 GB."""
    healthy_readings["bigquery"]["total_gb"] = 8.1                     # just over the 8 GB limit
    alerts = evaluate_thresholds(healthy_readings)                      # fixture value mutated then evaluated
    assert any(a["check"] == "bigquery_size" for a in alerts)


# ── GCS check ──────────────────────────────────────────────────────────────────

def test_gcs_bucket_size_trips_alert(healthy_readings):                 # pytest injects the fixture dict
    """Alert fires when any GCS bucket exceeds 5 GB (portfolio-mode; MLflow artifacts deleted)."""
    healthy_readings["gcs"]["bucket_sizes"]["bike-demand-staging"] = 5.1   # just over the 5 GB portfolio-mode limit
    alerts = evaluate_thresholds(healthy_readings)                      # fixture value mutated then evaluated
    assert any(a["check"] == "gcs_bucket" for a in alerts)


# ── Cloud Run checks ───────────────────────────────────────────────────────────

def test_unknown_cloud_run_service_trips_alert(healthy_readings):       # pytest injects the fixture dict
    """Alert fires for any Cloud Run service not in the allowlist."""
    healthy_readings["cloud_run"]["services"].append({"name": "mystery-service", "min_instances": 0})
    alerts = evaluate_thresholds(healthy_readings)                      # fixture value mutated then evaluated
    assert any(a["check"] == "cloud_run_unknown" for a in alerts)

def test_always_on_cloud_run_service_trips_alert(healthy_readings):     # pytest injects the fixture dict
    """Alert fires when any service has minScale > 0 (always-on cost risk)."""
    healthy_readings["cloud_run"]["services"][0]["min_instances"] = 1   # bike-demand-api set to always-on
    alerts = evaluate_thresholds(healthy_readings)                      # fixture value mutated then evaluated
    assert any(a["check"] == "cloud_run_always_on" for a in alerts)


# ── Spend check ────────────────────────────────────────────────────────────────

def test_spend_mtd_trips_alert(healthy_readings):                       # pytest injects the fixture dict
    """Alert fires when month-to-date spend exceeds ₹300 (portfolio-mode limit)."""
    healthy_readings["spend"]["mtd_cost_inr"] = 301.0                  # just over the ₹300 portfolio-mode limit
    alerts = evaluate_thresholds(healthy_readings)                      # fixture value mutated then evaluated
    assert any(a["check"] == "spend_mtd" for a in alerts)


# ── Multiple alerts ────────────────────────────────────────────────────────────

def test_multiple_thresholds_tripped_returns_all_alerts(healthy_readings):  # pytest injects the fixture dict
    """All breached thresholds are reported, not just the first."""
    healthy_readings["compute"]["running_vms"] = ["vm-a"]              # trip compute_vms threshold
    healthy_readings["spend"]["mtd_cost_inr"] = 400.0                  # trip spend_mtd threshold (>₹300 limit)
    alerts = evaluate_thresholds(healthy_readings)                      # evaluate with two breaches present
    for alert in alerts:                                                # verify every alert has minimum required fields
        assert "check" in alert, f"Alert missing 'check' key: {alert}" # check key identifies which threshold tripped
    checks = [a["check"] for a in alerts]                              # collect all check names for assertion
    assert "compute_vms" in checks                                     # compute breach must appear
    assert "spend_mtd" in checks                                       # spend breach must appear


# ── notify.py tests ────────────────────────────────────────────────────────────
from notify import format_alert_message, send_alert                     # formatter and delivery module under test  # noqa: E402
from unittest.mock import patch, MagicMock                              # mock smtplib to avoid real network calls  # noqa: E402


def test_format_alert_message_contains_key_fields():                    # no fixture needed — alert dicts are constructed inline
    """Formatted message includes recognisable content for each alert type."""
    alerts = [
        {"check": "registry_versions", "pkg": "bike-demand-api", "count": 8, "limit": 7},
        {"check": "compute_vms", "vms": ["instance-old"]},
        {"check": "spend_mtd", "mtd_cost_inr": 400.0, "limit": 300.0},
    ]
    msg = format_alert_message(alerts)                                  # call formatter with mixed alert types
    assert "bike-demand-api" in msg                                     # registry package name must appear
    assert "instance-old" in msg                                        # VM name must appear
    assert "400" in msg                                                 # spend amount must appear
    assert "3 problems found" in msg                                    # plain header with the count


# ── Plain-English wording (2026-11-27, owner: "understood right away") ──────
from notify import plain_summary, describe_alert, overall_urgency, URGENCY_ORDER  # plain-language helpers under test  # noqa: E402

ALL_ALERT_EXAMPLES = [                                                  # one example of every alert type the audit can raise
    {"check": "registry_versions", "pkg": "cost-audit", "count": 9, "limit": 7},
    {"check": "registry_size", "total_gb": 3.4, "limit": 3.0},
    {"check": "compute_vms", "vms": ["vm-1"]},
    {"check": "vertex_endpoints", "endpoints": ["ep-1"]},
    {"check": "bigquery_size", "total_gb": 8.5, "limit": 8.0},
    {"check": "gcs_bucket", "bucket": "b1", "size_gb": 5.5, "limit": 5.0},
    {"check": "cloud_run_unknown", "service": "mystery"},
    {"check": "cloud_run_always_on", "service": "bike-demand-api", "min_instances": 1},
    {"check": "spend_mtd", "mtd_cost_inr": 400.0, "limit": 300.0},
    {"check": "cloud_run_memory_errors", "service": "bike-demand-api", "count": 3, "limit": 0},
    {"check": "check_failed", "label": "gbfs_poller", "error": "403"},
    {"check": "gbfs_poller_requests", "count": 900, "limit": 320},
    {"check": "gbfs_poller_runtime", "billed_seconds": 9000.0, "longest_seconds": 60.0, "limit": 2880},
    {"check": "gbfs_poller_feed_stale", "age_minutes": 180, "limit": 60},
]


@pytest.mark.parametrize("alert", ALL_ALERT_EXAMPLES, ids=lambda a: a["check"])
def test_every_alert_has_urgency_what_why_and_action(alert):
    """Each alert type has an urgency tag and explains what happened, why it matters and what to do."""
    d = describe_alert(alert)                                           # {"urgency", "what", "why", "action"}
    assert d["urgency"] in URGENCY_ORDER                                # one of the three tags
    assert d["what"] and d["why"] and d["action"]                       # every part present
    assert "Unknown check" not in d["what"]                             # a real branch exists for every type


def test_registry_versions_says_no_action_needed():
    """The common self-clearing alert is tagged 'Can wait' and tells the reader they can ignore it."""
    d = describe_alert(ALL_ALERT_EXAMPLES[0])                           # registry versions example
    assert d["urgency"] == "Can wait"                                   # least urgent tag
    assert "9" in d["what"] and "cost-audit" in d["what"]              # numbers and name shown
    assert "no action needed" in d["action"].lower()                    # reassures the reader


def test_costly_resources_are_act_now():
    """Anything that bills by the hour (VMs, Vertex endpoints, always-on services) is 'Act now'."""
    for alert in ALL_ALERT_EXAMPLES[2:4] + ALL_ALERT_EXAMPLES[7:8]:     # VMs, Vertex endpoints, always-on
        assert describe_alert(alert)["urgency"] == "Act now"


def test_overall_urgency_is_the_most_urgent_problem():
    """The headline tag is the most urgent tag among the problems."""
    assert overall_urgency(ALL_ALERT_EXAMPLES[:1]) == "Can wait"        # registry versions only
    assert overall_urgency(ALL_ALERT_EXAMPLES[:3]) == "Act now"         # includes a running VM


def test_slack_message_shows_tag_why_and_what_to_do_for_each_problem():
    """Slack text lists each problem with its tag, a 'Why it matters' line and a 'What to do' line."""
    msg = format_alert_message(ALL_ALERT_EXAMPLES[:2])                 # two problems
    assert "2 problems found" in msg                                    # count in the header
    assert "[Can wait]" in msg and "[Check soon]" in msg               # per-problem tags
    assert msg.count("Why it matters") == 2                             # one reason per problem
    assert msg.count("What to do") == 2                                 # one action line per problem
    assert "Act now = " in msg                                          # tag legend included


def test_plain_summary_gives_each_problem_its_own_markdown_block():
    """The email summary has one block per problem: bold numbered tag line, then why and what-to-do lines."""
    text = plain_summary(ALL_ALERT_EXAMPLES[:2])                        # two problems
    blocks = text.split("\n\n")                                         # blank line separates problems
    assert len(blocks) == 2                                             # one block each
    assert blocks[0].startswith("**1. Can wait:** ")                    # bold numbered tag for problem 1
    assert blocks[1].startswith("**2. Check soon:** ")                  # bold numbered tag for problem 2
    for block in blocks:                                                # each block has three lines
        lines = block.split("  \n")                                     # markdown hard line breaks
        assert len(lines) == 3                                          # what / why / what to do
        assert lines[1].startswith("*Why it matters:* ")                # reason line
        assert lines[2].startswith("*What to do:* ")                    # action line
    assert "`" not in text                                              # Slack code markup stripped


def test_plain_summary_stays_under_the_email_copy_limit():
    """Many problems are cut short with a pointer to Slack, so the email copy is never silently truncated."""
    text = plain_summary(ALL_ALERT_EXAMPLES)                            # all 14 alert types at once
    assert len(text) <= 950                                             # under Google's ~1,000-character copy limit
    assert text.endswith("\n\n(full list in Slack #cost-alerts)")       # tells the reader where the rest is, on its own line
    assert text.count("**") % 2 == 0                                    # only whole problems kept: bold markers stay paired


def test_single_problem_header_is_singular():
    """One problem reads '1 problem found', not '1 problems'."""
    assert "1 problem found" in format_alert_message(ALL_ALERT_EXAMPLES[:1])


def test_send_alert_returns_true_on_success():                          # no fixture needed — only mocks are used
    """send_alert returns True when Slack webhook responds 200."""
    with patch("notify.requests.post") as mock_post:                    # mock the HTTP POST so no real Slack call is made
        mock_post.return_value = MagicMock(status_code=200)             # Slack returns 200 on a successful post
        result = send_alert("test message", "https://hooks.slack.com/services/T/B/x")
    assert result is True                                               # 200 → True


def test_send_alert_returns_false_on_non_200():                         # no fixture needed — only mocks are used
    """send_alert returns False when Slack responds with a non-200 status (e.g. bad webhook)."""
    with patch("notify.requests.post") as mock_post:
        mock_post.return_value = MagicMock(status_code=404)            # invalid/revoked webhook → 404
        result = send_alert("test message", "https://hooks.slack.com/services/bad")
    assert result is False                                              # non-200 → False


def test_send_alert_returns_false_on_network_error():                   # no fixture needed — only mocks are used
    """send_alert returns False (not raises) when the POST raises a network error."""
    with patch("notify.requests.post") as mock_post:
        mock_post.side_effect = OSError("network unreachable")         # simulate connection failure
        result = send_alert("test message", "https://hooks.slack.com/services/T/B/x")
    assert result is False                                              # network error → False, never an exception


# ── checks.py tests ────────────────────────────────────────────────────────────
from checks import (                                                    # all seven check functions under test  # noqa: E402
    check_artifact_registry,
    check_compute,
    check_vertex,
    check_bigquery,
    check_spend_mtd,
    check_gcs,
    check_cloud_run,
)


def test_check_artifact_registry_groups_by_package_and_sums_gb():
    """check_artifact_registry groups images by package name and sums total GB."""
    fake_img_a = MagicMock()                                           # first image — bike-demand-api package
    fake_img_a.name = "projects/p/locations/us-central1/repositories/r/dockerImages/bike-demand-api@sha256:aaa"
    fake_img_a.image_size_bytes = 500_000_000                          # 0.5 GB

    fake_img_b = MagicMock()                                           # second image — same package, different digest
    fake_img_b.name = "projects/p/locations/us-central1/repositories/r/dockerImages/bike-demand-api@sha256:bbb"
    fake_img_b.image_size_bytes = 300_000_000                          # 0.3 GB

    with patch("checks.artifactregistry_v1.ArtifactRegistryClient") as MockClient:
        MockClient.return_value.list_docker_images.return_value = [fake_img_a, fake_img_b]
        result = check_artifact_registry("proj", "us-central1", "bike-demand-repo")

    assert result["pkg_versions"]["bike-demand-api"] == 2              # two images = two versions of the same package
    assert abs(result["total_gb"] - 0.8) < 0.001                      # 0.5 + 0.3 GB


def test_check_compute_returns_running_vm_names():
    """check_compute returns names of VMs in RUNNING state; ignores TERMINATED."""
    fake_running = MagicMock()                                         # a VM that is actively running
    fake_running.name = "stray-vm"
    fake_running.status = "RUNNING"

    fake_stopped = MagicMock()                                         # a VM that is stopped — should NOT appear in results
    fake_stopped.name = "stopped-vm"
    fake_stopped.status = "TERMINATED"

    fake_zone_group = MagicMock()                                      # aggregated list zone group
    fake_zone_group.instances = [fake_running, fake_stopped]           # both VMs in the same zone

    with patch("checks.compute_v1.InstancesClient") as MockClient:
        MockClient.return_value.aggregated_list.return_value = [("zones/us-central1-a", fake_zone_group)]
        result = check_compute("proj")

    assert "stray-vm" in result["running_vms"]                         # running VM must appear
    assert "stopped-vm" not in result["running_vms"]                   # stopped VM must NOT appear


def test_check_compute_skips_empty_zone_groups():
    """check_compute handles zone groups with no instances without crashing."""
    empty_zone_group = MagicMock()                                     # simulate a zone group that has no VMs
    empty_zone_group.instances = []                                    # empty list — the guard `if instances_in_zone.instances` must handle this

    fake_running = MagicMock()                                         # a running VM in a different zone
    fake_running.name = "running-vm"
    fake_running.status = "RUNNING"

    non_empty_group = MagicMock()                                      # a zone group that contains one VM
    non_empty_group.instances = [fake_running]

    with patch("checks.compute_v1.InstancesClient") as MockClient:
        MockClient.return_value.aggregated_list.return_value = [
            ("zones/us-east1-a", empty_zone_group),                    # empty zone — should be skipped cleanly
            ("zones/us-central1-a", non_empty_group),                  # zone with VM — should be counted
        ]
        result = check_compute("proj")

    assert "running-vm" in result["running_vms"]                       # VM from non-empty zone must appear
    assert len(result["running_vms"]) == 1                             # empty zone must not contribute phantom entries


def test_check_vertex_returns_endpoint_list():
    """check_vertex returns endpoint list from Vertex AI REST response."""
    fake_endpoint = {"name": "projects/p/locations/us-central1/endpoints/123", "displayName": "test-ep"}

    with patch("checks.requests.get") as mock_get, \
         patch("checks._get_auth_headers", return_value={"Authorization": "Bearer fake"}):
        mock_resp = MagicMock()                                        # fake requests.Response
        mock_resp.json.return_value = {"endpoints": [fake_endpoint]}   # one endpoint in the response
        mock_resp.raise_for_status = MagicMock()                       # no-op; simulate 200 OK
        mock_get.return_value = mock_resp
        result = check_vertex("proj", "us-central1")

    assert len(result["endpoints"]) == 1                               # one endpoint returned
    assert result["endpoints"][0]["displayName"] == "test-ep"          # endpoint data preserved


def test_check_bigquery_sums_table_bytes():
    """check_bigquery sums num_bytes across all datasets and tables."""
    fake_ds = MagicMock()                                              # fake dataset list item
    fake_ds.dataset_id = "my_dataset"

    fake_tbl_item = MagicMock()                                        # fake table list item
    fake_tbl_item.table_id = "my_table"

    fake_table = MagicMock()                                           # fake full table metadata
    fake_table.num_bytes = 2_000_000_000                               # 2 GB in bytes

    with patch("checks.bigquery.Client") as MockClient:
        mock_bq = MockClient.return_value                              # the client instance
        mock_bq.list_datasets.return_value = [fake_ds]                # one dataset
        mock_bq.list_tables.return_value = [fake_tbl_item]            # one table in the dataset
        mock_bq.get_table.return_value = fake_table                   # table metadata with num_bytes set
        result = check_bigquery("proj")

    assert abs(result["total_gb"] - 2.0) < 0.001                      # 2 GB


def test_check_spend_mtd_returns_cost_from_billing_table():
    """check_spend_mtd returns month-to-date cost in INR from the billing export."""
    fake_row = {"mtd_cost_inr": 312.5}                                 # fake billing query result row

    with patch("checks.bigquery.Client") as MockClient:
        MockClient.return_value.query.return_value.result.return_value = [fake_row]
        result = check_spend_mtd("proj")

    assert result["mtd_cost_inr"] == 312.5                             # cost value passed through unchanged


def test_check_spend_mtd_returns_zero_on_missing_table():
    """check_spend_mtd returns 0.0 when billing table does not exist (graceful)."""
    with patch("checks.bigquery.Client") as MockClient:
        MockClient.return_value.query.side_effect = Exception("Table not found: billing_export")
        result = check_spend_mtd("proj")

    assert result["mtd_cost_inr"] == 0.0                               # graceful zero — no alert fires on absent table


def test_check_gcs_sums_blob_sizes_per_bucket():
    """check_gcs returns per-bucket sizes in GB summed across all blobs."""
    fake_bucket = MagicMock()                                          # fake bucket object
    fake_bucket.name = "bike-demand-staging"

    fake_blob = MagicMock()                                            # a single blob in the bucket
    fake_blob.size = 100_000_000                                       # 0.1 GB

    with patch("checks.storage.Client") as MockClient:
        MockClient.return_value.list_buckets.return_value = [fake_bucket]
        MockClient.return_value.list_blobs.return_value = [fake_blob]
        result = check_gcs("proj")

    assert "bike-demand-staging" in result["bucket_sizes"]             # bucket must appear in results
    assert abs(result["bucket_sizes"]["bike-demand-staging"] - 0.1) < 0.001  # 0.1 GB


def test_check_cloud_run_extracts_name_and_min_instances():
    """check_cloud_run extracts short service names and minInstanceCount values."""
    fake_service = {                                                    # Cloud Run v2 service resource dict
        "name": "projects/proj/locations/us-central1/services/bike-demand-api",
        "scaling": {"minInstanceCount": 0},                            # scale-to-zero = healthy
    }

    with patch("checks.requests.get") as mock_get, \
         patch("checks._get_auth_headers", return_value={"Authorization": "Bearer fake"}):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"services": [fake_service]}    # one service in the response
        mock_resp.raise_for_status = MagicMock()                      # no-op; simulate 200 OK
        mock_get.return_value = mock_resp
        result = check_cloud_run("proj", "us-central1")

    assert result["services"][0]["name"] == "bike-demand-api"          # resource path stripped to short name
    assert result["services"][0]["min_instances"] == 0                 # scale-to-zero confirmed


# ── Cloud Run memory-limit errors (added 2026-11-26 after the v4.5.1 incident) ──
from checks import check_cloud_run_memory_errors                         # new check under test  # noqa: E402


def _log_entry(service):                                                # helper — one fake Cloud Logging entry for a service
    """Return a minimal Cloud Logging entry dict for a Cloud Run revision."""
    return {"resource": {"labels": {"service_name": service}}, "textPayload": "Memory limit of 512 MiB exceeded"}


def test_check_memory_errors_counts_per_service_across_pages():
    """check_cloud_run_memory_errors counts log entries per service and follows nextPageToken."""
    page1 = MagicMock()                                                 # first page: two api errors, one token
    page1.json.return_value = {"entries": [_log_entry("bike-demand-api"), _log_entry("bike-demand-api")], "nextPageToken": "t2"}
    page2 = MagicMock()                                                 # second page: one error from another service, no token
    page2.json.return_value = {"entries": [_log_entry("cost-audit")]}

    with patch("checks.requests.post", side_effect=[page1, page2]) as mock_post, \
         patch("checks._get_auth_headers", return_value={"Authorization": "Bearer fake"}):
        result = check_cloud_run_memory_errors("proj")

    assert result["memory_errors"] == {"bike-demand-api": 2, "cost-audit": 1}  # grouped counts across both pages
    assert mock_post.call_count == 2                                    # followed the page token exactly once
    sent_filter = mock_post.call_args_list[0].kwargs["json"]["filter"]  # filter sent to the Logging API
    assert 'textPayload:"Memory limit of"' in sent_filter              # matches the Cloud Run OOM message
    assert 'resource.type="cloud_run_revision"' in sent_filter          # only Cloud Run revisions


def test_check_memory_errors_empty_when_no_entries():
    """No matching log entries -> empty dict (healthy)."""
    page = MagicMock()                                                  # response with no "entries" key at all
    page.json.return_value = {}
    with patch("checks.requests.post", return_value=page), \
         patch("checks._get_auth_headers", return_value={"Authorization": "Bearer fake"}):
        result = check_cloud_run_memory_errors("proj")

    assert result["memory_errors"] == {}                                # nothing to report


def test_memory_errors_trip_alert(healthy_readings):
    """Any memory-limit error on any service trips an alert naming the service and count."""
    healthy_readings["cloud_run_errors"] = {"memory_errors": {"bike-demand-api": 59}}  # today's real count
    alerts = evaluate_thresholds(healthy_readings)
    assert alerts == [{"check": "cloud_run_memory_errors", "service": "bike-demand-api", "count": 59, "limit": 0}]


def test_zero_memory_errors_no_alert(healthy_readings):
    """An empty memory_errors dict is healthy."""
    healthy_readings["cloud_run_errors"] = {"memory_errors": {}}        # check ran and found nothing
    assert evaluate_thresholds(healthy_readings) == []


def test_failed_check_trips_alert(healthy_readings):
    """A check that raised (stored as {"error": ...} by main.py) alerts instead of looking healthy."""
    healthy_readings["cloud_run_errors"] = {"error": "403 PERMISSION_DENIED logging.logEntries.list"}
    alerts = evaluate_thresholds(healthy_readings)
    assert alerts == [{"check": "check_failed", "label": "cloud_run_errors", "error": "403 PERMISSION_DENIED logging.logEntries.list"}]


def test_format_memory_error_and_check_failed_messages():
    """Formatter has dedicated lines for both new alert types (no 'Unknown check' fallback)."""
    msg = format_alert_message([
        {"check": "cloud_run_memory_errors", "service": "bike-demand-api", "count": 59, "limit": 0},
        {"check": "check_failed", "label": "cloud_run_errors", "error": "403"},
    ])
    assert "bike-demand-api" in msg and "59" in msg                    # service and count visible
    assert "memory limit" in msg.lower()                               # says what happened
    assert "cloud_run_errors" in msg and "403" in msg                  # failed check named with its error
    assert "Unknown check" not in msg                                  # both have real formatter branches


# ── GBFS poller runaway / silent-stop check (2026-11-27 restart) ─────────────
from checks import check_gbfs_poller                                     # check under test  # noqa: E402


def _request_entry(latency):                                            # helper — one fake Cloud Run request-log entry
    """Return a minimal Cloud Run request log entry with the given latency string."""
    return {"resource": {"labels": {"service_name": "gbfs-poller"}}, "httpRequest": {"latency": latency}}


def _fake_bq_client(age_minutes):                                       # helper — BigQuery client whose query returns one age row
    """Return a MagicMock bigquery.Client whose query().result() yields [{'age_minutes': age}]."""
    client = MagicMock()                                                # stands in for bigquery.Client(...)
    client.query.return_value.result.return_value = [{"age_minutes": age_minutes}]  # one row, like the real query
    return client


def test_check_gbfs_poller_sums_request_latency_and_reads_feed_age():
    """Counts poller requests, sums and maxes their latency, and reports the newest data's age."""
    page = MagicMock()                                                  # one page of request logs
    page.json.return_value = {"entries": [_request_entry("3.5s"), _request_entry("4.5s")]}
    with patch("checks.requests.post", return_value=page) as mock_post, \
         patch("checks._get_auth_headers", return_value={"Authorization": "Bearer fake"}), \
         patch("checks.bigquery.Client", return_value=_fake_bq_client(7)):
        result = check_gbfs_poller("proj")

    assert result == {"requests": 2, "billed_seconds": 8.0, "longest_seconds": 4.5, "feed_age_minutes": 7}
    sent_filter = mock_post.call_args.kwargs["json"]["filter"]          # filter sent to the Logging API
    assert 'resource.labels.service_name="gbfs-poller"' in sent_filter # only the poller service
    assert "run.googleapis.com%2Frequests" in sent_filter               # only request logs (they carry latency)


def test_check_gbfs_poller_reports_no_recent_data_as_none():
    """No rows in the recent partitions -> feed_age_minutes is None (treated as stale)."""
    page = MagicMock()                                                  # no requests at all
    page.json.return_value = {}
    with patch("checks.requests.post", return_value=page), \
         patch("checks._get_auth_headers", return_value={"Authorization": "Bearer fake"}), \
         patch("checks.bigquery.Client", return_value=_fake_bq_client(None)):
        result = check_gbfs_poller("proj")

    assert result == {"requests": 0, "billed_seconds": 0.0, "longest_seconds": 0.0, "feed_age_minutes": None}


def _poller(**overrides):                                               # helper — healthy poller reading with overrides
    """Return a healthy gbfs_poller reading (288 polls x ~4 s, fresh data) with selected fields replaced."""
    reading = {"requests": 288, "billed_seconds": 1150.0, "longest_seconds": 6.0, "feed_age_minutes": 4}
    reading.update(overrides)                                           # apply the test's changes
    return reading


def test_healthy_poller_no_alert(healthy_readings):
    """Normal day: 288 polls, ~4 s each, data a few minutes old -> silent."""
    healthy_readings["gbfs_poller"] = _poller()
    assert evaluate_thresholds(healthy_readings) == []


def test_poller_too_many_requests_trips_alert(healthy_readings):
    """More calls than the 5-minute schedule allows (e.g. retries or extra triggers) alerts."""
    healthy_readings["gbfs_poller"] = _poller(requests=900)
    alerts = evaluate_thresholds(healthy_readings)
    assert alerts == [{"check": "gbfs_poller_requests", "count": 900, "limit": 320}]


def test_poller_long_runtime_trips_alert(healthy_readings):
    """Total runtime above budget (slow feeds / hung calls) alerts before it leaves the free tier."""
    healthy_readings["gbfs_poller"] = _poller(billed_seconds=9000.0, longest_seconds=60.0)
    alerts = evaluate_thresholds(healthy_readings)
    assert alerts == [{"check": "gbfs_poller_runtime", "billed_seconds": 9000.0, "longest_seconds": 60.0, "limit": 2880}]


def test_poller_stale_feed_trips_alert(healthy_readings):
    """Newest data older than the limit = the feed stopped silently."""
    healthy_readings["gbfs_poller"] = _poller(feed_age_minutes=180)
    alerts = evaluate_thresholds(healthy_readings)
    assert alerts == [{"check": "gbfs_poller_feed_stale", "age_minutes": 180, "limit": 60}]


def test_poller_missing_feed_trips_alert(healthy_readings):
    """No recent data at all (age None) also counts as a stopped feed."""
    healthy_readings["gbfs_poller"] = _poller(requests=0, billed_seconds=0.0, longest_seconds=0.0, feed_age_minutes=None)
    alerts = evaluate_thresholds(healthy_readings)
    assert alerts == [{"check": "gbfs_poller_feed_stale", "age_minutes": None, "limit": 60}]


def test_poller_feed_check_skipped_when_deliberately_paused(healthy_readings, monkeypatch):
    """With gbfs_poller_expected_on = False (poller paused on purpose) a missing feed is not an alert."""
    import thresholds                                                   # module holding THRESHOLDS
    monkeypatch.setitem(thresholds.THRESHOLDS, "gbfs_poller_expected_on", False)  # owner paused it
    healthy_readings["gbfs_poller"] = _poller(requests=0, billed_seconds=0.0, longest_seconds=0.0, feed_age_minutes=None)
    assert evaluate_thresholds(healthy_readings) == []


def test_gbfs_poller_is_an_approved_cloud_run_service(healthy_readings):
    """The restarted poller must not trip the unknown-service alert."""
    healthy_readings["cloud_run"]["services"].append({"name": "gbfs-poller", "min_instances": 0})
    assert evaluate_thresholds(healthy_readings) == []


def test_format_gbfs_poller_messages():
    """Each poller alert has its own readable line (no 'Unknown check' fallback)."""
    msg = format_alert_message([
        {"check": "gbfs_poller_requests", "count": 900, "limit": 320},
        {"check": "gbfs_poller_runtime", "billed_seconds": 9000.0, "longest_seconds": 60.0, "limit": 2880},
        {"check": "gbfs_poller_feed_stale", "age_minutes": 180, "limit": 60},
        {"check": "gbfs_poller_feed_stale", "age_minutes": None, "limit": 60},
    ])
    assert "900" in msg and "320" in msg                               # request count vs limit
    assert "9000" in msg and "2880" in msg                             # runtime vs budget
    assert "180 min" in msg                                            # stale age shown
    assert "no data" in msg.lower()                                    # missing feed explained
    assert "Unknown check" not in msg                                  # every type has a formatter branch


# ── main.py integration tests ─────────────────────────────────────────────────
import importlib                                                        # used to reload main module after env var changes  # noqa: E402
import json                                                             # parses the handler's JSON log entry  # noqa: E402


def _healthy_check_readings():                                          # helper — NOT a pytest fixture, used only in integration tests
    """Return a complete readings dict where every check is within threshold."""
    return {                                                            # mirrors healthy_readings fixture but standalone for main.py tests
        "registry":  {"pkg_versions": {}, "total_gb": 1.0},           # no packages over limit; 1 GB total
        "compute":   {"running_vms": []},                              # no running VMs
        "vertex":    {"endpoints": []},                                 # no Vertex endpoints
        "bigquery":  {"total_gb": 0.5},                                # well under 8 GB limit
        "spend":     {"mtd_cost_inr": 100.0},                          # well under ₹300 portfolio-mode limit
        "gcs":       {"bucket_sizes": {}},                             # no buckets over limit
        "cloud_run": {"services": [{"name": "bike-demand-api", "min_instances": 0}]},  # one approved service at scale-to-zero
        "cloud_run_errors": {"memory_errors": {}},                     # no memory-limit errors in the last 24 h
        "gbfs_poller": {"requests": 288, "billed_seconds": 1150.0, "longest_seconds": 6.0, "feed_age_minutes": 4},  # normal poller day
    }


def test_audit_handler_silent_when_all_healthy():
    """Handler returns 200 and does NOT call Slack when all checks are healthy."""
    healthy = _healthy_check_readings()                                 # all readings within thresholds

    with patch("main.check_artifact_registry", return_value=healthy["registry"]), \
         patch("main.check_compute",           return_value=healthy["compute"]), \
         patch("main.check_vertex",            return_value=healthy["vertex"]), \
         patch("main.check_bigquery",          return_value=healthy["bigquery"]), \
         patch("main.check_spend_mtd",         return_value=healthy["spend"]), \
         patch("main.check_gcs",               return_value=healthy["gcs"]), \
         patch("main.check_cloud_run",         return_value=healthy["cloud_run"]), \
         patch("main.check_cloud_run_memory_errors", return_value=healthy["cloud_run_errors"]), \
         patch("main.check_gbfs_poller",       return_value=healthy["gbfs_poller"]), \
         patch("main.send_alert")           as mock_alert:          # email must never be sent on a healthy day
        import main as audit_main                                       # import after patches are in place
        fake_request = MagicMock()                                      # functions-framework passes a Flask Request object
        body, status = audit_main.audit(fake_request)

    assert status == 200                                                # always 200
    assert "healthy" in body                                            # response body confirms healthy state
    mock_alert.assert_not_called()                                      # core contract: no email on a healthy day


def test_audit_handler_sends_email_when_threshold_tripped(monkeypatch, capsys):
    """Handler calls send_alert exactly once when at least one threshold is breached."""
    import sys                                                          # needed to inject a fake secretmanager into sys.modules

    # ORDER MATTERS (1 of 3): setenv must happen BEFORE importlib.reload.
    # main.py reads os.environ["DRY_RUN"] at module load time (not inside audit()).
    # If reload runs first, it captures the old env value and the branch that skips
    # Slack is taken, making mock_slack.assert_called_once() fail.
    monkeypatch.setenv("DRY_RUN", "false")                             # ensure DRY_RUN is not active for this test

    tripped = _healthy_check_readings()                                 # start from healthy baseline
    tripped["registry"]["pkg_versions"]["bike-demand-api"] = 8         # 8 versions > portfolio-mode limit of 7 — trips an alert

    fake_sm_response = MagicMock()                                      # fake Secret Manager response
    fake_sm_response.payload.data = b"https://hooks.slack.com/services/T/B/x"  # fake Slack webhook URL bytes stored in the secret

    mock_sm_module = MagicMock()                                        # fake google.cloud.secretmanager module
    mock_sm_module.SecretManagerServiceClient.return_value \
        .access_secret_version.return_value = fake_sm_response         # wire the fake client method to return the fake response

    # ORDER MATTERS (2 of 3): reload happens AFTER setenv so the fresh module
    # sees the correct DRY_RUN value.  It must also happen BEFORE the
    # sys.modules injection below, because reload re-executes the top-level
    # import statements in main.py — any sys.modules entry set before reload
    # may be overwritten by the re-import machinery.
    import main as audit_main                                           # import module reference for reload and patching
    importlib.reload(audit_main)                                        # reload to pick up the monkeypatched DRY_RUN env var

    # ORDER MATTERS (3 of 3): inject the fake secretmanager AFTER reload but
    # BEFORE audit() is called.  audit() contains a local `from google.cloud
    # import secretmanager` — Python resolves that import by checking
    # sys.modules first, so the entry must be present at the moment audit()
    # executes, not at module-load time.  Injecting it before reload would
    # risk the reload overwriting the entry; injecting it after audit() would
    # be too late and the real SDK import (which may fail in CI) would run.
    monkeypatch.setitem(sys.modules, "google.cloud.secretmanager", mock_sm_module)  # intercept the local import

    with patch("main.check_artifact_registry", return_value=tripped["registry"]), \
         patch("main.check_compute",           return_value=tripped["compute"]), \
         patch("main.check_vertex",            return_value=tripped["vertex"]), \
         patch("main.check_bigquery",          return_value=tripped["bigquery"]), \
         patch("main.check_spend_mtd",         return_value=tripped["spend"]), \
         patch("main.check_gcs",               return_value=tripped["gcs"]), \
         patch("main.check_cloud_run",         return_value=tripped["cloud_run"]), \
         patch("main.check_cloud_run_memory_errors", return_value=tripped["cloud_run_errors"]), \
         patch("main.check_gbfs_poller",       return_value=tripped["gbfs_poller"]), \
         patch("main.send_alert")           as mock_alert:          # intercept email delivery
        mock_alert.return_value = True                                  # simulate email accepted
        body, status = audit_main.audit(MagicMock())                    # run the handler; the email line goes to stdout

    assert status == 200                                                # always 200
    mock_alert.assert_called_once()                                     # exactly one email when a threshold trips
    entries = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]  # JSON log entries on stdout
    complete = [e for e in entries if "Audit complete" in e["message"]]  # the entry the email alert watches
    assert len(complete) == 1 and complete[0]["severity"] == "INFO"     # exactly one structured INFO entry
    message = complete[0]["message"]                                    # the text Cloud Logging stores as jsonPayload.message
    assert message.startswith("Audit complete: 1 threshold(s) tripped [Can wait] || **1. Can wait:** ")  # count, headline tag, summary
    assert "*Why it matters:*" in message and "*What to do:*" in message  # the email gets the reason and action too
    assert "\n" in message                                              # line breaks survive inside the one entry
