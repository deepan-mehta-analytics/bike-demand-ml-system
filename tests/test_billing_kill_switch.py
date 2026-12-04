# tests/test_billing_kill_switch.py
# Unit tests for billing-kill-switch/main.py. Google client libraries are
# replaced by in-memory fakes, so no GCP call is ever made and the tests run
# without google-api-python-client installed.

# ── Imports ────────────────────────────────────────────────────────────────
import base64                                                    # build Pub/Sub-style base64 payloads
import importlib.util                                            # load main.py from its folder by path
import json                                                      # encode the budget notification
import sys                                                       # register stub modules before import
import types                                                     # create the stub modules
from pathlib import Path                                         # locate billing-kill-switch/main.py

import pytest                                                    # fixtures and monkeypatch


# ── Fake Cloud Billing client ──────────────────────────────────────────────
class _Call:                                                     # mimics a googleapiclient request object
    def __init__(self, fn):                                      # keep the function to run on execute()
        self._fn = fn                                            # deferred work

    def execute(self):                                           # googleapiclient runs the request here
        return self._fn()                                        # run the stored work


class FakeBilling:                                               # records calls; can fail chosen projects
    def __init__(self, projects, fail=()):                       # projects = list of projectBillingInfo dicts
        self.projects_list = projects                            # what list() returns
        self.fail = set(fail)                                    # project names whose unlink raises
        self.unlinked = []                                       # project names actually unlinked

    def billingAccounts(self):                                   # billing.billingAccounts()
        return self                                              # same object serves the chain

    def projects(self):                                          # .projects() on either resource
        return self                                              # same object serves the chain

    def list(self, **kwargs):                                    # billingAccounts().projects().list()
        return _Call(lambda: {"projectBillingInfo": self.projects_list})  # one page, no token

    def updateBillingInfo(self, name, body):                     # projects().updateBillingInfo()
        def run():                                               # executed on .execute()
            if name in self.fail:                                # simulate an API or IAM failure
                raise RuntimeError("permission denied")          # what a real failure looks like
            self.unlinked.append(name)                           # record a successful unlink
            return {}                                            # API returns the new billing info
        return _Call(run)                                        # defer until execute()


class FakeRequest:                                               # minimal Flask-like request
    def __init__(self, body):                                    # body = parsed JSON envelope
        self._body = body                                        # stored envelope

    def get_json(self, silent=False):                            # signature used by main.py
        return self._body                                        # return the envelope


# ── Helpers ────────────────────────────────────────────────────────────────
def envelope(cost, limit):                                       # Pub/Sub push envelope for a budget alert
    data = json.dumps({"costAmount": cost, "budgetAmount": limit}).encode()  # budget notification JSON
    return {"message": {"data": base64.b64encode(data).decode()}}  # base64 like Pub/Sub sends it


@pytest.fixture
def kill_switch(monkeypatch):                                    # load main.py with stubbed Google modules
    fake = {"client": None}                                      # holder for the client a test installs
    google = types.ModuleType("google")                          # stub package google
    auth = types.ModuleType("google.auth")                       # stub google.auth
    auth.default = lambda: (object(), "project")                 # ADC returns dummy credentials
    google.auth = auth                                           # attach submodule
    apiclient = types.ModuleType("googleapiclient")              # stub googleapiclient
    discovery = types.ModuleType("googleapiclient.discovery")    # stub discovery module
    discovery.build = lambda *a, **k: fake["client"]             # build() returns the test's fake
    apiclient.discovery = discovery                              # attach submodule
    for name, mod in {"google": google, "google.auth": auth,
                      "googleapiclient": apiclient,
                      "googleapiclient.discovery": discovery}.items():  # register every stub
        monkeypatch.setitem(sys.modules, name, mod)              # undone automatically after the test
    path = Path(__file__).resolve().parents[1] / "billing-kill-switch" / "main.py"  # module under test
    spec = importlib.util.spec_from_file_location("kill_switch_main", path)  # import by file path
    module = importlib.util.module_from_spec(spec)               # fresh module object
    spec.loader.exec_module(module)                              # run the module with stubs in place
    monkeypatch.setenv("BILLING_ACCOUNT_ID", "000000-000000-000000")  # dummy account id
    monkeypatch.delenv("DRY_RUN", raising=False)                 # live mode unless a test sets it
    return module, fake                                          # module plus the client holder


# ── Tests ──────────────────────────────────────────────────────────────────
def test_below_budget_does_nothing(kill_switch):                 # 50% / 90% alerts must not act
    module, fake = kill_switch                                   # loaded module and client holder
    fake["client"] = FakeBilling([{"name": "projects/a", "billingEnabled": True}])  # one live project
    assert module.stop_billing(FakeRequest(envelope(100, 850))) == ("", 204)  # acked
    assert fake["client"].unlinked == []                         # billing left on


def test_one_failed_unlink_does_not_stop_the_rest(kill_switch, capsys):  # per-project error handling
    module, fake = kill_switch                                   # loaded module and client holder
    fake["client"] = FakeBilling(                                # two live projects, the first one fails
        [{"name": "projects/a", "billingEnabled": True},
         {"name": "projects/b", "billingEnabled": True}],
        fail={"projects/a"})
    assert module.stop_billing(FakeRequest(envelope(900, 850))) == ("", 204)  # still 2xx, no redelivery
    assert fake["client"].unlinked == ["projects/b"]             # second project still unlinked
    assert "FAILED for 1" in capsys.readouterr().out             # failure named in the audit line


def test_already_unlinked_projects_are_skipped(kill_switch):     # no needless API calls
    module, fake = kill_switch                                   # loaded module and client holder
    fake["client"] = FakeBilling([{"name": "projects/a", "billingEnabled": False}])  # already off
    assert module.stop_billing(FakeRequest(envelope(900, 850))) == ("", 204)  # acked
    assert fake["client"].unlinked == []                         # nothing to do


def test_dry_run_unlinks_nothing(kill_switch, monkeypatch):      # DRY_RUN must never change billing
    module, fake = kill_switch                                   # loaded module and client holder
    monkeypatch.setenv("DRY_RUN", "true")                        # switch on dry run
    fake["client"] = FakeBilling([{"name": "projects/a", "billingEnabled": True}])  # one live project
    assert module.stop_billing(FakeRequest(envelope(900, 850))) == ("", 204)  # acked
    assert fake["client"].unlinked == []                         # nothing unlinked


def test_malformed_message_is_acked(kill_switch):                # bad data must not loop or crash
    module, fake = kill_switch                                   # loaded module and client holder
    bad = {"message": {"data": "not-base64!!"}}                  # undecodable payload
    assert module.stop_billing(FakeRequest(bad)) == ("", 204)    # acked so Pub/Sub drops it
