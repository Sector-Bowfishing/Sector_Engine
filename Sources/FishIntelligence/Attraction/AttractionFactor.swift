//
//  AttractionFactor.swift
//  Sector — Fish Intelligence, Phase 6 (Fish Attraction, v1)
//
//  One habitat consideration, what it read, and what it could not.
//
//  ATTRACTION IS RELATIVE AND THE TYPES SAY SO. There is no probability
//  anywhere in this file. `relativeSignal` places a segment against other
//  segments on the same lake at the same moment; it is not a chance that a fish
//  is there, and nothing in Phase 6 is entitled to claim one. The bands are
//  Poor / Fair / Good / Prime and they are cut by percentile.
//
//  MISSING IS NOT UNFAVOURABLE, AND THIS IS THE WHOLE POINT OF THE FILE. A
//  factor that cannot be evaluated returns `.unknown` and contributes NOTHING —
//  not zero, not neutral, nothing. It is dropped from the weighted mean and it
//  costs confidence. A segment with no depth data does not score badly; it
//  scores on less, and says so.
//
//  Two gaps are distinguished, because they are different problems:
//
//    noDataSource          — the layer does not exist for this lake at all.
//                            Substrate and vegetation are both this. No amount
//                            of looking at this segment will help.
//
//    notResolvedByLayer    — the layer exists and cannot answer the question.
//                            Guntersville's only depth layer is a single 2.74 m
//                            contour, and the spawning band the evidence gives
//                            is 1.2–6.1 m. The contour falls INSIDE the band, so
//                            "deep" means "somewhere past 2.74 m", which might
//                            be 3 m of prime spawning flat or 15 m of channel.
//                            That is ignorance, and reporting it as unsuitable
//                            would be the single easiest way to get this wrong.
//

import Foundation

/// What a factor concluded for one segment.
enum FactorOutcome: Equatable {
    /// Evidence-backed positive, 0…1.
    case supports(Double)
    /// Evidence-backed negative, 0…1.
    case detracts(Double)
    /// Evaluated, and it makes no difference here.
    case neutral
    /// Could not be evaluated. Contributes nothing and costs confidence.
    case unknown(FactorGap)

    var isEvaluated: Bool { if case .unknown = self { return false }; return true }

    /// Signed strength in −1…1. Only meaningful when evaluated.
    var signal: Double? {
        switch self {
        case .supports(let v): return max(0, min(1, v))
        case .detracts(let v): return -max(0, min(1, v))
        case .neutral:         return 0
        case .unknown:         return nil
        }
    }
}

/// Why a factor could not be evaluated.
enum FactorGap: Equatable {
    /// No source exists for this lake. Substrate and vegetation.
    case noDataSource(String)
    /// A source exists and is too coarse to answer. The 2.74 m contour against
    /// a 1.2–6.1 m spawning band.
    case notResolvedByLayer(String)
    /// The question does not apply to this segment.
    case notApplicable(String)

    var summary: String {
        switch self {
        case .noDataSource(let s):      return "no data source — \(s)"
        case .notResolvedByLayer(let s): return "layer too coarse — \(s)"
        case .notApplicable(let s):     return "not applicable — \(s)"
        }
    }

    /// Whether ingesting something would fix it. A coarse layer can be
    /// improved; a missing one has to be created.
    var isFixableByIngestion: Bool {
        if case .notApplicable = self { return false }
        return true
    }
}

/// How much a factor counts.
///
/// NOT a calibrated coefficient, and there is no data on this lake from which
/// one could be calibrated. It is a structural judgement about how directly the
/// source ties the factor to RESERVOIR SPAWNING: the sentence in the USFWS
/// model that begins "In reservoirs, spawning occurs in embayments…" is primary,
/// and a riverine observation the authors extend to reservoirs is supporting.
///
/// The validation suite perturbs these and checks the ordering survives, which
/// is the only honest thing to do with a number nobody measured.
enum FactorWeight: String, Equatable {
    case primary
    case supporting

    var value: Double { self == .primary ? 1.0 : 0.5 }
}

/// One factor's verdict on one segment, with everything needed to explain it.
struct FactorContribution: Equatable, Identifiable {
    var id: String { factorId }
    let factorId: String
    let label: String
    let outcome: FactorOutcome
    let weight: FactorWeight
    /// What this rests on. A `BiologicalRelationship.id` for attraction; a
    /// source key for huntability, which has no biology behind it.
    let evidenceId: String
    /// The source's own words, near enough to check without leaving the app.
    let source: String
    /// Whether this factor read the thing itself or a stand-in.
    let measurement: FactorMeasurement
    /// What this segment actually read.
    let detail: String

    /// One line for the rule trail. A proxy says so here, every time.
    var explanation: String {
        let tail = measurement.caveat.map { " [\($0)]" } ?? ""
        switch outcome {
        case .supports(let v):
            return "\(label): supports (\(pct(v)), \(weight.rawValue)) — \(detail)\(tail)"
        case .detracts(let v):
            return "\(label): counts against (\(pct(v)), \(weight.rawValue)) — \(detail)\(tail)"
        case .neutral:
            return "\(label): no effect — \(detail)\(tail)"
        case .unknown(let gap):
            return "\(label): NOT COUNTED (\(gap.summary)) — \(detail)"
        }
    }

    private func pct(_ v: Double) -> String { "\(Int((v * 100).rounded()))%" }
}

/// Where a factor's number actually comes from.
///
/// Added in Phase 6.1 because "away from main-channel current" was reading a
/// distance to a dredged centerline and presenting it as current. A proxy is
/// legitimate — it is often all a lake has — but it has to say it is one, in
/// the explanation the user reads and not only in a comment.
enum FactorMeasurement: Equatable {
    /// An instrument or a survey read this.
    case measured(String)
    /// A model produced it from something that was measured.
    case modelled(String)
    /// A stand-in. Carries what it stands in FOR and why it is not that thing.
    case proxy(for: String, note: String)
    /// Nothing supplies it here.
    case absent(String)

    var isDirect: Bool {
        switch self { case .measured, .modelled: return true; default: return false }
    }

    /// Appended to every explanation line, so the caveat travels with the claim.
    var caveat: String? {
        switch self {
        case .proxy(let what, let note):
            return "PROXY for \(what) — \(note)"
        case .absent(let note):
            return note
        case .measured, .modelled:
            return nil
        }
    }

    var summary: String {
        switch self {
        case .measured(let s):  return "measured: \(s)"
        case .modelled(let s):  return "modelled: \(s)"
        case .proxy(let w, _):  return "proxy for \(w)"
        case .absent(let s):    return "absent: \(s)"
        }
    }
}

/// A habitat factor: what it reads, what it rests on, and how to evaluate it.
struct AttractionFactor {
    let id: String
    let label: String
    let weight: FactorWeight
    let relationshipId: String
    let source: String
    /// Whether this factor reads the thing itself or a stand-in for it.
    let measurement: FactorMeasurement
    /// The `ShorelineSegment` fields this factor reads. Declared rather than
    /// inferred so a test can assert what is NOT read — `littoralAreaM2` in
    /// particular, which would hand a capped island an advantage it has not
    /// earned.
    let inputs: [String]
    let evaluate: (ShorelineSegment, AttractionContext) -> (FactorOutcome, String)
}

/// Everything a factor may need that is not on the segment itself.
///
/// Lake-scale only. A factor that needed a second segment would be measuring
/// something this engine does not model.
struct AttractionContext {
    /// Tributary registry rows by id, for flow provenance.
    let tributaries: [String: Tributary]
    /// Per-segment environment where one has been built. Optional because
    /// Phase 6 v1 reads static habitat, and the environment is what Phase 7
    /// will need.
    let environment: SegmentEnvironment?

    init(tributaries: [String: Tributary] = [:],
         environment: SegmentEnvironment? = nil) {
        self.tributaries = tributaries
        self.environment = environment
    }
}
