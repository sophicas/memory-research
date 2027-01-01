from subprocess import CompletedProcess

from scripts import verify_changes as runner


def test_full_order_and_targeted_scope():
    full = list(runner.checks([]))
    assert [name for name, _, _ in full] == ["pytest", "TypeScript", "Build", "Whitespace"]
    assert full[0][2][1:] == ["-m", "pytest", "-q"]
    assert full[1][2][1:] == ["tsc", "--noEmit"]
    assert full[2][2][1:] == ["run", "build"]
    assert full[2][1] == full[1][1] == runner.ROOT / "frontend"
    target, = runner.checks(["tests/test_api.py"])
    assert target[2][-1] == "tests/test_api.py"


def test_failure_stops_and_omits_fixture_values(monkeypatch, capsys):
    calls = []

    def fail(cmd, **kwargs):
        calls.append(cmd)
        return CompletedProcess(cmd, 2, "FAILED tests/a.py::test_a[private] - private\nprivate")

    monkeypatch.setattr(runner.subprocess, "run", fail)
    assert runner.verify([]) == 2
    assert len(calls) == 1
    out = capsys.readouterr().out
    assert "test_a" in out and "private" not in out


def test_build_failure_does_not_pass(monkeypatch, capsys):
    def run(cmd, **kwargs):
        return CompletedProcess(cmd, int(cmd[-1] == "build"), "400 passed, 1 skipped")

    monkeypatch.setattr(runner.subprocess, "run", run)
    assert runner.verify([]) == 1
    out = capsys.readouterr().out
    assert "400 passed, 1 skipped" in out and "Build FAIL" in out
    assert "Whitespace PASS" not in out
