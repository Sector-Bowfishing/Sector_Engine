//
//  SectorIntelligence.swift
//  Sector — Fish Intelligence, Phase 8
//
//  Interprets two independent answers. It does not combine them.
//
//  THERE IS NO BLENDED NUMBER IN THIS FILE, and that is a design constraint
//  rather than a preference. Attraction is a PERCENTILE among the segments
//  Sector could place; huntability is an ABSOLUTE 0–100 on the app's conditions
//  scale. Averaging a percentile with an absolute score produces a quantity
//  with no units and no meaning, and worse, it asserts that the two are
//  commensurable — that being in the 90th percentile of habitat is somehow
//  worth the same as 90 points of visibility. They are not the same kind of
//  thing and no arithmetic makes them one.
//
//  So the output is a CLASS, decided by an explicit matrix, with both
//  underlying results carried through intact and independently explainable.
//  `testNoBlendedScoreExists` fails the build if a numeric combination appears.
//
//  THE ORDERING IS LEXICOGRAPHIC, NOT ARITHMETIC. A list sorts by class
//  priority, then attraction percentile, then huntability score. No two of
//  those are ever added, multiplied or weighed against each other.
//

import Foundation
import SectorEngine
#if canImport(CoreLocation)
import CoreLocation
#endif

/// Both confidences, and an overall that cannot exceed the weaker one.
struct RecommendationConfidence: Equatable {
    typealias Band = AttractionConfidence.Band

    /// nil when the segment has no attraction reading at all.
    let attraction: Band?
    let huntability: Band
    let overall: Band
    /// Which axis held the overall down, in words. Empty when nothing did.
    let limitedBy: String

    /// Confidence in a combined statement can never be higher than confidence
    /// in the weakest input that statement MATERIALLY rests on.
    ///
    /// "Materially" is doing real work. A `habitatUnknown` recommendation does
    /// not rest on an attraction reading — there isn't one — so it is not
    /// limited by an attraction confidence that does not exist; it rests on
    /// huntability and on the ABSENCE, which is itself certain. A
    /// `unsafeTonight` recommendation rests on a gate, and a gate is a fact.
    static func combine(attraction: AttractionConfidence?,
                        huntability: HuntabilityConfidence,
                        for recommendation: RecommendationClass) -> RecommendationConfidence {
        let a = attraction?.band
        let h = huntability.band

        switch recommendation {
        case .unsafeTonight:
            // A severe-weather alert or an access restriction is not an
            // estimate. The recommendation is as certain as the gate.
            return RecommendationConfidence(
                attraction: a, huntability: h, overall: .high,
                limitedBy: "nothing — a safety gate is a fact, not an estimate, and it "
                         + "decides this regardless of either axis' confidence")
        case .habitatUnknown:
            // Rests on the absence of a habitat reading, which is certain, plus
            // huntability. Not limited by an attraction confidence that does
            // not exist.
            return RecommendationConfidence(
                attraction: a, huntability: h, overall: h,
                limitedBy: h == .high ? ""
                    : "huntability confidence (\(h.rawValue)); there is no attraction "
                    + "reading to be confident or unconfident about")
        default:
            // Both axes are material. Take the weaker, and name it.
            let weaker = min(a ?? .low, h)
            var limited = ""
            if weaker != .high {
                var parts: [String] = []
                if let a, a == weaker { parts.append("attraction confidence (\(a.rawValue))") }
                if h == weaker { parts.append("huntability confidence (\(h.rawValue))") }
                limited = parts.joined(separator: " and ")
            }
            return RecommendationConfidence(attraction: a, huntability: h,
                                            overall: weaker, limitedBy: limited)
        }
    }
}

/// A nearby segment with comparable habitat and a better night.
struct NearbyAlternative: Equatable, Identifiable {
    var id: String { segmentId }
    let segmentId: String
    let distanceM: Double
    let attractionBand: AttractionBand
    let attractionPercentile: Double?
    let huntabilityScore: Int
    let huntabilityBand: ConditionsBand
    let why: String
}

/// One segment, both axes, one recommendation, fully decomposable.
struct SegmentRecommendation: Equatable, Identifiable {
    var id: String { segmentId }
    let segmentId: String
    let speciesId: String
    let state: BiologicalState
    let recommendation: RecommendationClass
    let attractionTier: AttractionTier
    let huntabilityTier: HuntabilityTier
    /// Both underlying results. Huntability is intact. Attraction is the
    /// habitat rank among water that can be hunted — the lake-wide rank,
    /// unless solid mat was left out of the pool, in which case `habitat`
    /// holds the lake-wide one. See `rankedAmongHuntable`.
    let attraction: SegmentAttraction
    let huntability: SegmentHuntability
    let confidence: RecommendationConfidence
    /// Axis-tagged, so a user can tell which half of the answer is which.
    let statements: [RecommendationStatement]
    let alternatives: [NearbyAlternative]
    /// Provenance of the biological state this rests on.
    let stateProvenance: StateProvenance?
    /// The lake-wide habitat rank, set only when `attraction` differs from it.
    var habitat: SegmentAttraction? = nil

    /// Habitat before anything about hunting it: what the Habitat view draws
    /// and the inspector's fish axis reports.
    var lakeWideHabitat: SegmentAttraction { habitat ?? attraction }

    var explanation: [String] { statements.map(\.line) }

    /// The full audit: the recommendation's own statements, then each axis'
    /// own rule trail, still separated.
    var auditTrail: [String] {
        ["RECOMMENDATION: \(recommendation.headline) — \(recommendation.meaning)",
         "CONFIDENCE: overall \(confidence.overall.rawValue)"
            + (confidence.limitedBy.isEmpty ? "" : ", limited by \(confidence.limitedBy)")]
        + statements.map(\.line)
        + ["— attraction detail —"] + attraction.ruleTrail.map { "[attraction] \($0)" }
        + ["— huntability detail —"] + huntability.ruleTrail.map { "[huntability] \($0)" }
    }
}

enum SectorIntelligence {

    /// How far to look for a better night on comparable habitat.
    static let alternativeRadiusM: Double = 3_000
    static let maxAlternatives = 3

    /// Interpret one segment. Neither input is mutated or re-derived.
    static func recommend(attraction: SegmentAttraction,
                          huntability: SegmentHuntability,
                          stateProvenance: StateProvenance? = nil,
                          alternatives: [NearbyAlternative] = [],
                          rankedAmongHuntable: Bool = false) -> SegmentRecommendation {

        let aTier = AttractionTier(attraction.band)
        let hTier = HuntabilityTier(huntability.band)
        let safety = huntability.safetyGates
        let recommendation = DecisionMatrix.classify(
            attraction: aTier, huntability: hTier, hasSafetyGate: !safety.isEmpty)

        let confidence = RecommendationConfidence.combine(
            attraction: attraction.band.isRanked ? attraction.confidence : nil,
            huntability: huntability.confidence,
            for: recommendation)

        return SegmentRecommendation(
            segmentId: attraction.segmentId, speciesId: attraction.speciesId,
            state: attraction.state, recommendation: recommendation,
            attractionTier: aTier, huntabilityTier: hTier,
            attraction: attraction, huntability: huntability,
            confidence: confidence,
            statements: statements(recommendation, attraction, huntability,
                                   safety, confidence, alternatives,
                                   rankedAmongHuntable: rankedAmongHuntable),
            alternatives: alternatives, stateProvenance: stateProvenance)
    }

    /// Interpret a lake Sector has NO HABITAT ANSWER for tonight.
    ///
    /// WHY THIS EXISTS. The attraction model covers one species in one state —
    /// smallmouth buffalo, spawning, 59–62°F on the warming limb — so for most
    /// of the year `AttractionEngine.rank` correctly refuses and Fish
    /// Intelligence had nothing at all to show. But huntability does not
    /// depend on biological state: `HuntabilityEngine.assess` takes conditions
    /// and geometry and nothing else. Whether a bowfisher can work a bank —
    /// wind, chop, sightline, moon, safety — is answerable every night of the
    /// year, on every lake with a profile.
    ///
    /// So this returns the half of the answer that IS available, with the
    /// other half marked as a refusal rather than a low score.
    /// `AttractionBand.insufficientEvidence` already means exactly that, and
    /// `DecisionMatrix` already maps it to `habitatUnknown`, so nothing new is
    /// invented here and nothing downstream has to special-case it: an area
    /// built from these carries 0% prime habitat and 100% unplaceable
    /// segments, which is the literal truth.
    ///
    /// IT MUST NEVER BE PRESENTED AS "THE FISH ARE HERE." That is enforced at
    /// the area layer by `PriorityAreaClass.workableWaterOnly`, which has its
    /// own headline and is ranked separately.
    static func conditionsOnly(huntability: [SegmentHuntability],
                               speciesId: String,
                               state: BiologicalState) -> [SegmentRecommendation] {
        huntability.map { h in
            recommend(attraction: SegmentAttraction(
                segmentId: h.segmentId, speciesId: speciesId, state: state,
                relativeSignal: 0, band: .insufficientEvidence,
                percentile: nil, rank: nil, outOf: 0,
                confidence: AttractionConfidence(
                    coverage: 0, evaluatedFactors: 0, totalFactors: 0, gaps: [],
                    geometryCaveats: ["no habitat model for this species in this state"],
                    flowSupport: nil),
                contributions: [], evidenceVersion: "none"),
                      huntability: h)
        }
    }

    /// Interpret a whole lake, and find alternatives for the segments that need
    /// them — unless `findingAlternatives` is false; see the overload below.
    static func recommend(ranking: AttractionRanking,
                          huntability: [SegmentHuntability],
                          segments: [ShorelineSegment],
                          stateProvenance: StateProvenance? = nil,
                          findingAlternatives: Bool = true)
    -> [SegmentRecommendation] {
        recommend(attractions: ranking.results, huntability: huntability,
                  segments: segments, stateProvenance: stateProvenance,
                  findingAlternatives: findingAlternatives)
    }

    /// The same pass over an ALREADY-RANKED lake.
    ///
    /// Exists so tonight can be re-scored without re-ranking habitat. Wind
    /// moves huntability and nothing else — attraction is habitat and
    /// biological state, and neither changes between 8pm and 3am — so
    /// scrubbing the forecast should not redo a percentile sort of 6,504
    /// segments for a number that cannot have moved.
    ///
    /// - Parameter findingAlternatives: false skips the second pass.
    ///
    ///   IT IS O(n²) AND IT IS THE WHOLE COST OF THIS FUNCTION.
    ///   `nearbyAlternatives` scans every segment for each
    ///   `fishLikelyConditionsPoor` one, allocating a `CLLocation` per
    ///   candidate. On a calm night few segments qualify and it is nearly
    ///   free; at 18 mph most of the lake qualifies and the same call measured
    ///   **854 ms on 6,504 segments — four times the entire ranking chain it
    ///   was supposed to be a cheap alternative to.** A forecast scrub cannot
    ///   pay that per tick, and the priority areas never read `alternatives`
    ///   anyway; only the segment inspector does, for one segment at a time.
    static func recommend(attractions: [SegmentAttraction],
                          huntability: [SegmentHuntability],
                          segments: [ShorelineSegment],
                          stateProvenance: StateProvenance? = nil,
                          findingAlternatives: Bool = true)
    -> [SegmentRecommendation] {
        let huntById = Dictionary(uniqueKeysWithValues: huntability.map { ($0.segmentId, $0) })
        let segById = Dictionary(uniqueKeysWithValues: segments.map { ($0.id, $0) })
        let lakeWide = Dictionary(uniqueKeysWithValues: attractions.map { ($0.segmentId, $0) })
        let ranking = rankedAmongHuntable(
            attractions, unworkable: Set(huntability.filter(\.isUnworkable).map(\.segmentId)))

        // First pass: classify without alternatives.
        var first: [SegmentRecommendation] = []
        for a in ranking {
            guard let h = huntById[a.segmentId] else { continue }
            let original = lakeWide[a.segmentId]
            let reranked = original.map { $0 != a } ?? false
            var rec = recommend(attraction: a, huntability: h,
                                stateProvenance: stateProvenance,
                                rankedAmongHuntable: reranked)
            if reranked { rec.habitat = original }
            first.append(rec)
        }

        // Second pass: only the segments whose problem is TONIGHT get
        // alternatives. A low-attraction segment does not need somewhere else
        // to go; it needs a different reason.
        guard findingAlternatives else { return first }
        return first.map { rec in
            guard rec.recommendation == .fishLikelyConditionsPoor,
                  let origin = segById[rec.segmentId] else { return rec }
            let alts = nearbyAlternatives(for: rec, among: first,
                                          segments: segById, origin: origin)
            guard !alts.isEmpty else { return rec }
            // Rebuild with the alternatives attached. The ATTRACTION IS
            // PASSED THROUGH UNTOUCHED — finding somewhere better to stand
            // must not change what the habitat here is worth.
            var rebuilt = recommend(attraction: rec.attraction, huntability: rec.huntability,
                                    stateProvenance: rec.stateProvenance, alternatives: alts,
                                    rankedAmongHuntable: rec.habitat != nil)
            rebuilt.habitat = rec.habitat
            return rebuilt
        }
    }

    /// Habitat ranked among the water a bowfisher can hunt.
    ///
    /// SOLID MAT IS LEFT OUT OF THE POOL. The spotted gar model rates grass
    /// as its primary habitat factor, more is better, so on Guntersville the
    /// top 10% of the lake — Prime — was the mats: Mud Creek, a mat Michael
    /// drove over in August, ranked #1. A mat cannot be hunted, and once the
    /// huntability engine said so (`HuntabilityEngine.unworkableMatNDVI`)
    /// nothing Prime was left that could be, and the map said "No area clears
    /// the bar tonight" on a calm night on a lake full of gar (2026-09-25).
    /// Ranked without the mats, the best of the rest — grass with open water
    /// through it, the edge of the mat — is Prime, which is where the gar in
    /// that mat can be seen and shot.
    ///
    /// ONLY THE MAT MOVES A RANK. It is a standing condition of the bank, the
    /// same every night. Wind, whitecaps and storms never do: tonight's
    /// weather must not reorder habitat, which is the wall between the two
    /// engines. A mat keeps its lake-wide rank — the gar are in there — and
    /// its huntability says why it is not an answer.
    static func rankedAmongHuntable(_ attractions: [SegmentAttraction],
                                    unworkable: Set<String>) -> [SegmentAttraction] {
        guard !unworkable.isEmpty else { return attractions }
        let pool = attractions.filter { $0.percentile != nil && !unworkable.contains($0.segmentId) }
        guard !pool.isEmpty else { return attractions }
        let reranked = Dictionary(uniqueKeysWithValues:
            AttractionEngine.rankByPercentile(pool).map { ($0.segmentId, $0) })
        return attractions.map { reranked[$0.segmentId] ?? $0 }
    }

    /// Comparable habitat, better night, close enough to run to.
    ///
    /// "Comparable" means the SAME attraction tier — not better. The point is
    /// not to send someone to worse water that happens to be calm; it is to
    /// find the lee shore of equally good water.
    static func nearbyAlternatives(for rec: SegmentRecommendation,
                                   among all: [SegmentRecommendation],
                                   segments: [String: ShorelineSegment],
                                   origin: ShorelineSegment) -> [NearbyAlternative] {
        let from = CLLocation(latitude: origin.anchorLat, longitude: origin.anchorLon)
        var out: [NearbyAlternative] = []

        for candidate in all where candidate.segmentId != rec.segmentId {
            guard candidate.attractionTier == rec.attractionTier,
                  candidate.huntabilityTier == .workable,
                  candidate.huntability.safetyGates.isEmpty,
                  let seg = segments[candidate.segmentId] else { continue }
            let d = from.distance(from: CLLocation(latitude: seg.anchorLat,
                                                   longitude: seg.anchorLon))
            guard d <= alternativeRadiusM else { continue }
            out.append(NearbyAlternative(
                segmentId: candidate.segmentId, distanceM: d,
                attractionBand: candidate.attraction.band,
                attractionPercentile: candidate.attraction.percentile,
                huntabilityScore: candidate.huntability.score,
                huntabilityBand: candidate.huntability.band,
                why: "\(SectorUnits.distance(metres: d)) away, comparable habitat "
                   + "(\(candidate.attraction.band.label)), and tonight it reads "
                   + "\(candidate.huntability.score)/\(candidate.huntability.band.rawValue)"))
        }
        // Best night first, then closest. Never by a blended figure.
        return Array(out.sorted {
            $0.huntabilityScore != $1.huntabilityScore
                ? $0.huntabilityScore > $1.huntabilityScore
                : $0.distanceM < $1.distanceM
        }.prefix(maxAlternatives))
    }

    /// Sort a list for presentation. Lexicographic by class, then attraction
    /// percentile, then huntability score — never by a combined number.
    static func ordered(_ recs: [SegmentRecommendation]) -> [SegmentRecommendation] {
        recs.sorted { l, r in
            if l.recommendation.priority != r.recommendation.priority {
                return l.recommendation.priority < r.recommendation.priority
            }
            let lp = l.attraction.percentile ?? -1, rp = r.attraction.percentile ?? -1
            if lp != rp { return lp > rp }
            if l.huntability.score != r.huntability.score {
                return l.huntability.score > r.huntability.score
            }
            return l.segmentId < r.segmentId
        }
    }

    // MARK: Statements

    private static func statements(_ rec: RecommendationClass,
                                   _ a: SegmentAttraction,
                                   _ h: SegmentHuntability,
                                   _ safety: [HuntabilityGate],
                                   _ confidence: RecommendationConfidence,
                                   _ alternatives: [NearbyAlternative],
                                   rankedAmongHuntable: Bool = false)
    -> [RecommendationStatement] {
        var out: [RecommendationStatement] = []

        for gate in safety {
            out.append(.init(axis: .safety, text: gate.reason))
        }
        // A mat is not danger, but it is the whole answer for this bank.
        for gate in h.gates where gate.kind == .unworkable {
            out.append(.init(axis: .huntability, text: gate.reason))
        }

        // Attraction, in its own terms — a rank among placeable habitat, or
        // among the placeable habitat that can be hunted.
        if let rank = a.rank, let pct = a.percentile {
            out.append(.init(axis: .attraction,
                             text: "\(a.band.label) habitat: rank \(rank) of \(a.outOf) "
                                 + (rankedAmongHuntable ? "segments that can be hunted"
                                                        : "placeable segments")
                                 + " (\(Int((pct * 100).rounded()))th "
                                 + "percentile) for \(a.speciesId) in \(a.state.label)."))
            if rankedAmongHuntable {
                out.append(.init(axis: .attraction,
                                 text: "Ranked among water that can be hunted: solid grass "
                                     + "mat is left out, because a fish in a mat cannot be "
                                     + "seen or shot."))
            }
        } else {
            out.append(.init(axis: .attraction,
                             text: "Habitat could not be placed: "
                                 + a.confidence.gaps.map(\.summary)
                                       .joined(separator: "; ")
                                 + ". This is a data gap, not a verdict on the bank."))
        }
        if let top = a.contributions
            .filter({ $0.outcome.signal != nil })
            .max(by: { abs($0.outcome.signal ?? 0) * $0.weight.value
                     < abs($1.outcome.signal ?? 0) * $1.weight.value }) {
            out.append(.init(axis: .attraction, text: top.explanation))
        }

        // Huntability, in ITS own terms — an absolute score, not a percentile.
        out.append(.init(axis: .huntability,
                         text: "Tonight reads \(h.score)/100 (\(h.band.rawValue)) on the "
                             + "conditions scale — an absolute reading, not a rank."))
        if let worst = h.contributions
            .compactMap({ c -> (FactorContribution, Double)? in
                guard let f = HuntabilityEngine.favourability(c.outcome) else { return nil }
                return (c, f)
            })
            .min(by: { $0.1 < $1.1 }) {
            out.append(.init(axis: .huntability, text: worst.0.explanation))
        }

        // The combined statement says which problem the user has. It is a
        // sentence, never a number.
        out.append(.init(axis: .combined, text: rec.meaning))
        if rec == .fishLikelyConditionsPoor {
            out.append(.init(axis: .combined,
                             text: "The habitat rank above is unchanged by tonight's "
                                 + "conditions and has not been demoted."))
        }
        for alt in alternatives {
            out.append(.init(axis: .combined,
                             text: "Nearby alternative \(alt.segmentId): \(alt.why)"))
        }
        if !confidence.limitedBy.isEmpty {
            out.append(.init(axis: .combined,
                             text: "Overall confidence is \(confidence.overall.rawValue), "
                                 + "limited by \(confidence.limitedBy)."))
        }
        return out
    }
}
