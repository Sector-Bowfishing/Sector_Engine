//
//  GrassCarpMigrationModel.swift
//  Sector — Fish Intelligence, Phase 6
//
//  Grass carp, moving upstream. The model that exists so the FEEDING model
//  cannot quietly answer for a state it does not describe.
//
//  THE STATE MACHINE ALREADY HAD THIS STATE AND NOTHING COULD ANSWER FOR IT.
//  `springTributaryMigration` is a real transition in the grass carp contract,
//  driven by Hessler et al. (2023): migrations at 15–28°C on HIGH AND
//  INCREASING discharge. It describes fish leaving the weed beds and running up
//  tributary and riverine arms. That is a different piece of water from the
//  feeding model's answer, and while it had no model of its own, a lake in that
//  state either got the feeding answer — wrong water — or nothing.
//
//  WHY IT IS A SEPARATE FILE RATHER THAN A STATE ADDED TO THE FEEDING MODEL.
//  Because the habitat claim is different, and `AttractionEngine` treats one
//  model's `validStates` as "the answer is the same across all of these". It
//  is not: a fish eating hydrilla in an embayment and a fish running up Town
//  Creek on a rise are in the same lake and not on the same bank.
//
//  WHAT HESSLER DOES AND DOES NOT SUPPORT. It supports UPSTREAM TRIBUTARY
//  WATER as the destination. It does not support a distance up the arm, a
//  depth, or a substrate — the study tracked fish, not habitat. So this model
//  is two geometric factors and it says so, and it is `.proxy` throughout.
//
//  IT IS ALSO A MINORITY EVENT, AND THAT IS CARRIED. Hessler recorded 11 of 43
//  diploids and 9 of 43 triploids migrating — roughly a quarter of tracked
//  fish. The state means the lake is in the period when upstream migration
//  occurs, not that the population has moved. The contract's own caveat says
//  this; the recommendation copy inherits it through the state provenance.
//

import Foundation

enum GrassCarpMigrationModel: AttractionModel {

    static let speciesId = "grass_carp"
    static let relationshipId = "grass_carp|tributaryFlowCfs|all"

    static let validStates: Set<BiologicalState> = [.springTributaryMigration]
    static let whereToLook = "Spring run: they push up the creek arms on rising water."

    private static let hessler =
        "Hessler et al. (2023): grass carp migrations into tributary and riverine reaches "
      + "at 15–28°C during high and increasing discharge; 11 of 43 diploid and 9 of 43 "
      + "triploid tracked fish made the movement"

    static let factors: [AttractionFactor] = [tributaryWater, upstreamReach]

    static var totalWeight: Double { factors.reduce(0) { $0 + $1.weight.value } }

    /// The destination is the whole claim, so it is required. A mainstem bank
    /// is not a weaker version of a tributary arm during a tributary
    /// migration — it is the wrong place, and it should be refused rather
    /// than scored low on a second factor.
    static let requiredFactorIds: Set<String> = ["tributaryWater"]

    // MARK: F1 — tributary water

    static let tributaryWater = AttractionFactor(
        id: "tributaryWater",
        label: "Tributary or riverine arm",
        weight: .primary,
        relationshipId: relationshipId,
        source: hessler,
        measurement: .proxy(for: "tributary reach",
                            note: "basin class and the mapped tributary registry stand in "
                                + "for 'tributary and riverine reaches'; Guntersville has "
                                + "two live gauges for 48 systems, so which arm is "
                                + "actually rising is a basin-scale inference"),
        inputs: ["basinClass", "tributaryId", "hydrologicClass"],
        evaluate: { segment, context in
            switch segment.basinClass {
            case .largeTributaryArm:
                let gauged = segment.tributaryId
                    .flatMap { context.tributaries[$0] }?.hasLiveFlow ?? false
                return (.supports(1.0),
                        "large tributary arm" + (gauged ? ", live gauge" : ", modelled flow"))
            case .minorTributary:
                return (.supports(0.7), "minor tributary")
            case .mainstem:
                return (.detracts(0.6),
                        "mainstem bank — this state is fish LEAVING the main lake")
            case .unknown:
                return (.unknown(.noDataSource("basin class was never resolved")),
                        "basin unresolved")
            }
        })

    // MARK: F2 — upstream reach

    /// "Upstream" is the direction Hessler records, and the nearest thing
    /// Sector can read is how far up an arm a stretch of bank sits — distance
    /// from the confluence, which the tributary registry carries.
    static let upstreamReach = AttractionFactor(
        id: "upstreamReach",
        label: "Up the arm",
        weight: .supporting,
        relationshipId: relationshipId,
        source: "\(hessler) — the movement is UPSTREAM, so bank further up an arm is "
              + "further along the described path. The study gives no distance, so this "
              + "orders stretches and states no threshold.",
        measurement: .proxy(for: "position along the arm",
                            note: "distance from the tributary confluence; a long "
                                + "shallow arm and a short steep one are treated alike"),
        inputs: ["distanceToTributaryM", "basinClass"],
        evaluate: { segment, _ in
            guard segment.basinClass != .mainstem else {
                return (.unknown(.notApplicable(
                    "a mainstem bank has no position along an arm")),
                        "not on an arm")
            }
            guard let d = segment.distanceToTributaryM else {
                return (.unknown(.noDataSource("no confluence distance for this stretch")),
                        "position unknown")
            }
            switch d {
            case ..<500:    return (.supports(0.3), "at the mouth")
            case ..<2_000:  return (.supports(0.6), "\(Int(d / 100) * 100) m up the arm")
            case ..<6_000:  return (.supports(0.9), "well up the arm")
            default:        return (.supports(1.0), "far up the arm")
            }
        })
}
