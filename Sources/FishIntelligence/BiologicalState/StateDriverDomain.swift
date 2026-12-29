//
//  StateDriverDomain.swift
//  Sector — Fish Intelligence, Phase 5.1 (architectural correction)
//
//  Which question each piece of biological knowledge answers.
//
//  The knowledge base says what is known about a fish. It does not say what
//  that knowledge is FOR, and conflating the two is how a substrate preference
//  ends up gating whether the engine can say it is April.
//
//  Three different questions get asked of the same species:
//
//    WHAT PHASE OF ITS YEAR IS THIS POPULATION IN?   — Phase 5, lake-wide.
//      Heat, the direction heat is moving, daylight, the calendar, discharge,
//      pool stage. All of it true of the whole reservoir at once.
//
//    WHERE ON THIS LAKE, INSIDE THAT PHASE?           — Phase 6, per-segment.
//      Substrate, vegetation, local turbidity, local oxygen, openness,
//      structure, depth. None of it known for most of Guntersville's ~6,286
//      segments, and that is fine: not knowing where reduces attraction and
//      confidence for that segment. It does not stop the engine knowing that
//      the buffalo are spawning.
//
//    WHEN DURING THE NIGHT?                           — later, and separate.
//      Diel activity. Bowfishing happens after dark, so this matters a great
//      deal; it just says nothing about the season.
//
//  This file is the classification, kept HERE rather than on
//  `BiologicalRelationship` on purpose. The biology belongs to the fish. The
//  decision about which facts are allowed to gate a state belongs to the state
//  engine, and it should be reviewable in one screen rather than scattered
//  through seven hundred lines of citations.
//
//  `testEveryRelationshipIsClassified` fails if the knowledge base grows a
//  relationship this table does not mention, so the classification cannot
//  silently fall behind.
//

import Foundation

/// What a biological relationship is evidence ABOUT.
enum DriverDomain: String, Codable, Equatable, CaseIterable {
    /// Answers "what phase of its year is this population in?". Lake-wide, and
    /// the only domain a Phase 5 state transition may rest on.
    case populationState
    /// Answers "where on this lake, within that phase?". Per-segment. Phase 6
    /// attraction, where its absence costs confidence rather than blocking.
    case habitatSelection
    /// Answers "when during the night?". Neither season nor place.
    case dielActivity
    /// Answers neither — record reliability, taxonomy, population age
    /// structure. Real knowledge; not a driver of anything the engine emits.
    case contextOnly

    var label: String {
        switch self {
        case .populationState:  return "population state"
        case .habitatSelection: return "habitat selection"
        case .dielActivity:     return "diel activity"
        case .contextOnly:      return "context"
        }
    }

    /// Only one domain may gate a biological state. Everything else needs a
    /// written justification on the transition naming the primary evidence.
    var mayGateAState: Bool { self == .populationState }
}

enum StateDriverDomain {

    /// Every relationship in the knowledge base, and which question it answers.
    ///
    /// Read this as the amendment's ledger. Five entries moved out of the state
    /// models to get here, and one of them is worth pausing on:
    /// `grass_carp|lifeStage|all` is Bain et al. 1990, the single most directly
    /// applicable study in the whole base — Guntersville itself, verified,
    /// strong, `.direct`. It is classified `.habitatSelection`, because what it
    /// establishes is where immature and mature fish go, not when the year
    /// turns. Having excellent evidence about a species is not having evidence
    /// about its season, and the strength of a study does not entitle it to
    /// answer a question it did not ask.
    static let byRelationshipId: [String: DriverDomain] = [

        // Smallmouth buffalo
        "smallmouth_buffalo|waterTempF|adult":   .populationState,
        "smallmouth_buffalo|waterTempF|all":     .populationState,
        "smallmouth_buffalo|feedingMode|all":    .habitatSelection,
        "smallmouth_buffalo|spawningHabitat|adult": .habitatSelection,
        "smallmouth_buffalo|flowCfs|all":        .habitatSelection,
        "smallmouth_buffalo|habitatType|all":    .habitatSelection,
        "smallmouth_buffalo|dielPeriod|all":     .dielActivity,

        // Grass carp
        "grass_carp|waterTempF|all":             .populationState,
        "grass_carp|tributaryFlowCfs|all":       .populationState,
        "grass_carp|flowCfs|mature":             .populationState,
        "grass_carp|vegetationDensity|all":      .habitatSelection,
        "grass_carp|lifeStage|all":              .habitatSelection,

        // Common carp
        "common_carp|waterTempF|adult":          .populationState,
        "common_carp|waterTempF|all":            .populationState,
        "common_carp|turbidityFNU|all":          .habitatSelection,
        "common_carp|habitatType|all":           .habitatSelection,
        "common_carp|dielPeriod|all":            .dielActivity,

        // Spotted gar
        "spotted_gar|waterTempTrend|all":        .populationState,
        "spotted_gar|waterTempF|all":            .populationState,
        "spotted_gar|waterTempF|adult":          .populationState,
        "spotted_gar|vegetationDensity|all":     .habitatSelection,
        "spotted_gar|dissolvedOxygen|all":       .habitatSelection,
        "spotted_gar|dielPeriod|all":            .dielActivity,

        // Longnose gar
        "longnose_gar|waterTempF|adult":         .populationState,
        "longnose_gar|waterTempF|all":           .populationState,
        "longnose_gar|habitatOpenness|all":      .habitatSelection,
        "longnose_gar|dissolvedOxygen|all":      .habitatSelection,

        // Bigmouth buffalo (secondary)
        "bigmouth_buffalo|feedingMode|all":      .habitatSelection,
        "bigmouth_buffalo|flowCfs|all":          .habitatSelection,
        "bigmouth_buffalo|age|all":              .contextOnly,

        // Black buffalo (secondary)
        "black_buffalo|flowCfs|all":             .habitatSelection,
        "black_buffalo|identification|all":      .contextOnly,
    ]

    /// An unclassified relationship is not assumed to be safe. It is assumed to
    /// be the thing we have not thought about yet, which is the only default
    /// that fails in the right direction.
    static func domain(of relationshipId: String) -> DriverDomain? {
        byRelationshipId[relationshipId]
    }

    /// Relationship ids a transition may not rest on without a justification:
    /// unclassified, or classified as something other than population state.
    static func nonStateDrivers(among ids: [String]) -> [String] {
        ids.filter { domain(of: $0)?.mayGateAState != true }.sorted()
    }

    /// The Phase 6 vocabulary, named so the boundary is checkable.
    ///
    /// Not one of these appears in `StateDriver`, and
    /// `testStateDriversContainNoHabitatVariable` fails if one ever does.
    static let habitatSelectionVariables: Set<String> = [
        "substrate", "vegetationDensity", "turbidityFNU", "dissolvedOxygen",
        "habitatOpenness", "structure", "depthFt", "depthClass",
        "distanceToDeepWaterM", "littoralAreaM2", "shorelineComplexity",
    ]
}
