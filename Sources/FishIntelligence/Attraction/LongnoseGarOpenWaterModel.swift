//
//  LongnoseGarOpenWaterModel.swift
//  Sector — Fish Intelligence, Phase 6
//
//  Longnose gar, on the open bank. The model that sends a person somewhere
//  ELSE.
//
//  EVERY OTHER MODEL IN THIS FOLDER POINTS AT THE BACK OF A CREEK. Smallmouth
//  buffalo spawn in tributary backwater; grass carp eat the weed beds; spotted
//  gar hold in vegetated low-current margin. A lake whose every answer is "go
//  up a creek" is a lake Sector is describing with one idea. Longnose gar are
//  the species the knowledge base explicitly separates from that: they "use
//  more open and main-channel-associated water than spotted gar, and tolerate
//  a wider range of conditions".
//
//  THERE IS NO SUBSTRATE RULE HERE, AND THAT IS A FINDING, NOT A GAP. Hawthorne
//  et al. (2024) list recorded longnose gar spawning substrates: hydrilla beds,
//  stump fields, gravel, rock riffles, sand beds, boulders, bedrock, smallmouth
//  bass nests, and barren rocky points and open shorelines. A model that scored
//  substrate for this species would be contradicting its own evidence. Sector
//  has no substrate layer for Guntersville either, so the point is academic
//  today — but it is written down so that the day a substrate layer lands,
//  nobody wires it into this model by reflex.
//
//  WHY IT SPANS THE YEAR. The openness relationship carries `conditions: []`
//  and `lifeStage: nil` — it is a statement about where the species lives, not
//  about a season. The seasonal-activity relationship, by contrast, is recorded
//  as UNVERIFIED and is deliberately not read here; the state engine decides
//  what time of year it is, and this file has no opinion about it.
//
//  WHAT THIS MODEL IS WEAK AT, SAID PLAINLY. "More open than spotted gar" is a
//  comparative, qualitative claim. It supports an ORDERING of banks and it does
//  not support a number. Every factor here is geometry, which means coverage is
//  high and confidence is capped by the fact that nothing in it was measured in
//  the water.
//

import Foundation

enum LongnoseGarOpenWaterModel: AttractionModel {

    static let speciesId = "longnose_gar"
    static let opennessRelationship = "longnose_gar|habitatOpenness|all"

    static let validStates: Set<BiologicalState> = [
        .winter, .preSpawn, .spawn, .postSpawn, .summerFeeding, .fallTransition,
    ]
    static let whereToLook = "Longnose gar use open banks near the river channel."

    private static let etnier =
        "Etnier & Starnes, The Fishes of Tennessee: wider habitat breadth than congeners; "
      + "found in open water as well as backwater"
    private static let boschung =
        "Boschung & Mayden, Fishes of Alabama: widely distributed across habitat types"

    static let factors: [AttractionFactor] = [openness, channelAssociation, marginAccess]

    static var totalWeight: Double { factors.reduce(0) { $0 + $1.weight.value } }

    /// OPENNESS IS REQUIRED — and unlike vegetation it is geometry, so it is
    /// available on every segment of every profiled lake. This model therefore
    /// places far more of the shoreline than the vegetation models do, which
    /// is a real difference in what Sector can say and not a difference in how
    /// confident it should be.
    static let requiredFactorIds: Set<String> = ["openness"]

    // MARK: F1 — openness

    /// Fetch is the honest reading of "open water" on a reservoir: it is the
    /// distance of unobstructed water in front of a bank, which is what makes
    /// a place open rather than sheltered.
    static let openness = AttractionFactor(
        id: "openness",
        label: "Open water",
        weight: .primary,
        relationshipId: opennessRelationship,
        source: "\(etnier); \(boschung). Stated comparatively — more open water than "
              + "spotted gar — which supports an ordering of banks and not a threshold.",
        measurement: .proxy(for: "habitat openness",
                            note: "maximum fetch across sixteen bearings stands in for "
                                + "how open a bank is; it measures exposure, which is "
                                + "what 'open' means from the water but not what it "
                                + "means to a fish"),
        inputs: ["maxFetchM", "basinClass"],
        evaluate: { segment, _ in
            let fetch = segment.maxFetchM
            guard fetch > 0 else {
                return (.unknown(.noDataSource("no fetch was computed for this stretch")),
                        "fetch unknown")
            }
            // Bands from the lake's own distribution rather than a literature
            // number, because the literature offers none. Documented as such.
            let signal: Double, word: String
            switch fetch {
            case ..<400:    signal = 0.15; word = "tight pocket"
            case ..<1_200:  signal = 0.45; word = "sheltered"
            case ..<3_000:  signal = 0.75; word = "open"
            default:        signal = 1.00; word = "wide open"
            }
            return (.supports(signal), "\(word) — \(Int(fetch)) m of fetch")
        })

    // MARK: F2 — channel association

    static let channelAssociation = AttractionFactor(
        id: "channelAssociation",
        label: "Main-channel association",
        weight: .supporting,
        relationshipId: opennessRelationship,
        source: "\(etnier) — the relationship names MAIN-CHANNEL-ASSOCIATED water "
              + "specifically, which on a river reservoir is a different fact from "
              + "openness and is measurable separately.",
        measurement: .proxy(for: "channel association",
                            note: "straight-line distance to the mapped navigation "
                                + "channel; a bank 200 m from the channel behind an "
                                + "island is not on the river and this cannot tell"),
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

    // MARK: F3 — margin access

    /// Even an open-water fish is shot in the shallows at night. This is the
    /// one term that keeps the model pointed at bank a bowfisher can work,
    /// and it is weighted as the small correction it is rather than as a
    /// claim about the species.
    static let marginAccess = AttractionFactor(
        id: "marginAccess",
        label: "Workable margin",
        weight: .supporting,
        relationshipId: opennessRelationship,
        source: "A reachability term, not a habitat claim: an open bank that drops "
              + "straight off is open water a bowfisher cannot work. Deliberately "
              + "separate from the openness factor so the two are not confused.",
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
