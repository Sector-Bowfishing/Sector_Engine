//
//  HuntabilityEngine.swift
//  Sector — Fish Intelligence, Phase 7
//
//  "If fish are present along this segment tonight, how favourable is it for a
//  bowfisher to locate, see, approach and shoot them?"
//
//  THE AXES DO NOT TOUCH. This file cannot read an attraction result — there is
//  no attraction type in its signature — and `AttractionEngine` cannot read a
//  huntability one. A prime spawning flat with two miles of open water upwind
//  is PRIME attraction and POOR huntability, and the product's job is to show
//  both, not to average them into a number that means neither. Averaging is how
//  a user ends up unable to tell "the fish aren't there" from "you can't see
//  them tonight", which are opposite problems with opposite responses.
//
//  WHAT IS REUSED. The lake-wide seeability picture is already computed by the
//  existing conditions engine; `HuntabilityConditions` is its narrowing. The
//  output band is `ConditionsBand(score:)` — the app's one scheme, Prime 80 /
//  Good 65 / Fair 50 / Poor. Turbidity type, observation provenance and the
//  score-capping GATE pattern all come from code that already existed.
//
//  WHAT IS NEW, and the only reason this file exists: the lake-wide engine
//  cannot tell a lee bank from a windward one. Fetch — over-water distance in
//  sixteen compass sectors, measured at build time — is what makes "15 mph and
//  sheltered" different from "15 mph across two miles of open water", and no
//  combination of the other fields on a segment can express it.
//

import Foundation
import SectorEngine

/// A cap on the score, and why. The same shape as `ConditionsResult.gates`:
/// a gate does not subtract, it limits, so the reason survives into the output.
struct HuntabilityGate: Equatable {
    /// Whether this gate is about DANGER or about DIFFICULTY.
    ///
    /// Phase 8 needs the difference. "There is a severe thunderstorm warning
    /// out" and "this particular bank is whitecapped" both cap a score, but
    /// only the first should override how a recommendation is presented — the
    /// second is a condition, and the fish are still there.
    enum Kind: String, Equatable {
        /// Do not go. Overrides the recommendation presentation outright.
        case safety
        /// Hard to hunt. Caps the score and nothing more.
        case conditions
        /// Not huntable here on ANY night — a standing condition of the bank,
        /// not of the weather: a surface weed mat. Caps like `.conditions`,
        /// but it is not "rough tonight", so the priority areas never offer
        /// it as fishy water waiting for a better night.
        case unworkable
    }
    let kind: Kind
    let reason: String
    let cap: Int
}

/// One segment, tonight.
struct SegmentHuntability: Equatable, Identifiable {
    var id: String { segmentId }
    let segmentId: String
    /// 0…100 on the app's existing conditions scale — NOT a percentile and not
    /// a probability of anything.
    let score: Int
    let band: ConditionsBand
    let gates: [HuntabilityGate]
    let contributions: [FactorContribution]
    let confidence: HuntabilityConfidence

    /// Gates that are about danger, not difficulty.
    var safetyGates: [HuntabilityGate] { gates.filter { $0.kind == .safety } }

    /// Not huntable on any night — a solid mat. Static, unlike every other
    /// gate, which is why it alone may move a habitat ranking
    /// (`SectorIntelligence.rankedAmongHuntable`).
    var isUnworkable: Bool { gates.contains { $0.kind == .unworkable } }

    var ruleTrail: [String] {
        gates.map { "GATE (\($0.kind.rawValue)): \($0.reason) — capped at \($0.cap)" }
            + contributions
                .sorted { weightOf($0) > weightOf($1) }
                .map(\.explanation)
    }

    private func weightOf(_ c: FactorContribution) -> Double {
        guard let s = c.outcome.signal else { return -1 }
        return abs(s) * c.weight.value
    }
}

/// How much of tonight could actually be read here. Separate from the score,
/// for the same reason attraction keeps them apart.
struct HuntabilityConfidence: Equatable {
    let coverage: Double
    let evaluatedFactors: Int
    let totalFactors: Int
    let gaps: [FactorGap]
    /// Inputs that were modelled rather than measured. Not a fault — most of
    /// this lake is modelled — but the reader is entitled to know.
    let modelledInputs: [String]

    var band: AttractionConfidence.Band {
        if coverage < 0.5 { return .low }
        if !gaps.isEmpty || !modelledInputs.isEmpty { return .moderate }
        return .high
    }

    var summary: String {
        var parts = ["\(evaluatedFactors)/\(totalFactors) factors evaluated "
                   + "(\(Int((coverage * 100).rounded()))% of weight)"]
        if !modelledInputs.isEmpty {
            parts.append("modelled: " + modelledInputs.joined(separator: ", "))
        }
        return parts.joined(separator: "; ")
    }
}

/// One huntability consideration.
struct HuntabilityFactor {
    let id: String
    let label: String
    let weight: FactorWeight
    let evidenceId: String
    let source: String
    let measurement: FactorMeasurement
    /// What it reads. Declared so a test can assert no ATTRACTION-only input
    /// leaks in, and vice versa.
    let inputs: [String]
    /// Returns 0…1 favourability, or `.unknown`.
    let evaluate: (ShorelineSegment, HuntabilityConditions) -> (FactorOutcome, String)
}

enum HuntabilityEngine {

    /// Below this share of factor weight, tonight cannot be assessed here.
    static let coverageFloor = 0.5

    static let factors: [HuntabilityFactor] = [
        windExposure, waterClarity, lightAndDarkness, precipitation,
        workableShallows, vegetationObstruction,
    ]

    /// Where grass starts to cost anything: below this is open water or
    /// scattered growth, the attraction models' own "scattered" edge.
    static let scatteredNDVI = 0.15
    /// Where a bank stops being workable at all: the strip reads as SOLID mat.
    ///
    /// ABOVE THE ATTRACTION MODELS' "HEAVY MAT" EDGE OF 0.40, because the
    /// index is a MEAN over the whole littoral strip and a strip at 0.40 can be
    /// a mat's edge — which is where a bowfisher works grass. Gating there
    /// removed all 1,285 of Guntersville's start-here banks: every one reads
    /// 0.40 or higher, because the spotted gar model rates vegetation as its
    /// primary habitat factor.
    ///
    /// CALIBRATED ON THE ONE PLACE WITH GROUND TRUTH. Mud Creek, a mat Michael
    /// drove over in August, has a median of +0.58. At 0.55 it stayed the top
    /// area on 4.8 mi of pockets inside the mat.
    ///
    /// ON ITS OWN THIS LINE LEFT SPOTTED GAR WITH NO TOP AREA AT ALL. Its
    /// model rates vegetation as its primary habitat factor, more is better,
    /// and Prime is the top 10% of the lake — so Prime was the mats, and a
    /// rule that a mat cannot be hunted left nothing Prime that could. That is
    /// fixed in the ranking, not here: habitat is ranked among the water that
    /// can be hunted (`SectorIntelligence.rankedAmongHuntable`).
    static let unworkableMatNDVI = 0.50
    /// Poor on the app's band scheme, so a matted bank can never be "Fair".
    static let unworkableMatCap = 30

    static func assess(segment: ShorelineSegment,
                       conditions: HuntabilityConditions) -> SegmentHuntability {
        var contributions: [FactorContribution] = []
        var sum = 0.0, evaluatedWeight = 0.0, gaps: [FactorGap] = []
        var modelled: [String] = []

        for f in factors {
            let (outcome, detail) = f.evaluate(segment, conditions)
            contributions.append(FactorContribution(
                factorId: f.id, label: f.label, outcome: outcome, weight: f.weight,
                evidenceId: f.evidenceId, source: f.source,
                measurement: f.measurement, detail: detail))
            if let fav = favourability(outcome) {
                sum += fav * f.weight.value
                evaluatedWeight += f.weight.value
            } else if case .unknown(let gap) = outcome {
                gaps.append(gap)
            }
            if case .modelled(let what) = f.measurement, outcome.isEvaluated {
                modelled.append(what)
            }
        }

        let total = factors.reduce(0) { $0 + $1.weight.value }
        let coverage = total > 0 ? evaluatedWeight / total : 0
        // Unknown factors are DROPPED and the remaining weight renormalised —
        // the same rule as attraction, and for the same reason: a missing
        // vegetation layer is not an obstructed bank.
        var score = evaluatedWeight > 0
            ? Int((sum / evaluatedWeight * 100).rounded())
            : 50

        let gates = self.gates(for: segment, conditions: conditions)
        for gate in gates { score = min(score, gate.cap) }

        return SegmentHuntability(
            segmentId: segment.id, score: score, band: ConditionsBand(score: score),
            gates: gates, contributions: contributions,
            confidence: HuntabilityConfidence(
                coverage: coverage,
                evaluatedFactors: contributions.filter { $0.outcome.isEvaluated }.count,
                totalFactors: factors.count, gaps: gaps,
                modelledInputs: modelled))
    }

    static func assess(segments: [ShorelineSegment],
                       conditions: HuntabilityConditions) -> [SegmentHuntability] {
        segments.map { assess(segment: $0, conditions: conditions) }
    }

    // MARK: Gates

    /// Safety caps. A gate limits the score and keeps its reason; it does not
    /// quietly subtract, because a user who is told "Fair" deserves to know it
    /// is Fair because there is a severe thunderstorm warning out.
    static func gates(for segment: ShorelineSegment,
                      conditions: HuntabilityConditions) -> [HuntabilityGate] {
        var out: [HuntabilityGate] = []
        if let alert = conditions.severeAlert {
            out.append(HuntabilityGate(
                kind: .safety,
                reason: "Active severe weather: \(alert). Open water in a small boat at "
                      + "night is the wrong place to be.", cap: 10))
        }
        if let wind = conditions.effectiveWindMph, wind >= 25 {
            out.append(HuntabilityGate(
                kind: .safety,
                reason: "\(Int(wind)) mph wind — a small boat should not be working open "
                      + "water at night.", cap: 25))
        }
        // A chop gate, and it is per-segment — which is the whole reason Phase 7
        // exists. The lake-wide engine can gate on 25 mph across the reservoir;
        // only this one can say that 18 mph is unworkable on THIS bank and fine
        // on the one across the creek.
        //
        // Without it, one bad primary factor out of four left a bank with two
        // miles of whitecaps upwind scoring "Good" because the water was clear
        // and the moon was down. You cannot shoot what you cannot see, however
        // dark it is.
        if let wind = conditions.effectiveWindMph {
            let fetch = conditions.windFromDeg
                .flatMap { segment.upwindFetchM(windFromDeg: $0) } ?? segment.maxFetchM
            let chop = chopIndex(windMph: wind, fetchM: fetch)
            if chop >= 0.7 {
                out.append(HuntabilityGate(
                    kind: .conditions,
                    reason: "\(Int(wind)) mph across "
                          + "\(SectorUnits.distance(metres: fetch)) of open water — this "
                          + "bank is whitecapped whatever else tonight is doing.",
                    cap: 45))
            }
        }
        // A HEAVY MAT IS UNWORKABLE, whatever tonight is doing. A fish under
        // topped-out grass cannot be seen or shot, and a hull cannot be run
        // through it. Mud Creek ranked #1 on Guntersville on the strength of
        // exactly this mat — 92% of its bank reads heavy on Sentinel-2 — which
        // Michael drove over in August: "so thick you could go out there and
        // play football" (2026-09-25). The mat IS gar habitat, and attraction
        // keeps saying so; this is the half that says you cannot hunt it.
        if segment.vegetationStatus == "classified", segment.vegetationSource != nil,
           let ndvi = segment.vegetationIndex, ndvi >= unworkableMatNDVI {
            let seen = segment.vegetationObservedOn.map { ", seen \($0)" } ?? ""
            out.append(HuntabilityGate(
                kind: .unworkable,
                reason: "Solid surface mat (NDVI \(String(format: "%+.2f", ndvi))\(seen))"
                      + " — fish under it cannot be seen or shot, and a boat cannot be "
                      + "run through it.",
                cap: unworkableMatCap))
        }
        if !segment.restrictions.isEmpty {
            out.append(HuntabilityGate(
                kind: .safety,
                reason: "Access restricted here: "
                      + segment.restrictions.joined(separator: ", "), cap: 20))
        }
        return out
    }

    // MARK: Factors

    /// THE spatial factor, and the reason Phase 7 is per-segment at all.
    ///
    /// Chop is wind ACROSS WATER. 15 mph with 150 m of fetch behind it is a
    /// ripple; the same 15 mph with 5 km behind it is a whitecapped bank you
    /// cannot see into and cannot hold a boat against. The lake-wide conditions
    /// engine has one wind number for the whole reservoir and no way to tell
    /// those apart.
    static let windExposure = HuntabilityFactor(
        id: "windExposure",
        label: "Wind exposure and chop",
        weight: .primary,
        evidenceId: "huntability|windFetch",
        source: "Fetch — over-water distance upwind — is the standard control on "
              + "wave development alongside wind speed and duration; a lee bank under "
              + "the same wind stays workable",
        measurement: .measured("over-water distance in 16 compass sectors, measured "
                             + "against the NHD waterbody at build time"),
        inputs: ["fetchByBearingM", "maxFetchM"],
        evaluate: { segment, c in
            guard let wind = c.effectiveWindMph else {
                return (.unknown(.noDataSource("no wind reading")), "wind unknown")
            }
            guard let from = c.windFromDeg else {
                // Wind speed without direction cannot be localised. Fall back
                // to the segment's worst exposure and SAY that it is the worst
                // case rather than the actual one.
                let worst = segment.maxFetchM
                let chop = chopIndex(windMph: wind, fetchM: worst)
                return (.supports(1 - chop),
                        "\(Int(wind)) mph, direction unknown — worst-case exposure used "
                        + "(\(SectorUnits.distance(metres: worst)) of open water at this "
                        + "segment's most exposed bearing)")
            }
            guard let fetch = segment.upwindFetchM(windFromDeg: from) else {
                return (.unknown(.noDataSource("no fetch measured for this segment")),
                        "fetch unavailable")
            }
            let chop = chopIndex(windMph: wind, fetchM: fetch)
            let dir = compass(from)
            if fetch < 300 {
                return (.supports(1 - chop),
                        "\(Int(wind)) mph from the \(dir) with only "
                        + "\(SectorUnits.distance(metres: fetch)) of open water upwind — "
                        + "a lee bank")
            }
            return (.supports(1 - chop),
                    "\(Int(wind)) mph from the \(dir) across "
                    + "\(SectorUnits.distance(metres: fetch)) of open water")
        })

    /// How far a light reaches into the water. The single biggest control on
    /// whether a bowfisher can see a fish at all.
    static let waterClarity = HuntabilityFactor(
        id: "waterClarity",
        label: "Water clarity",
        weight: .primary,
        evidenceId: "huntability|clarity",
        source: "Bowfishing is sight fishing; the existing conditions engine already "
              + "scores clarity in feet of sightline, and records that algal water "
              + "costs the sightline roughly twice as fast as the same reading of "
              + "sediment",
        measurement: .modelled("clarity is modelled from rain decay and turbidity for "
                             + "most of this lake"),
        inputs: ["clarityFt", "turbidityType", "canonicalClarity"],
        evaluate: { seg, c in
            // Stage 4 A/B: this bank's own canonical clarity. Unsupported is
            // unknown — never muddy, never clear, never a stand-in number.
            if let cc = c.canonicalClarity {
                let b = cc.bank(lat: seg.anchorLat, lon: seg.anchorLon)
                guard b.supported, let ft = b.ft else {
                    return (.unknown(.noDataSource("no current clarity here: \(b.why)")),
                            "clarity unknown here (\(b.why))")
                }
                let favourability = max(0, min(1, (ft - 0.5) / 3.5))
                return (.supports(favourability),
                        String(format: "%.1f ft of sightline", ft)
                            + " (satellite-derived, \(b.confidence.label.lowercased()) confidence)")
            }
            guard let ft = c.clarityFt, c.clarityOrigin.isAvailable else {
                return (.unknown(.noDataSource(
                    "no clarity reading and no model output for tonight")),
                        "clarity unknown")
            }
            // Algal water kills the sightline about twice as fast, per the
            // existing engine's clarity note.
            let effective = c.turbidityType == .algal ? ft / 2 : ft
            let favourability = max(0, min(1, (effective - 0.5) / 3.5))
            let origin = c.clarityOrigin.isMeasured ? "measured" : "modelled"
            return (.supports(favourability),
                    String(format: "%.1f ft of sightline", ft) + " (\(origin))"
                    + (c.turbidityType == .algal ? ", algal — halved" : ""))
        })

    /// Darkness is the point: a bowfishing light works against a dark
    /// background, and a bright moon under a clear sky costs contrast.
    static let lightAndDarkness = HuntabilityFactor(
        id: "lightAndDarkness",
        label: "Darkness and moon",
        weight: .supporting,
        evidenceId: "huntability|darkness",
        source: "The existing conditions engine scores darkness and moon as a first-"
              + "class factor; cloud cover mutes a bright moon",
        measurement: .modelled("moon illumination is computed; cloud cover is forecast"),
        inputs: ["moonIlluminationPct", "cloudCoverPct"],
        evaluate: { _, c in
            guard let moon = c.moonIlluminationPct else {
                return (.unknown(.noDataSource("no moon phase for tonight")),
                        "moon unknown")
            }
            let cloud = (c.cloudCoverPct ?? 0) / 100
            // Cloud mutes the moon rather than replacing it.
            let effectiveMoon = (moon / 100) * (1 - 0.7 * cloud)
            return (.supports(1 - effectiveMoon),
                    "\(Int(moon))% moon"
                    + (c.cloudCoverPct.map { ", \(Int($0))% cloud" } ?? ""))
        })

    /// Rain on the surface ends a sightline as effectively as mud in the water.
    static let precipitation = HuntabilityFactor(
        id: "precipitation",
        label: "Rain and surface disturbance",
        weight: .supporting,
        evidenceId: "huntability|precipitation",
        source: "Rain dimples the surface and scatters a bowfishing light; the "
              + "conditions engine already treats active precipitation as a seeability "
              + "cost rather than a fish-side one",
        measurement: .modelled("forecast precipitation for the hour"),
        inputs: ["precipitationInchNow"],
        evaluate: { _, c in
            guard let p = c.precipitationInchNow else {
                return (.unknown(.noDataSource("no precipitation reading")),
                        "precipitation unknown")
            }
            if p <= 0.001 { return (.supports(1), "dry") }
            let cost = min(1, p / 0.15)
            return (.supports(1 - cost),
                    String(format: "%.2f in of rain falling", p))
        })

    /// Somewhere to work. Bowfishing happens over water you can see the bottom
    /// of and run a boat across.
    ///
    /// Reads the same depth field Phase 6 does, and that is fine — the SAME
    /// measurement answers two different questions. Attraction asks whether the
    /// depth suits spawning; huntability asks whether a light reaches the
    /// bottom and a hull clears it. Neither result touches the other.
    static let workableShallows = HuntabilityFactor(
        id: "workableShallows",
        label: "Workable shallow water",
        weight: .primary,
        evidenceId: "huntability|access",
        source: "A bowfisher works water shallow enough to see into and wide enough to "
              + "run; the 2.74 m navigation contour is the only depth boundary this "
              + "lake has",
        measurement: .measured("USACE 2007 Inland ENC contour and the derived littoral "
                             + "band width"),
        inputs: ["depthStatus", "depthClass", "littoralOffshoreCapM",
                 "littoralLateralBound"],
        evaluate: { segment, _ in
            switch segment.depthStatus {
            case .unavailable:
                return (.unknown(.noDataSource("no charted depth reaches this shoreline")),
                        "depth unavailable")
            case .classified:
                switch segment.depthClass {
                case .shallow:
                    // How much water there is to work, from the offshore cap —
                    // NOT from polygon area, which a capped island would inflate.
                    let workable = max(0, min(1, segment.littoralOffshoreCapM / 200))
                    return (.supports(0.6 + 0.4 * workable),
                            "inside the 2.74 m contour with "
                            + "\(SectorUnits.distance(metres: segment.littoralOffshoreCapM))"
                            + " of workable band")
                case .deep:
                    return (.detracts(0.6),
                            "outside the 2.74 m contour — a light may not reach bottom")
                case .unknown:
                    return (.unknown(.noDataSource("depth class not resolved")),
                            "depth class unknown")
                }
            }
        })

    /// Weed mats hide fish and stop arrows.
    ///
    /// Read from the Sentinel-2 NDVI the attraction models already use. It was
    /// written before that layer existed and returned unknown on every bank —
    /// and then kept returning unknown after the layer arrived, so the
    /// thickest grass on the lake counted for a bank and never against it.
    ///
    /// Grass is not the enemy: a bank that is part open water is edges and
    /// holes, which is where a bowfisher works grass, and costs only a
    /// little. A mat is the gate in `gates(for:)`, which caps the score; this
    /// factor carries the same reading into the weighted score so the
    /// in-between is graded rather than switched.
    ///
    /// Standing timber would belong here too, and still has no layer.
    static let vegetationObstruction = HuntabilityFactor(
        id: "vegetationObstruction",
        label: "Vegetation obstruction",
        weight: .supporting,
        evidenceId: "huntability|vegetation",
        source: "Surface weed mats and standing timber obstruct both the sightline and "
              + "the shot",
        measurement: .modelled("Sentinel-2 NDVI over the littoral polygon — "
                             + "surface-reaching vegetation only"),
        inputs: ["vegetationStatus", "vegetationSource", "vegetationIndex",
                 "vegetationObservedOn"],
        evaluate: { segment, _ in
            guard segment.vegetationStatus == "classified",
                  segment.vegetationSource != nil,
                  let ndvi = segment.vegetationIndex else {
                return (.unknown(.noDataSource(
                    "no vegetation survey or imagery derivation has been ingested; an "
                    + "unobstructed bank and an unsurveyed one look identical here")),
                        "vegetation unknown")
            }
            let reading = "NDVI \(String(format: "%+.2f", ndvi))"
                + (segment.vegetationObservedOn.map { ", seen \($0)" } ?? "")
            switch ndvi {
            case ..<scatteredNDVI:
                return (.supports(1.0), "open or scattered grass — \(reading)")
            case ..<unworkableMatNDVI:
                // Graded: the more of the strip is mat, the less of it is edge.
                let matShare = (ndvi - scatteredNDVI) / (unworkableMatNDVI - scatteredNDVI)
                return (.supports(1.0 - 0.6 * matShare),
                        "grass with open water through it — edges and holes to work; "
                        + reading)
            default:
                return (.detracts(0.9), "solid surface mat — \(reading)")
            }
        })

    // MARK: Helpers

    /// Huntability reads a `FactorOutcome` differently from attraction, and the
    /// difference is not cosmetic.
    ///
    /// Attraction weighs evidence FOR and AGAINST a hypothesis, so its scale
    /// runs −1…1 around a neutral middle. Huntability measures a CONDITION you
    /// either have or do not: 1.8 ft of sightline is 1.8 ft, not "weak evidence
    /// for clarity". Passing it through attraction's −1…1 remap floored every
    /// factor at 0.5 and put 6,095 of 6,504 Guntersville segments at Prime on a
    /// 16 mph night with under two feet of visibility — a number that was
    /// arithmetically consistent and obviously false.
    static func favourability(_ outcome: FactorOutcome) -> Double? {
        switch outcome {
        case .supports(let v): return max(0, min(1, v))
        case .detracts(let v): return max(0, min(1, 1 - v))
        case .neutral:         return 0.5
        case .unknown:         return nil
        }
    }

    /// 0 (glass) … 1 (unworkable). Wind and fetch together, because neither
    /// alone says anything: 20 mph across 100 m is a ripple, 10 mph across
    /// 5 km is a chop you cannot see through.
    static func chopIndex(windMph: Double, fetchM: Double) -> Double {
        guard windMph > 3 else { return 0 }
        return min(1, windFactor(windMph: windMph) * fetchFactor(fetchM: fetchM))
    }

    /// Chop separates cleanly into a term that belongs to the BANK and a term
    /// that belongs to the HOUR, and the map needs them apart.
    ///
    /// The exposure ribbon used to carry a finished `chop` per segment, which
    /// meant the whole 3.9 MB shoreline had to be re-staged and re-parsed by
    /// Mapbox every time the wind moved. A GeoJSON source is blank while it
    /// re-parses, so scrubbing the forecast left the bank shading absent in
    /// seven frames out of eight. The fetch term never changes, so it is baked
    /// into the geometry once; the wind term is one number per frame and rides
    /// in the layer's colour expression, which costs no reload at all.
    ///
    /// `chopIndex` is written in terms of both, so the two paths cannot drift.
    static func fetchFactor(fetchM: Double) -> Double {
        min(1, (fetchM / 2_000).squareRoot())
    }

    static func windFactor(windMph: Double) -> Double {
        min(1, max(0, (windMph - 3) / 17))
    }

    static func compass(_ deg: Double) -> String {
        let names = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
                     "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
        let n = (deg.truncatingRemainder(dividingBy: 360) + 360)
            .truncatingRemainder(dividingBy: 360)
        return names[Int((n / 22.5).rounded()) % 16]
    }
}
