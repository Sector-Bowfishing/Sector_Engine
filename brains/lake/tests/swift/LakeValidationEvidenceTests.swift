//
//  LakeValidationEvidenceTests.swift
//  Lake Brain — /validation/lake-brain stays NOT_VALIDATED unless a committed result passed and the owner approved that exact result
//

import XCTest
@testable import SectorEngine
@testable import LakeBrain

final class LakeValidationEvidenceTests: XCTestCase {

    let now = BrainPlatform.parseTime("2027-02-01T12:00:00Z")!
    let sha = String(repeating: "a", count: 64)

    func proposal() -> LakeBrainRunner.ValidationSummary {
        .init(brainId: LakeBrainSpec.brainId, modelVersion: LakeBrainSpec.modelVersion, validationVersion: "test-protocol (prereg 0123456789ab)",
              status: "PARTIAL", lastRunAt: "2027-01-20T06:00:00Z", holdoutType: "synthetic", sampleCount: 1000, lakeCount: 50, notes: ["Scope: LB-04 only."])
    }
    func evidence(_ edit: (inout LakeValidationEvidence) -> Void = { _ in }) -> LakeValidationEvidence {
        var e = LakeValidationEvidence(resultFile: "result.json", resultSha256: sha, verdict: "PASS", proposed: proposal())
        edit(&e)
        return e
    }
    func approval(_ edit: (inout LakeValidationApproval) -> Void = { _ in }) -> LakeValidationApproval {
        var a = LakeValidationApproval(record: "approval.md", resultSha256: sha, approvedStatus: "PARTIAL")
        edit(&a)
        return a
    }
    func summary(_ e: LakeValidationEvidence?, _ a: LakeValidationApproval?) -> LakeBrainRunner.ValidationSummary {
        LakeBrainRunner.validationSummary(result: LakeBrainRunResult(), now: now, evidence: e, approval: a)
    }

    /// The owner decision itself: changing either value must be a deliberate edit of this test too.
    func testNothingIsCommittedOrApproved() {
        XCTAssertNil(LakeValidationGate.committed)
        XCTAssertNil(LakeValidationGate.approval)
    }

    func testTodaysRunPublishesTheUnchangedNotValidatedValue() {
        let s = LakeBrainRunner.validationSummary(result: LakeBrainRunResult(), now: now)
        XCTAssertEqual(s, .init(brainId: "lake-brain", modelVersion: LakeBrainSpec.modelVersion, validationVersion: "none", status: "NOT_VALIDATED",
                                lastRunAt: "2027-02-01T12:00:00Z", holdoutType: "none", sampleCount: 0, lakeCount: 0,
                                notes: ["No classification checks exist yet; readiness is capped at BETA.",
                                        "Method cross-check (not a validation): Lake Hartwell's computed seasonal band is compared with the CWMS-published percentile series in the pilot report."]))
    }

    func testAnApprovedPassIsPublishedWordForWord() {
        XCTAssertEqual(summary(evidence(), approval()), proposal())
    }

    func testEveryFailedCheckStaysNotValidated() {
        let cases: [(String, LakeValidationEvidence?, LakeValidationApproval?)] = [
            ("no result", nil, approval()),
            ("no approval", evidence(), nil),
            ("approval of another result", evidence(), approval { $0.resultSha256 = String(repeating: "b", count: 64) }),
            ("malformed hash on both sides", evidence { $0.resultSha256 = "abc" }, approval { $0.resultSha256 = "abc" }),
            ("empty hash on both sides", evidence { $0.resultSha256 = "" }, approval { $0.resultSha256 = "" }),
            ("uppercase hash on both sides", evidence { $0.resultSha256 = String(repeating: "A", count: 64) },
             approval { $0.resultSha256 = String(repeating: "A", count: 64) }),
            ("unnamed result", evidence { $0.resultFile = "" }, approval()),
            ("unnamed approval", evidence(), approval { $0.record = "" }),
            ("FAIL", evidence { $0.verdict = "FAIL" }, approval()),
            ("INCONCLUSIVE", evidence { $0.verdict = "INCONCLUSIVE" }, approval()),
            ("VALIDATED is never published", evidence { $0.proposed.status = "VALIDATED" }, approval { $0.approvedStatus = "VALIDATED" }),
            ("approved for another status", evidence(), approval { $0.approvedStatus = "VALIDATED" }),
            ("another Brain", evidence { $0.proposed.brainId = "wind" }, approval()),
            ("older rules", evidence { $0.proposed.modelVersion = "lake-level-rules-v1" }, approval()),
            ("no samples", evidence { $0.proposed.sampleCount = 0 }, approval()),
            ("no lakes", evidence { $0.proposed.lakeCount = 0 }, approval()),
            ("unreadable time", evidence { $0.proposed.lastRunAt = "yesterday" }, approval()),
            ("future time", evidence { $0.proposed.lastRunAt = "2027-03-01T00:00:00Z" }, approval()),
        ]
        for (name, e, a) in cases {
            let s = summary(e, a)
            XCTAssertEqual(s.status, "NOT_VALIDATED", name)
            XCTAssertEqual(s, summary(nil, nil), "\(name): the published value is today's value")
        }
    }
}
