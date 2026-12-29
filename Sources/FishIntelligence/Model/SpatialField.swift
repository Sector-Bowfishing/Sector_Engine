//
//  SpatialField.swift
//  Sector — Fish Intelligence, Phase 1
//
//  How one lake-wide acquisition becomes ~6,500 per-segment values.
//
//  A `SpatialField` is a pure function from a segment to a provenanced value. It
//  performs NO I/O — that is the whole architectural point. The environment is
//  fetched once per lake per TTL; everything below that line is local
//  arithmetic, which is why scoring every Guntersville segment costs about a
//  tenth of a second rather than fifty thousand network reads.
//
//  Lake-wide fields return a constant tagged `.lakeWide`. That is honest rather
//  than lazy: at 200 m spacing Open-Meteo returns identical wind and cloud, and
//  claiming otherwise would be the false precision the plan forbids.
//

import Foundation

/// A value resolved for one segment, with its provenance intact.
typealias SegmentValue = EnvironmentalObservation<Double>

/// A pure spatial transform: lake environment in, per-segment value out.
///
/// Conforming types must be deterministic and free of I/O. Validation gate N
/// exists to prove it.
protocol SpatialField {
    /// The `ConditionsInput`-compatible variable name this produces.
    var variable: String { get }
    /// What geography the underlying source describes, before any interpolation.
    var sourceCoverage: ObservationCoverage { get }
    func value(for segment: ShorelineSegment) -> SegmentValue
}

/// The common case: one number that is genuinely true of the whole lake.
///
/// Wind, cloud, pressure, moon, pool elevation and dam generation are all this.
/// Resisting the urge to fake sub-lake variation in them is what keeps the
/// confidence model meaningful.
struct LakeWideField: SpatialField {
    let variable: String
    let unit: String
    let reading: Double?
    let origin: ObservationOrigin
    let observedAt: Date?
    let quality: Double
    var sourceCoverage: ObservationCoverage = .lakeWide

    func value(for segment: ShorelineSegment) -> SegmentValue {
        SegmentValue(variable: variable, value: reading, unit: unit, origin: origin,
                     observedAt: observedAt, coverage: .lakeWide, quality: quality)
    }
}

/// A value that varies with distance from a tributary mouth.
///
/// Runoff enters at a creek's mouth and dilutes as it mixes into the main lake.
/// Segments inside the arm get most of the tributary signal; mainstem segments
/// get the lake baseline; the transition is monotonic in distance.
///
/// The interpolation carries its own honesty problem, and the type records it:
/// with two live gauges on the entire reservoir, the signal being spread is
/// nearly always modelled. `origin` reflects the SOURCE, not the arithmetic.
struct TributaryInfluenceField: SpatialField {
    let variable: String
    let unit: String
    /// Per-tributary value, by tributary id.
    let byTributary: [String: Double]
    /// What the main lake reads where no arm dominates.
    let baseline: Double?
    /// Distance over which arm influence decays to the baseline.
    let mixingDistanceM: Double
    let origin: ObservationOrigin
    let observedAt: Date?
    let baseQuality: Double
    var sourceCoverage: ObservationCoverage = .watershed(approxMiles: 24)

    func value(for segment: ShorelineSegment) -> SegmentValue {
        guard let tribId = segment.tributaryId,
              let armValue = byTributary[tribId] else {
            return SegmentValue(variable: variable, value: baseline, unit: unit,
                                origin: origin, observedAt: observedAt,
                                coverage: .lakeWide, quality: baseQuality * 0.8)
        }
        guard let baseline else {
            return SegmentValue(variable: variable, value: armValue, unit: unit,
                                origin: origin, observedAt: observedAt,
                                coverage: .segment(segment.id), quality: baseQuality)
        }
        // Full arm influence at the mouth, decaying to the lake baseline.
        let d = segment.distanceToTributaryM ?? mixingDistanceM
        let influence = max(0, min(1, 1 - d / mixingDistanceM))
        let blended = armValue * influence + baseline * (1 - influence)
        // An interpolated value is less trustworthy the further it is from the
        // thing actually measured.
        let quality = baseQuality * (0.6 + 0.4 * influence)
        return SegmentValue(variable: variable, value: blended, unit: unit,
                            origin: origin, observedAt: observedAt,
                            coverage: .segment(segment.id), quality: quality)
    }
}

/// A value that is simply absent here.
///
/// Exists so a missing input is an explicit object rather than a nil that some
/// later `?? 0` quietly turns into data. The plan is emphatic about this:
/// missing data must not silently become average data.
struct UnavailableField: SpatialField {
    let variable: String
    let unit: String
    let gap: ObservationGap
    var sourceCoverage: ObservationCoverage = .unknown

    func value(for segment: ShorelineSegment) -> SegmentValue {
        SegmentValue(variable: variable, value: nil, unit: unit,
                     origin: .unavailable(gap), coverage: .unknown, quality: 0)
    }
}

/// Everything resolved for one segment at one moment — the input every later
/// phase consumes.
///
/// Built by pure transforms over a single lake acquisition. Nothing in here
/// touched a network.
struct SegmentEnvironment: Identifiable {
    var id: String { segmentId }
    let segmentId: String
    let resolvedAt: Date
    let values: [String: SegmentValue]
    /// The dataset versions behind this, so a stored recommendation stays
    /// interpretable after the models move on.
    let versions: LakeDatasetVersions

    subscript(_ variable: String) -> SegmentValue? { values[variable] }

    func number(_ variable: String) -> Double? { values[variable]?.value }

    /// Variables with no usable source here — what a confidence model reads and
    /// what a diagnostics screen shows.
    var unavailable: [SegmentValue] {
        values.values.filter { !$0.origin.isAvailable }.sorted { $0.variable < $1.variable }
    }

    /// Share of values that came from an instrument rather than a model. On a
    /// lake with two live gauges this is low, and saying so is the point.
    var measuredFraction: Double {
        guard !values.isEmpty else { return 0 }
        return Double(values.values.filter(\.origin.isMeasured).count) / Double(values.count)
    }
}
