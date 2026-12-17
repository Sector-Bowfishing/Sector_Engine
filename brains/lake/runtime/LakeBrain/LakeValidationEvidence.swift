//
//  LakeValidationEvidence.swift
//  Lake Brain — the committed validation result that /validation/lake-brain may publish
//
//  The operator-truth protocols (jobs/lake-brain/validation/operator_truth, pre-registration §8) say how a result would be published:
//  the result is committed as Lake runtime evidence, the owner approves THAT result, and the run reads both. This file is the reading side.
//
//  FAILS CLOSED: unless every check in `decide` holds, the run publishes NOT_VALIDATED, exactly as before this file existed.
//  `committed` and `approval` are both nil today, so nothing changes. Setting either is an owner decision, not a code cleanup:
//  PARTIAL lifts the 5.0 cap in lake-brain-score-v1. VALIDATED cannot be published from here at all (it needs prospective evidence).
//
//  CI reads the files: brains/lake/tests/test_validation_evidence.py renders both lines below from them and requires an exact match. The run
//  compares only the recorded hashes, because the image does not carry the files.
//

import Foundation

struct LakeValidationEvidence: Equatable, Sendable {
    /// The validation runner's result JSON, committed unchanged. Repository path and the sha256 of its bytes.
    var resultFile: String
    var resultSha256: String
    /// The runner's fleet verdict: PASS, FAIL or INCONCLUSIVE.
    var verdict: String
    /// The runner's `proposedValidationNode`, word for word.
    var proposed: LakeBrainRunner.ValidationSummary
}

/// The owner's approval of one result, bound to it by hash: a re-run or an edited result needs a new approval.
struct LakeValidationApproval: Equatable, Sendable {
    /// Repository path of the approval record (docs/cortex/approvals/…).
    var record: String
    var resultSha256: String
    /// The status the owner approved for publication.
    var approvedStatus: String
}

enum LakeValidationGate {
    /// No result has been committed or approved. Leave both nil until Michael approves a specific result; then paste the lines CI renders.
    static let committed: LakeValidationEvidence? = nil
    static let approval: LakeValidationApproval? = nil

    enum Decision: Equatable {
        case publish(LakeBrainRunner.ValidationSummary)
        /// Why the run stays NOT_VALIDATED.
        case notValidated(String)
    }

    static func decide(evidence: LakeValidationEvidence?, approval: LakeValidationApproval?, brainId: String, modelVersion: String,
                       now: Date) -> Decision {
        guard let evidence else { return .notValidated("no committed result") }
        guard let approval else { return .notValidated("the committed result is not approved") }
        guard isSha256(evidence.resultSha256), approval.resultSha256 == evidence.resultSha256 else {
            return .notValidated("the approval is for a different result")
        }
        guard !evidence.resultFile.isEmpty, !approval.record.isEmpty else { return .notValidated("the result or approval record is not named") }
        guard evidence.verdict == "PASS" else { return .notValidated("the verdict is \(evidence.verdict)") }
        let p = evidence.proposed
        guard p.status == "PARTIAL", approval.approvedStatus == p.status else { return .notValidated("only an approved PARTIAL can be published") }
        guard p.brainId == brainId else { return .notValidated("the result is for another Brain") }
        // A result describes the rules it tested. New rules need a new result.
        guard p.modelVersion == modelVersion else { return .notValidated("the result is for \(p.modelVersion), not \(modelVersion)") }
        guard p.sampleCount > 0, p.lakeCount > 0 else { return .notValidated("the result has no scored sample") }
        guard let ranAt = ISO8601DateFormatter().date(from: p.lastRunAt), ranAt <= now else {
            return .notValidated("the result's run time is unreadable or in the future")
        }
        return .publish(p)
    }

    private static func isSha256(_ s: String) -> Bool {
        s.utf8.count == 64 && s.utf8.allSatisfy { (48...57).contains($0) || (97...102).contains($0) }
    }
}
