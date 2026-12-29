//
//  EnvironmentalObservation.swift
//  Sector — Fish Intelligence, Phase 1
//
//  Where a number came from, carried with the number.
//
//  The existing Conditions Engine holds bare `Double`s and one boolean,
//  `waterTempEstimated`. That works when the only question is "what is the
//  score", and it fails completely once the question is "why is this stretch of
//  shoreline ranked above that one" — because the honest answer is often "we
//  measured one and modelled the other."
//
//  This vocabulary deliberately MIRRORS `EnvironmentProvenance` in the engine
//  package. One set of words for both engines: an origin that says what kind of
//  claim a value is, a coverage that says what geography it describes, and a
//  quality that feeds confidence without touching the score.
//

import Foundation
#if canImport(CoreLocation)
import CoreLocation
#else
import SectorEngine   // the Linux CoreLocation shim
#endif

/// What kind of claim a value is. Not "is it good" — what KIND.
enum ObservationOrigin: Equatable, Hashable {
    /// An instrument read the water. `siteCode` identifies which.
    case measured(siteCode: String?)
    /// A model produced it. Named, so a later calibration pass knows what to blame.
    case modelled(String)
    /// Computed from other values already in hand (a trend, a window maximum).
    case derived(String)
    /// A person reported it — a guide's clarity call, a logged water temp.
    case userReported
    /// Nothing answered. The reason matters: "no gauge exists on this lake" and
    /// "the nearest gauge is 40 miles away" degrade confidence differently and
    /// suggest different fixes.
    case unavailable(ObservationGap)

    var isAvailable: Bool { if case .unavailable = self { return false }; return true }
    var isMeasured: Bool { if case .measured = self { return true }; return false }

    /// Short label for the diagnostics sheet.
    var label: String {
        switch self {
        case .measured(let s):   return s.map { "measured · \($0)" } ?? "measured"
        case .modelled(let m):   return "modelled · \(m)"
        case .derived(let d):    return "derived · \(d)"
        case .userReported:      return "reported"
        case .unavailable(let g): return "unavailable · \(g.label)"
        }
    }
}

enum ObservationGap: Equatable, Hashable {
    case noSourceExists
    case fetchFailed
    case tooOld(hours: Double)
    case tooFar(miles: Double)
    case notApplicableHere
    /// The source exists and we are allowed to read it, but not to ship it.
    case licenceRestricted

    var label: String {
        switch self {
        case .noSourceExists:    return "no source"
        case .fetchFailed:       return "fetch failed"
        case .tooOld(let h):     return String(format: "%.0f h old", h)
        case .tooFar(let m):     return String(format: "%.0f mi away", m)
        case .notApplicableHere: return "not applicable"
        case .licenceRestricted: return "licence"
        }
    }
}

/// What geography a value actually describes.
///
/// Without this a caller cannot tell that a watershed rainfall total covers a
/// ~50 mile box while a stage reading covers one gauge — and will happily paint
/// both onto a 200 m segment as if they meant the same thing.
enum ObservationCoverage: Equatable, Hashable {
    case point(CLLocationCoordinate2D, radiusMiles: Double?)
    /// True of the whole waterbody. At 200 m spacing that is a MEASURED fact for
    /// weather, not a convenience: Open-Meteo returns identical wind and cloud
    /// at 0 m, 200 m and 1 km, changing only around 5 km.
    case lakeWide
    case watershed(approxMiles: Double)
    case grid(approxKm: Double)
    /// Resolved to one shoreline segment by a spatial transform.
    case segment(String)
    case unknown

    static func == (a: Self, b: Self) -> Bool { a.label == b.label }
    func hash(into h: inout Hasher) { h.combine(label) }

    var label: String {
        switch self {
        case .point(let c, let r):
            return String(format: "point(%.4f,%.4f,%.1f)", c.latitude, c.longitude, r ?? -1)
        case .lakeWide:            return "lakeWide"
        case .watershed(let m):    return String(format: "watershed(%.0f)", m)
        case .grid(let km):        return String(format: "grid(%.1f)", km)
        case .segment(let id):     return "segment(\(id))"
        case .unknown:             return "unknown"
        }
    }

    /// Is this value specific enough to distinguish two adjacent segments?
    /// `false` for everything lake-wide — which is most of what we have, and
    /// saying so plainly is the point.
    var resolvesWithinLake: Bool {
        switch self {
        case .segment, .point: return true
        case .grid(let km):    return km <= 1.0
        default:               return false
        }
    }
}

/// One time-aware environmental value with its full provenance.
struct EnvironmentalObservation<Value>: Identifiable {
    var id: String { "\(variable)@\(coverage.label)" }

    /// The thing measured, e.g. "waterTempF". Matches the engine's key so the
    /// two provenance records can be read together.
    let variable: String
    let value: Value?
    let unit: String
    let origin: ObservationOrigin
    /// When the observation was taken. nil for a model with no single instant.
    let observedAt: Date?
    /// When this process obtained it — distinct from `observedAt`, and the pair
    /// is what makes "3-day-old satellite" different from "6-hour-old weather".
    let ingestedAt: Date
    let coverage: ObservationCoverage
    /// 0…1. An input to confidence, never to the score.
    let quality: Double
    /// Plus-or-minus, in `unit`, where the source states one.
    let uncertainty: Double?

    init(variable: String, value: Value?, unit: String = "",
         origin: ObservationOrigin, observedAt: Date? = nil,
         ingestedAt: Date = Date(), coverage: ObservationCoverage = .unknown,
         quality: Double, uncertainty: Double? = nil) {
        self.variable = variable
        self.value = value
        self.unit = unit
        self.origin = origin
        self.observedAt = observedAt
        self.ingestedAt = ingestedAt
        self.coverage = coverage
        self.quality = quality
        self.uncertainty = uncertainty
    }

    /// Age in hours at `now`, or nil when the value has no observation time.
    func ageHours(at now: Date = Date()) -> Double? {
        observedAt.map { now.timeIntervalSince($0) / 3600 }
    }

    /// Freshness judged against what this KIND of value should be, not one
    /// global rule. A 30-day-old vegetation survey is current; 30-day-old
    /// discharge is meaningless. Validation gate G exists to prove this.
    func isFresh(at now: Date = Date(), maxAge: TimeInterval) -> Bool {
        guard let observedAt else { return origin.isAvailable }
        return now.timeIntervalSince(observedAt) <= maxAge
    }
}

/// Comparable when the value it wraps is — so a resolution carrying its inputs
/// can be compared, which is what a scenario test needs.
extension EnvironmentalObservation: Equatable where Value: Equatable {
    static func == (a: Self, b: Self) -> Bool {
        a.variable == b.variable && a.value == b.value && a.unit == b.unit
            && a.origin == b.origin && a.observedAt == b.observedAt
            && a.coverage == b.coverage && a.quality == b.quality
            && a.uncertainty == b.uncertainty
    }
}

/// How long each class of value stays useful. One rule per kind — deliberately
/// not one rule for everything.
enum ObservationFreshness {
    static let discharge: TimeInterval = 3 * 3600
    static let stage: TimeInterval = 3 * 3600
    static let waterTemperature: TimeInterval = 6 * 3600
    static let turbidity: TimeInterval = 6 * 3600
    static let weather: TimeInterval = 2 * 3600
    static let rainfall: TimeInterval = 12 * 3600
    static let satelliteScene: TimeInterval = 10 * 24 * 3600
    static let vegetationSurvey: TimeInterval = 365 * 24 * 3600
    /// Bathymetry does not go stale in the way a reading does — it goes
    /// OBSOLETE, which is a different problem and a different conversation.
    /// The Guntersville source is a 2007 survey.
    static let bathymetry: TimeInterval = .infinity
}

/// Whether a source is usable right now — the thing a diagnostics screen shows
/// and a confidence model reads.
enum DataSourceHealth: String, Equatable {
    case operational
    case stale
    case degraded
    case unavailable
    case rateLimited
    /// Reachable and correct, but we may not ship what it returns.
    case licensingDisabled

    var isUsable: Bool { self == .operational || self == .stale || self == .degraded }
}

struct DataSourceStatus: Identifiable {
    var id: String { provider }
    let provider: String
    let product: String
    let health: DataSourceHealth
    let lastSuccess: Date?
    let lastFailure: Date?
    let note: String?
}
