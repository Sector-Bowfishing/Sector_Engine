//
//  LakeProfile.swift
//  Sector — Fish Intelligence, Phase 1
//
//  A lake's identity, its modelling configuration and — critically — what data
//  actually exists for it.
//
//  Lake-specific facts belong here, never in the engine. Phase 12 onboards a new
//  lake by writing one of these, not by forking the scorer.
//

import Foundation
#if canImport(CoreLocation)
import CoreLocation
#else
import SectorEngine   // the Linux CoreLocation shim
#endif

/// Every dataset a recommendation rests on, stamped so an old recommendation can
/// be tied to what produced it.
///
/// The existing Conditions Engine stamps nothing on a result, which is fine while
/// nothing is stored. Phase 10 logs which segment Sector recommended and how it
/// ranked; without versions that log cannot be interpreted a season later.
struct LakeDatasetVersions: Codable, Equatable {
    var lakeProfile: String
    var shoreline: String
    var environmentalModel: String
    var speciesModel: String?
    var vegetation: String?
    var bathymetry: String?
    var satelliteSceneId: String?
    var satelliteSceneDate: Date?

    static let unknown = LakeDatasetVersions(
        lakeProfile: "unknown", shoreline: "unknown", environmentalModel: "unknown")
}

/// Canonical lake identity. `id` matches the engine's directory (`"Name|ST"`),
/// so the two sides agree on what "this lake" means without a mapping table.
struct FishIntelLake: Codable, Equatable, Identifiable {
    let id: String
    let name: String
    let state: String
    let huc8: String
    let centroidLat: Double
    let centroidLon: Double

    var coordinate: CLLocationCoordinate2D {
        .init(latitude: centroidLat, longitude: centroidLon)
    }
}

/// How the water behaves where a segment sits. Geometry answers some of this;
/// geology does not, and is left `unknown` rather than guessed.
enum BasinClass: String, Codable, Equatable {
    case mainstem
    case largeTributaryArm
    case minorTributary
    case unknown
}

/// The hydrologic character of a tributary — whether it flashes with runoff or
/// is buffered by springs.
///
/// Every Guntersville tributary is `unknown` today. The working assumption is
/// that the Cumberland Plateau side behaves differently from the Sand Mountain
/// side, but no authoritative dataset classifying them was found, and this is
/// too load-bearing to guess at. It is an open research question.
enum HydrologicClass: String, Codable, Equatable {
    case karstSpringInfluenced
    case flashyRunoffDominated
    case mainstem
    case unknown
}

/// Hydrological bank convention: which side facing downstream.
enum BankSide: String, Codable, Equatable {
    case left, right, unknown
}

/// Where a segment's littoral boundary came from — and therefore how much to
/// trust its area and width.
enum LittoralBoundarySource: String, Codable, Equatable {
    /// Clipped to the shallow side of a charted depth contour.
    case ienc9ft
    /// A fixed offshore buffer, because nothing is charted here.
    case fixedBuffer

    var isDepthAware: Bool { self == .ienc9ft }
}

/// How a littoral band was bounded ALONG the shore.
///
/// Offshore and lateral are different limits and were conflated until the
/// Phase 5.2 geometry pass. This one answers "how far past my own endpoints may
/// I claim water", and the honest answer is sometimes "there was no way to
/// tell".
enum LittoralLateralBound: String, Codable, Equatable {
    /// Cut by the normals at the segment's own two endpoints. The good case.
    case endpointNormals
    /// A closed single-segment ring — an island small enough that one segment
    /// is the whole shoreline, so there are no endpoints to cut. The width cap
    /// is what holds these.
    case closedRing
    /// The normals would have closed the band to nothing, on the inside of a
    /// tight bend. The Voronoi cell alone bounds it, and the segment says so
    /// rather than being retired for having awkward geometry.
    case voronoiOnly
    /// Built before the lateral bound existed.
    case unbounded

    var isLaterallyBounded: Bool { self == .endpointNormals }
}

/// What we know about a segment's depth. Deliberately three states — "we looked
/// and there is nothing" is not the same as "we never looked".
enum DepthStatus: String, Codable, Equatable {
    case classified
    case unavailable
}

enum DepthClass: String, Codable, Equatable {
    case shallow, deep, unknown
}

/// What data a lake can actually offer. Read before promising anything.
struct LakeSensorAvailability: Codable, Equatable {
    var liveDischargeGauges: Int
    var liveStageGauges: Int
    var liveWaterTemperatureGauges: Int
    var liveTurbidityGauges: Int
    var reservoirPoolGaugeLid: String?
    var tailwaterGaugeLid: String?
    var bathymetryCoveragePct: Double
    var vegetationSurveyYear: Int?

    /// True when the lake has so little live instrumentation that a spatial
    /// recommendation rests mostly on static habitat and lake-wide conditions.
    /// Guntersville qualifies: two live gauges across 809 miles of shoreline.
    var isSparselyInstrumented: Bool {
        liveDischargeGauges + liveWaterTemperatureGauges + liveTurbidityGauges <= 3
    }
}

/// Everything lake-specific the models need.
struct LakeProfile: Codable, Equatable, Identifiable {
    var id: String { lake.id }

    let lake: FishIntelLake
    let versions: LakeDatasetVersions

    /// Segmentation parameters the shoreline was built with.
    let targetSegmentMeters: Double
    let littoralFallbackMeters: Double
    let littoralMaxMeters: Double
    let h3Resolution: Int

    let gisSource: String
    let depthSource: String?
    let depthContourMeters: Double?

    let sensors: LakeSensorAvailability

    /// Areas no recommendation may ever point at — dam safety zones, refuges,
    /// closed water. Empty today: no authoritative boundaries were found, which
    /// is a gap, not a statement that none exist.
    var restrictions: [LakeRestriction]

    /// Which species this waterbody supports. Deliberately per-lake: a universal
    /// species list would put alligator gar on Guntersville.
    var speciesAvailability: [SpeciesAvailability]
}

struct LakeRestriction: Codable, Equatable, Identifiable {
    enum Kind: String, Codable { case damSafety, refuge, private_, unsafe, seasonalClosure }
    let id: String
    let kind: Kind
    let name: String
    let source: String
    /// Segment ids this restriction excludes. Resolved at build time so Tier-0
    /// is a lookup, not a geometry test on every evaluation.
    let excludedSegmentIds: [String]
    let effectiveFrom: Date?
    let effectiveTo: Date?
}

/// Whether a species is present in THIS water — never a global list.
struct SpeciesAvailability: Codable, Equatable, Identifiable {
    enum Presence: String, Codable {
        case present
        case absent
        /// No reliable modern evidence either way. The default, and the reason
        /// alligator gar is not a Guntersville target until something says so.
        case unknown
    }
    var id: String { speciesId }
    let speciesId: String
    let commonName: String
    let presence: Presence
    let evidence: String?
    let evidenceVersion: String?
}
