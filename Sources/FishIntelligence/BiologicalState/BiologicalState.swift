//
//  BiologicalState.swift
//  Sector — Fish Intelligence, Phase 5 (structure only)
//
//  Where a species is in its year, and what it would take to say so.
//
//  This phase builds the contracts and the refusal, not the answer. The engine
//  can describe every state a species passes through and every transition
//  between them, and it will still decline to name a state for a real date
//  unless the relationships driving that transition are verified. Declining is
//  the feature: a state engine that always answers is one that guesses when it
//  does not know, and everything downstream — Phase 6's attraction model — keys
//  off the state.
//
//  Nothing here scores. There are no weights, no ranking and no attraction. A
//  state is a label with provenance attached.
//
//  AMENDMENT (Phase 5.1). Biological state is a LAKE-WIDE, POPULATION-LEVEL
//  question — what phase of its year a species is in. It is not a per-segment
//  question, and it must never be blocked by the absence of per-segment habitat
//  information. That separation is now structural rather than editorial:
//
//    * `StateDriver` contains only population/state variables. Substrate,
//      vegetation, local turbidity, local dissolved oxygen, habitat openness,
//      structure and depth are not in this enum and cannot get into it without
//      failing `testStateDriversContainNoHabitatVariable`.
//    * A `StateTransition` may only rest on relationships classified
//      `.populationState` (see `StateDriverDomain`). Resting on a habitat,
//      diel or context relationship requires an explicit written justification
//      naming the primary evidence, and the engine refuses without one.
//    * Missing habitat therefore reduces Phase 6 attraction and confidence. It
//      does not reach Phase 5 at all.
//

import Foundation

/// A point in a species' year.
///
/// The plan lists a superset; each species declares the subset that applies to
/// it, because the states are not universal. A species with no distinct
/// pre-spawn staging should not have a `preSpawn` state to sit in.
enum BiologicalState: String, Codable, Equatable, CaseIterable {
    case winter
    case lateWinterTransition
    /// A spring upstream movement into tributary and riverine arms, driven by
    /// discharge and temperature rather than by reproduction.
    ///
    /// Its own state because reproductive success is NOT required for it:
    /// Hessler et al. tracked sterile triploid grass carp making the same
    /// migrations as fertile diploids. Calling that "pre-spawn" would attach a
    /// reproductive claim the evidence explicitly declines to make, and would
    /// also hide the finding that matters here — a portion of the population
    /// leaves the main lake for the arms in April and May.
    case springTributaryMigration
    case preSpawn
    case spawn
    case postSpawn
    case earlySummer
    case summerFeeding
    case lateSummer
    case fallTransition
    /// Not a state. The honest return when a state cannot be named.
    case indeterminate

    var label: String {
        switch self {
        case .winter:                   return "Winter"
        case .lateWinterTransition:     return "Late winter transition"
        case .springTributaryMigration: return "Spring tributary migration"
        case .preSpawn:                 return "Pre-spawn"
        case .spawn:                    return "Spawn"
        case .postSpawn:                return "Post-spawn"
        case .earlySummer:              return "Early summer"
        case .summerFeeding:            return "Summer feeding"
        case .lateSummer:               return "Late summer"
        case .fallTransition:           return "Fall transition"
        case .indeterminate:            return "Indeterminate"
        }
    }

    var isDeterminate: Bool { self != .indeterminate }
}

/// What can drive a transition.
///
/// EVERY CASE HERE IS A POPULATION/STATE VARIABLE, and that is the invariant
/// this enum exists to hold. These are the things that tell you what time of
/// year it is for a fish: heat, the direction heat is moving, daylight, the
/// calendar, and the hydrograph. They are all lake-scale or larger.
///
/// Segment habitat variables are deliberately absent. `substrate`,
/// `vegetationDensity`, `turbidityFNU`, `dissolvedOxygen`, `habitatOpenness`,
/// `structure` and `depthFt` answer "where on this lake", which is Phase 6's
/// question, not this one. `StateDriverDomain.habitatSelectionVariables` names
/// them so the boundary is checkable rather than remembered.
enum StateDriver: String, Codable, Equatable, CaseIterable {
    case waterTempF
    /// Direction and rate of change, not the value. The plan is explicit that
    /// some species change physiologically at the same temperature depending on
    /// whether it is spring or autumn, which a bare temperature cannot express.
    case waterTempTrend
    case photoperiodHours
    /// Whether daylight is lengthening or shortening. Arithmetic, not a
    /// measurement — and load-bearing: Snedden names INCREASING photoperiod
    /// alongside temperature as what initiates spotted gar spawning, and
    /// Hawthorne reports longnose gar spawning in December in Florida spring
    /// water that barely changes temperature at all.
    case photoperiodTrend
    case dayOfYear
    case tributaryFlowCfs
    /// Whether tributary discharge is rising, and how fast. Hessler et al.
    /// describe grass carp migration under "high AND increasing" discharge —
    /// two different facts, and a level alone cannot carry the second.
    case tributaryFlowTrend
    /// Reservoir pool elevation. The reservoir analogue of river stage, which
    /// is what Snedden's spring movement finding keys on.
    case reservoirElevationFt
    case reservoirElevationTrend
    /// Named to match the MRMS variable the lake snapshot already carries.
    case rainWatershed72hIn
    /// Species-specific physiology that is not an environmental reading.
    case physiology

    var label: String {
        switch self {
        case .waterTempF:              return "water temperature"
        case .waterTempTrend:          return "temperature trend"
        case .photoperiodHours:        return "photoperiod"
        case .photoperiodTrend:        return "photoperiod trend"
        case .dayOfYear:               return "day of year"
        case .tributaryFlowCfs:        return "tributary flow"
        case .tributaryFlowTrend:      return "tributary flow trend"
        case .reservoirElevationFt:    return "pool elevation"
        case .reservoirElevationTrend: return "pool elevation trend"
        case .rainWatershed72hIn:      return "recent watershed rainfall"
        case .physiology:              return "physiology"
        }
    }

    /// True by construction for every case, and asserted by test. The property
    /// exists so the claim is written down where the enum is, not only in a
    /// test file someone might delete.
    var domain: DriverDomain { .populationState }
}

/// One move between states, and what has to be true to make it.
///
/// A transition names the `BiologicalRelationship`s it rests on. That link is
/// what lets the engine refuse: if a required relationship is unverified,
/// conflicting, or its evidence does not transfer here, the transition cannot
/// fire and the state stays indeterminate.
struct StateTransition: Equatable, Identifiable {
    var id: String { "\(speciesId)|\(from.rawValue)->\(to.rawValue)" }

    let speciesId: String
    let from: BiologicalState
    let to: BiologicalState
    let drivers: [StateDriver]
    /// `BiologicalRelationship.id` values. Every one must clear the project's
    /// verification threshold before this transition may be evaluated live,
    /// AND every one must be classified `.populationState` unless
    /// `habitatDependencyJustification` says why not.
    let requiredRelationshipIds: [String]
    /// What has to be true of the environment, and which KIND of claim each
    /// condition rests on. Empty is not allowed at runtime: a transition with
    /// no rules can never be evaluated, and the evaluator says so rather than
    /// quietly treating it as satisfied.
    let rules: [TransitionRule]
    /// What the transition means, in words. Not a formula — Phase 5 is structure.
    let description: String
    /// Why this is hard, where it is hard. Carried so a later phase does not
    /// rediscover the difficulty.
    let caveat: String?
    /// A backwards move: re-entering a state the species has already left this
    /// season. Only legal into a state the model declares recurrent.
    let isReentry: Bool
    /// Required when a transition rests on a relationship that is NOT a
    /// population/state driver. The bar is primary evidence that the variable
    /// is necessary to infer the STATE — not that it matters to the fish, which
    /// is a Phase 6 question about where the fish sits inside the state.
    ///
    /// nil is the normal and expected value.
    let habitatDependencyJustification: String?

    init(speciesId: String, from: BiologicalState, to: BiologicalState,
         drivers: [StateDriver], requiredRelationshipIds: [String],
         rules: [TransitionRule] = [],
         description: String, caveat: String?,
         isReentry: Bool = false,
         habitatDependencyJustification: String? = nil) {
        self.speciesId = speciesId
        self.from = from
        self.to = to
        self.drivers = drivers
        self.requiredRelationshipIds = requiredRelationshipIds
        self.rules = rules
        self.description = description
        self.caveat = caveat
        self.isReentry = isReentry
        self.habitatDependencyJustification = habitatDependencyJustification
    }
}

/// A state a species may enter more than once in one season, and what is known
/// about how often.
///
/// Common carp are the reason this type exists. Their spawning is episodic —
/// several bouts across a spring rather than one event — and a one-way cycle
/// reports the first bout and then says post-spawn for the rest of the season.
/// On a product whose whole job is "is it worth going tonight", being wrong for
/// six weeks in the direction of "the spawn is over" is not a rounding error.
struct RecurrentState: Codable, Equatable {
    let state: BiologicalState
    /// What has to happen AGAIN for a re-entry. Never "time passes" — a state
    /// you fall back into on the calendar alone is not a biological state.
    let reentryDrivers: [StateDriver]
    /// Bouts per season where a source gives a count. nil is the honest value
    /// when nobody has counted them in this water, which is the case here.
    let observedBoutsPerSeason: ClosedRange<Int>?
    /// Required. What is actually known about the recurrence, including that
    /// nothing is.
    let note: String

    private enum CodingKeys: String, CodingKey {
        case state, reentryDrivers, boutsLower, boutsUpper, note
    }
    init(state: BiologicalState, reentryDrivers: [StateDriver],
         observedBoutsPerSeason: ClosedRange<Int>? = nil, note: String) {
        self.state = state
        self.reentryDrivers = reentryDrivers
        self.observedBoutsPerSeason = observedBoutsPerSeason
        self.note = note
    }
    init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        state = try c.decode(BiologicalState.self, forKey: .state)
        reentryDrivers = try c.decode([StateDriver].self, forKey: .reentryDrivers)
        note = try c.decode(String.self, forKey: .note)
        if let lo = try c.decodeIfPresent(Int.self, forKey: .boutsLower),
           let hi = try c.decodeIfPresent(Int.self, forKey: .boutsUpper) {
            observedBoutsPerSeason = lo...hi
        } else { observedBoutsPerSeason = nil }
    }
    func encode(to e: Encoder) throws {
        var c = e.container(keyedBy: CodingKeys.self)
        try c.encode(state, forKey: .state)
        try c.encode(reentryDrivers, forKey: .reentryDrivers)
        try c.encode(note, forKey: .note)
        try c.encodeIfPresent(observedBoutsPerSeason?.lowerBound, forKey: .boutsLower)
        try c.encodeIfPresent(observedBoutsPerSeason?.upperBound, forKey: .boutsUpper)
    }
}

/// Which states a species passes through, and how it moves between them.
struct SpeciesStateModel: Equatable, Identifiable {
    var id: String { speciesId }

    let speciesId: String
    /// This species' own states. Not every species uses every case.
    let states: [BiologicalState]
    let transitions: [StateTransition]
    /// States this species can enter more than once in a season. Empty for a
    /// straightforward one-way year, which is most of them.
    let recurrentStates: [RecurrentState]
    let evidenceVersion: String

    init(speciesId: String, states: [BiologicalState], transitions: [StateTransition],
         recurrentStates: [RecurrentState] = [], evidenceVersion: String) {
        self.speciesId = speciesId
        self.states = states
        self.transitions = transitions
        self.recurrentStates = recurrentStates
        self.evidenceVersion = evidenceVersion
    }

    func transitions(from state: BiologicalState) -> [StateTransition] {
        transitions.filter { $0.from == state }
    }

    /// Every relationship any transition depends on.
    var requiredRelationshipIds: Set<String> {
        Set(transitions.flatMap(\.requiredRelationshipIds))
    }

    var reentryTransitions: [StateTransition] { transitions.filter(\.isReentry) }

    func recurrence(for state: BiologicalState) -> RecurrentState? {
        recurrentStates.first { $0.state == state }
    }

    /// A declared recurrent state with no way back into it is a contract that
    /// describes a capability the model does not have. The engine treats this
    /// as a refusal, not a warning.
    var unrepresentableRecurrentStates: [BiologicalState] {
        recurrentStates
            .filter { r in !transitions.contains { $0.isReentry && $0.to == r.state } }
            .map(\.state)
    }
}

// MARK: - Resolution

/// Whether a state could be named, and if not, why not.
enum StateResolution: Equatable {
    case resolved(BiologicalState, StateProvenance)
    /// Between two states, on the edge of the window that separates them.
    ///
    /// Not a hedge. It is what the evidence says when an observation sits where
    /// the source's own sampling ran out, and it is strictly more honest than
    /// rounding to whichever side is nearer.
    case transitioning(from: BiologicalState, to: BiologicalState, StateProvenance)
    case withheld(WithheldReason)

    var state: BiologicalState {
        if case .resolved(let s, _) = self { return s }
        return .indeterminate
    }

    var provenance: StateProvenance? {
        switch self {
        case .resolved(_, let p):         return p
        case .transitioning(_, _, let p): return p
        case .withheld:                   return nil
        }
    }

    /// A settled, single-state answer. A transition window is deliberately NOT
    /// one — callers that need a single label have to decide what to do with
    /// the in-between, rather than being handed a guess.
    var isResolved: Bool { if case .resolved = self { return true }; return false }

    /// Whether the engine said anything at all about where in the year we are.
    var isDetermined: Bool { if case .withheld = self { return false }; return true }
}

/// Why no state was named. Each case names what would fix it.
enum WithheldReason: Equatable {
    /// Relationships exist but have not been verified against their sources.
    case unverifiedEvidence(relationshipIds: [String])
    /// The literature disagrees, and the plan forbids resolving that into a rule.
    case conflictingEvidence(relationshipIds: [String])
    /// Verified, but the evidence does not transfer to this water.
    case evidenceDoesNotTransfer(relationshipIds: [String])
    /// A state transition rests on a relationship that answers a different
    /// question — habitat selection, diel activity or background context —
    /// without primary evidence that it is needed to infer the state itself.
    /// A structural error in the model, not a data gap.
    case stateDependsOnNonStateDriver(relationshipIds: [String])
    /// The model declares a state the species can re-enter but provides no way
    /// back into it, so it cannot represent that species' year honestly.
    case unrepresentableRecurrence(states: [BiologicalState])
    /// An environmental input the transition needs is not available here.
    /// Only ever a population/state input — habitat never reaches this check.
    case missingInput(drivers: [StateDriver])
    /// No state model has been written for this species.
    case noStateModel(speciesId: String)
    /// The species is not established in this water.
    case speciesNotPresent(speciesId: String, waterbodyId: String)
    /// The evidence is fine and the boundary is not there. Several states
    /// could be the one, and nothing in the literature separates them — so the
    /// engine names the candidates instead of picking the middle.
    case boundaryNotEstablished(candidates: [BiologicalState], detail: [String])
    /// Two states that are not neighbours both hold. A contradiction in the
    /// rules, not a gap in them.
    case ambiguousState(states: [BiologicalState])
    /// EVERY evidence gate is clear and the model is structurally sound — and
    /// there is still no evaluator, because writing one means choosing how a
    /// threshold behaves, and the evidence for these species deliberately
    /// declines to supply thresholds. Wrenn's 59–62°F is recorded as where the
    /// run has been observed, explicitly not as a switch.
    ///
    /// This is the only refusal that is not a data problem, and it is the
    /// answer to "which species could resolve on verified state evidence alone".
    case noTransitionEvaluator(speciesId: String)

    var summary: String {
        switch self {
        case .unverifiedEvidence(let ids):
            return "Evidence not verified for: \(ids.joined(separator: ", "))"
        case .conflictingEvidence(let ids):
            return "Literature conflicts and must not be resolved into a rule: "
                 + ids.joined(separator: ", ")
        case .evidenceDoesNotTransfer(let ids):
            return "Evidence does not transfer to this water: "
                 + ids.joined(separator: ", ")
        case .stateDependsOnNonStateDriver(let ids):
            return "Biological state must not depend on habitat, diel or context "
                 + "variables: " + ids.joined(separator: ", ")
        case .unrepresentableRecurrence(let states):
            return "Re-entrant states declared with no re-entry transition: "
                 + states.map(\.label).joined(separator: ", ")
        case .missingInput(let d):
            return "No data for: " + d.map(\.label).joined(separator: ", ")
        case .noStateModel(let s):
            return "No state model for \(s)"
        case .speciesNotPresent(let s, let w):
            return "\(s) is not established in \(w)"
        case .boundaryNotEstablished(let states, _):
            return "No source places the boundary between: "
                 + states.map(\.label).joined(separator: ", ")
        case .ambiguousState(let states):
            return "Rules support two states that are not neighbours: "
                 + states.map(\.label).joined(separator: ", ")
        case .noTransitionEvaluator(let s):
            return "\(s) clears every evidence gate; no transition evaluator exists yet"
        }
    }

    /// What would have to happen. The difference between a blocker and a task.
    var remedy: String {
        switch self {
        case .unverifiedEvidence:      return "Verify the cited sources."
        case .conflictingEvidence:     return "Research what mediates the disagreement — "
                                            + "do not pick a side."
        case .evidenceDoesNotTransfer: return "Find evidence from a comparable system."
        case .stateDependsOnNonStateDriver:
            return "Move the dependency to Phase 6 attraction, or cite primary evidence "
                 + "that the variable is required to infer the state itself."
        case .unrepresentableRecurrence:
            return "Add a re-entry transition into each recurrent state, or stop "
                 + "declaring the state recurrent."
        case .missingInput:            return "Ingest the missing environmental source."
        case .noStateModel:            return "Write a state model for this species."
        case .speciesNotPresent:       return "Establish presence before modelling state."
        case .boundaryNotEstablished:
            return "Find a source that places this boundary in a comparable system. "
                 + "Do not interpolate one."
        case .ambiguousState:
            return "Two states' rules overlap — fix the contract, not the data."
        case .noTransitionEvaluator:
            return "Decide, under review, how an association becomes an evaluation — "
                 + "the evidence gives windows, not switches."
        }
    }

    /// Whether the blocker is about the biology rather than about the code.
    /// `noTransitionEvaluator` is the one case that is not.
    var isEvidenceBlocker: Bool {
        switch self {
        case .unverifiedEvidence, .conflictingEvidence, .evidenceDoesNotTransfer:
            return true
        default:
            return false
        }
    }
}

/// What a resolved state rests on. Carried so a stored state stays interpretable
/// after the models move on — the same requirement Phase 10's logging has.
struct StateProvenance: Equatable {
    let speciesId: String
    let waterbodyId: String
    let resolvedAt: Date
    let transitionId: String?
    /// The relationships that justified it, and the evidence behind each.
    let drivingRelationshipIds: [String]
    let citations: [String]
    /// The LAKE-SCALE environmental values actually used, with their own
    /// provenance. Never a per-segment value: a population's phase of year is
    /// not a property of 200 m of shoreline.
    let inputs: [String: SegmentValue]
    let evidenceVersion: String
    /// Live resolutions are held to the verification threshold; hypothetical
    /// ones are for scenario tests and are never shown to a user.
    let mode: ResolutionMode
    /// Which entry into a recurrent state this is. 1 for everything that
    /// happens once. Carried so a second spawning bout is distinguishable from
    /// the first in a stored recommendation.
    let occurrence: Int
    /// States that could NOT be ruled out because their boundary is unknown.
    /// Empty is the good case. Non-empty means the answer is "this one, and
    /// these others are not excluded" — which is a different claim, and the
    /// caller is entitled to know which it received.
    let unresolvedAlternatives: [BiologicalState]
    /// The rules that were read, in the source's own terms. A resolution you
    /// cannot audit is a number with a label on it.
    let ruleTrail: [String]

    /// The two states a transition window spans, when this provenance came
    /// from one.
    ///
    /// Looked up from the species contract rather than stored, so it cannot
    /// disagree with the transition it names. A caller that shows a state to a
    /// person has to be able to tell "the lake IS spawning" from "the lake is
    /// somewhere between spawning and post-spawn", and `transitionId` alone
    /// makes that a lookup every caller would have to write.
    var stateWindow: (from: BiologicalState, to: BiologicalState)? {
        guard let transitionId,
              let model = SpeciesStateModels.model(speciesId),
              let t = model.transitions.first(where: { $0.id == transitionId })
        else { return nil }
        return (t.from, t.to)
    }

    init(speciesId: String, waterbodyId: String, resolvedAt: Date,
         transitionId: String?, drivingRelationshipIds: [String],
         citations: [String], inputs: [String: SegmentValue],
         evidenceVersion: String, mode: ResolutionMode, occurrence: Int = 1,
         unresolvedAlternatives: [BiologicalState] = [],
         ruleTrail: [String] = []) {
        self.unresolvedAlternatives = unresolvedAlternatives
        self.ruleTrail = ruleTrail
        self.speciesId = speciesId
        self.waterbodyId = waterbodyId
        self.resolvedAt = resolvedAt
        self.transitionId = transitionId
        self.drivingRelationshipIds = drivingRelationshipIds
        self.citations = citations
        self.inputs = inputs
        self.evidenceVersion = evidenceVersion
        self.mode = mode
        self.occurrence = occurrence
    }
}

/// Whether a resolution is for real.
enum ResolutionMode: String, Codable, Equatable {
    /// A real date, for a real user. Held to the verification threshold.
    case live
    /// A constructed scenario, for the Phase 4–6 validation gate. May resolve on
    /// unverified evidence BECAUSE the point is to exercise the logic, and its
    /// output must never reach a user.
    case hypothetical
}
