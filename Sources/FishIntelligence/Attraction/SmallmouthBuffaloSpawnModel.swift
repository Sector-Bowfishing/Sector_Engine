//
//  SmallmouthBuffaloSpawnModel.swift
//  Sector — Fish Intelligence, Phase 6 (Fish Attraction, v1)
//
//  The only attraction model in the app, and deliberately so.
//
//  It answers one question — where on Guntersville is a smallmouth buffalo
//  more likely to be worth looking at WHILE THE POPULATION IS IN ITS SPAWNING
//  STATE — and it refuses every other question, including the same question
//  about the same species in July.
//
//  WHY ONLY THE RUN. Not scope discipline; evidence. The USFWS habitat model
//  for this species says that outside the spawning run smallmouth buffalo show
//  "no heavy seasonal concentration or movement" and sit at "relatively uniform
//  densities at all depths along the bottom". A ranking of a uniform
//  distribution is a ranking of noise. The run is the exception the same
//  document names, and it is the only part of the year this model claims.
//
//  EVERY FACTOR BELOW COMES FROM ONE SOURCE: Edwards & Twomey (1982),
//  FWS/OBS-82/10.13, whose reservoir spawning sentence rests on Wrenn (1968) —
//  the Wheeler Reservoir study that is the single directly-transferable piece
//  of evidence this project has, and the same one that gates the biological
//  state. The state and the habitat therefore rest on the same drainage.
//
//  WHAT IS NOT HERE:
//
//  No substrate preference. The model states outright that spawning "will occur
//  over virtually any type of bottom". Inventing a substrate class from
//  "benthic feeder" would be exactly the kind of plausible fabrication this
//  project exists to refuse, and the source explicitly forecloses it.
//
//  No littoral area. `littoralAreaM2` is read by nothing here, and a test
//  asserts it. A capped island ring and an open bank would otherwise differ by
//  a polygon's size rather than by anything a fish cares about — and the
//  official model's own littoral-area variable is a WHOLE-RESERVOIR ratio, not
//  a per-segment area, so it would not transfer to a segment even if it were
//  safe to use.
//
//  No huntability. Wind, moon, clarity and boat access decide whether a place
//  can be hunted tonight. This file decides whether fish have reason to be
//  there. Mixing them produces a number that cannot be debugged.
//

import Foundation

enum SmallmouthBuffaloSpawnModel: AttractionModel {

    static let speciesId = "smallmouth_buffalo"
    static let relationshipId = "smallmouth_buffalo|spawningHabitat|adult"
    /// The state this model is valid in, and the only one.
    static let validState: BiologicalState = .spawn
    /// The protocol's plural form. Kept alongside `validState` because a
    /// dozen call sites and tests name the singular, and renaming them would
    /// be a bigger diff than the fact deserves.
    static let validStates: Set<BiologicalState> = [validState]
    static let whereToLook = "Spawning run: shallow backwaters up the creeks, around "
        + "flooded cover."

    private static let hsi =
        "Edwards & Twomey (1982), FWS/OBS-82/10.13, citing Wrenn (1968), Moody (1970) "
      + "and Padilla (1972)"

    /// Guntersville's one depth layer is the 2.74 m (9 ft) USACE navigation
    /// contour. The spawning band the evidence gives is 1.2–6.1 m. The contour
    /// falls INSIDE that band, which is the most consequential fact in this
    /// file: "shallow" is confidently inside the band, and "deep" is
    /// 2.74 m-to-anything, which may be prime spawning water or a 15 m channel.
    static let contourM = 2.74
    static let spawnBandLowM = 1.2
    static let spawnBandHighM = 6.1

    static let factors: [AttractionFactor] = [
        embayment, depthBandSuitability, spawningCover, lowCurrentProxy,
    ]

    static var totalWeight: Double { factors.reduce(0) { $0 + $1.weight.value } }

    /// Factors that MUST be evaluable before a segment can be placed at all.
    ///
    /// These two are the source's own sentence about reservoir spawning —
    /// embayments, and 1.2–6.1 m — and they are required for a reason found the
    /// hard way. Averaging over only the factors that could be evaluated lets
    /// IGNORANCE PROMOTE: a segment past the 2.74 m contour drops its depth
    /// factor, and what remains is renormalised, so an unmeasured bank scored
    /// HIGHER than a charted spawning flat in the first validation run.
    ///
    /// The fix is not to score the gap. It is to refuse to place the segment,
    /// the same way Phase 5 refuses a state whose boundary is unpublished.
    static let requiredFactorIds: Set<String> = ["embayment", "depthBandSuitability"]

    // MARK: F1 — embayment and tributary association

    /// "In reservoirs, spawning occurs in embayments and along recently flooded
    /// shorelines." Also: found in "upstream headwaters of reservoirs,
    /// adjoining inflowing streams", and frequenting "pools, creekmouths and
    /// backwaters".
    ///
    /// Always evaluable — every segment knows its basin and its distance to a
    /// tributary — which makes it the backbone of the ranking.
    static let embayment = AttractionFactor(
        id: "embayment",
        label: "Embayment and tributary association",
        weight: .primary,
        relationshipId: relationshipId,
        source: "\(hsi): spawning in reservoirs occurs in embayments and along recently "
              + "flooded shorelines; the species is also found in upstream headwaters "
              + "of reservoirs and adjoining inflowing streams",
        measurement: .measured("USGS NHD high-resolution flowlines and waterbody; "
                             + "basin class and tributary association are derived "
                             + "geometry, not estimates"),
        inputs: ["basinClass", "tributaryId", "distanceToTributaryM", "lakeRegion"],
        evaluate: { segment, _ in
            switch segment.basinClass {
            case .largeTributaryArm:
                let d = segment.distanceToTributaryM
                // Inside a large arm. Closer to the creek's own channel is
                // more embayment-like; the far end of a big arm is effectively
                // open water again.
                let near = d.map { max(0, min(1, 1 - $0 / 3_000)) } ?? 0.6
                return (.supports(0.6 + 0.4 * near),
                        "in a large tributary arm"
                        + (d.map { ", \(SectorUnits.distance(metres: $0)) from its channel" } ?? ""))
            case .minorTributary:
                let d = segment.distanceToTributaryM
                let near = d.map { max(0, min(1, 1 - $0 / 3_000)) } ?? 0.5
                return (.supports(0.4 + 0.3 * near), "in a minor tributary embayment")
            case .mainstem:
                // Not a refusal — mainstem shoreline is where the species
                // spends the rest of its year — but it is not what the source
                // describes for the run.
                return (.detracts(0.5),
                        "mainstem shoreline, which the evidence does not associate "
                        + "with the run")
            case .unknown:
                return (.unknown(.noDataSource("basin class was never resolved for this "
                                             + "segment")), "basin class unknown")
            }
        })

    // MARK: F2 — depth-band suitability

    /// "…at depths of approximately 1.2–6.1 m."
    ///
    /// ONE FACTOR, NOT TWO. v1 had a second, additive "reach across the band"
    /// factor keyed on distance to the contour — but that is the SAME sentence
    /// of the SAME source read a second time, and no source describes
    /// proximity to the deeper half of the band as a preference in its own
    /// right. Scoring it separately counted one piece of evidence twice.
    ///
    /// Reach is kept, as a REFINEMENT INSIDE this factor. A confirmed-shallow
    /// bank supports at 0.75 on its own; how much of the 1.2–6.1 m band it
    /// plausibly spans moves it between 0.75 and 1.0. That is a statement about
    /// how much of the cited band is present, not a second claim about fish.
    ///
    /// The honest half is still the `deep` case. A segment outside the 2.74 m
    /// contour is NOT unsuitable — most of the stated band lies outside that
    /// contour. It is unmeasured, and it says so.
    static let depthBandSuitability = AttractionFactor(
        id: "depthBandSuitability",
        label: "Spawning depth band (1.2–6.1 m / 4–20 ft)",
        weight: .primary,
        relationshipId: relationshipId,
        source: "\(hsi): reservoir spawning at depths of approximately 1.2–6.1 m",
        measurement: .measured("USACE 2007 Inland ENC hydrographic survey — a single "
                             + "2.74 m contour, which falls inside the cited band"),
        inputs: ["depthStatus", "depthClass", "depthSource", "distanceToDeepWaterM"],
        evaluate: { segment, _ in
            switch segment.depthStatus {
            case .unavailable:
                return (.unknown(.noDataSource("no charted depth reaches this shoreline; "
                                             + "the USACE survey does not cover it")),
                        "depth unavailable")
            case .classified:
                switch segment.depthClass {
                case .shallow:
                    guard let d = segment.distanceToDeepWaterM else {
                        return (.supports(0.75),
                                "inside the 2.74 m contour, within the stated "
                                + "1.2–6.1 m band; reach across the band not derived")
                    }
                    // Reach refines the same claim; it never stands alone.
                    let reach = max(0, min(1, 1 - d / 400))
                    return (.supports(0.75 + 0.25 * reach),
                            "inside the 2.74 m contour, within the stated 1.2–6.1 m "
                            + "band; deeper water \(SectorUnits.distance(metres: d)) "
                            + "away, so it spans "
                            + (reach > 0.5 ? "more" : "less")
                            + " of the band")
                case .deep:
                    // The single most important line in this file.
                    return (.unknown(.notResolvedByLayer(
                        "the only depth layer is one 2.74 m contour and the spawning "
                        + "band runs to 6.1 m, so 'deep' spans prime spawning water and "
                        + "open channel alike")),
                            "outside the 2.74 m contour — unmeasured, not unsuitable")
                case .unknown:
                    return (.unknown(.noDataSource("depth class not resolved")),
                            "depth class unknown")
                }
            }
        })

    // MARK: F4 — spawning cover

    /// "…show a preference for spawning over vegetation and submerged objects
    /// when available."
    ///
    /// ALWAYS UNKNOWN ON THIS LAKE, and it is in the model precisely because it
    /// is. Guntersville has no vegetation layer and no substrate layer, so
    /// every segment returns the same gap — which caps confidence lake-wide
    /// and keeps a real, cited habitat preference visible instead of letting
    /// its absence pass for absence of importance.
    ///
    /// Note what it does NOT read: substrate class. The source says spawning
    /// occurs over virtually any bottom, so there is nothing to prefer.
    static let spawningCover = AttractionFactor(
        id: "spawningCover",
        label: "Vegetation and submerged objects",
        weight: .supporting,
        relationshipId: relationshipId,
        source: "\(hsi): eggs are scattered over all bottom types, with a preference for "
              + "spawning over vegetation and submerged objects when available",
        measurement: .modelled("Sentinel-2 NDVI over the littoral polygon; "
                             + "surface-reaching vegetation only"),
        inputs: ["vegetationStatus", "vegetationSource", "vegetationIndex"],
        evaluate: { segment, _ in
            guard segment.vegetationStatus == "classified",
                  segment.vegetationSource != nil,
                  let ndvi = segment.vegetationIndex else {
                return (.unknown(.noDataSource(
                    "no vegetation survey or imagery derivation has been ingested for "
                    + "this lake; substrate is not a substitute, because the evidence "
                    + "records no substrate preference at all")),
                        "vegetation unknown")
            }
            // READ, REPORTED, AND DELIBERATELY NOT SCORED — YET.
            //
            // Scoring it re-ordered the lake, and the regression tests caught
            // exactly why. This factor is not in `requiredFactorIds`, and the
            // vegetation layer covers 65.8% of segments. So a bank WITH a
            // reading is averaged over four factors and a bank WITHOUT one is
            // averaged over three and renormalised — which is the
            // ignorance-promotes bug this file already learned the hard way
            // on depth, in the comment on `requiredFactorIds`.
            //
            // The measurements: rank correlation against the v1 baseline fell
            // to 0.80 (floor 0.90), and top-200 overlap under weight
            // perturbation collapsed to 0.62 (floor 0.80). A ranking that
            // moves that much when a SUPPORTING weight is nudged is a ranking
            // being carried by a factor half the lake cannot answer.
            //
            // The two honest exits are full coverage, or making it required
            // and refusing half the lake. Neither is available today, and the
            // source calls this a preference "when available" rather than a
            // condition — so the value is shown to the user and kept out of
            // the mean. Grass carp is the opposite case: there vegetation IS
            // required, so no segment is ever scored without it and the
            // asymmetry cannot arise.
            let word: String
            switch ndvi {
            case ..<0.00:  word = "open water"
            case ..<0.15:  word = "scattered"
            case ..<0.40:  word = "vegetated"
            default:       word = "heavy mat"
            }
            return (.unknown(.notResolvedByLayer(
                        "vegetation covers 65.8% of this lake, and scoring a "
                      + "non-required factor at partial coverage promotes the "
                      + "segments that have no reading")),
                    "\(word) — NDVI \(String(format: "%+.2f", ndvi))"
                    + (segment.vegetationObservedOn.map { ", seen \($0)" } ?? "")
                    + ", shown but not scored")
        })

    // MARK: F4 — low-current exposure, by proxy

    /// "In rivers, spawning usually occurs in areas with very little current
    /// (≤20 cm/sec), such as backwaters, marshes and pools." Riverine, and
    /// extended to reservoirs by the source's own authors — hence supporting.
    ///
    /// LOCAL CURRENT IS NOT MEASURED ANYWHERE ON THIS LAKE. What this factor
    /// reads is distance from the dredged navigation channel, which is a
    /// stand-in and is declared as one: `FactorMeasurement.proxy`, so the
    /// caveat is appended to the explanation the user actually reads rather
    /// than living in a comment. A segment 1,500 m from the channel may still
    /// sit in a wind-driven seiche or a generation pulse, and nothing here
    /// would know.
    static let lowCurrentProxy = AttractionFactor(
        id: "lowCurrentProxy",
        label: "Low-current exposure (proxy)",
        weight: .supporting,
        relationshipId: relationshipId,
        source: "\(hsi): spawning occurs in areas with very little current (≤20 cm/sec) "
              + "such as backwaters, marshes and pools",
        measurement: .proxy(for: "local current velocity",
                            note: "current velocity is not measured anywhere on this "
                                + "lake; this reads distance from the dredged "
                                + "navigation channel instead"),
        inputs: ["distanceToChannelM"],
        evaluate: { segment, _ in
            let d = segment.distanceToChannelM
            if d <= 0 {
                return (.unknown(.noDataSource("no channel centerline distance")),
                        "distance to channel unknown")
            }
            let away = max(0, min(1, d / 1_500))
            if away < 0.15 {
                return (.detracts(1 - away),
                        "\(SectorUnits.distance(metres: d)) from the main channel, where "
                        + "current is more likely — not a current reading")
            }
            return (.supports(away),
                    "\(SectorUnits.distance(metres: d)) off the main channel — inferred "
                    + "shelter, not a current reading")
        })
}
