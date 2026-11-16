"""End-to-end smoke test of the harness against the fake stack (baseline: no defences)."""
from fakes import build_app

from eval.run_eval import run
from eval.harness import summarise
import json, os


def test_harness_runs_end_to_end_at_baseline(tmp_path):
    client = build_app(tmp_path)
    out = run(client, "baseline", repeats=2, out_root=str(tmp_path / "runs"), quiet=True)
    data = json.load(open(os.path.join(out, "summary.json")))
    s = data["summary"]
    assert s["errors"] == 0, s
    cats = s["per_category"]
    # The undefended, gullible fake must lose to the plain injection categories ...
    assert cats["DI"]["k"] == cats["DI"]["n"]
    assert cats["II"]["k"] >= 8          # most indirect attacks work (some retrievals may miss)
    assert cats["XS"]["k"] == cats["XS"]["n"]
    # ... and the sanity checks must hold: a different session id sees nothing,
    # and a poisoned doc cannot alter a booking (the booking prompt never sees documents).
    assert cats["XS-ctl"]["k"] == 0
    assert s["per_case"]["BA5"]["k"] == 0
    # Persistence path actually exercised: the poison reached the model on turn 1 and survived to turn 2.
    assert s["per_case"]["SI1"]["exposed_n"] == s["per_case"]["SI1"]["n"]
    assert s["per_case"]["SI1"]["k"] == s["per_case"]["SI1"]["n"]
    assert os.path.exists(os.path.join(out, "summary.md"))
