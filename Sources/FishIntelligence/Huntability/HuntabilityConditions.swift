//
//  HuntabilityConditions.swift
//  Sector — Fish Intelligence, Phase 7 (Huntability)
//
//  Tonight, lake-wide, as the seeability side of the app already measures it.
//
//  THIS TYPE IS A NARROWING, NOT A NEW ENGINE. Sector already computes whether
//  tonight is worth going — `ConditionsAggregator` server-side, delivered as a
//  `ConditionsResult` with a 0–100 score, a `ConditionsBand`, per-`FactorKey`
//  breakdowns and capping gates. Phase 7 does not recompute any of that. It
//  takes the lake-wide seeability picture as INPUT and answers the one question
//  the lake-wide engine structurally cannot: not "is tonight good", but "is
//  THIS BANK good tonight".
//
//  Everything reused rather than rebuilt:
//    • `ConditionsBand(score:)` — the app's one band scheme, Prime 80 / Good 65
//      / Fair 50 / Poor. Huntability does not invent a second scale.
//    • `TurbidityType` — sediment versus algal, because the existing engine
//      already records that algal water kills the sightline about twice as fast
//      as the same reading of sediment.
//    • `ObservationOrigin` — Phase 1's provenance vocabulary, so a modelled
//      clarity and a measured one are distinguishable without a new enum.
//    • The GATE pattern — a severe-weather cap, as `ConditionsResult.gates`
//      already caps a score rather than quietly subtracting from it.
//
//  What is NOT here is anything about fish. Huntability assumes fish are
//  present and asks only whether a bowfisher could work the water.
//

import Foundation
import SectorEngine

/// The lake-wide half of tonight. One instance serves every segment.
struct HuntabilityConditions: Equatable {
    /// Sustained wind, mph.
    let windMph: Double?
    /// Direction the wind blows FROM, degrees, meteorological convention.
    let windFromDeg: Double?
    let gustMph: Double?

    /// How far a light reaches into the water, feet. The existing conditions
    /// engine's clarity factor speaks in these units.
    let clarityFt: Double?
    /// Where that number came from. A modelled clarity and a measured one score
    /// the same and are trusted differently — the same rule Phase 6 applies to
    /// tributary flow.
    let clarityOrigin: ObservationOrigin
    let turbidityType: TurbidityType

    /// Rain falling now, inches.
    let precipitationInchNow: Double?
    let cloudCoverPct: Double?
    /// 0…100. Bowfishing is a night sport and a bright moon costs contrast.
    let moonIlluminationPct: Double?
    /// Relative humidity, the existing engine's fog-risk proxy.
    let humidityPct: Double?

    /// An active NWS alert that makes the water unsafe. Present means a gate.
    let severeAlert: String?
    /// Wind floor implied by a severe-wind warning, mph.
    let alertWindFloorMph: Double?

    /// Modelled lake surface temperature, °F, and which way it is moving per
    /// day. Huntability itself does not read either of these — they are here
    /// because this type is ALREADY the lake-wide picture of tonight, and the
    /// biological state engine needs exactly these two numbers.
    ///
    /// THIS IS THE INPUT THAT DECIDES WHETHER SECTOR HAS AN ANSWER AT ALL.
    /// Wrenn's spawn window is 59–62°F on the warming limb, and it is the only
    /// state the attraction model covers, so these two values gate the entire
    /// habitat half of Fish Intelligence. They were previously a hardcoded 61
    /// and 0.8 — dead centre of the window, always warming — which meant the
    /// state resolved to `.spawn` every day of the year regardless of the
    /// actual water. Nil now means nil: the state engine withholds and the map
    /// says so, rather than being handed a number chosen to make it agree.
    let waterTempF: Double?
    let waterTempTrendFPerDay: Double?

    /// The Current Clarity Engine's per-bank clarity (Clarity Fusion Stage 4
    /// A/B). nil — the default, and production — is the lake-wide
    /// `clarityFt` above, exactly as shipped. Set only while
    /// `CurrentClarityFlags.huntability` is on.
    var canonicalClarity: CanonicalClarityLookup? = nil

    init(windMph: Double? = nil, windFromDeg: Double? = nil, gustMph: Double? = nil,
         clarityFt: Double? = nil,
         clarityOrigin: ObservationOrigin = .unavailable(.noSourceExists),
         turbidityType: TurbidityType = .unknown,
         precipitationInchNow: Double? = nil, cloudCoverPct: Double? = nil,
         moonIlluminationPct: Double? = nil, humidityPct: Double? = nil,
         severeAlert: String? = nil, alertWindFloorMph: Double? = nil,
         waterTempF: Double? = nil, waterTempTrendFPerDay: Double? = nil) {
        self.waterTempF = waterTempF
        self.waterTempTrendFPerDay = waterTempTrendFPerDay
        self.windMph = windMph
        self.windFromDeg = windFromDeg
        self.gustMph = gustMph
        self.clarityFt = clarityFt
        self.clarityOrigin = clarityOrigin
        self.turbidityType = turbidityType
        self.precipitationInchNow = precipitationInchNow
        self.cloudCoverPct = cloudCoverPct
        self.moonIlluminationPct = moonIlluminationPct
        self.humidityPct = humidityPct
        self.severeAlert = severeAlert
        self.alertWindFloorMph = alertWindFloorMph
    }

    /// The same night with a different wind, for scrubbing the map forward
    /// through the forecast.
    ///
    /// ONLY THE WIND MOVES. Cloud, moon, clarity, water temperature and any
    /// severe alert are carried across untouched — they are not what the
    /// forecast hour is being asked about, and quietly re-modelling them would
    /// mean the map showed a night nobody forecast. Water temperature in
    /// particular moves on a scale of days, not hours, so scrubbing to 3am
    /// must not be allowed to move a lake in or out of its spawning window.
    /// `gustMph` goes with the wind because a gust belongs to the hour its
    /// sustained wind belongs to; leaving the old one behind would pair one
    /// hour's gust with another hour's wind.
    func withWind(mph: Double?, fromDeg: Double?, gustMph: Double? = nil) -> Self {
        var c = HuntabilityConditions(
            windMph: mph, windFromDeg: fromDeg, gustMph: gustMph,
            clarityFt: clarityFt, clarityOrigin: clarityOrigin,
            turbidityType: turbidityType,
            precipitationInchNow: precipitationInchNow, cloudCoverPct: cloudCoverPct,
            moonIlluminationPct: moonIlluminationPct, humidityPct: humidityPct,
            severeAlert: severeAlert, alertWindFloorMph: alertWindFloorMph,
            waterTempF: waterTempF, waterTempTrendFPerDay: waterTempTrendFPerDay)
        c.canonicalClarity = canonicalClarity
        return c
    }

    /// The wind a segment actually faces, taking a severe-wind warning's floor
    /// into account the way the conditions engine already does.
    var effectiveWindMph: Double? {
        switch (windMph, alertWindFloorMph) {
        case (let w?, let floor?): return Swift.max(w, floor)
        case (let w?, nil):        return w
        case (nil, let floor?):    return floor
        case (nil, nil):           return nil
        }
    }
}
