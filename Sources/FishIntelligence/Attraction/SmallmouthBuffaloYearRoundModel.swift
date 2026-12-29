//
//  SmallmouthBuffaloYearRoundModel.swift
//  Sector — Fish Intelligence
//
//  Smallmouth buffalo when they are not spawning, which is most of the year.
//
//  EVERY SPECIES ANSWERS EVERY NIGHT (Michael, 2026-09-25): "i can assure you i
//  can go to guntersville and shoot a common and buffalo tonight". Buffalo had
//  one model — the spawning run, a few weeks of spring — and the map refused
//  them the rest of the year. This is the habitat the evidence supports with
//  no season on it, written the way the gar models are: where the fish lives,
//  not what time of year it is. The spawning model still wins its window.
//
//  WHAT IT RESTS ON. Two statements, neither tied to a season:
//    - More associated with flowing water and the main channel than bigmouth
//      buffalo (Pflieger; Ross): `smallmouth_buffalo|flowCfs|all`.
//    - Adults use river pools, backwaters and main channels, and lakes and
//      reservoirs (FishBase): `smallmouth_buffalo|habitatType|all`.
//  The first separates one bank from another, so it carries the model. The
//  second says a reservoir is buffalo water at all.
//
//  NO BOTTOM TERM. The species feeds off the bottom
//  (`smallmouth_buffalo|feedingMode|all`), but no substrate preference is
//  established and Sector has no substrate layer — a bottom factor would be a
//  guess twice over.
//
//  WHAT IT IS WEAK AT. "More current than bigmouth" compares two species, and
//  what it means inside a regulated pool is not established; the relationship
//  says so. It orders banks by how river-like they are. It does not say how
//  many buffalo are on any of them.
//

import Foundation

enum SmallmouthBuffaloYearRoundModel: AttractionModel {

    static let speciesId = "smallmouth_buffalo"
    static let currentRelationship = "smallmouth_buffalo|flowCfs|all"
    static let habitatRelationship = "smallmouth_buffalo|habitatType|all"

    /// Every state. Registered as the species' FALLBACK: the spawning model is
    /// the sharper row and wins a night known to be the spawn; this answers
    /// every other night, including one that might be either.
    static let validStates: Set<BiologicalState> = AttractionModelRegistry.everyState

    static let whereToLook = "Buffalo lean toward current: shallow flats close to the "
        + "river channel."

    static let factors: [AttractionFactor] = [nearCurrent, marginAccess]

    /// Geometry, so it is on every segment and the model places the whole lake.
    static let requiredFactorIds: Set<String> = ["nearCurrent"]

    private static let pflieger =
        "Pflieger, The Fishes of Missouri: associated with current and main-channel "
      + "habitat more than bigmouth buffalo"
    private static let fishBase =
        "FishBase: adults in river pools, backwaters and main channels, and in lakes and "
      + "reservoirs"

    // MARK: F1 — near the current

    static let nearCurrent = AttractionFactor(
        id: "nearCurrent",
        label: "Near the current",
        weight: .primary,
        relationshipId: currentRelationship,
        source: "\(pflieger); Ross, Inland Fishes of Mississippi. Stated as a comparison "
              + "with bigmouth buffalo, so it orders banks and sets no threshold.",
        measurement: .proxy(for: "current",
                            note: "straight-line distance to the mapped navigation "
                                + "channel; current in a regulated pool is a dam "
                                + "schedule, and a bank behind an island is off the river "
                                + "whatever this reads"),
        inputs: ["basinClass", "distanceToChannelM"],
        evaluate: { segment, _ in
            let d = segment.distanceToChannelM
            if segment.basinClass == .mainstem && d < 300 {
                return (.supports(1.0), "on the river, \(Int(d)) m off the channel")
            }
            switch d {
            case ..<300:    return (.supports(0.85), "\(Int(d)) m off the channel")
            case ..<800:    return (.supports(0.6), "\(Int(d)) m off the channel")
            case ..<2_000:  return (.supports(0.35), "\(Int(d)) m off the channel")
            default:        return (.supports(0.15), "well back off the channel")
            }
        })

    // MARK: F2 — margin access

    /// Buffalo are shot in the shallows at night. This keeps the model on
    /// water a bowfisher can work, weighted as the correction it is.
    static let marginAccess = AttractionFactor(
        id: "marginAccess",
        label: "Workable margin",
        weight: .supporting,
        relationshipId: habitatRelationship,
        source: "A reachability term, not a habitat claim: a bank near the channel that "
              + "drops straight off is buffalo water nobody can work. \(fishBase).",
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
