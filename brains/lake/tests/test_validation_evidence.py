"""The Lake validation result named in LakeValidationEvidence.swift is the committed file the owner approved (hashes of the real bytes).

The Swift run compares the recorded hashes; only CI can read the repository files. With nothing committed (today) there is nothing to hash."""
import hashlib
import json
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[3]
SWIFT = ROOT / "brains" / "lake" / "runtime" / "LakeBrain" / "LakeValidationEvidence.swift"


def declaration(src: str, name: str) -> str:
    """The right-hand side of `static let <name>: … = …`, up to the next declaration."""
    m = re.search(rf"^    static let {name}: \w+\? = (.*?)(?=^    (?:static|enum|private|///)|^\}}|^$)", src, re.M | re.S)
    assert m, f"LakeValidationGate.{name} not found"
    return m.group(1).strip()


def field(block: str, name: str):
    m = re.search(rf'\b{name}:\s*(?:"((?:[^"\\]|\\.)*)"|(\d+))', block)
    assert m, f"{name} must be a literal"
    return m.group(1) if m.group(1) is not None else int(m.group(2))


def problems(src: str, root: pathlib.Path) -> list:
    committed, approval = declaration(src, "committed"), declaration(src, "approval")
    out = []
    if committed == "nil":
        return out if approval == "nil" else ["an approval without a committed result"]
    path = root / field(committed, "resultFile")
    if not path.is_file():
        return ["the result file is not committed"]
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != field(committed, "resultSha256"):
        return ["the result file does not match its recorded sha256"]
    result = json.loads(raw)
    node = result.get("proposedValidationNode") or {}
    if (result.get("verdict") or {}).get("verdict") != field(committed, "verdict"):
        out.append("verdict differs from the result file")
    for k in ("brainId", "modelVersion", "validationVersion", "status", "lastRunAt", "holdoutType", "sampleCount", "lakeCount"):
        if k in ("brainId", "modelVersion") and not re.search(rf'\b{k}:\s*"', committed):
            out.append(f"{k} must be a literal, so a later rules version cannot inherit this result")
        elif node.get(k) != field(committed, k):
            out.append(f"{k} differs from the result file")
    if approval != "nil":
        record = root / field(approval, "record")
        if not record.is_file() or field(approval, "resultSha256") not in record.read_text():
            out.append("the approval record is missing or does not name the result's sha256")
    return out


def test_the_committed_declarations_match_their_files():
    assert problems(SWIFT.read_text(), ROOT) == []


NODE = {"brainId": "lake-brain", "modelVersion": "lake-level-rules-v2", "validationVersion": "p", "status": "PARTIAL",
        "lastRunAt": "2027-01-20T06:00:00Z", "holdoutType": "h", "sampleCount": 10, "lakeCount": 5, "notes": ["n"]}


def swift(root, *, sha=None, model='"lake-level-rules-v2"', samples=10, approval=True, record_sha=None, committed=True):
    raw = json.dumps({"verdict": {"verdict": "PASS"}, "proposedValidationNode": NODE}).encode()
    (root / "r.json").write_bytes(raw)
    sha = sha or hashlib.sha256(raw).hexdigest()
    (root / "a.md").write_text(f"approved {record_sha or sha}")
    ev = (f'.init(\n        resultFile: "r.json", resultSha256: "{sha}", verdict: "PASS",\n        proposed: .init(brainId: "lake-brain", modelVersion: {model}, '
          f'validationVersion: "p",\n            status: "PARTIAL", lastRunAt: "2027-01-20T06:00:00Z", holdoutType: "h", sampleCount: {samples}, lakeCount: 5, notes: ["n"]))')
    ap = f'.init(record: "a.md", resultSha256: "{sha}", approvedStatus: "PARTIAL")'
    return (f"enum LakeValidationGate {{\n    static let committed: LakeValidationEvidence? = {ev if committed else 'nil'}\n"
            f"    static let approval: LakeValidationApproval? = {ap if approval else 'nil'}\n\n    enum Decision {{}}\n}}\n")


@pytest.mark.parametrize("kw,expected", [
    ({}, None),
    ({"approval": False}, None),
    ({"sha": "0" * 64}, "does not match its recorded sha256"),
    ({"samples": 11}, "sampleCount differs"),
    ({"model": "LakeBrainSpec.modelVersion"}, "modelVersion must be a literal"),
    ({"record_sha": "0" * 64}, "approval record"),
    ({"committed": False}, "without a committed result"),
])
def test_problems(tmp_path, kw, expected):
    got = problems(swift(tmp_path, **kw), tmp_path)
    assert got == [] if expected is None else (len(got) == 1 and expected in got[0]), got


def test_a_missing_result_file_is_a_problem(tmp_path):
    src = swift(tmp_path)
    (tmp_path / "r.json").unlink()
    assert problems(src, tmp_path) == ["the result file is not committed"]
