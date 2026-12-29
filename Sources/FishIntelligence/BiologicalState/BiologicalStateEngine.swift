//
//  BiologicalStateEngine.swift
//  Sector — Fish Intelligence, Phase 5 (structure only)
//
//  Names a species' biological state, or explains why it will not.
//
//  Phase 5 is structure. The engine walks the transition contracts, checks each
//  required relationship against the project's verification threshold, and
//  returns `.withheld` with a reason and a remedy when anything falls short. It
//  does not compute a state from an environmental reading — no thresholds are
//  encoded here, because encoding one means deciding how an ASSOCIATION becomes
//  an EVALUATION, and Wrenn's 59–62°F is recorded as where the run has been
//  observed, explicitly not as a switch. That decision deserves its own review.
//
//  THE GATE. A live resolution requires every driving relationship to be
//  verified, directional or evaluably conditional, backed by evidence that
//  transfers to this water, and classified as a POPULATION/STATE driver — and
//  requires the species to be established here. A hypothetical resolution
//  bypasses the evidence threshold on purpose, because the Phase 4–6 validation
//  gate has to exercise transition logic against constructed scenarios, and its
//  output is never shown to a user. It does NOT bypass the structural checks: a
//  model that cannot represent a species' year is broken in both modes.
//
//  WHAT THIS ENGINE DOES NOT READ. Anything per-segment. Biological state is a
//  lake-wide, population-level question — what phase of its year a species is
//  in — and `StateDriver` contains no habitat variable, so the absence of
//  substrate, vegetation, local turbidity, local oxygen, openness, structure or
//  depth for a stretch of shoreline cannot reach this code. Missing habitat
//  costs Phase 6 attraction and confidence. It does not make the season
//  unknowable.
//

import Foundation

enum BiologicalStateEngine {

    /// Resolve a species' state for a date in a water.
    ///
    /// `lakeEnvironment` is LAKE-SCALE: one value per driver for the whole
    /// reservoir, keyed by `StateDriver.rawValue`. Passing per-segment values
    /// would be a category error — a population's phase of year is not a
    /// property of 200 m of shoreline — and the driver vocabulary makes it
    /// impossible to express one.
    ///
    /// Returns `.withheld` whenever anything required is missing, unverified or
    /// conflicting. The reason names what is wrong and the remedy names what
    /// would fix it, so a blocker is distinguishable from a task.
    static func resolve(speciesId: String,
                        waterbodyId: String,
                        on date: Date,
                        lakeEnvironment: [String: SegmentValue] = [:],
                        mode: ResolutionMode = .live,
                        strictness: Strictness = .requireExclusion) -> StateResolution {

        // A state for a fish that does not live here is not a smaller claim than
        // a wrong state — it is the same claim with extra steps.
        if mode == .live {
            let presence = WaterbodySpeciesRegistry.presence(of: speciesId, in: waterbodyId)
            guard presence?.presence == .present else {
                return .withheld(.speciesNotPresent(speciesId: speciesId,
                                                    waterbodyId: waterbodyId))
            }
        }

        guard let model = SpeciesStateModels.model(speciesId) else {
            return .withheld(.noStateModel(speciesId: speciesId))
        }
        guard let knowledge = SpeciesKnowledgeBase.species(speciesId) else {
            return .withheld(.noStateModel(speciesId: speciesId))
        }

        // Structural checks run in BOTH modes. A contract that cannot describe
        // the animal is not a data problem a scenario can paper over.
        let unrepresentable = model.unrepresentableRecurrentStates
        if !unrepresentable.isEmpty {
            return .withheld(.unrepresentableRecurrence(states: unrepresentable))
        }
        let misclassified = nonStateDependencies(of: model)
        if !misclassified.isEmpty {
            return .withheld(.stateDependsOnNonStateDriver(relationshipIds: misclassified))
        }

        let audit = audit(model: model, knowledge: knowledge)

        // Evidence gating is PER TRANSITION. Phase 5.1 applied it per species,
        // which was right when nothing could be evaluated anyway; now that
        // individual transitions carry rules it throws away good evidence.
        // Common carp spawning rests on Swee & McCrimmon — verified, a stated
        // bound — while its autumn rests on a seasonal claim that could not be
        // verified. Refusing the species refuses the half that works.
        let blocked = mode == .live
            ? audit.conflicting.union(audit.unverified)
                  .union(audit.doesNotTransfer).union(audit.missing)
            : audit.missing
        if mode == .live {
            let anyEvaluable = model.transitions.contains { t in
                t.requiredRelationshipIds.allSatisfy { !blocked.contains($0) }
            }
            if !anyEvaluable {
                // Nothing at all can be computed. Report the most specific
                // reason, in the order that says the most: a conflict is not
                // fixable by verification, so it outranks one.
                if !audit.conflicting.isEmpty {
                    return .withheld(.conflictingEvidence(relationshipIds:
                        audit.conflicting.sorted()))
                }
                if !audit.unverified.isEmpty {
                    return .withheld(.unverifiedEvidence(relationshipIds:
                        audit.unverified.sorted()))
                }
                if !audit.doesNotTransfer.isEmpty {
                    return .withheld(.evidenceDoesNotTransfer(relationshipIds:
                        audit.doesNotTransfer.sorted()))
                }
            }
        }

        // An absent input is not a zero. Every driver checked here is a
        // population/state variable by construction of the enum.
        //
        // THE GATE IS PER TRANSITION, NOT PER SPECIES — the same correction
        // Phase 5.1 made to evidence gating, applied to inputs. It used to
        // demand every driver of every transition, so one unsupplied input
        // refused the whole species: grass carp has two live tributary gauges
        // for 48 systems, and `tributaryFlowTrend` being unavailable silenced
        // the six transitions that never asked for it.
        //
        // The cost of the old rule was worse than a refusal. `lakeEnvironment`
        // answered it by handing the engine a MEASURED ZERO for every driver
        // Sector could not supply, which is the fabrication this codebase
        // refuses everywhere else — and a zero is not neutral: `.falling`
        // reads it as flat and `.rising` reads it as not-rising, so invented
        // inputs were deciding real states.
        //
        // A transition missing an input is simply not evaluable, which
        // `TransitionEvaluator` already handles: the rule returns
        // `.unevaluable`, the state goes `.indeterminate`, and under
        // `.requireExclusion` an indeterminate state still blocks a confident
        // answer. Nothing is loosened. If NO transition has what it needs, the
        // species is still refused, and the reason still names the drivers.
        func isSupplied(_ d: StateDriver) -> Bool {
            guard let v = lakeEnvironment[d.rawValue] else { return false }
            return v.value != nil && v.origin.isAvailable
        }
        let evaluableOnInputs = model.transitions.contains { $0.drivers.allSatisfy(isSupplied) }
        if !evaluableOnInputs {
            let missing = Set(model.transitions.flatMap(\.drivers)).filter { !isSupplied($0) }
            return .withheld(.missingInput(drivers: missing.sorted { $0.rawValue < $1.rawValue }))
        }

        // Phase 5.2: evaluate. Every rule reads a verified source, no rule
        // invents a boundary, and where the source gives no boundary the
        // engine says so instead of splitting the difference.
        return decide(model: model, knowledge: knowledge, waterbodyId: waterbodyId,
                      on: date, lakeEnvironment: lakeEnvironment,
                      mode: mode, strictness: strictness, blocked: blocked)
    }

    /// What to do when a state is positively supported but other states cannot
    /// be ruled out because nobody has established their boundary.
    enum Strictness {
        /// Withhold. The default for a live answer: "it is spawn, probably,
        /// and it might be summer" is not an answer a user should be handed.
        case requireExclusion
        /// Resolve, and carry the states that could not be excluded in the
        /// provenance. For diagnostics and for the validation cases, where the
        /// point is to see what the evidence DOES reach.
        case reportAlternatives
    }

    private static func decide(model: SpeciesStateModel,
                               knowledge: SpeciesKnowledge,
                               waterbodyId: String,
                               on date: Date,
                               lakeEnvironment: [String: SegmentValue],
                               mode: ResolutionMode,
                               strictness: Strictness,
                               blocked: Set<String>) -> StateResolution {

        let assessments = model.states.map {
            TransitionEvaluator.assess($0, in: model, environment: lakeEnvironment,
                                       blockedRelationships: blocked)
        }
        let supported = assessments.filter { $0.occupancy == .supported }
        let marginal = assessments.filter { $0.occupancy == .marginal }
        let indeterminate = assessments.filter { $0.occupancy == .indeterminate }

        func provenance(_ transitionId: String?, _ trail: [String],
                        alternatives: [BiologicalState]) -> StateProvenance {
            let ids = model.transitions.first { $0.id == transitionId }?
                .requiredRelationshipIds ?? []
            let citations = knowledge.relationships
                .filter { ids.contains($0.id) }
                .flatMap(\.evidence)
                .filter { $0.verification == .verified }
                .map(\.citation)
            return StateProvenance(
                speciesId: model.speciesId, waterbodyId: waterbodyId, resolvedAt: date,
                transitionId: transitionId, drivingRelationshipIds: ids.sorted(),
                citations: citations, inputs: lakeEnvironment,
                evidenceVersion: model.evidenceVersion, mode: mode,
                unresolvedAlternatives: alternatives.sorted { $0.rawValue < $1.rawValue },
                ruleTrail: trail)
        }

        /// Two states are neighbours when a transition joins them either way.
        func neighbours(_ a: BiologicalState, _ b: BiologicalState) -> StateTransition? {
            model.transitions.first { ($0.from == a && $0.to == b)
                                   || ($0.from == b && $0.to == a) }
        }

        // More than one state positively holds. Adjacent means the population
        // is between them; non-adjacent means the rules contradict each other,
        // which is a contract bug and must not be smoothed over.
        if supported.count > 1 {
            for a in supported {
                for b in supported where a.state != b.state {
                    if let t = neighbours(a.state, b.state) {
                        return .transitioning(from: t.from, to: t.to,
                                              provenance(t.id, a.verdict.reasons + b.verdict.reasons,
                                                         alternatives: indeterminate.map(\.state)))
                    }
                }
            }
            return .withheld(.ambiguousState(states: supported.map(\.state)))
        }

        if let only = supported.first {
            // Supported, but a neighbour is on the edge of its own window: the
            // population is leaving one state for the next.
            if let edge = marginal.first(where: { neighbours(only.state, $0.state) != nil }),
               let t = neighbours(only.state, edge.state) {
                return .transitioning(from: t.from, to: t.to,
                                      provenance(t.id, edge.verdict.reasons,
                                                 alternatives: indeterminate.map(\.state)))
            }
            if !indeterminate.isEmpty && strictness == .requireExclusion {
                return .withheld(.boundaryNotEstablished(
                    candidates: ([only.state] + indeterminate.map(\.state))
                        .sorted { $0.rawValue < $1.rawValue },
                    detail: ["\(only.state.label) is supported, and these cannot be "
                           + "ruled out because no source places their boundary: "
                           + indeterminate.map(\.state.label).joined(separator: ", ")]))
            }
            return .resolved(only.state,
                             provenance(only.transitionId, ruleTrail(model, only),
                                        alternatives: indeterminate.map(\.state)))
        }

        // Nothing positively holds. Two states on the edge of the same boundary
        // is the honest in-between; one is the same answer with less support.
        if marginal.count >= 1 {
            for a in marginal {
                for b in marginal where a.state != b.state {
                    if let t = neighbours(a.state, b.state) {
                        return .transitioning(from: t.from, to: t.to,
                                              provenance(t.id, a.verdict.reasons + b.verdict.reasons,
                                                         alternatives: indeterminate.map(\.state)))
                    }
                }
            }
            // A lone marginal state names the transition it sits on — but only
            // if the state it would be coming FROM is still live. At 88°F the
            // buffalo spawn window is excluded outright, and reporting
            // "spawn → post-spawn" in August because post-spawn's trend rule
            // was merely flat would be a fabricated journey.
            let excluded = Set(assessments.filter { $0.occupancy == .excluded }.map(\.state))
            if let one = marginal.first,
               let t = model.transitions.first(where: { $0.id == one.transitionId }),
               !excluded.contains(t.from) {
                return .transitioning(from: t.from, to: t.to,
                                      provenance(t.id, one.verdict.reasons,
                                                 alternatives: indeterminate.map(\.state)))
            }
        }

        // Falling through with a state still on the edge of its window: that
        // state belongs in the candidate list too. Dropping it would report
        // "autumn or winter" on water sitting squarely inside the spawning
        // band that simply is not moving.
        let stillLive = marginal + indeterminate
        if !stillLive.isEmpty {
            return .withheld(.boundaryNotEstablished(
                candidates: stillLive.map(\.state).sorted { $0.rawValue < $1.rawValue },
                detail: stillLive.flatMap(\.verdict.reasons)))
        }

        // Every state excluded. The readings are outside everything the
        // evidence describes — which is a real answer about the evidence.
        return .withheld(.boundaryNotEstablished(
            candidates: [],
            detail: ["every state is excluded; the readings sit outside every window "
                   + "and trend this species' evidence describes"]))
    }

    private static func ruleTrail(_ model: SpeciesStateModel,
                                  _ a: TransitionEvaluator.StateAssessment) -> [String] {
        guard let t = model.transitions.first(where: { $0.id == a.transitionId })
        else { return [] }
        return t.rules.map { "\($0.driver.label) \($0.requirement.description) "
                           + "[\($0.kind.label)] — \($0.source)" }
    }

    /// Relationship ids a model's transitions rest on that answer a different
    /// question, and whose transition offers no justification for it.
    static func nonStateDependencies(of model: SpeciesStateModel) -> [String] {
        var out: Set<String> = []
        for t in model.transitions where t.habitatDependencyJustification == nil {
            out.formUnion(StateDriverDomain.nonStateDrivers(among: t.requiredRelationshipIds))
        }
        return out.sorted()
    }

    // MARK: Readiness

    /// What stands between one TRANSITION and a live evaluation.
    ///
    /// Per-transition rather than per-species, because per-species was hiding
    /// the interesting answer. Smallmouth buffalo's whole spawning cycle rests
    /// on Wrenn — verified, direct, this drainage — while its autumn turn rests
    /// on an unverified reference-work claim. "Not ready" describes both
    /// equally and usefully describes neither.
    struct TransitionReadiness: Identifiable {
        var id: String { transitionId }
        let transitionId: String
        let from: BiologicalState
        let to: BiologicalState
        let isReentry: Bool
        let unverified: [String]
        let conflicting: [String]
        let doesNotTransfer: [String]
        let missingRelationships: [String]
        /// Relationships that answer a habitat, diel or context question and
        /// carry no justification for gating a state. Zero after the Phase 5.1
        /// amendment, and a test keeps it there.
        let nonStateDependencies: [String]
        /// Which of the four boundary kinds this transition's rules rest on.
        let boundaryKinds: [BoundaryKind]
        /// Rules whose boundary nobody has established, with the reason.
        let unknownBoundaries: [String]

        /// The SECOND gate, and the one Phase 5.2 added. A transition can
        /// clear every evidence check and still be uncomputable, because a
        /// verified relationship is not the same thing as a boundary: Adams &
        /// Parsons verify that autumn buffalo differ from spring buffalo and
        /// say nothing about where autumn starts.
        var clearsBoundaryGate: Bool { unknownBoundaries.isEmpty && !boundaryKinds.isEmpty }

        var blockers: [String] {
            (unverified + conflicting + doesNotTransfer
             + missingRelationships + nonStateDependencies).sorted()
        }
        /// True when every relationship this transition names is verified,
        /// transferable, evaluable and a population/state driver.
        var clearsEvidenceGate: Bool { blockers.isEmpty }
        /// Both gates. Only these transitions can ever fire.
        var isComputable: Bool { clearsEvidenceGate && clearsBoundaryGate }
    }

    /// What stands between a species and a live state. The point of the phase:
    /// a structured, checkable list rather than a vague "not yet".
    struct Readiness: Identifiable {
        var id: String { speciesId }
        let speciesId: String
        let commonName: String
        let hasStateModel: Bool
        let isPresentInWater: Bool
        let stateCount: Int
        let transitionCount: Int
        /// Relationship ids a transition needs that are not verified.
        let unverified: [String]
        /// …that conflict, and therefore cannot be fixed by verification.
        let conflicting: [String]
        /// …that are verified but whose evidence does not transfer here.
        let doesNotTransfer: [String]
        /// …that a transition names but that no relationship provides.
        let missingRelationships: [String]
        /// …that answer a habitat, diel or context question instead.
        let nonStateDependencies: [String]
        /// Drivers with no data source on this lake at all.
        let driversWithoutData: [StateDriver]
        /// Per-transition detail — the useful granularity.
        let transitions: [TransitionReadiness]
        /// States declared re-enterable, and any that the contract cannot
        /// actually re-enter.
        let recurrentStates: [BiologicalState]
        let unrepresentableRecurrence: [BiologicalState]

        var clearedTransitions: [TransitionReadiness] {
            transitions.filter(\.clearsEvidenceGate)
        }
        var blockedTransitions: [TransitionReadiness] {
            transitions.filter { !$0.clearsEvidenceGate }
        }
        /// Transitions that clear BOTH gates — verified evidence AND an
        /// established boundary. These are the only ones that can ever fire.
        var computableTransitions: [TransitionReadiness] {
            transitions.filter(\.isComputable)
        }
        /// Cleared the evidence, blocked on a boundary nobody has published.
        /// The most actionable list in the report: each one is a specific
        /// research question, not a vague gap.
        var awaitingABoundary: [TransitionReadiness] {
            transitions.filter { $0.clearsEvidenceGate && !$0.clearsBoundaryGate }
        }

        /// Whether the model can honestly describe this species' year at all —
        /// separate from whether the evidence is in. A declared recurrent state
        /// with no way back into it fails here.
        var isStructurallySound: Bool {
            hasStateModel && unrepresentableRecurrence.isEmpty
                && nonStateDependencies.isEmpty && missingRelationships.isEmpty
        }

        /// At least one transition could be evaluated on verified state
        /// evidence alone, if an evaluator existed.
        var hasTransitionsClearingOnVerifiedEvidence: Bool {
            !clearedTransitions.isEmpty
        }

        /// Ready means the engine could name this species' state on ANY day of
        /// the year. Phase 5.2 made that a stricter bar than it was: clearing
        /// the evidence is not enough, because smallmouth buffalo clears all
        /// seven of its relationships and still cannot say what August is.
        var isReadyForLiveState: Bool {
            hasStateModel && isPresentInWater && isStructurallySound
                && blockedTransitions.isEmpty && driversWithoutData.isEmpty
                && awaitingABoundary.isEmpty
        }
        /// Whether the engine can say anything at all about this species'
        /// year — the question Phase 5.2 actually answers.
        var canResolveSomeOfItsYear: Bool { !computableTransitions.isEmpty }
    }

    /// Drivers nothing currently supplies for Guntersville.
    ///
    /// Water temperature is modelled lake-wide and counts as supplied; trend is
    /// derivable from the same model. Photoperiod and day-of-year are
    /// arithmetic. Pool elevation comes from NOAA NWPS (GVHA1) and its trend
    /// from the same series. Watershed rainfall comes from MRMS. Tributary flow
    /// has two live gauges for 48 systems — thin, and enough for a BASIN-SCALE
    /// rising/falling call, which is all a lake-wide state asks of it.
    ///
    /// Nothing here is blocked on an environmental source. Every blocker in
    /// this phase is a citation someone has to read, which is worth knowing
    /// because it means no amount of ingestion moves Phase 5 forward.
    /// Drivers no source can supply on a given lake. Per-lake, because the
    /// answer is a fact about a lake's instrumentation and not about the model.
    ///
    /// Empty for the reference lake, and — importantly — empty for an unknown
    /// lake too, because "we have not assessed this water's gauges" is not the
    /// same claim as "this water has no gauges". The capability manifest is
    /// where a lake's missing sources are recorded; this set is only for
    /// drivers that are known to be unobtainable.
    static func driversWithoutData(at waterbodyId: String) -> Set<StateDriver> {
        switch waterbodyId {
        default: return []
        }
    }

    /// Defaults to the REFERENCE lake, which is what a diagnostics screen with
    /// no lake in hand should report on. Not a literal, and not an assumption
    /// that every lake is Guntersville.
    static func readiness(speciesId: String,
                          waterbodyId: String) -> Readiness {
        let knowledge = SpeciesKnowledgeBase.species(speciesId)
        let model = SpeciesStateModels.model(speciesId)
        let presence = WaterbodySpeciesRegistry.presence(of: speciesId, in: waterbodyId)
        let a = model.flatMap { m in knowledge.map { audit(model: m, knowledge: $0) } }

        let perTransition: [TransitionReadiness] = (model?.transitions ?? []).map { t in
            var unverified: [String] = [], conflicting: [String] = []
            var doesNotTransfer: [String] = [], missing: [String] = []
            for id in t.requiredRelationshipIds.sorted() {
                if a?.conflicting.contains(id) == true { conflicting.append(id) }
                if a?.unverified.contains(id) == true { unverified.append(id) }
                if a?.doesNotTransfer.contains(id) == true { doesNotTransfer.append(id) }
                if a?.missing.contains(id) == true { missing.append(id) }
            }
            let nonState = t.habitatDependencyJustification == nil
                ? StateDriverDomain.nonStateDrivers(among: t.requiredRelationshipIds)
                : []
            return TransitionReadiness(
                transitionId: t.id, from: t.from, to: t.to, isReentry: t.isReentry,
                unverified: unverified, conflicting: conflicting,
                doesNotTransfer: doesNotTransfer, missingRelationships: missing,
                nonStateDependencies: nonState,
                boundaryKinds: Array(Set(t.rules.map(\.kind)))
                    .sorted { $0.rawValue < $1.rawValue },
                unknownBoundaries: t.rules.compactMap {
                    if case .unknown(let why) = $0.requirement {
                        return "\($0.driver.label): \(why)"
                    }
                    return nil
                })
        }

        return Readiness(
            speciesId: speciesId,
            commonName: knowledge?.commonName ?? speciesId,
            hasStateModel: model != nil,
            isPresentInWater: presence?.presence == .present,
            stateCount: model?.states.count ?? 0,
            transitionCount: model?.transitions.count ?? 0,
            unverified: (a?.unverified ?? []).sorted(),
            conflicting: (a?.conflicting ?? []).sorted(),
            doesNotTransfer: (a?.doesNotTransfer ?? []).sorted(),
            missingRelationships: (a?.missing ?? []).sorted(),
            nonStateDependencies: model.map(nonStateDependencies(of:)) ?? [],
            driversWithoutData: (model?.transitions.flatMap(\.drivers))
                .map { Set($0).intersection(driversWithoutData(at: waterbodyId)) }
                .map { $0.sorted { $0.rawValue < $1.rawValue } } ?? [],
            transitions: perTransition,
            recurrentStates: (model?.recurrentStates ?? []).map(\.state),
            unrepresentableRecurrence: model?.unrepresentableRecurrentStates ?? [])
    }

    static func readinessReport(
        waterbodyId: String) -> [Readiness] {
        SpeciesKnowledgeBase.all.map { readiness(speciesId: $0.speciesId,
                                                 waterbodyId: waterbodyId) }
    }

    // MARK: Audit

    private struct Audit {
        var unverified: Set<String> = []
        var conflicting: Set<String> = []
        var doesNotTransfer: Set<String> = []
        var missing: Set<String> = []
    }

    /// Check every relationship the model's transitions depend on.
    private static func audit(model: SpeciesStateModel,
                              knowledge: SpeciesKnowledge) -> Audit {
        var out = Audit()
        var byId: [String: BiologicalRelationship] = [:]
        // Not `uniqueKeysWithValues`: a duplicate id is a data error that
        // should surface as a failing structural test, not as a crash inside
        // the engine on a user's phone.
        for r in knowledge.relationships { byId[r.id] = r }

        for id in model.requiredRelationshipIds {
            guard let rel = byId[id] else {
                // A transition naming a relationship that does not exist is a
                // structural error, and it must surface as one rather than as a
                // silently skipped check.
                out.missing.insert(id)
                continue
            }
            if rel.direction == .conflicting {
                out.conflicting.insert(id)
                continue
            }
            if rel.direction == .unknown {
                out.unverified.insert(id)
                continue
            }
            let verified = rel.evidence.filter { $0.verification == .verified }
            if verified.isEmpty {
                out.unverified.insert(id)
            } else if !verified.contains(where: \.supportsInferenceInRatingFrame) {
                out.doesNotTransfer.insert(id)
            }
        }
        return out
    }
}
