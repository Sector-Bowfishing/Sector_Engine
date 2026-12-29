"""The shared Swift-Brain artifact entry (Lake, Water Temperature): folder round trip, delete refusal, the job's command line, and no database writer."""
import datetime as dt
import json
import os
import signal
import subprocess
import sys
import threading
import time
import types

import pytest

from sector_brain_platform import swift_artifact_entry as SE


def test_underscore_folders_are_not_paths(tmp_path):
    (tmp_path / "brains" / "x").mkdir(parents=True)
    (tmp_path / "brains" / "x" / "status.json").write_text('"OK"')
    (tmp_path / "_archive").mkdir()
    (tmp_path / "_archive" / "a.json").write_text("{}")
    assert SE.read_write_set(str(tmp_path)) == {"brains/x/status": "OK"}


def test_a_delete_is_refused_before_the_builder_runs():
    builder = types.SimpleNamespace(build_artifact=lambda *a, **k: pytest.fail("builder called"), BuildContext=lambda *a: None)
    with pytest.raises(ValueError, match="delete"):
        SE.seal(builder, {"brains/x/status": None}, now=dt.datetime(2026, 11, 3, tzinfo=dt.timezone.utc), code_version="t")


def test_the_brain_decides_its_job_command(tmp_path):
    seen = []
    job = tmp_path / "Job"
    job.write_text("#!/bin/sh\necho \"$@\" > \"$3/args.txt\"; exit 9\n"); job.chmod(0o755)

    def cmd(a, td):
        seen.append(td)
        return [a.job, "--dry-run", td, "--read-rtdb", a.read_rtdb]
    assert SE.main(["--job", str(job), "--read-rtdb", "https://x", "--artifact-dir", str(tmp_path / "s")], brain_id="b", builder=None,
                   bucket_env="NONE", add_job_args=lambda ap: None, job_command=cmd) == 3
    assert seen and not os.path.exists(tmp_path / "s")


def test_the_jobs_stderr_survives_a_kill_at_the_time_limit(tmp_path):
    job = tmp_path / "Job"
    job.write_text("#!/bin/sh\necho 'waiting 60 s' >&2\nexec sleep 60\n"); job.chmod(0o755)
    code = ("import sys; from sector_brain_platform import swift_artifact_entry as SE; "
            "SE.run_job([sys.argv[1]])")
    log = tmp_path / "stderr.log"
    with open(log, "wb") as err:                                                   # as Pulse does: a file for stderr, one process group, SIGTERM
        p = subprocess.Popen([sys.executable, "-c", code, str(job)], stdout=subprocess.DEVNULL, stderr=err, start_new_session=True,
                             env={**os.environ, "PYTHONPATH": os.path.dirname(os.path.dirname(SE.__file__))})
        try:
            for _ in range(200):
                if log.read_text():
                    break
                time.sleep(0.05)
        finally:
            os.killpg(p.pid, signal.SIGTERM)
            p.wait(timeout=15)
    assert "waiting 60 s" in log.read_text()


def test_the_jobs_output_and_exit_code_are_kept(tmp_path, capsys):
    job = tmp_path / "Job"
    job.write_text("#!/bin/sh\necho out; echo err >&2; exit 4\n"); job.chmod(0o755)
    r = SE.run_job([str(job)])
    assert (r.returncode, r.stdout, r.stderr) == (4, "out\n", "err\n")
    seen = capsys.readouterr()
    assert (seen.out, seen.err) == ("", "err\n")


@pytest.mark.parametrize("error", [BrokenPipeError(32, "Broken pipe"), OSError(28, "No space left on device"), ValueError("I/O operation on closed file")])
def test_a_stderr_that_cannot_be_written_does_not_block_the_job(tmp_path, monkeypatch, error):
    class Broken:
        def write(self, _):
            raise error

        def flush(self):
            raise error
    job = tmp_path / "Job"                                                         # 400 kB on stderr: more than a pipe holds
    job.write_text("#!/bin/sh\ni=0; while [ $i -lt 4000 ]; do printf '%0100d\\n' $i >&2; i=$((i+1)); done; echo done\n"); job.chmod(0o755)
    result = []
    monkeypatch.setattr(sys, "stderr", Broken())
    t = threading.Thread(target=lambda: result.append(SE.run_job([str(job)])), daemon=True)
    t.start(); t.join(30)
    monkeypatch.undo()
    assert result, "the job is blocked on its stderr"
    assert (result[0].returncode, result[0].stdout, len(result[0].stderr.splitlines())) == (0, "done\n", 4000)


def test_no_database_writer_in_the_shared_entry():
    src = open(SE.__file__).read()
    assert "BrainRtdb" not in src and "RtdbRestPublisherClient" not in src and ".update(" not in src
