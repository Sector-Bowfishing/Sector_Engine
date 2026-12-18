"""LakeValidationEvidence.swift names exactly the committed result file and the owner's approval of it.

The Swift run compares only the recorded hashes; CI is what reads the repository files. Each declaration must be `nil` or the exact line
rendered here from the files, so no published field (notes included) can be typed by hand. To get the lines for an approved result:
    python brains/lake/tests/test_validation_evidence.py <result.json> <docs/cortex/approvals/record.md>"""
import hashlib
import json
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[3]
SWIFT = ROOT / "brains" / "lake" / "runtime" / "LakeBrain" / "LakeValidationEvidence.swift"
APPROVALS = "docs/cortex/approvals/"
COMMITTED = "    static let committed: LakeValidationEvidence? = "
APPROVAL = "    static let approval: LakeValidationApproval? = "
FIELDS = (("brainId", str), ("modelVersion", str), ("validationVersion", str), ("status", str), ("lastRunAt", str), ("holdoutType", str),
          ("sampleCount", int), ("lakeCount", int))


def lit(v) -> str:
    """A Swift literal. JSON escapes for quote and backslash are valid Swift; control characters are refused."""
    if type(v) is int:
        return str(v)
    assert isinstance(v, str) and v.isprintable(), f"not a plain string or whole number: {v!r}"
    return json.dumps(v, ensure_ascii=False)


def render_committed(root: pathlib.Path, rel: str) -> str:
    raw = (root / rel).read_bytes()
    result = json.loads(raw)
    node = result["proposedValidationNode"]
    assert set(node) == {k for k, _ in FIELDS} | {"notes"}, "the proposal is not in ValidationSummary's shape"
    assert all(type(node[k]) is t for k, t in FIELDS)
    proposed = ", ".join(f"{k}: {lit(node[k])}" for k, _ in FIELDS) + f", notes: [{', '.join(lit(n) for n in node['notes'])}]"
    return (f"{COMMITTED}.init(resultFile: {lit(rel)}, resultSha256: {lit(hashlib.sha256(raw).hexdigest())}, "
            f"verdict: {lit(result['verdict']['verdict'])}, proposed: .init({proposed}))")


def approval_line(sha: str, status: str) -> str:
    """The line the approval record must contain, on its own."""
    return f"APPROVED FOR PUBLICATION: {status}, result sha256 {sha}"


def render_approval(root: pathlib.Path, record: str, sha: str, status: str) -> str:
    assert re.fullmatch(re.escape(APPROVALS) + r"[\w.-]+\.md", record), f"approval records live in {APPROVALS}"
    assert approval_line(sha, status) in (root / record).read_text().splitlines(), "the record does not approve this result and status"
    return f"{APPROVAL}.init(record: {lit(record)}, resultSha256: {lit(sha)}, approvedStatus: {lit(status)})"


def check(src: str, root: pathlib.Path) -> None:
    """Raises unless both declarations are nil, or a committed result (with or without its approval) matches its files."""
    lines = src.splitlines()
    committed = [x for x in lines if re.search(r"\bstatic\s+let\s+committed\b", x)]
    approval = [x for x in lines if re.search(r"\bstatic\s+let\s+approval\b", x)]
    assert len(committed) == len(approval) == 1, "one declaration of each, each on one line"
    if committed == [COMMITTED + "nil"]:
        assert approval == [APPROVAL + "nil"], "an approval without a committed result"
        return
    m = re.match(re.escape(COMMITTED) + r'\.init\(resultFile: "([^"\\]+)"', committed[0])
    assert m, "the committed line is not the rendered one"
    assert committed[0] == render_committed(root, m.group(1)), "the committed line differs from the result file"
    if approval == [APPROVAL + "nil"]:
        return
    raw = (root / m.group(1)).read_bytes()
    r = re.match(re.escape(APPROVAL) + r'\.init\(record: "([^"\\]+)"', approval[0])
    assert r, "the approval line is not the rendered one"
    status = json.loads(raw)["proposedValidationNode"]["status"]
    assert approval[0] == render_approval(root, r.group(1), hashlib.sha256(raw).hexdigest(), status), "the approval is for something else"


def test_the_committed_declarations_match_their_files():
    check(SWIFT.read_text(), ROOT)


RECORD = APPROVALS + "lake-validation.md"


@pytest.fixture
def good(tmp_path):
    node = {"brainId": "lake-brain", "modelVersion": "lake-level-rules-v2", "validationVersion": "p", "status": "PARTIAL",
            "lastRunAt": "2027-01-20T06:00:00Z", "holdoutType": 'a "quoted" type', "sampleCount": 10, "lakeCount": 5, "notes": ["Scope: LB-04 only.", "n2"]}
    (tmp_path / "r.json").write_text(json.dumps({"verdict": {"verdict": "PASS"}, "proposedValidationNode": node}))
    sha = hashlib.sha256((tmp_path / "r.json").read_bytes()).hexdigest()
    (tmp_path / APPROVALS).mkdir(parents=True)
    (tmp_path / RECORD).write_text(f"# Approval\n\n{approval_line(sha, 'PARTIAL')}\n")
    return tmp_path, render_committed(tmp_path, "r.json") + "\n" + render_approval(tmp_path, RECORD, sha, "PARTIAL") + "\n", sha


def test_rendered_lines_pass_with_and_without_the_approval(good):
    root, src, _ = good
    check(src, root)
    check(src.splitlines()[0] + "\n" + APPROVAL + "nil\n", root)


@pytest.mark.parametrize("old,new", [
    ("Scope: LB-04 only.", "VALIDATED all"),
    ("sampleCount: 10", "sampleCount: 11"),
    ('validationVersion: "p"', 'validationVersion: "p" + "zz"'),
    ('verdict: "PASS"', '/* verdict: "PASS" */ verdict: "FAIL"'),
    ('modelVersion: "lake-level-rules-v2"', "modelVersion: LakeBrainSpec.modelVersion"),
    ('approvedStatus: "PARTIAL"', 'approvedStatus: "VALIDATED"'),
    ("lake-validation.md", "other.md"),
])
def test_any_hand_edit_is_refused(good, old, new):
    root, src, _ = good
    assert old in src
    with pytest.raises((AssertionError, FileNotFoundError)):
        check(src.replace(old, new), root)


def test_an_approval_of_another_result_is_refused(good):
    root, src, sha = good
    committed, approval = src.splitlines()
    with pytest.raises(AssertionError):
        check(committed + "\n" + approval.replace(sha, "0" * 64) + "\n", root)
    with pytest.raises(AssertionError):
        check(COMMITTED + "nil\n" + approval + "\n", root)


def test_a_changed_or_missing_file_is_refused(good):
    root, src, sha = good
    (root / RECORD).write_text(f"REJECTED {sha}\n")
    with pytest.raises(AssertionError):
        check(src, root)
    (root / "r.json").write_text((root / "r.json").read_text() + "\n")
    with pytest.raises(AssertionError):
        check(src, root)
    (root / "r.json").unlink()
    with pytest.raises(FileNotFoundError):
        check(src, root)


if __name__ == "__main__":
    _result, _record = sys.argv[1:3]
    _raw = (ROOT / _result).read_bytes()
    print(render_committed(ROOT, _result))
    print(render_approval(ROOT, _record, hashlib.sha256(_raw).hexdigest(), json.loads(_raw)["proposedValidationNode"]["status"]))
