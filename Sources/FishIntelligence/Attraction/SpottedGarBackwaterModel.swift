//
//  SpottedGarBackwaterModel.swift
//  Sector — Fish Intelligence, Phase 6
//
//  Spotted gar, in vegetated low-current backwater. The third attraction model
//  and the first that answers for a species people actually aim at all year.
//
//  WHY THIS SPECIES. Three reasons, and the third is the one that matters.
//
//  1. THE ASSOCIATION IS WHAT SEPARATES THE TWO GAR. `SpeciesKnowledgeBase`
//     records it as "associated with vegetated, low-current backwater and
//     shallow margin habitat — MORE SO than longnose gar, which is the usual
//     basis for separating the two". A habitat statement that is used to tell
//     two species apart is a habitat statement with teeth.
//
//  2. THE NOCTURNAL EVIDENCE IS THE STRONGEST IN THE BASE. Snedden et al.
//     (1999) is a telemetry study, `.verified`, `.strong`: spotted gar are
//     more active at night, orient to the shoreline, prefer submerged branch
//     habitat and feed more heavily after dark. That is Sector's entire
//     operating period described in one finding.
//
//  3. THE SOURCES DO NOT CONDITION IT ON SEASON, so neither does this model.
//     Both habitat relationships carry `conditions: []` and `lifeStage: nil`.
//     That is the honest reading of the evidence AND it is what gives Sector
//     something to say in November — every other model here is a summer model
//     or a three-week spawn model.
//
//  WHAT SPANNING EVERY STATE DOES AND DOES NOT CLAIM. It does not claim the
//  fish are doing the same thing in January and June. It claims the SHORELINE
//  RANKING is the same one, because the only habitat evidence available is
//  stated without a season, and inventing a seasonal modulation on top of it
//  would be adding precision the sources decline to offer. If a source is ever
//  found that splits it, this model splits with it.
//
//  WHAT IT DOES NOT CLAIM AT ALL. Not spawning location — nothing in the base
//  describes spotted gar spawning substrate for this drainage. Not oxygen: the
//  air-breathing relationship says hypoxic backwater is USABLE, which removes
//  a disqualifier rather than adding an attractor, and Sector has no
//  per-segment dissolved oxygen to read anyway.
//

import Foundation

enum SpottedGarBackwaterModel: AttractionModel {

    static let speciesId = "spotted_gar"
    static let vegetationRelationship = "spotted_gar|vegetationDensity|all"
    static let dielRelationship = "spotted_gar|dielPeriod|all"

    /// Every state the contract declares. See the header — the evidence is
    /// unconditioned on season, and pretending otherwise would be the
    /// invention, not the span.
    static let validStates: Set<BiologicalState> = [
        .winter, .preSpawn, .spawn, .postSpawn, .summerFeeding, .fallTransition,
    ]
    static let whereToLook = "Spotted gar hold in shallow, grassy water off the current."

    private static let etnier =
        "Etnier & Starnes, The Fishes of Tennessee: associated with quiet, vegetated water"
    private static let ross =
        "Ross, Inland Fishes of Mississippi: backwater and vegetated habitat association "
      + "described for southern waters"
    private static let snedden =
        "Snedden, Kelso & Rutherford (1999), Trans. Am. Fish. Soc. 128(1): telemetry in "
      + "the lower Atchafalaya — more active at night, oriented to the shoreline, "
      + "feeding more heavily after dark"

    static let factors: [AttractionFactor] = [vegetation, lowCurrent, shallowMargin]

    static var totalWeight: Double { factors.reduce(0) { $0 + $1.weight.value } }

    /// VEGETATION IS REQUIRED. Same rule, same reason as every other model
    /// here: a segment with no vegetation reading is not a segment with
    /// average vegetation, and scoring it on the two geometric factors alone
    /// would let an unmeasured bank out-rank a measured one.
    static let requiredFactorIds: Set<String> = ["vegetation"]

    // MARK: F1 — vegetation

    static let vegetation = AttractionFactor(
        id: "vegetation",
        label: "Aquatic vegetation",
        weight: .primary,
        relationshipId: vegetationRelationship,
        source: "\(etnier); \(ross). The association is stronger than in longnose gar and "
              + "is the usual basis for separating the two species.",
        measurement: .modelled("Sentinel-2 NDVI over the littoral polygon — "
                             + "surface-reaching vegetation only"),
        inputs: ["vegetationStatus", "vegetationIndex", "vegetationObservedOn"],
        evaluate: { segment, _ in
            guard segment.vegetationStatus == "classified",
                  let ndvi = segment.vegetationIndex else {
                return (.unknown(.noDataSource(
                    "no vegetation layer reaches this stretch. The association with "
                    + "vegetated water is what distinguishes this species' habitat, and "
                    + "it cannot be inferred from geometry.")),
                        "vegetation unknown")
            }
            // Monotonic, because the relationship is stated as an association
            // and no source describes an optimum to peak at.
            let signal: Double, word: String
            switch ndvi {
            case ..<0.00:  signal = 0.00; word = "open water"
            case ..<0.15:  signal = 0.30; word = "scattered"
            case ..<0.40:  signal = 0.75; word = "vegetated"
            default:       signal = 1.00; word = "heavy mat"
            }
            return (.supports(signal),
                    "\(word) — NDVI \(String(format: "%+.2f", ndvi))"
                    + (segment.vegetationObservedOn.map { ", seen \($0)" } ?? ""))
        })

    // MARK: F2 — low current

    /// "Low-current backwater" is half of the cited statement, and Sector can
    /// read it: distance from the navigation channel is the one current proxy
    /// a reservoir shoreline offers without a hydrodynamic model.
    static let lowCurrent = AttractionFactor(
        id: "lowCurrent",
        label: "Off the current",
        weight: .supporting,
        relationshipId: vegetationRelationship,
        source: "\(etnier); \(ross) — the statement is 'vegetated, LOW-CURRENT backwater', "
              + "and the two halves are not separable in the source.",
        measurement: .proxy(for: "current velocity",
                            note: "distance from the navigation channel and basin class "
                                + "stand in for velocity; Sector has no flow field, and a "
                                + "mainstem bank behind an island is quieter than this "
                                + "reads"),
        inputs: ["basinClass", "distanceToChannelM"],
        evaluate: { segment, _ in
            switch segment.basinClass {
            case .largeTributaryArm:
                return (.supports(1.0), "large tributary arm, off the river")
            case .minorTributary:
                return (.supports(0.9), "minor tributary, off the river")
            case .mainstem:
                // Inside the mainstem the channel distance is the only thing
                // left to read, and it is a weak reading — which is why this
                // factor is `.supporting` and the band is coarse.
                let d = segment.distanceToChannelM
                if d >= 600 { return (.supports(0.5),
                                      "mainstem, \(Int(d)) m off the channel") }
                if d >= 250 { return (.supports(0.3),
                                      "mainstem, \(Int(d)) m off the channel") }
                return (.supports(0.1), "mainstem, on the channel edge")
            case .unknown:
                return (.unknown(.noDataSource("basin class was never resolved")),
                        "basin unresolved")
            }
        })

    // MARK: F3 — shallow margin

    /// The third term of the same sentence: "shallow MARGIN habitat". Also the
    /// term that ties the model to Snedden's shoreline orientation — a gar
    /// working a bank after dark is in the margin by definition.
    static let shallowMargin = AttractionFactor(
        id: "shallowMargin",
        label: "Shallow margin",
        weight: .supporting,
        relationshipId: dielRelationship,
        source: "\(snedden). Combined with the shallow-margin half of the habitat "
              + "statement: the shoreline a gar orients to at night is the shallow one.",
        measurement: .proxy(for: "margin depth",
                            note: "Guntersville's only depth layer is the 2.74 m USACE "
                                + "navigation contour — coarse for a fish working the "
                                + "first few feet"),
        inputs: ["depthStatus", "depthClass"],
        evaluate: { segment, _ in
            guard segment.depthStatus == .classified else {
                return (.unknown(.noDataSource("no charted depth reaches this shoreline")),
                        "depth uncharted")
            }
            switch segment.depthClass {
            case .shallow: return (.supports(1.0), "inside the 2.74 m contour")
            case .deep:    return (.supports(0.2),
                                   "drops away past the 2.74 m contour")
            case .unknown: return (.unknown(.noDataSource("depth class not resolved")),
                                   "depth class unresolved")
            }
        })
}
