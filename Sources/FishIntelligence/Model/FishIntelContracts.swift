//
//  FishIntelContracts.swift
//  Sector — Fish Intelligence, Phase 1
//
//  The shapes Phases 4–9 will fill. Declared now so today's decisions stay
//  compatible with them; deliberately EMPTY of logic.
//
//  Nothing here scores a fish. No weights, no thresholds, no biology. Phases 1–3
//  are gated for review before any of that exists, and a plausible-looking
//  placeholder rule is worse than none — it gets believed.
//

import Foundation

// MARK: - Attraction and huntability stay separate

/// How strongly a segment matches where a species should be, on biology and
/// habitat alone.
///
/// Reuses the Conditions vocabulary on purpose: `FactorBreakdown`-shaped rows
/// with a renormalised weight and a signed contribution, absent inputs surfaced
/// as dormant rather than scored zero, and hard/soft gates. One set of concepts
/// across both engines.
protocol AttractionResult {
    var speciesId: String { get }
    var segmentId: String { get }
    /// 0–100. Banded through the shared `Prime/Good/Fair/Poor` cut-points, and
    /// never presented as a probability that fish are present.
    var score: Int { get }
    var factors: [FishIntelFactor] { get }
    var dormantFactors: [FishIntelDormantFactor] { get }
    var gates: [FishIntelGate] { get }
    var modelVersion: String { get }
}

/// Given fish are here, how favourable conditions are for finding, seeing,
/// reaching and shooting them.
///
/// Expected to be the existing `evaluate()` run against a per-segment
/// `ConditionsInput` variant rather than a new scoring primitive — the clarity
/// factor, the wind factor and the seeability ceiling already exist and are pure.
protocol HuntabilityResult {
    var segmentId: String { get }
    var score: Int { get }
    var factors: [FishIntelFactor] { get }
    var limitingFactor: String? { get }
}

/// Kept separate from both, and never allowed to move either score.
protocol ConfidenceResult {
    var score: Int { get }
    /// Named, itemised deductions tied to specific missing inputs — the shape
    /// the Conditions confidence model already uses.
    var deductions: [(reason: String, points: Double)] { get }
    var limitations: [String] { get }
}

// MARK: - Shared row shapes

/// Mirrors the engine's `FactorBreakdown`. Same fields, same meanings, so a
/// breakdown sheet renders either engine's output.
struct FishIntelFactor: Equatable, Identifiable {
    var id: String { key }
    let key: String
    /// 0–100 sub-score.
    let score: Int
    /// Active weight after renormalising over the factors actually present.
    let weightPct: Int
    /// The value a tile shows, e.g. "3.7 ft".
    let label: String
    let why: String
    /// Signed points off the baseline. Lets a breakdown reconcile arithmetically.
    let contribution: Double
}

/// A factor not in play, surfaced rather than silently scored as average.
struct FishIntelDormantFactor: Equatable, Identifiable {
    var id: String { key }
    let key: String
    let label: String
    let reason: String
}

/// A veto or a cap. `softness` of 0 is a hard cap (a species is absent, the
/// water is closed); above 0 pulls the score most of the way down while keeping
/// enough of what it earned that several capped segments do not flatten into an
/// arbitrary order.
struct FishIntelGate: Equatable {
    let reason: String
    let cap: Int
    let softness: Double
}

// MARK: - Species and biological state

/// A species' rules, versioned against the evidence behind them.
///
/// Empty of content in Phase 1. Phase 4 fills it, and only with what research
/// supports — the plan is explicit that a supported relationship
/// ("spawning activity rises in this window") is not a calibrated weight
/// ("temperature is therefore 27%").
protocol SpeciesModel {
    var speciesId: String { get }
    var commonName: String { get }
    /// Which waters this model may be applied to.
    var waterbodyPresence: [String: SpeciesAvailability.Presence] { get }
    /// Life stage matters: Guntersville telemetry showed immature and mature
    /// grass carp behaving very differently, so one universal habitat rule set
    /// would be wrong for both.
    var lifeStages: [String] { get }
    var evidenceVersion: String { get }
    var knownUnknowns: [String] { get }
}

// `BiologicalState` was a placeholder protocol here in Phase 1. Phase 5 replaced
// it with a real enum plus `StateTransition`, `StateResolution` and
// `StateProvenance` in FishIntel/BiologicalState/ — which supersede it in every
// respect, and deliberately drop the `confidence: Int` the placeholder carried,
// because a number attached to a state is the beginning of scoring and Phase 5
// is structure only.

// MARK: - The product

/// What a user is eventually shown: a ranked stretch of shoreline, with the two
/// scores kept apart, confidence kept apart from both, and the limitation said
/// out loud.
protocol SectorRecommendation {
    var segmentId: String { get }
    var displayName: String { get }
    var attraction: AttractionResult { get }
    var huntability: HuntabilityResult { get }
    var confidence: ConfidenceResult { get }
    var why: [String] { get }
    /// e.g. "Water clarity is modelled, not measured." Never omitted when true.
    var limitations: [String] { get }
    /// Which model and which data produced this, so Phase 10's log can be read
    /// back meaningfully.
    var versions: LakeDatasetVersions { get }
    /// Whether Sector recommended this segment, and at what rank, at the time a
    /// user visited it. Mandatory for Phase 11: without it, machine learning
    /// trains on the places Sector already sent everyone and calls the feedback
    /// loop a signal.
    var rankWhenShown: Int? { get }
}
