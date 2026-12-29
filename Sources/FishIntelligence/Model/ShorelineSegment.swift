//
//  ShorelineSegment.swift
//  Sector — Fish Intelligence, Phase 1
//
//  The unit of recommendation: roughly 200 m of shoreline and the bowfishable
//  water in front of it.
//
//  Not a grid cell and not an H3 hex. Bowfishing is a shoreline search, so the
//  thing being ranked is a stretch of bank. H3 still earns its keep underneath
//  as a covariate raster (satellite, vegetation, wind fetch), summarised ONTO
//  these segments rather than replacing them.
//
//  Geometry-free by design. Polygons belong to the Mapbox source; the scorer
//  never needs them, and keeping them out is what lets ~6,500 segments be
//  evaluated without touching a map.
//

import Foundation
#if canImport(CoreLocation)
import CoreLocation
#else
import SectorEngine   // the Linux CoreLocation shim
#endif

struct ShorelineSegment: Codable, Equatable, Identifiable {

    /// Stable across regeneration, and carried across dataset refreshes by
    /// nearest-anchor matching rather than reissued. IDs are what Phase 10's
    /// observation log is keyed on; renumbering them silently orphans history.
    let id: String

    /// Which closed ring this came from — "main" or an island. Neighbours are
    /// only meaningful within a ring.
    let ring: String
    let indexInRing: Int
    let previousSegmentId: String?
    let nextSegmentId: String?

    /// Midpoint of the shoreline chain. Also the key used to carry the id
    /// forward when the source geometry is refreshed.
    let anchorLat: Double
    let anchorLon: Double
    /// H3 cell of the anchor — the join key for raster covariates.
    let anchorH3: String
    /// Every H3 cell the littoral polygon touches.
    let h3Cells: [String]

    let shorelineLengthM: Double
    let littoralAreaM2: Double
    /// Measured offshore extent, not area ÷ length.
    let littoralWidthM: Double
    let littoralBoundary: LittoralBoundarySource
    /// How the band was bounded ALONG the shore, as distinct from offshore.
    ///
    /// A Voronoi cell has no lateral limit, so before Phase 5.2 a segment could
    /// own the round end cap of its own offshore buffer — water beside its bank
    /// rather than off it. Bands are now cut by the normals at their own
    /// endpoints. A closed single-segment island ring has no endpoints to cut,
    /// and a bank on a tight bend can have its wedge closed off entirely; both
    /// say so here rather than pretending to a bound they do not have.
    let littoralLateralBound: LittoralLateralBound
    /// The offshore distance actually applied, in metres. Below the lake's cap
    /// when the width limit reduced it.
    let littoralOffshoreCapM: Double
    /// Area before the width cap, when one applied. nil is the common case.
    ///
    /// A 123 m island ring once held 280,602 m² of water — an effective width
    /// of 2,279 m off 123 m of bank. The cap removed it; this field means the
    /// number is reduced rather than lost.
    let littoralUncappedAreaM2: Double?

    /// Over-water distance in 16 compass sectors, metres, measured at build
    /// time. Index 0 is due north, then clockwise every 22.5°.
    ///
    /// Bearings pointing inland read 0, which is why no outward normal is
    /// stored: a ray that leaves the water at its first step has no fetch.
    /// A ray stops at the FIRST land it meets, so water beyond an island does
    /// not count.
    let fetchByBearingM: [Int]
    /// The longest of those, for a quick exposure read.
    let maxFetchM: Double

    /// Over-water distance in one direction, by 22.5° sector.
    func fetch(towards bearingDeg: Double) -> Double? {
        guard fetchByBearingM.count == 16 else { return nil }
        let normalised = (bearingDeg.truncatingRemainder(dividingBy: 360) + 360)
            .truncatingRemainder(dividingBy: 360)
        let sector = Int((normalised / 22.5).rounded()) % 16
        return Double(fetchByBearingM[sector])
    }

    /// Open water the wind crosses before it reaches this bank.
    ///
    /// `windFromDeg` is the meteorological convention — the direction the wind
    /// blows FROM — so the fetch that matters is the one looking INTO the wind.
    func upwindFetchM(windFromDeg: Double) -> Double? {
        fetch(towards: windFromDeg)
    }

    /// Area ÷ shoreline length. NOT the offshore extent — `littoralWidthM` is
    /// that — but it is the number an area-weighted habitat term implicitly
    /// uses, so it is the one worth checking.
    var effectiveWidthM: Double {
        shorelineLengthM > 0 ? littoralAreaM2 / shorelineLengthM : 0
    }
    /// Whether the width cap reduced this segment's water.
    var isWidthCapped: Bool { littoralUncappedAreaM2 != nil }

    // Where it sits
    let lakeRegion: String
    let basinClass: BasinClass
    let bank: BankSide
    let distanceToChannelM: Double
    let tributaryId: String?
    let distanceToTributaryM: Double?
    /// Through the water to the mouth of this bank's own arm (the hydrologic
    /// arm graph). ONLY the Tributary Influence layer reads it; the species
    /// models keep `distanceToTributaryM`. nil off the arms.
    let throughWaterToArmMouthM: Double?
    let hydrologicClass: HydrologicClass

    // Depth — three states, never a fabricated number
    let depthSource: String?
    let depthStatus: DepthStatus
    let depthClass: DepthClass
    /// Distance to water past the charted contour. The spec's "distance to
    /// deeper water" and "channel-edge proximity" both come from this.
    let distanceToDeepWaterM: Double?

    // MARK: Vegetation
    //
    // `vegetationStatus` is "classified" once a derivation has run, and
    // "unavailable" otherwise. A STATUS ALONE WAS NEVER ENOUGH: the attraction
    // model's spawning-cover factor checked the status, found no value to
    // read, and returned "vegetation classified but unmodelled" — so even a
    // perfect survey would have changed nothing. `vegetationIndex` is the
    // value that was missing.
    let vegetationSource: String?
    let vegetationStatus: String
    /// Mean NDVI over this segment's littoral water, −1…+1.
    ///
    /// SURFACE-REACHING VEGETATION ONLY. Topped-out hydrilla and milfoil, pads
    /// and emergent stands lift it; beds well below the surface do not, and a
    /// dense algal bloom is indistinguishable from a vascular plant. Named
    /// `index` rather than `cover` or `density` because it is a reflectance
    /// ratio, not a percentage of anything.
    let vegetationIndex: Double?
    /// The acquisition the index came from. Vegetation is seasonal and a
    /// reading without its date is a reading that will be believed too long.
    let vegetationObservedOn: String?
    let substrateSource: String?

    /// Restriction ids excluding this segment. Empty is not "unrestricted" — it
    /// is "no restriction dataset has been ingested".
    let restrictions: [String]

    /// How much to trust this segment's STATIC description, before any
    /// conditions are applied. Higher where the littoral edge came from a real
    /// survey than where it is a fixed offset with nothing behind it.
    let staticConfidence: Double

    var anchor: CLLocationCoordinate2D { .init(latitude: anchorLat, longitude: anchorLon) }

    /// A segment on the main river rather than up an arm.
    var isMainstem: Bool { basinClass == .mainstem }

    /// Shallow enough to shoot, as far as anything charted says. `nil` means
    /// unknown — which is not the same as `false`.
    var isShallow: Bool? {
        switch depthStatus {
        case .classified:  return depthClass == .shallow
        case .unavailable: return nil
        }
    }

    private enum CodingKeys: String, CodingKey {
        case id, ring, indexInRing, previousSegmentId, nextSegmentId
        case anchor, anchorH3, h3Cells
        case shorelineLengthM, littoralAreaM2, littoralWidthM, littoralBoundary
        case littoralLateralBound, littoralOffshoreCapM, littoralUncappedAreaM2
        case fetchByBearingM, maxFetchM
        case lakeRegion, basinClass, bank, distanceToChannelM
        case tributaryId, distanceToTributaryM, throughWaterToArmMouthM, hydrologicClass
        case depthSource, depthStatus, depthClass, distanceToDeepWaterM
        case vegetationSource, vegetationStatus, substrateSource
        case vegetationIndex, vegetationObservedOn
        case restrictions, staticConfidence
        case anchorLat, anchorLon
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        ring = try c.decode(String.self, forKey: .ring)
        indexInRing = try c.decode(Int.self, forKey: .indexInRing)
        previousSegmentId = try c.decodeIfPresent(String.self, forKey: .previousSegmentId)
        nextSegmentId = try c.decodeIfPresent(String.self, forKey: .nextSegmentId)

        // The generator writes the anchor as [lat, lon]; accept either shape so
        // a hand-written fixture stays readable.
        if let pair = try? c.decode([Double].self, forKey: .anchor), pair.count == 2 {
            anchorLat = pair[0]; anchorLon = pair[1]
        } else {
            anchorLat = try c.decode(Double.self, forKey: .anchorLat)
            anchorLon = try c.decode(Double.self, forKey: .anchorLon)
        }
        anchorH3 = try c.decode(String.self, forKey: .anchorH3)
        h3Cells = try c.decodeIfPresent([String].self, forKey: .h3Cells) ?? []

        shorelineLengthM = try c.decode(Double.self, forKey: .shorelineLengthM)
        littoralAreaM2 = try c.decode(Double.self, forKey: .littoralAreaM2)
        littoralWidthM = try c.decode(Double.self, forKey: .littoralWidthM)
        littoralBoundary = try c.decodeIfPresent(LittoralBoundarySource.self,
                                                 forKey: .littoralBoundary) ?? .fixedBuffer
        littoralLateralBound = try c.decodeIfPresent(LittoralLateralBound.self,
                                                     forKey: .littoralLateralBound)
            ?? .unbounded
        littoralOffshoreCapM = try c.decodeIfPresent(Double.self,
                                                     forKey: .littoralOffshoreCapM)
            ?? littoralWidthM
        littoralUncappedAreaM2 = try c.decodeIfPresent(Double.self,
                                                       forKey: .littoralUncappedAreaM2)
        fetchByBearingM = try c.decodeIfPresent([Int].self, forKey: .fetchByBearingM) ?? []
        maxFetchM = try c.decodeIfPresent(Double.self, forKey: .maxFetchM)
            ?? Double(fetchByBearingM.max() ?? 0)

        lakeRegion = try c.decode(String.self, forKey: .lakeRegion)
        basinClass = try c.decodeIfPresent(BasinClass.self, forKey: .basinClass) ?? .unknown
        bank = try c.decodeIfPresent(BankSide.self, forKey: .bank) ?? .unknown
        distanceToChannelM = try c.decodeIfPresent(Double.self, forKey: .distanceToChannelM) ?? 0
        tributaryId = try c.decodeIfPresent(String.self, forKey: .tributaryId)
        distanceToTributaryM = try c.decodeIfPresent(Double.self, forKey: .distanceToTributaryM)
        throughWaterToArmMouthM = try c.decodeIfPresent(Double.self, forKey: .throughWaterToArmMouthM)
        hydrologicClass = try c.decodeIfPresent(HydrologicClass.self,
                                                forKey: .hydrologicClass) ?? .unknown

        depthSource = try c.decodeIfPresent(String.self, forKey: .depthSource)
        depthStatus = try c.decodeIfPresent(DepthStatus.self, forKey: .depthStatus) ?? .unavailable
        depthClass = try c.decodeIfPresent(DepthClass.self, forKey: .depthClass) ?? .unknown
        distanceToDeepWaterM = try c.decodeIfPresent(Double.self, forKey: .distanceToDeepWaterM)

        vegetationSource = try c.decodeIfPresent(String.self, forKey: .vegetationSource)
        vegetationStatus = try c.decodeIfPresent(String.self, forKey: .vegetationStatus) ?? "unavailable"
        vegetationIndex = try c.decodeIfPresent(Double.self, forKey: .vegetationIndex)
        vegetationObservedOn = try c.decodeIfPresent(String.self, forKey: .vegetationObservedOn)
        substrateSource = try c.decodeIfPresent(String.self, forKey: .substrateSource)
        restrictions = try c.decodeIfPresent([String].self, forKey: .restrictions) ?? []
        staticConfidence = try c.decodeIfPresent(Double.self, forKey: .staticConfidence) ?? 0.4
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(id, forKey: .id)
        try c.encode(ring, forKey: .ring)
        try c.encode(indexInRing, forKey: .indexInRing)
        try c.encodeIfPresent(previousSegmentId, forKey: .previousSegmentId)
        try c.encodeIfPresent(nextSegmentId, forKey: .nextSegmentId)
        try c.encode([anchorLat, anchorLon], forKey: .anchor)
        try c.encode(anchorH3, forKey: .anchorH3)
        try c.encode(h3Cells, forKey: .h3Cells)
        try c.encode(shorelineLengthM, forKey: .shorelineLengthM)
        try c.encode(littoralAreaM2, forKey: .littoralAreaM2)
        try c.encode(littoralWidthM, forKey: .littoralWidthM)
        try c.encode(littoralBoundary, forKey: .littoralBoundary)
        try c.encode(littoralLateralBound, forKey: .littoralLateralBound)
        try c.encode(littoralOffshoreCapM, forKey: .littoralOffshoreCapM)
        try c.encodeIfPresent(littoralUncappedAreaM2, forKey: .littoralUncappedAreaM2)
        try c.encode(fetchByBearingM, forKey: .fetchByBearingM)
        try c.encode(maxFetchM, forKey: .maxFetchM)
        try c.encode(lakeRegion, forKey: .lakeRegion)
        try c.encode(basinClass, forKey: .basinClass)
        try c.encode(bank, forKey: .bank)
        try c.encode(distanceToChannelM, forKey: .distanceToChannelM)
        try c.encodeIfPresent(tributaryId, forKey: .tributaryId)
        try c.encodeIfPresent(distanceToTributaryM, forKey: .distanceToTributaryM)
        try c.encodeIfPresent(throughWaterToArmMouthM, forKey: .throughWaterToArmMouthM)
        try c.encode(hydrologicClass, forKey: .hydrologicClass)
        try c.encodeIfPresent(depthSource, forKey: .depthSource)
        try c.encode(depthStatus, forKey: .depthStatus)
        try c.encode(depthClass, forKey: .depthClass)
        try c.encodeIfPresent(distanceToDeepWaterM, forKey: .distanceToDeepWaterM)
        try c.encodeIfPresent(vegetationSource, forKey: .vegetationSource)
        try c.encode(vegetationStatus, forKey: .vegetationStatus)
        try c.encodeIfPresent(vegetationIndex, forKey: .vegetationIndex)
        try c.encodeIfPresent(vegetationObservedOn, forKey: .vegetationObservedOn)
        try c.encodeIfPresent(substrateSource, forKey: .substrateSource)
        try c.encode(restrictions, forKey: .restrictions)
        try c.encode(staticConfidence, forKey: .staticConfidence)
    }
}

/// A tributary as the models need it: where it enters, what drains into it, and
/// whether anyone is measuring it.
struct Tributary: Codable, Equatable, Identifiable {
    let id: String
    let name: String

    /// Where the named channel meets the main river — the hydrologic mouth.
    let confluenceLat: Double?
    let confluenceLon: Double?
    /// Where natural channel ends and reservoir begins: the head of the
    /// embayment. Usually more useful than the confluence for runoff influence,
    /// because it is where the creek's water actually arrives.
    let embaymentHeadLat: Double?
    let embaymentHeadLon: Double?

    let naturalChannelKm: Double
    let reservoirPathKm: Double
    let huc8: String
    let reachCode: String

    let usgsSite: String?
    let usgsSiteName: String?
    let usgsParameters: [String]
    /// NHDPlus COMID, sampled UP the natural channel — never at the mouth, where
    /// the lookup snaps to the mainstem.
    let nwmFeatureId: String?

    let hydrologicClass: HydrologicClass
    let armClass: BasinClass
    /// measured (a live gauge) · modeled (NWM only) · unavailable.
    let flowSupport: String
    let segmentIds: [String]
    let source: String

    var confluence: CLLocationCoordinate2D? {
        guard let confluenceLat, let confluenceLon else { return nil }
        return .init(latitude: confluenceLat, longitude: confluenceLon)
    }

    /// A live gauge on this creek, as opposed to a model standing in for one.
    var hasLiveFlow: Bool { flowSupport == "measured" }

    private enum CodingKeys: String, CodingKey {
        case id, name, confluence, embaymentHead
        case naturalChannelKm, reservoirPathKm, huc8, reachCode
        case usgsSite, usgsSiteName, usgsParameters, nwmFeatureId
        case hydrologicClass, armClass, flowSupport, segmentIds, source
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        name = try c.decode(String.self, forKey: .name)
        // Both points are written as [lat, lon] pairs, and either can be absent
        // — a creek with no natural channel in this HUC has no embayment head.
        let conf = try c.decodeIfPresent([Double].self, forKey: .confluence)
        confluenceLat = conf?.count == 2 ? conf?[0] : nil
        confluenceLon = conf?.count == 2 ? conf?[1] : nil
        let head = try c.decodeIfPresent([Double].self, forKey: .embaymentHead)
        embaymentHeadLat = head?.count == 2 ? head?[0] : nil
        embaymentHeadLon = head?.count == 2 ? head?[1] : nil

        naturalChannelKm = try c.decodeIfPresent(Double.self, forKey: .naturalChannelKm) ?? 0
        reservoirPathKm = try c.decodeIfPresent(Double.self, forKey: .reservoirPathKm) ?? 0
        huc8 = try c.decodeIfPresent(String.self, forKey: .huc8) ?? ""
        reachCode = try c.decodeIfPresent(String.self, forKey: .reachCode) ?? ""
        usgsSite = try c.decodeIfPresent(String.self, forKey: .usgsSite)
        usgsSiteName = try c.decodeIfPresent(String.self, forKey: .usgsSiteName)
        usgsParameters = try c.decodeIfPresent([String].self, forKey: .usgsParameters) ?? []
        nwmFeatureId = try c.decodeIfPresent(String.self, forKey: .nwmFeatureId)
        hydrologicClass = try c.decodeIfPresent(HydrologicClass.self,
                                                forKey: .hydrologicClass) ?? .unknown
        armClass = try c.decodeIfPresent(BasinClass.self, forKey: .armClass) ?? .unknown
        flowSupport = try c.decodeIfPresent(String.self, forKey: .flowSupport) ?? "unavailable"
        segmentIds = try c.decodeIfPresent([String].self, forKey: .segmentIds) ?? []
        source = try c.decodeIfPresent(String.self, forKey: .source) ?? ""
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(id, forKey: .id)
        try c.encode(name, forKey: .name)
        if let confluenceLat, let confluenceLon {
            try c.encode([confluenceLat, confluenceLon], forKey: .confluence)
        }
        if let embaymentHeadLat, let embaymentHeadLon {
            try c.encode([embaymentHeadLat, embaymentHeadLon], forKey: .embaymentHead)
        }
        try c.encode(naturalChannelKm, forKey: .naturalChannelKm)
        try c.encode(reservoirPathKm, forKey: .reservoirPathKm)
        try c.encode(huc8, forKey: .huc8)
        try c.encode(reachCode, forKey: .reachCode)
        try c.encodeIfPresent(usgsSite, forKey: .usgsSite)
        try c.encodeIfPresent(usgsSiteName, forKey: .usgsSiteName)
        try c.encode(usgsParameters, forKey: .usgsParameters)
        try c.encodeIfPresent(nwmFeatureId, forKey: .nwmFeatureId)
        try c.encode(hydrologicClass, forKey: .hydrologicClass)
        try c.encode(armClass, forKey: .armClass)
        try c.encode(flowSupport, forKey: .flowSupport)
        try c.encode(segmentIds, forKey: .segmentIds)
        try c.encode(source, forKey: .source)
    }
}
