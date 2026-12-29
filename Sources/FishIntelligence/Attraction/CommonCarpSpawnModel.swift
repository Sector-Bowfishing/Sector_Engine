//
//  CommonCarpSpawnModel.swift
//  Sector — Fish Intelligence, Phase 6
//
//  Common carp, spawning. The best-specified habitat statement in the entire
//  knowledge base, and it had no model.
//
//  THE EVIDENCE IS UNUSUALLY CONCRETE. Most habitat claims Sector holds are
//  associations — "found in vegetated water", "uses open water". This one gives
//  a depth, a cover type and a hydraulic condition, and it is `.verified`:
//
//      "Reproduction May–June at 18–23°C, in water under 1.8 m over aquatic or
//       flooded terrestrial vegetation in calm or slow water."
//       — New Jersey Div. Fish & Wildlife, citing Swee & McCrimmon (1966),
//         Jester (1974), Edwards & Twomey (1982)
//
//  Corroborated twice regionally: Etnier & Starnes record spring spawning in
//  "shallow weedy or flooded margins"; Ross records it for southern waters "in
//  shallow vegetated habitat". Three sources, one habitat description, no
//  disagreement — which is rarer here than it sounds.
//
//  SPAWNING ONLY, AND THAT IS DELIBERATE. `postSpawn` is not covered. Nothing
//  in the base describes where a common carp goes after it spawns, and the one
//  thing that IS recorded about this species' non-spawning behaviour — whether
//  it moves shallow at night — is `.conflicting`, the strongest refusal in the
//  evidence vocabulary. A model spanning `postSpawn` would be extending the
//  spawning description into water the sources never looked at.
//
//  THE 1.8 M FIGURE CANNOT BE READ DIRECTLY. Guntersville's only depth layer is
//  the 2.74 m USACE navigation contour. Inside it is "under 2.74 m", which
//  contains "under 1.8 m" and a metre of water that is not it. The factor says
//  so, in `.proxy`, and the confidence band carries it.
//
//  WHAT THE CALENDAR IN THAT QUOTE IS WORTH HERE: NOTHING. "May–June" is New
//  Jersey, and Swee & McCrimmon's own seasons were Ontario. The knowledge base
//  records this explicitly — "CALENDAR DOES NOT TRANSFER" — and this model
//  reads no date. The state engine decides when it is spawning, from the
//  temperature bound Swee & McCrimmon state AS a bound.
//

import Foundation

enum CommonCarpSpawnModel: AttractionModel {

    static let speciesId = "common_carp"
    static let spawnRelationship = "common_carp|waterTempF|adult"
    static let turbidityRelationship = "common_carp|turbidityFNU|all"

    /// Spawning only. See the header.
    static let validStates: Set<BiologicalState> = [.spawn]
    static let whereToLook = "Spawning: shallow, weedy or flooded margins in calm water."

    private static let njSource =
        "New Jersey Div. Fish & Wildlife, citing Swee & McCrimmon (1966), Jester (1974) "
      + "and Edwards & Twomey (1982): reproduction in water under 1.8 m over aquatic or "
      + "flooded terrestrial vegetation, in calm or slow water"
    private static let etnier =
        "Etnier & Starnes: spring spawning in shallow weedy or flooded margins"
    private static let ross =
        "Ross: spring spawning in southern waters, in shallow vegetated habitat"

    static let factors: [AttractionFactor] = [spawningVegetation, shallowWater, calmWater]

    static var totalWeight: Double { factors.reduce(0) { $0 + $1.weight.value } }

    /// BOTH VEGETATION AND DEPTH ARE REQUIRED, which is stricter than any
    /// other model here and matches how specific the source is. "Under 1.8 m
    /// over vegetation in calm water" is a conjunction, not a weighted blend:
    /// a deep weed bed and a bare shallow flat each fail it, and scoring
    /// either on the factors that happen to be available would rank a segment
    /// the source excludes.
    static let requiredFactorIds: Set<String> = ["spawningVegetation", "shallowWater"]

    // MARK: F1 — spawning vegetation

    static let spawningVegetation = AttractionFactor(
        id: "spawningVegetation",
        label: "Vegetated or flooded margin",
        weight: .primary,
        relationshipId: spawnRelationship,
        source: "\(njSource). \(etnier). \(ross).",
        measurement: .modelled("Sentinel-2 NDVI over the littoral polygon. Reads "
                             + "surface-reaching aquatic vegetation; FLOODED TERRESTRIAL "
                             + "vegetation, which the source names equally, is not "
                             + "distinguishable from it here and on a drawn-down pool is "
                             + "not there to see at all"),
        inputs: ["vegetationStatus", "vegetationIndex", "vegetationObservedOn"],
        evaluate: { segment, _ in
            guard segment.vegetationStatus == "classified",
                  let ndvi = segment.vegetationIndex else {
                return (.unknown(.noDataSource(
                    "no vegetation layer reaches this stretch, and the cover type is "
                    + "named in all three sources — this is not a segment with average "
                    + "cover, it is one Sector cannot place.")),
                        "vegetation unknown")
            }
            let signal: Double, word: String
            switch ndvi {
            case ..<0.00:  signal = 0.00; word = "bare open water"
            case ..<0.15:  signal = 0.25; word = "scattered cover"
            case ..<0.40:  signal = 0.80; word = "weedy margin"
            default:       signal = 1.00; word = "heavy weed"
            }
            return (.supports(signal),
                    "\(word) — NDVI \(String(format: "%+.2f", ndvi))"
                    + (segment.vegetationObservedOn.map { ", seen \($0)" } ?? ""))
        })

    // MARK: F2 — shallow water

    static let shallowWater = AttractionFactor(
        id: "shallowWater",
        label: "Under the spawning depth",
        weight: .primary,
        relationshipId: spawnRelationship,
        source: "\(njSource) — the depth is stated as a bound, under 1.8 m, not as a "
              + "preference.",
        measurement: .proxy(for: "1.8 m spawning depth",
                            note: "the only depth layer here is the 2.74 m USACE "
                                + "navigation contour. Inside it means under 2.74 m, "
                                + "which CONTAINS the source's 1.8 m and about a metre "
                                + "of water that is not it — this factor is therefore "
                                + "generous, never strict"),
        inputs: ["depthStatus", "depthClass"],
        evaluate: { segment, _ in
            guard segment.depthStatus == .classified else {
                return (.unknown(.noDataSource(
                    "no charted depth reaches this shoreline, and the source states a "
                    + "depth bound rather than a preference")),
                        "depth uncharted")
            }
            switch segment.depthClass {
            case .shallow: return (.supports(1.0), "inside the 2.74 m contour")
            case .deep:    return (.detracts(0.8),
                                   "past the 2.74 m contour — the source states spawning "
                                   + "under 1.8 m")
            case .unknown: return (.unknown(.noDataSource("depth class not resolved")),
                                   "depth class unresolved")
            }
        })

    // MARK: F3 — calm water

    /// "Calm or slow water" is the third clause of the same sentence. It gets
    /// `.supporting` weight because fetch is a proxy for chop rather than for
    /// current, and the source's "slow" is about flow.
    static let calmWater = AttractionFactor(
        id: "calmWater",
        label: "Calm or slow water",
        weight: .supporting,
        relationshipId: spawnRelationship,
        source: "\(njSource) — 'in calm or slow water'. Also the one place the turbidity "
              + "tolerance is relevant: \(turbidityRelationship) records tolerance of "
              + "turbid water, which removes a disqualifier from a back-of-creek bank "
              + "rather than adding an attraction to it.",
        measurement: .proxy(for: "calm water",
                            note: "maximum fetch and basin class stand in for both chop "
                                + "and current; a sheltered mainstem bank in a strong "
                                + "generation pull reads as calm here and is not"),
        inputs: ["maxFetchM", "basinClass"],
        evaluate: { segment, _ in
            let fetch = segment.maxFetchM
            let sheltered = segment.basinClass == .largeTributaryArm
                         || segment.basinClass == .minorTributary
            switch (sheltered, fetch) {
            case (true, ..<1_000):  return (.supports(1.0), "sheltered arm, little fetch")
            case (true, _):         return (.supports(0.7), "arm, but \(Int(fetch)) m of fetch")
            case (false, ..<800):   return (.supports(0.6), "mainstem pocket")
            case (false, ..<2_500): return (.supports(0.3), "\(Int(fetch)) m of fetch")
            default:                return (.detracts(0.4), "wide open — \(Int(fetch)) m of fetch")
            }
        })
}
