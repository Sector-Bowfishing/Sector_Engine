//
//  AttractionModelRegistry.swift
//  Sector — Fish Intelligence, Phase 6
//
//  Which habitat model answers for which species in which state.
//
//  THIS FILE IS THE FIX FOR THE NARROWEST THING IN FISH INTELLIGENCE. The
//  engine used to open with:
//
//      guard speciesId == SmallmouthBuffaloSpawnModel.speciesId else { … }
//      guard resolved == SmallmouthBuffaloSpawnModel.validState else { … }
//
//  Two lines, and they were the whole reason a system with five species'
//  annual cycles mapped, seven species in its knowledge base and 36 state
//  transitions could answer exactly one question: smallmouth buffalo, spawning,
//  about three weeks a year.
//
//  The biology was never the bottleneck. `SpeciesStateModels` already has
//  seven evaluable transitions for grass carp against two for smallmouth
//  buffalo, and rates the grass carp vegetation association as the least
//  contested thing known about that species. What was missing was somewhere
//  for a second model to plug in.
//
//  ADDING A SPECIES IS NOW ADDING A MODEL. Not editing the engine, not
//  touching the state machine, not weakening a refusal. A species with no
//  model still gets `.noModelForSpecies`; a state with no model still gets
//  `.stateNotSupportedByModel`. Nothing here loosens a guard — it just stops
//  one model being hardcoded into the guard's identity.
//

import Foundation

/// What the engine needs from a habitat model, regardless of which one it is.
protocol AttractionModel {
    static var speciesId: String { get }
    static var validStates: Set<BiologicalState> { get }
    static var factors: [AttractionFactor] { get }
    static var requiredFactorIds: Set<String> { get }
    /// Where this model sends a bowfisher, in one sentence for the species
    /// menu. It says what the factors weigh, in the water's terms — never
    /// more than the model scores.
    static var whereToLook: String { get }
}

/// A resolved model, erased to a value the engine can hold.
struct ResolvedAttractionModel {
    let speciesId: String
    let state: BiologicalState
    let factors: [AttractionFactor]
    let requiredFactorIds: Set<String>
    var whereToLook: String = ""
    /// A species' year-round association, answering because no sharper row
    /// could — see `ResolvedAttractionModelSpec.isFallback`.
    var isFallback: Bool = false
}

enum AttractionModelRegistry {

    /// Every model Sector ships, as (species, states, factors, required).
    ///
    /// Declared as data rather than a switch so the coverage report and the
    /// tests can read it — "which species and states does Sector actually
    /// answer for" should be answerable without grepping the engine.
    /// ORDER IS PRIORITY. The first model whose species and state both answer
    /// wins, and nothing blends two. Ordered by how specific the answer is:
    /// a three-week spawning run is a sharper claim than a year-round habitat
    /// association, so it should not be out-voted by one.
    static let all: [ResolvedAttractionModelSpec] = [
        // Spawning runs first — narrow states, strong claims.
        .init(SmallmouthBuffaloSpawnModel.self,
              states: [SmallmouthBuffaloSpawnModel.validState]),
        .init(CommonCarpSpawnModel.self),
        // Then the seasonal-behaviour models.
        .init(GrassCarpMigrationModel.self),
        .init(GrassCarpVegetationModel.self),
        // Then the year-round habitat associations, which answer when nothing
        // sharper does.
        .init(SpottedGarBackwaterModel.self),
        .init(LongnoseGarOpenWaterModel.self),
        // EVERY SPECIES ANSWERS EVERY NIGHT (Michael, 2026-09-25: "i can
        // assure you i can go to guntersville and shoot a common and buffalo
        // tonight"). A FALLBACK is a species' year-round association: it
        // answers in any state, but only when none of that species' sharper
        // rows can — the spawning run still wins a night that is known to be
        // the spawn, and a night that MIGHT be the spawn gets the year-round
        // water rather than a spawning claim. Last, so the automatic choice —
        // which asks one row at a time — takes every sharper answer first and
        // reaches a fallback only on a night nothing sharper answers.
        .init(GrassCarpVegetationModel.self, states: everyState, fallback: true),
        .init(SmallmouthBuffaloYearRoundModel.self, fallback: true),
        .init(CommonCarpYearRoundModel.self, fallback: true),
    ]

    /// Every state a population can be in; `.indeterminate` is a verdict, not
    /// a state.
    static let everyState: Set<BiologicalState> =
        Set(BiologicalState.allCases).subtracting([.indeterminate])

    /// One model that covers EVERY one of these states, if there is one.
    ///
    /// The question this answers is narrow and load-bearing: the state engine
    /// often says "it is one of these and nothing in the literature separates
    /// them". That is only a problem for a habitat answer if the candidates
    /// would send a person to different water. When one model covers all of
    /// them, the inability to tell them apart does not reach the user, because
    /// the answer is the same either way.
    ///
    /// Returns nil for an empty set on purpose: `boundaryNotEstablished` with
    /// no candidates means every state was EXCLUDED, which is the opposite of
    /// "any of these", and treating it as vacuously covered would answer for a
    /// lake whose readings sit outside everything the evidence describes.
    ///
    /// A SHARPER ROW FIRST, THE FALLBACK SECOND. When the candidates straddle
    /// two sharper models — "pre-spawn or spawning", "the spring run or early
    /// summer" — no one of them may answer, and the species' year-round
    /// fallback does, because it is the one answer that does not turn on
    /// which season it is.
    ///
    /// - Parameter specs: the rows to search. The automatic species choice
    ///   passes one row at a time, so a row answers on its own states only.
    static func modelCoveringAll(speciesId: String, states: [BiologicalState],
                                 in specs: [ResolvedAttractionModelSpec] = all)
    -> ResolvedAttractionModel? {
        guard !states.isEmpty else { return nil }
        let rows = specs.filter { $0.speciesId == speciesId }
        guard let spec = rows.first(where: {
                  !$0.isFallback && states.allSatisfy($0.states.contains)
              }) ?? rows.first(where: {
                  $0.isFallback && states.allSatisfy($0.states.contains)
              }) else { return nil }
        // Any of them names the same factors; the first in a stable order
        // keeps the ranking reproducible.
        let state = states.min { $0.rawValue < $1.rawValue }!
        return ResolvedAttractionModel(speciesId: spec.speciesId, state: state,
                                       factors: spec.factors,
                                       requiredFactorIds: spec.requiredFactorIds,
                                       whereToLook: spec.whereToLook,
                                       isFallback: spec.isFallback)
    }

    static func hasModel(speciesId: String,
                         in specs: [ResolvedAttractionModelSpec] = all) -> Bool {
        specs.contains { $0.speciesId == speciesId }
    }

    static func model(speciesId: String, state: BiologicalState,
                      in specs: [ResolvedAttractionModelSpec] = all)
    -> ResolvedAttractionModel? {
        let rows = specs.filter { $0.speciesId == speciesId && $0.states.contains(state) }
        guard let spec = rows.first(where: { !$0.isFallback }) ?? rows.first
        else { return nil }
        return ResolvedAttractionModel(speciesId: spec.speciesId, state: state,
                                       factors: spec.factors,
                                       requiredFactorIds: spec.requiredFactorIds,
                                       whereToLook: spec.whereToLook,
                                       isFallback: spec.isFallback)
    }

    /// Every species Sector can model, and in which states. Used by the
    /// diagnostics sheet and by the onboarding readiness report, so "what does
    /// this app actually cover" is a question with an answer on screen.
    static var coverage: [(speciesId: String, states: [BiologicalState])] {
        all.map { ($0.speciesId, $0.states.sorted { $0.rawValue < $1.rawValue }) }
    }
}

struct ResolvedAttractionModelSpec {
    let speciesId: String
    let states: Set<BiologicalState>
    let factors: [AttractionFactor]
    let requiredFactorIds: Set<String>
    let whereToLook: String
    /// A species' year-round association: it may claim states a sharper row
    /// of the same species also claims, and answers only when none of them
    /// can. One per species at most.
    let isFallback: Bool

    /// Built from the model type itself, so a registry row cannot name one
    /// model's species and another's factors. The `states` override exists
    /// for `SmallmouthBuffaloSpawnModel`, which predates the protocol and
    /// declares a single `validState`, and for grass carp's vegetation model
    /// in its second, year-round row.
    init<M: AttractionModel>(_ model: M.Type, states: Set<BiologicalState>? = nil,
                             fallback: Bool = false) {
        self.speciesId = M.speciesId
        self.states = states ?? M.validStates
        self.factors = M.factors
        self.requiredFactorIds = M.requiredFactorIds
        self.whereToLook = M.whereToLook
        self.isFallback = fallback
    }
}
