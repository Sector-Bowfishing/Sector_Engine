//
//  AttractionEngine.swift
//  Sector — Fish Intelligence, Phase 6 (Fish Attraction, v1)
//
//  Ranks Guntersville's shoreline against itself, for one species, in one
//  biological state, and explains every place in the order.
//
//  IT CONSUMES THE BIOLOGICAL STATE; IT DOES NOT RE-DERIVE IT. The engine takes
//  a `StateResolution` and will not run without `.resolved(.spawn)` from the
//  STRICT live resolver. There is no temperature, no photoperiod and no
//  calendar anywhere in Phase 6 — asking this file what season it is would get
//  a compile error, which is the intent.
//
//  IT IS RELATIVE AND IT IS NOT A PROBABILITY. A segment gets a percentile
//  against the rest of the lake and a band: Poor, Fair, Good, Prime. There is
//  no number in this file that could be read as "the chance a fish is here",
//  and the one number that exists — `relativeSignal` — is documented and named
//  so it cannot be mistaken for one.
//
//  CONFIDENCE IS A SEPARATE AXIS AND NEVER MOVES THE RANKING. A prime segment
//  with no depth data and a prime segment with a charted flat rank the same and
//  are trusted differently. Folding confidence into the score would make both
//  of them wrong: the first would be demoted for a gap in Sector's data rather
//  than in its habitat, and the gap would stop being visible.
//
//  A SEGMENT THAT CANNOT BE EVALUATED IS NOT RANKED. Below a coverage floor a
//  segment returns `.insufficientEvidence` and is left out of the percentile
//  entirely. That is the alternative to the thing this project forbids —
//  quietly scoring a segment on two factors and letting it out-rank one scored
//  on four.
//

import Foundation

/// Relative standing on one lake at one moment. Never a probability.
enum AttractionBand: String, Codable, Equatable, CaseIterable {
    case poor, fair, good, prime
    /// Too little habitat data to place this segment at all. NOT a low score —
    /// a refusal to give one.
    case insufficientEvidence

    var label: String {
        switch self {
        case .poor:  return "Poor"
        case .fair:  return "Fair"
        case .good:  return "Good"
        case .prime: return "Prime"
        case .insufficientEvidence: return "Not enough data"
        }
    }

    var isRanked: Bool { self != .insufficientEvidence }
}

/// How much to trust a placement, kept entirely apart from the placement.
struct AttractionConfidence: Equatable {
    /// Weight of the factors that could be evaluated, over total weight.
    let coverage: Double
    let evaluatedFactors: Int
    let totalFactors: Int
    let gaps: [FactorGap]
    /// Geometry provenance that should temper the reading — a capped band, a
    /// closed island ring, a segment whose lateral bound had to fall back.
    let geometryCaveats: [String]
    /// Whether the tributary this segment sits on has a real gauge behind it.
    let flowSupport: String?

    /// Comparable so a combined confidence can take the WEAKER of two without
    /// anyone having to remember which direction the enum runs.
    enum Band: String, Equatable, Comparable, CaseIterable {
        case low, moderate, high
        private var rank: Int {
            switch self { case .low: return 0; case .moderate: return 1; case .high: return 2 }
        }
        static func < (a: Band, b: Band) -> Bool { a.rank < b.rank }
    }

    /// HIGH REQUIRES A COMPLETE READING, not merely a good one.
    ///
    /// The first pass put 3,634 Guntersville segments at high confidence while
    /// a cited habitat preference — spawning over vegetation and submerged
    /// objects — was unmeasured on every one of them. Coverage of 0.857 cleared
    /// a 0.8 threshold and the permanent gap vanished into a rounding. If a
    /// factor the evidence names cannot be evaluated anywhere on the lake, no
    /// segment on that lake is a complete reading, and the ceiling should say
    /// so rather than the brochure.
    var band: Band {
        if coverage < 0.5 || !geometryCaveats.isEmpty { return .low }
        if !gaps.isEmpty { return .moderate }
        return .high
    }

    var summary: String {
        var parts = ["\(evaluatedFactors)/\(totalFactors) factors evaluated "
                   + "(\(Int((coverage * 100).rounded()))% of weight)"]
        if let flowSupport { parts.append("tributary flow: \(flowSupport)") }
        parts.append(contentsOf: geometryCaveats)
        return parts.joined(separator: "; ")
    }
}

/// One segment's placement, with everything needed to defend it.
struct SegmentAttraction: Equatable, Identifiable {
    var id: String { segmentId }
    let segmentId: String
    let speciesId: String
    /// `.indeterminate` when several states survived the readings and no
    /// source separates them. `stateCandidates` then names them.
    let state: BiologicalState
    /// The unseparated candidates, when `state` is `.indeterminate`. Carried
    /// per segment because that is where the recommendation layer reads it,
    /// and because a segment's answer is not interpretable without knowing
    /// which states it was ranked for.
    var stateCandidates: [BiologicalState] = []
    /// 0…1 relative signal. NOT a probability, NOT a fish count, and not
    /// comparable across lakes or across dates. It exists to order segments.
    let relativeSignal: Double
    let band: AttractionBand
    /// 0…1 among ranked segments. nil when the segment was not ranked.
    let percentile: Double?
    let rank: Int?
    let outOf: Int
    /// The state in words a person on the water can use, naming the
    /// candidates when the engine could not separate them.
    ///
    /// "Indeterminate" is what the enum returns and it is not an answer. What
    /// a user is owed is either the state or the short list the evidence
    /// leaves standing — and crucially, that the habitat answer is the SAME
    /// across that list, which is why it was allowed to be ranked at all.
    /// The same fact, short enough for a line on the map.
    ///
    /// The full phrase is right in a detail sheet and wrong on the panel: "fall
    /// transition, summer feeding or winter — the same water in all of them"
    /// is four seasons of hedging above a list of creeks, and a person at a
    /// ramp reads the first four words and stops. Past two candidates the
    /// useful statement is not WHICH seasons survived, it is that the habitat
    /// reading does not turn on the answer.
    var shortStatePhrase: String {
        guard state == .indeterminate else { return state.label }
        switch stateCandidates.count {
        case 0:  return "season not established"
        case 1:  return stateCandidates[0].label
        case 2:  return stateCandidates.map { $0.label.lowercased() }
                        .joined(separator: " or ")
        default: return "any season — this habitat reading does not change with it"
        }
    }

    var statePhrase: String {
        guard state == .indeterminate else { return state.label }
        let names = stateCandidates.map { $0.label.lowercased() }
        switch names.count {
        case 0:  return "season not established"
        case 1:  return names[0].prefix(1).uppercased() + names[0].dropFirst()
        case 2:  return "\(names[0]) or \(names[1]) — the same water either way"
        default:
            return names.dropLast().joined(separator: ", ")
                 + " or \(names.last!) — the same water in all of them"
        }
    }

    let confidence: AttractionConfidence
    let contributions: [FactorContribution]
    /// The evidence version the factors were built from, so a stored ranking
    /// stays interpretable.
    let evidenceVersion: String

    /// Every meaningful contribution, in the order it mattered.
    var ruleTrail: [String] {
        contributions
            .sorted { weightOf($0) > weightOf($1) }
            .map(\.explanation)
    }

    private func weightOf(_ c: FactorContribution) -> Double {
        guard let s = c.outcome.signal else { return -1 }
        return abs(s) * c.weight.value
    }
}

/// The whole lake, ordered.
struct AttractionRanking: Equatable {
    let speciesId: String
    /// The state this ranking is for, or `.indeterminate` when the state
    /// engine could not separate several and one model covered them all. Never
    /// one candidate standing in for the set — see `candidateStates`.
    let state: BiologicalState
    /// When `state` is `.indeterminate`: the states that survived the
    /// readings and that no source separates. Empty otherwise.
    ///
    /// EXISTS BECAUSE THE FIRST VERSION PICKED ONE. `modelCoveringAll` used to
    /// return the alphabetically first candidate as "the" state, so a lake
    /// that was winter, summer-feeding or fall-transition was reported as fall
    /// transition — in June. The model is the same for all three, which is why
    /// the ranking is allowed; the LABEL is not the same, and inventing one is
    /// exactly the rounding this engine exists to refuse.
    let candidateStates: [BiologicalState]
    let results: [SegmentAttraction]
    let rankedCount: Int
    let unrankedCount: Int
    let evidenceVersion: String
    /// The answering model's sentence for the species menu.
    var whereToLook: String = ""

    func result(_ segmentId: String) -> SegmentAttraction? {
        results.first { $0.segmentId == segmentId }
    }
    var ranked: [SegmentAttraction] { results.filter { $0.band.isRanked } }
    var top: [SegmentAttraction] { Array(ranked.prefix(10)) }
    var bottom: [SegmentAttraction] { Array(ranked.suffix(10).reversed()) }
}

/// Why no ranking was produced.
enum AttractionUnavailable: Equatable {
    /// The biological state is not one this model is valid in.
    case stateNotResolved(WithheldReason)
    /// The state came from the permissive resolver. `reportAlternatives` is a
    /// research and diagnostics mode; a production ranking must not be built on
    /// a state that could not rule out other states.
    case stateNotStrictlyResolved(alternatives: [BiologicalState])
    case stateNotSupportedByModel(BiologicalState)
    case noModelForSpecies(String)

    var summary: String {
        switch self {
        case .stateNotResolved(let why):
            return "Biological state not resolved: \(why.summary)"
        case .stateNotSupportedByModel(let s):
            return "No attraction model for \(s.label) — this species is ranked only "
                 + "during its spawning run, because the evidence says it is uniformly "
                 + "distributed the rest of the year"
        case .stateNotStrictlyResolved(let alts):
            return "Biological state was resolved permissively — these states could not "
                 + "be ruled out: " + alts.map(\.label).joined(separator: ", ")
        case .noModelForSpecies(let id):
            return "No attraction model for \(id)"
        }
    }

    var remedy: String {
        switch self {
        case .stateNotResolved(let why):    return why.remedy
        case .stateNotSupportedByModel:     return "Wait for the run, or build a model "
                                                 + "for another state under review."
        case .stateNotStrictlyResolved:     return "Re-resolve with "
                                                 + "`.requireExclusion`. The permissive "
                                                 + "mode is for research screens."
        case .noModelForSpecies:            return "No habitat model ships for this "
                                                 + "species yet. Adding one is adding a "
                                                 + "file to `AttractionModelRegistry`."
        }
    }

    /// THE SAME REFUSAL, FOR SOMEBODY STANDING AT A RAMP.
    ///
    /// `summary` and `remedy` are written for whoever maintains the evidence
    /// base, and they were reaching the species picker verbatim: "Biological
    /// state not resolved: No source places the boundary between: Fall
    /// transition, Summer feeding, Winter". Every word of that is true and
    /// none of it tells a bowfisher anything they can use. They stay as they
    /// are for the diagnostics sheet, which is who they were written for.
    ///
    /// This says the same thing in the terms a person has: what Sector could
    /// not work out, and whether it is a gap in the app or a gap in what
    /// anybody knows. The distinction matters — "nobody has published this"
    /// is not a bug report, and a user who can tell the two apart stops
    /// wondering whether their phone is broken.
    func userFacing(speciesName: String) -> String {
        let fish = speciesName.lowercased()
        switch self {
        case .stateNotSupportedByModel(let state):
            return "Sector reads the lake as \(state.label.lowercased()), and what "
                 + "\(fish) do then is not something the evidence describes well "
                 + "enough to put on a map."
        case .noModelForSpecies:
            return "No habitat model for \(fish) yet — Sector will not guess one from "
                 + "another species' habits."
        case .stateNotStrictlyResolved:
            return "The season for \(fish) could only be settled by ignoring states "
                 + "that could not be ruled out, which is not a good enough reason to "
                 + "send anyone anywhere."
        case .stateNotResolved(let why):
            switch why {
            case .speciesNotPresent:
                return "Not established in this water."
            case .boundaryNotEstablished(let candidates, _) where candidates.count > 1:
                let names = candidates.map { $0.label.lowercased() }
                let list = names.count == 2
                    ? names.joined(separator: " or ")
                    : names.dropLast().joined(separator: ", ") + " or \(names.last!)"
                return "Tonight could be \(list) for \(fish), and nobody has published "
                     + "where those seasons divide on a southern reservoir. They are not "
                     + "the same water, so Sector will not pick one."
            case .boundaryNotEstablished:
                return "The water is outside every season this species' evidence "
                     + "describes, so Sector has nothing to place it in."
            case .missingInput(let drivers):
                let names = drivers.map(\.label).joined(separator: ", ")
                return "No \(names) for this lake tonight, and \(fish) cannot be "
                     + "placed without it."
            case .ambiguousState:
                return "Two seasons that are not neighbours both hold for \(fish). "
                     + "That is a contradiction in Sector's own rules, not a gap — it "
                     + "is worth reporting."
            case .unverifiedEvidence, .conflictingEvidence, .evidenceDoesNotTransfer:
                return "What is published about \(fish) here is either unverified or "
                     + "contradicts itself, so Sector holds the answer back."
            case .noStateModel, .noTransitionEvaluator:
                return "Sector does not yet track what \(fish) do through the year."
            case .stateDependsOnNonStateDriver, .unrepresentableRecurrence:
                return "Sector's own model of the \(fish) year has a fault in it. "
                     + "That is a bug, not an evidence gap."
            }
        }
    }
}

enum AttractionOutcome: Equatable {
    case ranked(AttractionRanking)
    case unavailable(AttractionUnavailable)
}

enum AttractionEngine {

    /// Below this share of factor weight a segment is not placed at all.
    ///
    /// Set so that a segment with no charted depth falls under it. A third of
    /// Guntersville has no depth, and ranking it on embayment and channel
    /// distance alone would put creek-mouth guesses above charted flats.
    static let coverageFloor = 0.5

    /// Percentile cuts. Deliberately coarse: four bands over a lake whose
    /// habitat data is two-thirds charted is as fine as the evidence justifies.
    static let primeCut = 0.90
    static let goodCut = 0.70
    static let fairCut = 0.40

    /// Rank a lake's segments for a species in a resolved biological state.
    ///
    /// `state` must come from the strict live resolver. There is no path here
    /// that computes a season.
    /// - Parameter specs: the registry rows allowed to answer. The automatic
    ///   species choice passes one row at a time; everything else passes all.
    static func rank(speciesId: String,
                     segments: [ShorelineSegment],
                     state: StateResolution,
                     context: AttractionContext = AttractionContext(),
                     weightOverrides: [String: Double] = [:],
                     specs: [ResolvedAttractionModelSpec] = AttractionModelRegistry.all)
    -> AttractionOutcome {

        // MODEL DISPATCH. One `guard speciesId ==` was the entire reason this
        // engine covered a single species in a single state — not the
        // biology, which already describes five species across the year, and
        // not the evidence, which is stronger for grass carp than for
        // smallmouth buffalo. A registry means adding a species is adding a
        // model, not editing the engine.
        guard AttractionModelRegistry.hasModel(speciesId: speciesId, in: specs) else {
            return .unavailable(.noModelForSpecies(speciesId))
        }
        let resolved: BiologicalState
        switch state {
        case .withheld(.boundaryNotEstablished(let candidates, _))
                where AttractionModelRegistry.modelCoveringAll(
                    speciesId: speciesId, states: candidates, in: specs) != nil:
            // "IT IS ONE OF THESE AND NOBODY HAS PUBLISHED WHERE THEY DIVIDE"
            // IS ONLY A PROBLEM IF THEY DISAGREE.
            //
            // This is the most common refusal the state engine issues, and for
            // most of the year it was throwing away an answer Sector could
            // give. `boundaryNotEstablished` does not mean the readings are
            // uninformative — it means several states survive them and no
            // source separates the survivors. When ONE habitat model covers
            // every survivor, the distinction the literature failed to draw is
            // a distinction that does not change where a person should go, so
            // refusing on it refuses nothing useful.
            //
            // The guard is strict in the two ways that matter. Every candidate
            // must be covered, not most of them; and `modelCoveringAll`
            // returns nil for an EMPTY candidate list, which is the separate
            // verdict "every state was excluded" and must keep refusing.
            //
            // The user is still told. `stateProvenance` is nil on this path —
            // there is no transition to cite — so the copy layer reports the
            // candidates rather than naming a season.
            let model = AttractionModelRegistry.modelCoveringAll(
                speciesId: speciesId, states: candidates, in: specs)!
            return rankSegments(model: model, speciesId: speciesId, segments: segments,
                                context: context, weightOverrides: weightOverrides,
                                resolved: .indeterminate,
                                candidates: candidates.sorted { $0.rawValue < $1.rawValue })

        case .withheld(let why):
            return .unavailable(.stateNotResolved(why))

        case .resolved(let s, let p):
            guard AttractionModelRegistry.model(speciesId: speciesId, state: s, in: specs) != nil
            else { return .unavailable(.stateNotSupportedByModel(s)) }
            // The strict resolver leaves this empty by construction; a
            // non-empty list means the caller used `.reportAlternatives`,
            // which exists for research screens and must not reach a
            // production ranking.
            guard p.unresolvedAlternatives.isEmpty else {
                return .unavailable(.stateNotStrictlyResolved(
                    alternatives: p.unresolvedAlternatives))
            }
            resolved = s

        case .transitioning(let from, let to, _):
            // A TRANSITION WINDOW IS AN ANSWER, AND REFUSING IT COST MOST OF
            // THE YEAR.
            //
            // This used to return `.stateNotSupportedByModel` on the grounds
            // that "Phase 6 will not rank on 'probably spawning'". That is the
            // right instinct about the wrong verdict. `.transitioning` is not
            // a probability and not a hedge — `TransitionEvaluator` returns it
            // when a reading sits where the SOURCE's own sampling ran out, and
            // it names both states rather than rounding to the nearer one. Six
            // of grass carp's twelve months are determined and only one of
            // them is `.resolved`; discarding the other five left a lake with
            // a working habitat model showing nothing all summer.
            //
            // BOTH ENDS OR NEITHER. The window is answerable only when one
            // model covers both states, because then the habitat answer is the
            // same wherever in the window the population actually is. A window
            // spanning a state the model does not describe —
            // `springTributaryMigration` to `earlySummer`, say — sends a
            // person to two different pieces of water, and taking the covered
            // half would be picking a side the engine has just said it cannot
            // pick.
            //
            // ONE MODEL MEANS ONE MODEL. This checked that each end HAD a
            // model, which was the same thing while no species had two. Once
            // buffalo had a spawning model and a year-round one, a pre-spawn →
            // spawn window passed the check and was ranked with the spawning
            // rules — the exact side-picking this comment refuses. So the
            // window is answered by one model covering both ends, or by the
            // species' year-round fallback, labelled as the unsure window it
            // is rather than as the season it is heading into.
            guard let window = AttractionModelRegistry.modelCoveringAll(
                    speciesId: speciesId, states: [from, to], in: specs)
            else { return .unavailable(.stateNotSupportedByModel(to)) }
            if window.isFallback {
                return rankSegments(model: window, speciesId: speciesId, segments: segments,
                                    context: context, weightOverrides: weightOverrides,
                                    resolved: .indeterminate,
                                    candidates: [from, to].sorted { $0.rawValue < $1.rawValue })
            }
            // Deliberately NOT checking `unresolvedAlternatives` here. On the
            // resolved path a non-empty list means the caller asked for the
            // permissive resolver. On this path the STRICT resolver fills it
            // in as description — states whose boundary nobody has published
            // and which therefore cannot be excluded — while still returning a
            // positively-supported window. That belongs in the caveat, and
            // `provenance.unresolvedAlternatives` carries it there.
            return rankSegments(model: window, speciesId: speciesId, segments: segments,
                                context: context, weightOverrides: weightOverrides,
                                resolved: to)
        }
        guard let model = AttractionModelRegistry.model(speciesId: speciesId,
                                                        state: resolved, in: specs)
        else { return .unavailable(.stateNotSupportedByModel(resolved)) }
        return rankSegments(model: model, speciesId: speciesId, segments: segments,
                            context: context, weightOverrides: weightOverrides,
                            resolved: resolved)
    }

    /// The ranking itself, once a model and a state have been settled on.
    ///
    /// Split out of `rank` so the three ways a state can be settled — resolved,
    /// a covered transition window, and a set of unseparated candidates one
    /// model covers — share one body rather than three copies that drift.
    private static func rankSegments(model: ResolvedAttractionModel,
                                     speciesId: String,
                                     segments: [ShorelineSegment],
                                     context: AttractionContext,
                                     weightOverrides: [String: Double],
                                     resolved: BiologicalState,
                                     candidates: [BiologicalState] = []) -> AttractionOutcome {

        let factors = model.factors
        let version = SpeciesKnowledgeBase.species(speciesId)?.evidenceVersion ?? "unknown"

        func weight(_ f: AttractionFactor) -> Double {
            weightOverrides[f.id] ?? f.weight.value
        }
        let totalWeight = factors.reduce(0) { $0 + weight($1) }

        // ── evaluate ──
        var evaluated: [(SegmentAttraction, Double)] = []
        for segment in segments {
            var contributions: [FactorContribution] = []
            var signalSum = 0.0, evaluatedWeight = 0.0, gaps: [FactorGap] = []
            var missingRequired: [String] = []

            for f in factors {
                let (outcome, detail) = f.evaluate(segment, context)
                contributions.append(FactorContribution(
                    factorId: f.id, label: f.label, outcome: outcome, weight: f.weight,
                    evidenceId: f.relationshipId, source: f.source,
                    measurement: f.measurement, detail: detail))
                if let s = outcome.signal {
                    signalSum += s * weight(f)
                    evaluatedWeight += weight(f)
                } else if case .unknown(let gap) = outcome {
                    gaps.append(gap)
                    if model.requiredFactorIds.contains(f.id) {
                        missingRequired.append(f.label)
                    }
                }
            }

            // A missing REQUIRED factor is disqualifying, not discountable.
            // Renormalising over what is left lets ignorance promote: drop the
            // depth factor from a bank past the contour and its remaining
            // factors carry the whole mean.
            let coverage = missingRequired.isEmpty
                ? (totalWeight > 0 ? evaluatedWeight / totalWeight : 0)
                : 0.0
            // Unknown factors are DROPPED, not zeroed: the mean is over the
            // weight that could actually be evaluated.
            let mean = evaluatedWeight > 0 ? signalSum / evaluatedWeight : 0
            let signal = 0.5 + 0.5 * mean

            let confidence = AttractionConfidence(
                coverage: coverage,
                evaluatedFactors: contributions.filter { $0.outcome.isEvaluated }.count,
                totalFactors: factors.count,
                gaps: gaps,
                geometryCaveats: geometryCaveats(for: segment),
                flowSupport: segment.tributaryId.flatMap { context.tributaries[$0]?.flowSupport })

            let result = SegmentAttraction(
                segmentId: segment.id, speciesId: speciesId, state: resolved,
                stateCandidates: candidates, relativeSignal: signal,
                band: coverage < coverageFloor ? .insufficientEvidence : .poor,
                percentile: nil, rank: nil, outOf: segments.count,
                confidence: confidence, contributions: contributions,
                evidenceVersion: version)
            evaluated.append((result, coverage))
        }

        // ── rank, over the placeable segments only ──
        let placeable = evaluated.filter { $0.1 >= coverageFloor }.map(\.0)
        let unplaceable = evaluated.filter { $0.1 < coverageFloor }.map(\.0)
        let n = placeable.count
        let ranked = rankByPercentile(placeable)
        let all = ranked + unplaceable.map {
            SegmentAttraction(segmentId: $0.segmentId, speciesId: $0.speciesId,
                              state: $0.state, stateCandidates: $0.stateCandidates,
                              relativeSignal: $0.relativeSignal,
                              band: .insufficientEvidence, percentile: nil, rank: nil,
                              outOf: n, confidence: $0.confidence,
                              contributions: $0.contributions,
                              evidenceVersion: $0.evidenceVersion)
        }

        return .ranked(AttractionRanking(
            speciesId: speciesId, state: resolved, candidateStates: candidates,
            results: all, rankedCount: ranked.count, unrankedCount: unplaceable.count,
            evidenceVersion: version, whereToLook: model.whereToLook))
    }

    /// Rank segments best first and band them — THE definition of an
    /// attraction percentile. `rank` ranks the lake's placeable habitat with
    /// it, and `SectorIntelligence.rankedAmongHuntable` re-ranks the water
    /// that can be hunted with it, so the two cannot disagree about what a
    /// percentile is.
    ///
    /// - Parameter key: what orders the pool — the model's raw signal, unless
    ///   the pool mixes models. A species GROUP does ("Gar" is two models, and
    ///   one model's 0.8 is not the other's), so it orders by each member's
    ///   own percentile instead. See `FishIntelMapModel.merged`.
    static func rankByPercentile(_ segments: [SegmentAttraction],
                                 by key: (SegmentAttraction) -> Double = { $0.relativeSignal })
    -> [SegmentAttraction] {
        let sorted = segments.sorted { lhs, rhs in
            key(lhs) != key(rhs)
                ? key(lhs) > key(rhs)
                : lhs.segmentId < rhs.segmentId    // stable, for reproducibility
        }
        let n = sorted.count
        return sorted.enumerated().map { i, r in
            // Percentile from the top: 1.0 is the best segment in the pool.
            let percentile = n > 1 ? Double(n - 1 - i) / Double(n - 1) : 1.0
            return SegmentAttraction(
                segmentId: r.segmentId, speciesId: r.speciesId, state: r.state,
                stateCandidates: r.stateCandidates,
                relativeSignal: r.relativeSignal, band: band(forPercentile: percentile),
                percentile: percentile, rank: i + 1, outOf: n,
                confidence: r.confidence, contributions: r.contributions,
                evidenceVersion: r.evidenceVersion)
        }
    }

    static func band(forPercentile p: Double) -> AttractionBand {
        if p >= primeCut { return .prime }
        if p >= goodCut  { return .good }
        if p >= fairCut  { return .fair }
        return .poor
    }

    /// Geometry provenance that should temper a reading.
    ///
    /// No factor reads `littoralAreaM2`, so a capped island cannot gain from
    /// its polygon. What it CAN do is tell the reader that this segment's water
    /// was bounded by a fallback rather than by its own bank.
    static func geometryCaveats(for segment: ShorelineSegment) -> [String] {
        var out: [String] = []
        switch segment.littoralLateralBound {
        case .closedRing:
            out.append("closed island ring — no endpoints to bound its water, so the "
                     + "width cap is doing that work")
        case .voronoiOnly:
            out.append("lateral bound fell back to the Voronoi cell on a tight bend")
        case .unbounded:
            out.append("littoral geometry predates the lateral bound")
        case .endpointNormals:
            break
        }
        if segment.isWidthCapped {
            out.append("littoral band reduced to \(SectorUnits.distance(metres: segment.littoralOffshoreCapM)) "
                     + "offshore by the width cap")
        }
        return out
    }

    // MARK: Explaining an order

    /// Why one segment sits above another, in the factors that actually moved
    /// it. This is the question a user asks and the one a ranking has to be
    /// able to answer.
    struct Comparison: Equatable {
        let higher: String
        let lower: String
        let signalGap: Double
        /// Factors where the two differ, largest difference first.
        let differences: [Difference]
        /// Factors neither could evaluate — often the real story.
        let sharedGaps: [String]

        struct Difference: Equatable {
            let factorId: String
            let label: String
            let higherDetail: String
            let lowerDetail: String
            let weightedGap: Double
        }

        var narrative: [String] {
            var lines = ["\(higher) ranks above \(lower) "
                       + "(relative signal \(fmt(signalGap)) apart)."]
            for d in differences {
                lines.append("\(d.label): \(higher) — \(d.higherDetail); "
                           + "\(lower) — \(d.lowerDetail)")
            }
            if !sharedGaps.isEmpty {
                lines.append("Neither could be evaluated on: "
                           + sharedGaps.joined(separator: ", ")
                           + ". The order does not rest on these.")
            }
            return lines
        }

        private func fmt(_ v: Double) -> String { String(format: "%.3f", v) }
    }

    static func compare(_ a: SegmentAttraction, _ b: SegmentAttraction) -> Comparison {
        let (hi, lo) = a.relativeSignal >= b.relativeSignal ? (a, b) : (b, a)
        let loById = Dictionary(uniqueKeysWithValues: lo.contributions.map { ($0.factorId, $0) })

        var differences: [Comparison.Difference] = []
        var sharedGaps: [String] = []
        for h in hi.contributions {
            guard let l = loById[h.factorId] else { continue }
            switch (h.outcome.signal, l.outcome.signal) {
            case (nil, nil):
                sharedGaps.append(h.label)
            case (let hs?, let ls?):
                let gap = (hs - ls) * h.weight.value
                if abs(gap) > 0.001 {
                    differences.append(.init(factorId: h.factorId, label: h.label,
                                             higherDetail: h.detail, lowerDetail: l.detail,
                                             weightedGap: gap))
                }
            case (let hs?, nil):
                differences.append(.init(factorId: h.factorId, label: h.label,
                                         higherDetail: h.detail,
                                         lowerDetail: "not evaluated — " + l.detail,
                                         weightedGap: hs * h.weight.value))
            case (nil, let ls?):
                differences.append(.init(factorId: h.factorId, label: h.label,
                                         higherDetail: "not evaluated — " + h.detail,
                                         lowerDetail: l.detail,
                                         weightedGap: -ls * h.weight.value))
            }
        }
        return Comparison(
            higher: hi.segmentId, lower: lo.segmentId,
            signalGap: hi.relativeSignal - lo.relativeSignal,
            differences: differences.sorted { abs($0.weightedGap) > abs($1.weightedGap) },
            sharedGaps: sharedGaps)
    }
}
