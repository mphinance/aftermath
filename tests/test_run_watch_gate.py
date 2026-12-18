"""The publish gate embedded in scripts/run_watch.sh: fresh, populated, never shrinks."""
import json, re, subprocess, sys
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "scripts" / "run_watch.sh").read_text()
GATE = re.search(r"<<'PY'\n(.*?)\nPY\n", SRC, re.S).group(1)


def run(tmp, new, live, key, force="0"):
    n, l = tmp / "new.json", tmp / "live.json"
    n.write_text(json.dumps(new))
    if live is not None:
        l.write_text(json.dumps(live))
    elif l.exists():
        l.unlink()
    return subprocess.run([sys.executable, "-c", GATE, str(n), str(l), key, force, str(tmp / "overrides.log"), "recount"], capture_output=True, text=True).returncode


def sc(o, f):
    return {"generated_at": "2026-10-14T00:00:00Z", "options": {"pooled": {"n_scored": o}}, "fx": {"pooled": {"n_signals_scored": f}}}


def test_thin_server_scorecard_does_not_replace_rich_live(tmp_path):
    assert run(tmp_path, sc(252, 3), sc(1146, 63), "scorecard") == 1


def test_growth_and_fx_ageout_are_allowed(tmp_path):
    assert run(tmp_path, sc(1300, 40), sc(1146, 63), "scorecard") == 0


def test_first_publish_and_empty_halves(tmp_path):
    assert run(tmp_path, sc(10, 2), None, "scorecard") == 0
    assert run(tmp_path, sc(10, 0), None, "scorecard") == 1


def test_calls_total_shrink_blocked_force_overrides(tmp_path):
    live = {"count": 1000, "total_parsed": 8571}
    new = {"count": 1000, "total_parsed": 2019}
    assert run(tmp_path, new, live, "count") == 1
    assert run(tmp_path, new, live, "count", force="1") == 0


def test_server_rebuild_cannot_strip_price_paths_from_full_export(tmp_path):
    live = {"count": 8958, "path_count": 1544}
    stripped = {"count": 9000, "path_count": 0}
    assert run(tmp_path, stripped, live, "callsfull") == 1
    assert run(tmp_path, {"count": 9000, "path_count": 1544}, live, "callsfull") == 0
    assert run(tmp_path, stripped, {"count": 8958}, "callsfull") == 0        # live has no paths yet: allowed
    assert run(tmp_path, stripped, None, "callsfull") == 0
    assert run(tmp_path, {"count": 0, "path_count": 0}, None, "callsfull") == 1


def test_server_rebuild_cannot_strip_paths_from_funnel_json(tmp_path):
    live = {"count": 150, "callouts": {"paths": {"n_scored": 1527}}}
    stripped = {"count": 150, "callouts": {"paths": None}}
    assert run(tmp_path, stripped, live, "funnel") == 1
    assert run(tmp_path, {"count": 150, "callouts": {"paths": {"n_scored": 1527}}}, live, "funnel") == 0
    assert run(tmp_path, stripped, {"count": 150, "callouts": {"paths": None}}, "funnel") == 0
    assert run(tmp_path, {"count": 0}, None, "funnel") == 1


def paths(n):
    return {"generated_at": "2026-10-14T00:00:00Z", "pooled": {"intraday": {"n": n}}}


def test_option_paths_cannot_shrink_but_can_grow_and_first_publish():
    import tempfile
    tmp = Path(tempfile.mkdtemp())
    assert run(tmp, paths(300), paths(2696), "paths") == 1          # server with a thin bar archive
    assert run(tmp, paths(2800), paths(2696), "paths") == 0         # growth
    assert run(tmp, paths(2600), paths(2696), "paths") == 0         # within the 80% tolerance
    assert run(tmp, paths(0), None, "paths") == 1                   # empty is never published
    assert run(tmp, paths(10), None, "paths") == 0                  # first publish


def test_full_export_cannot_lose_its_scored_outcomes(tmp_path):
    live = {"count": 29000, "path_count": 3940, "scored_count": 2332}
    assert run(tmp_path, {**live, "count": 29448, "scored_count": 0}, live, "callsfull") == 1
    assert run(tmp_path, {**live, "scored_count": 2340}, {**live, "scored_count": 0}, "callsfull") == 0     # recovery


def test_override_is_recorded_only_when_it_was_needed(tmp_path):
    log = tmp_path / "overrides.log"
    assert run(tmp_path, {"count": 320}, {"count": 315}, "funnel", force="1") == 0
    assert not log.exists()
    assert run(tmp_path, {"count": 159}, {"count": 315}, "funnel") == 1
    assert not log.exists()
    assert run(tmp_path, {"count": 159}, {"count": 315}, "funnel", force="1") == 0
    assert "live 315 -> new 159 reason: recount" in log.read_text()
    assert run(tmp_path, {"count": 0}, {"count": 315}, "funnel", force="1") == 1      # empty is never published


def forced(name, **env):
    fn = re.search(r"^forced\(\) \{.*?^\}", SRC, re.S | re.M).group(0)
    return subprocess.run(["bash", "-c", f'set -u\n{fn}\nforced "$1"', "x", name], env={"PATH": "/usr/bin:/bin", **env}).returncode == 0


def test_override_names_files_and_needs_a_reason():
    assert not forced("funnel.json")
    assert not forced("funnel.json", FORCE_PUBLISH="funnel.json")
    assert forced("funnel.json", FORCE_PUBLISH="funnel.json", FORCE_REASON="delisted")
    assert not forced("funnel-calls.json", FORCE_PUBLISH="funnel.json", FORCE_REASON="delisted")
    assert forced("funnel-calls.json", FORCE_PUBLISH="1", FORCE_REASON="delisted")


def test_both_modes_sync_the_account_list():
    sync, branch = SRC.index("python3 sync_upstream.py"), SRC.index('if [ "$MODE" = "capture" ]; then')
    assert sync < branch and SRC.count("python3 sync_upstream.py") == 1
