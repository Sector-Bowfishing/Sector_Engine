//
//  CommonCarpYearRoundModel.swift
//  Sector — Fish Intelligence
//
//  Common carp when they are not spawning, which is most of the year.
//
//  EVERY SPECIES ANSWERS EVERY NIGHT (Michael, 2026-09-25). Common carp had
//  one model, the spring spawn, and the map refused them from June on. This is
//  the habitat the evidence gives with no season on it:
//  `common_carp|habitatType|all` (FishBase) — large bodies of slow or still
//  water, well vegetated, over soft bottom sediment. The spawning model still
//  wins its window.
//
//  NO BOTTOM TERM. Soft sediment is part of the statement, and Sector has no
//  substrate layer for any lake; the factor is left out rather than faked.
//
//  WHAT IT IS WEAK AT. The source calls the species hardy and tolerant of a
//  wide range of conditions, so this says where carp do best, not the only
//  place they are. And "slow water" on a reservoir is read from the basin and
//  the distance to the channel, which is geometry standing in for current.
//

import Foundation

enum CommonCarpYearRoundModel: AttractionModel {

    static let speciesId = "common_carp"
    static let habitatRelationship = "common_carp|habitatType|all"

    /// Every state. Registered as the species' FALLBACK: the spawning model is
    /// the sharper row and wins a night known to be the spawn; this answers
    /// every other night, including one that might be either.
    static let validStates: Set<BiologicalState> = AttractionModelRegistry.everyState

    static let whereToLook = "Carp favor slow, grassy water off the current."

    static let factors: [AttractionFactor] = [slowWater, vegetated, marginAccess]

    /// Slow water is geometry, on every segment. Vegetation is NOT required:
    /// "well vegetated" is part of the statement, but a third of Guntersville
    /// has no reading, and carp are too tolerant a fish for missing grass
    /// data to rule a bank out.
    static let requiredFactorIds: Set<String> = ["slowWater"]

    private static let fishBase =
        "FishBase: favours large bodies of slow-flowing or standing water with soft bottom "
      + "sediment, in well-vegetated lakes"

    // MARK: F1 — slow water

    static let slowWater = AttractionFactor(
        id: "slowWater",
        label: "Off the current",
        weight: .primary,
        relationshipId: habitatRelationship,
        source: "\(fishBase). The slow-or-standing-water half of the statement.",
        measurement: .proxy(for: "current velocity",
                            note: "basin class and distance from the navigation channel "
                                + "stand in for velocity; Sector has no flow field"),
        inputs: ["basinClass", "distanceToChannelM"],
        evaluate: { segment, _ in
            switch segment.basinClass {
            case .largeTributaryArm:
                return (.supports(1.0), "large tributary arm, off the river")
            case .minorTributary:
                return (.supports(0.9), "minor tributary, off the river")
            case .mainstem:
                let d = segment.distanceToChannelM
                if d >= 600 { return (.supports(0.55),
                                      "mainstem, \(Int(d)) m off the channel") }
                if d >= 250 { return (.supports(0.35),
                                      "mainstem, \(Int(d)) m off the channel") }
                return (.supports(0.1), "mainstem, on the channel edge")
            case .unknown:
                return (.unknown(.noDataSource("basin class was never resolved")),
                        "basin unresolved")
            }
        })

    // MARK: F2 — vegetated

    static let vegetated = AttractionFactor(
        id: "vegetated",
        label: "Grass",
        weight: .supporting,
        relationshipId: habitatRelationship,
        source: "\(fishBase). The well-vegetated half of the statement.",
        measurement: .modelled("Sentinel-2 NDVI over the littoral polygon — "
                             + "surface-reaching vegetation only"),
        inputs: ["vegetationStatus", "vegetationIndex", "vegetationObservedOn"],
        evaluate: { segment, _ in
            guard segment.vegetationStatus == "classified",
                  let ndvi = segment.vegetationIndex else {
                return (.unknown(.noDataSource("no vegetation layer reaches this stretch")),
                        "vegetation unknown")
            }
            let signal: Double, word: String
            switch ndvi {
            case ..<0.00:  signal = 0.2; word = "open water"
            case ..<0.15:  signal = 0.5; word = "scattered"
            case ..<0.40:  signal = 0.9; word = "vegetated"
            default:       signal = 1.0; word = "heavy grass"
            }
            return (.supports(signal),
                    "\(word) — NDVI \(String(format: "%+.2f", ndvi))"
                    + (segment.vegetationObservedOn.map { ", seen \($0)" } ?? ""))
        })

    // MARK: F3 — margin access

    static let marginAccess = AttractionFactor(
        id: "marginAccess",
        label: "Workable margin",
        weight: .supporting,
        relationshipId: habitatRelationship,
        source: "A reachability term, not a habitat claim: carp are shot in the shallows, "
              + "and slow water that drops straight off cannot be worked.",
        measurement: .proxy(for: "margin depth",
                            note: "the 2.74 m USACE navigation contour"),
        inputs: ["depthStatus", "depthClass"],
        evaluate: { segment, _ in
            guard segment.depthStatus == .classified else {
                return (.unknown(.noDataSource("no charted depth reaches this shoreline")),
                        "depth uncharted")
            }
            switch segment.depthClass {
            case .shallow: return (.supports(1.0), "inside the 2.74 m contour")
            case .deep:    return (.supports(0.3), "past the 2.74 m contour")
            case .unknown: return (.unknown(.noDataSource("depth class not resolved")),
                                   "depth class unresolved")
            }
        })
}
