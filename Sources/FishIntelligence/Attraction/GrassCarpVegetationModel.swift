//
//  GrassCarpVegetationModel.swift
//  Sector — Fish Intelligence, Phase 6
//
//  Grass carp, feeding. The second attraction model, and the first one that
//  answers a question in summer.
//
//  WHY THIS SPECIES AND THIS STATE. Three reasons, all of them measured rather
//  than chosen:
//
//  1. THE EVIDENCE IS THE STRONGEST IN THE BASE. `SpeciesKnowledgeBase` records
//     the vegetation relationship at `.strong` from two independent sources and
//     says of it: "Association with vegetated water is the least contested
//     thing known about the species." Nothing about smallmouth buffalo is
//     stated that confidently.
//
//  2. THE STATE MACHINE ALREADY REACHES IT. Of grass carp's nine transitions,
//     seven are evaluable — including `earlySummer -> summerFeeding`. Compare
//     smallmouth buffalo, where only two of seven are. The biology was never
//     the bottleneck for this species.
//
//  3. IT IS SUMMER. The buffalo spawn model covers roughly three weeks in
//     April. This covers the months when the lake is warm, which is when
//     people are actually on the water.
//
//  WHAT BLOCKED IT UNTIL NOW: `vegetationIndex`. A model whose primary factor
//  is vegetation density is worthless without a vegetation layer, and until
//  the Sentinel-2 derivation landed there was none. That is why this file did
//  not exist, not because the fish were not understood.
//
//  WHAT THIS DOES NOT CLAIM. Not spawning — grass carp spawning needs flowing
//  river reaches and long drift distances, and a reservoir shoreline is not
//  where it happens. Not immature fish: the knowledge base records that
//  Guntersville telemetry showed immature and mature fish moving differently
//  and that the study has not been located, so the distinction is carried
//  unresolved and this model does not split on it.
//

import Foundation

enum GrassCarpVegetationModel: AttractionModel {

    static let speciesId = "grass_carp"
    static let relationshipId = "grass_carp|vegetationDensity|all"

    /// The states this model is valid in.
    ///
    /// FEEDING STATES, ALL OF THEM. `lateWinterTransition` is "feeding resumes
    /// as water warms off winter minimum", `earlySummer` and `summerFeeding`
    /// are the lake warm and the fish eating, and `lateSummer` is "late-season
    /// decline in growth and feeding rate" — a slower herbivore, not one that
    /// has left the weed beds. The differences between them are real and are
    /// not things this model reads, so claiming to separate them would be
    /// inventing a distinction; refusing three of the four would be pretending
    /// a herbivore stops associating with vegetation in March.
    ///
    /// NOT `springTributaryMigration`: that state is fish LEAVING the beds and
    /// running up an arm, which is a different bank and has its own model in
    /// `GrassCarpMigrationModel`. Not `winter` or `fallTransition`: the
    /// contract's own rules for those rest on boundaries nobody has published,
    /// and the feeding evidence is about a fish that is eating.
    static let validStates: Set<BiologicalState> = [
        .lateWinterTransition, .earlySummer, .summerFeeding, .lateSummer,
    ]


    /// The whole year, as grass carp's FALLBACK row in the registry (every
    /// species answers every night — Michael, 2026-09-25). The vegetation
    /// association carries no season, and nothing in the evidence moves the
    /// fish anywhere else when the water cools: FishBase gives a tolerance of
    /// roughly 0–38 °C, and `grass_carp|waterTempF` is about how MUCH they eat,
    /// not where they live. The feeding row above stays the sharper claim for
    /// the months the fish is feeding hard.
    static let whereToLook = "They stay with the grass they eat: work the edges of shallow, "
        + "sheltered beds."

    private static let etnier =
        "Etnier & Starnes, The Fishes of Tennessee: introduced herbivore, feeds on "
      + "aquatic macrophytes"
    private static let boschung =
        "Boschung & Mayden, Fishes of Alabama: stocked in Alabama waters for aquatic "
      + "vegetation control"

    static let factors: [AttractionFactor] = [vegetation, shallowAccess, embaymentShelter]

    static var totalWeight: Double { factors.reduce(0) { $0 + $1.weight.value } }

    /// VEGETATION IS REQUIRED, AND IT IS THE ONLY REQUIRED FACTOR.
    ///
    /// The same lesson the buffalo model learned the hard way: averaging over
    /// whatever happened to be evaluable lets ignorance promote. For a
    /// herbivore, a segment with no vegetation reading is not a segment with
    /// average vegetation — it is a segment Sector cannot place, and it must
    /// be refused rather than scored.
    static let requiredFactorIds: Set<String> = ["vegetation"]

    // MARK: F1 — vegetation

    static let vegetation = AttractionFactor(
        id: "vegetation",
        label: "Aquatic vegetation",
        weight: .primary,
        relationshipId: relationshipId,
        source: "\(etnier); \(boschung). Introduced specifically for vegetation control.",
        measurement: .modelled("Sentinel-2 NDVI over the littoral polygon — "
                             + "surface-reaching vegetation only"),
        inputs: ["vegetationStatus", "vegetationIndex", "vegetationObservedOn"],
        evaluate: { segment, _ in
            guard segment.vegetationStatus == "classified",
                  let ndvi = segment.vegetationIndex else {
                return (.unknown(.noDataSource(
                    "no vegetation layer for this lake. A herbivore's habitat cannot be "
                    + "inferred from geometry, and this model will not place a segment "
                    + "without it.")),
                        "vegetation unknown")
            }
            // Monotonic, because the relationship is. The evidence says the
            // association is positive and does not describe an optimum, so
            // this must not invent one by peaking in the middle and falling
            // off — more vegetation is more reason, all the way up.
            let signal: Double
            let word: String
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

    // MARK: F2 — shallow access

    /// Grass carp feed in water shallow enough for rooted plants to reach the
    /// light, which is the same water the vegetation index can see. This does
    /// not add a new claim about the fish — it checks that the vegetation
    /// reading is somewhere plants could actually be rooted, rather than a
    /// bloom over the channel.
    static let shallowAccess = AttractionFactor(
        id: "shallowAccess",
        label: "Shallow enough to be rooted",
        weight: .supporting,
        relationshipId: relationshipId,
        source: "Submersed macrophytes are light-limited; rooted beds occur inside the "
              + "photic depth. Used here to distinguish rooted vegetation from surface "
              + "algae over deep water, not as a separate habitat claim.",
        measurement: .proxy(for: "photic depth",
                            note: "Guntersville's only depth layer is the 2.74 m USACE "
                                + "navigation contour, which is a coarse stand-in for "
                                + "where light reaches bottom"),
        inputs: ["depthStatus", "depthClass"],
        evaluate: { segment, _ in
            guard segment.depthStatus == .classified else {
                return (.unknown(.noDataSource("no charted depth reaches this shoreline")),
                        "depth uncharted")
            }
            switch segment.depthClass {
            case .shallow: return (.supports(1.0), "inside the 2.74 m contour")
            case .deep:    return (.supports(0.25),
                                   "past the 2.74 m contour — rooted beds less likely")
            case .unknown: return (.unknown(.noDataSource("depth class not resolved")),
                                   "depth class unresolved")
            }
        })

    // MARK: F3 — shelter

    /// Vegetated embayments over vegetated main-lake bank, weakly.
    ///
    /// Deliberately `.supporting` and deliberately small. The evidence for a
    /// basin preference in grass carp is nothing like the evidence for the
    /// vegetation association, and weighting it as though it were would let a
    /// geometric fact outvote the one thing that is actually established.
    static let embaymentShelter = AttractionFactor(
        id: "embaymentShelter",
        label: "Embayment shelter",
        weight: .supporting,
        relationshipId: relationshipId,
        source: "Vegetation beds develop most extensively in protected water. A shelter "
              + "term, not a separate claim about the fish.",
        measurement: .proxy(for: "wave exposure",
                            note: "basin class stands in for fetch-limited water"),
        inputs: ["basinClass"],
        evaluate: { segment, _ in
            switch segment.basinClass {
            case .largeTributaryArm: return (.supports(1.0), "large tributary arm")
            case .minorTributary:    return (.supports(0.8), "minor tributary")
            case .mainstem:          return (.supports(0.35), "mainstem bank")
            case .unknown:
                return (.unknown(.noDataSource("basin class was never resolved")),
                        "basin unresolved")
            }
        })
}
