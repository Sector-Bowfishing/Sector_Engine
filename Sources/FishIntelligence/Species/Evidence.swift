//
//  Evidence.swift
//  Sector — Fish Intelligence, Phase 4
//
//  What a biological claim rests on, carried with the claim.
//
//  The plan is explicit that a supported relationship ("spawning activity rises
//  in this window") is NOT a calibrated weight ("temperature is therefore 27%").
//  This file is the first half only. Nothing here scores anything, and there are
//  no weights in the module at all.
//
//  Two design decisions matter more than the rest:
//
//  CONFLICT IS A STATE, NOT A PROBLEM. Common carp diel behaviour genuinely
//  conflicts across the literature depending on habitat, season and system. A
//  model that picks a winner has thrown away the most useful thing it knows.
//  `RelationshipDirection.conflicting` is a first-class value and a relationship
//  can carry evidence that disagrees with itself.
//
//  TRANSFERABILITY IS SEPARATE FROM STRENGTH. A large, well-designed Wisconsin
//  study of bigmouth buffalo is strong evidence about Wisconsin. Whether it says
//  anything about a Tennessee River reservoir is a different question with a
//  different answer, and collapsing the two is how a Wisconsin result ends up
//  driving an Alabama recommendation.
//

import Foundation

/// Which way a relationship runs. `conflicting` and `unknown` are outcomes, not
/// gaps to be filled in later with a guess.
enum RelationshipDirection: String, Codable, Equatable, CaseIterable {
    /// More of the driver, more of the response.
    case positive
    /// More of the driver, less of the response.
    case negative
    /// Direction depends on something else — stated in `conditions`.
    case conditional
    /// Studies disagree, and the disagreement is preserved.
    case conflicting
    /// Nobody has established it. Not "probably positive".
    case unknown

    var label: String {
        switch self {
        case .positive:    return "positive"
        case .negative:    return "negative"
        case .conditional: return "conditional"
        case .conflicting: return "conflicting"
        case .unknown:     return "unknown"
        }
    }

    /// Whether a later scoring phase may use this at all. Conflicting and
    /// unknown relationships are documentation until something resolves them.
    var isDirectional: Bool { self == .positive || self == .negative }
}

/// How much the study itself supports its claim — about its own system.
enum EvidenceStrength: String, Codable, Equatable, CaseIterable {
    /// Multiple independent studies, or one large well-designed one.
    case strong
    /// A single study, or several small ones agreeing.
    case moderate
    /// Small sample, indirect measure, or a secondary source.
    case weak
    /// Observation, angler report, regional guide text.
    case anecdotal

    var rank: Int {
        switch self {
        case .strong: return 4; case .moderate: return 3
        case .weak: return 2; case .anecdotal: return 1
        }
    }
}

/// How far a finding travels, RELATIVE TO THE FRAME IT WAS RATED IN.
///
/// Every entry shipped today was rated against `LakeEvidenceFrame.guntersville`
/// — a Tennessee River reservoir in northern Alabama — and the wording below
/// still describes that frame, because that is what the ratings mean. Asking
/// about another lake goes through `Evidence.effectiveTransferability(at:)`,
/// which caps the rating by frame distance and never raises it.
enum Transferability: String, Codable, Equatable, CaseIterable {
    /// Same system, or a reservoir on the rating frame's own river.
    case direct
    /// Similar system and latitude; southern reservoir or large southern river.
    case high
    /// Same species, different system type or a notably different climate.
    case moderate
    /// Different system type AND different climate — a northern natural lake,
    /// a floodplain river, an aquaculture pond.
    case low
    /// Not assessed.
    case unknown

    var rank: Int {
        switch self {
        case .direct: return 5; case .high: return 4; case .moderate: return 3
        case .low: return 2; case .unknown: return 1
        }
    }
}

/// The kind of water a study was done in. Kept separate from geography because
/// a Tennessee farm pond and a Tennessee River reservoir are different places.
enum SystemType: String, Codable, Equatable, CaseIterable {
    case tennesseeRiverReservoir
    /// An impoundment on the mainstem of a large river, outside the Tennessee
    /// system. Structurally the closest analogue to Guntersville that a study
    /// elsewhere can be; the climate and latitude still have to be judged
    /// separately, which is what `transferabilityNote` is for.
    case mainstemRiverineReservoir
    case southernReservoir
    case northernReservoir
    case largeRiver
    case floodplainRiverBackwater
    case naturalLake
    case pondOrAquaculture
    case laboratory
    case multiSystemReview
    case unknown
}

/// Whether a human has checked this entry against the source.
///
/// Every entry seeded in Phase 4 starts `needsVerification`. The point of the
/// field is that an unchecked claim must never be mistaken for a checked one —
/// and the Phase 4 handoff reports the count, so the research pass gets a
/// structured target list rather than prose.
enum VerificationStatus: String, Codable, Equatable {
    /// Checked against the source by a person.
    case verified
    /// Drawn from standard regional ichthyological references and recorded in
    /// good faith, but not page-checked. Treat as a lead, not a fact.
    case needsVerification
    /// Checked and found wrong or unsupported. Kept so it is not re-added.
    case refuted
}

/// One study, reference or observation.
struct Evidence: Codable, Equatable, Identifiable {
    var id: String { "\(citation)|\(studyGeography)" }

    /// Author, year, title, source. Written out rather than keyed, so an entry
    /// is checkable by a reader with no database.
    let citation: String
    /// Where the work was done. "Tennessee River, Alabama", "Wisconsin".
    let studyGeography: String
    let systemType: SystemType
    /// Publication or observation year. nil for a standing reference work.
    let studyYear: Int?
    let strength: EvidenceStrength
    /// Whether it travels to Guntersville, and why.
    let transferability: Transferability
    let transferabilityNote: String
    /// What the source actually says, in one sentence.
    let finding: String
    /// Sample size, method, duration — whatever is known.
    let method: String?
    let verification: VerificationStatus

    /// Usable only when the evidence is both reasonably strong and reasonably
    /// transferable. Deliberately strict: it is the gate a later phase would
    /// have to pass, and it should be hard.
    ///
    /// "IN RATING FRAME" IS LOAD-BEARING. `transferability` was assessed
    /// against one reference lake — a Tennessee River reservoir in northern
    /// Alabama — so this answers the question only for that frame. For any
    /// other lake use `supportsInference(at:)`, which caps the rating by how
    /// far that lake sits from the frame it was rated in. See
    /// `LakeEvidenceFrame`; the property was called
    /// `supportsGuntersvilleInference` until Phase 12 made the frame a value
    /// instead of a name.
    var supportsInferenceInRatingFrame: Bool {
        verification == .verified
            && strength.rank >= EvidenceStrength.moderate.rank
            && transferability.rank >= Transferability.moderate.rank
    }
}

/// One biological relationship: a driver, a response, a direction, and what
/// that rests on.
struct BiologicalRelationship: Codable, Equatable, Identifiable {
    var id: String { "\(speciesId)|\(driver)|\(lifeStage ?? "all")" }

    let speciesId: String
    /// The environmental variable, named to match the engine where one exists —
    /// "waterTempF", "vegetationDensity", "depthFt", "flowCfs", "dielPeriod".
    let driver: String
    /// What it affects. Habitat use, spawning activity, depth selection.
    let response: String
    let direction: RelationshipDirection
    /// Plain language, and specific. Never a rule.
    let statement: String
    /// What the direction depends on, when it is `conditional`.
    let conditions: [String]
    /// nil when it applies across life stages.
    let lifeStage: String?
    let evidence: [Evidence]
    /// Written when `direction == .conflicting`: what the disagreement IS. This
    /// is the most valuable field in the type and must not be left empty.
    let conflictNote: String?

    /// Strongest evidence that both stands up and travels here. Empty is the
    /// common case today and is the honest answer.
    var usableEvidence: [Evidence] {
        evidence.filter(\.supportsInferenceInRatingFrame)
            .sorted { $0.strength.rank > $1.strength.rank }
    }

    var unverifiedCount: Int {
        evidence.filter { $0.verification == .needsVerification }.count
    }

    /// Whether a later phase could act on this. False for everything today,
    /// because every entry still needs verification.
    var isActionable: Bool { direction.isDirectional && !usableEvidence.isEmpty }
}
