//
//  TributaryInfluence.swift
//  Sector — Fish Intelligence
//
//  Where creek water reaches the lake, and how confident Sector is about the
//  creek behind it.
//
//  THIS IS GEOMETRY, NOT BIOLOGY. It says "this stretch of bank is 400 m from
//  the mouth of a large tributary arm whose flow is measured at a USGS gauge".
//  It does NOT say fish are there, and it must never be presented as though it
//  does — no attraction band, no score, no recommendation. Creek mouths matter
//  to a bowfisher for reasons Sector can state plainly (runoff carries colour
//  and bait, an arm fills and falls before the main lake does) and for reasons
//  it cannot yet measure. The layer draws the first part and stays quiet about
//  the second.
//
//  WHAT IT MEASURES. `throughWaterToArmMouthM`: through the water, from the
//  bank to the mouth of its own arm in the hydrologic arm graph (Clarity
//  Fusion). It replaced `distanceToTributaryM` here on 2026-09-28: that was a
//  straight line to the creek's whole named line chain, and once banks took
//  their arm by the water, 414 of them carried a distance to a different
//  creek than the one they are drawn for. The species models still read
//  `distanceToTributaryM`; only this layer moved. Guntersville: 4,268 of
//  6,504 banks sit in an arm with a distance (main-stem banks belong to no
//  creek), median 3.5 km. Nothing is derived, fetched or invented here — this
//  reads what the profile already knows and bands it for drawing.
//
//  THE BANDS ARE A PRESENTATION CHOICE AND SAY SO. There is no published decay
//  constant for "how far a creek's influence extends", and inventing one and
//  calling it a model would be exactly the fabrication this codebase refuses
//  everywhere else. So this bands raw distance, the bands are named for what
//  they measure — distance — and the legend says the same.
//

import Foundation

/// How close a stretch of bank is to the mouth of the creek it belongs to.
///
/// Named for distance because that is what it measures. A band is not a claim
/// about fish, water colour or anything else Sector has not measured.
enum TributaryProximity: String, CaseIterable, Equatable {
    /// Inside the mouth. The creek's own water, not the main lake's.
    case atMouth
    /// Close enough that the arm and the lake meet here.
    case near
    /// Still within the arm's reach on a normal flow.
    case within
    /// In a creek's arm, but more than 2.5 km through the water from its mouth.
    case beyond

    /// Metres. Round numbers, chosen to be legible on a legend rather than
    /// derived from anything — see the file header.
    static func band(metres d: Double) -> TributaryProximity {
        switch d {
        case ..<250:   return .atMouth
        case ..<1_000: return .near
        case ..<2_500: return .within
        default:       return .beyond
        }
    }

    var label: String {
        switch self {
        case .atMouth: return "At the mouth"
        case .near:    return "Near"
        case .within:  return "Within reach"
        case .beyond:  return "Farther from the mouth"
        }
    }

    /// Only the first three are drawn. `beyond` means "associated with a creek
    /// but not meaningfully in it", and shading the whole lake faintly would
    /// say nothing while making everything else harder to read.
    var isDrawn: Bool { self != .beyond }
}

/// One stretch of bank's relationship to its creek.
struct SegmentTributaryInfluence: Equatable, Identifiable {
    var id: String { segmentId }
    let segmentId: String
    let tributaryId: String
    let tributaryName: String
    let distanceM: Double
    let proximity: TributaryProximity
    /// The profile's own classification, passed through.
    let armClass: BasinClass
    /// `measured` (a real gauge), `modeled`, or `unavailable`. Shown rather
    /// than folded in: a creek with a USGS gauge behind it and one with a
    /// national-model estimate are different things to trust.
    let flowSupport: String

    var hasGauge: Bool { flowSupport == "measured" }
    var isMajorArm: Bool { armClass == .largeTributaryArm }
}

enum TributaryInfluenceEngine {

    /// Read the profile. Nothing is computed that the profile does not already
    /// contain, and a segment with no association is simply absent rather than
    /// being given a default.
    static func build(segments: [ShorelineSegment],
                      tributaries: [Tributary]) -> [SegmentTributaryInfluence] {
        let byId = Dictionary(uniqueKeysWithValues: tributaries.map { ($0.id, $0) })
        return segments.compactMap { seg in
            guard let tid = seg.tributaryId,
                  let d = seg.throughWaterToArmMouthM,
                  let trib = byId[tid] else { return nil }
            return SegmentTributaryInfluence(
                segmentId: seg.id,
                tributaryId: tid,
                tributaryName: trib.name,
                distanceM: d,
                proximity: .band(metres: d),
                armClass: trib.armClass,
                flowSupport: trib.flowSupport)
        }
    }

    /// What the layer can honestly say it covers, for the diagnostics sheet
    /// and for the onboarding readiness report.
    static func coverage(_ influences: [SegmentTributaryInfluence],
                         of total: Int) -> (associated: Int, drawn: Int, gauged: Int) {
        (influences.count,
         influences.filter { $0.proximity.isDrawn }.count,
         influences.filter(\.hasGauge).count)
    }
}
