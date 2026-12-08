import XCTest
@testable import SectorEngine

/// Sector_Ops #43, #44: the Lake level/trend customer path reads only the CUSTOMER-lane copy and fails closed at every gate.
final class LakeLevelOutputTests: XCTestCase {
    struct Reader: BrainOutputReader {
        let nodes: [String: String]
        func get(_ path: String) async throws -> Data? { nodes[path].map { Data($0.utf8) } }
    }

    static let lake = "wheeler-lake-al"
    static let on = LakeLevelEligibility(enabled: true, eligibleLakeIds: [lake])
    static let now = ISO8601DateFormatter().date(from: "2026-11-01T21:00:00Z")!

    static func copy(status: String = "AVAILABLE", schema: String = LakeLevelOutputAPI.copySchema, lakeId: String = lake,
                     elevation: String = "555.62", trend: String = "FALLING", freshUntil: String = "2026-11-01T21:20:00Z") -> String {
        """
        {"schema":"\(schema)","lakeId":"\(lakeId)","status":"\(status)","elevationFt":\(elevation),"datum":"NGVD29",
         "observationTime":"2026-11-01T20:00:00Z","sourceAgeHours":1.2,"trend":"\(trend)","change24hFt":-0.15,
         "freshUntil":"\(freshUntil)","brainId":"lake-brain","futureField":1}
        """
    }

    static func reader(_ copy: String = copy()) -> Reader {
        Reader(nodes: [LakeLevelOutputAPI.copyPath(lake): copy])
    }

    func out(_ e: LakeLevelEligibility = on, _ r: BrainOutputReader? = reader()) async -> LakeLevelOutput {
        await LakeLevelOutputAPI.output(lakeId: Self.lake, eligibility: e, reader: r, now: Self.now)
    }

    func testShippedDefaultsAreUnknownEverywhere() async {
        let shipped = LakeLevelEligibility.fromEnvironment([:])
        XCTAssertFalse(shipped.enabled)
        let o = await out(shipped)
        XCTAssertEqual(o.status, LakeLevelOutput.unknown)
        XCTAssertEqual(o.reason, LakeLevelOutputAPI.notEnabled)
        XCTAssertNil(o.elevationFt)
        // The flag alone opens nothing for a lake that is not on the validated list.
        let flagged = await out(LakeLevelEligibility.fromEnvironment(["SECTOR_LAKE_LEVEL_OUTPUT": "1"]))
        XCTAssertEqual(flagged.reason, LakeLevelOutputAPI.notValidatedHere)
    }

    func testValidatedListMatchesTheLakeBetaResult() async {
        let ids = LakeLevelEligibility.validatedLakeIds
        // Every REVIEWED lake (5 pilots + accepted batches 1 and 2; owner approval 2026-11-20 20:01Z, Sector_Ops #51), and no other.
        XCTAssertEqual(ids.count, 294)
        // (Equality with LakeSourceBindings.reviewed is asserted in LakeBrainTests, which can see both modules.)
        for lake in ["Lake Hartwell|SC", "Bluestone Lake|WV", "Tappan Lake|OH",
                     // returned after the 2026-11-21 research (binding/history fixes or confirmed real drawdown)
                     "Sutton Lake|WV", "Sardis Lake|MS", "Deep Creek Lake|MD", "El Vado Lake|NM",
                     // batch 2: excluded lakes that passed the 2026-11-22 re-check (Sector_Ops #51 comment 7075462499)
                     "Cagles Mill Lake|IN", "Navajo Reservoir|NM", "Kentucky Lake|KY", "Canyon Lake|TX"] { XCTAssertTrue(ids.contains(lake), lake) }
        // Failed the two-gauge check, held or excluded: no reviewed binding, never listed.
        for lake in ["Brookville Lake|IN", "Sumner Lake|NM", "Tygart Lake|WV", "Clinton Lake|IL", "Lake Shafer|IN",
                     // held out of batch 2 after the #222 review (live checks pending on the Mac mini)
                     "Lake Mattamuskeet|NC", "Blue Marsh Lake|PA",
                     // held after the 2026-11-22 live checks: check (b) FAIL (Sector_Ops #51 comment 7085401013)
                     "Lake Darling|ND", "Rend Lake|IL",
                     // still held after the 2026-11-21 dry-run gauge check and research (held_lakes.json dryrunCheck: no live source)
                     "Badin Lake|NC", "High Rock Lake|NC"] {
            XCTAssertFalse(ids.contains(lake), lake)
        }
        // Every reviewed TVA lake is listed like any other lake: no operator-only class (owner decision 2026-11-22 19:34Z, Sector_Ops #51 comment 7084511040).
        for lake in ["Guntersville|AL", "Wheeler|AL", "Wilson|AL", "Pickwick Lake|TN",
                     "Kentucky Lake|KY", "Kentucky Lake|TN", "Cherokee Lake|TN", "Chickamauga Lake|TN"] { XCTAssertTrue(ids.contains(lake), lake) }
        // Every listed id is a directory lake.
        let directory = Set(LakeDirectory.all.map(\.id))
        XCTAssertTrue(ids.isSubset(of: directory), "\(ids.subtracting(directory))")
        // Listed and flagged, but with no reader the lake is still UNKNOWN.
        let o = await LakeLevelOutputAPI.output(lakeId: "Bluestone Lake|WV", eligibility: .fromEnvironment(["SECTOR_LAKE_LEVEL_OUTPUT": "1"]),
                                                reader: nil)
        XCTAssertEqual(o.reason, LakeLevelOutputAPI.noReader)
    }

    func testReadsOnlyTheCustomerCopy() async {
        XCTAssertEqual(LakeLevelOutputAPI.copyPath(Self.lake), "customer/lakes/wheeler_lake_al/level")
        // Lake's INTERNAL state at its own path is never read, even when it is there.
        let internalOnly = Reader(nodes: ["lakes/wheeler_lake_al/states/lake": Self.copy()])
        let o = await out(Self.on, internalOnly)
        XCTAssertEqual(o.reason, LakeLevelOutputAPI.noPublication)
    }

    func testEachGateFailsClosed() async {
        let notListed = await out(LakeLevelEligibility(enabled: true, eligibleLakeIds: ["other"]))
        XCTAssertEqual(notListed.reason, LakeLevelOutputAPI.notValidatedHere)
        let noReader = await out(Self.on, nil)
        XCTAssertEqual(noReader.reason, LakeLevelOutputAPI.noReader)
        let missing = await out(Self.on, Reader(nodes: [:]))
        XCTAssertEqual(missing.reason, LakeLevelOutputAPI.noPublication)
        let otherLake = await out(Self.on, Self.reader(Self.copy(lakeId: "wheeler-lake-tn")))
        XCTAssertEqual(otherLake.reason, LakeLevelOutputAPI.noPublication)
        let otherSchema = await out(Self.on, Self.reader(Self.copy(schema: "sector-customer-lake-level-v2")))
        XCTAssertEqual(otherSchema.reason, LakeLevelOutputAPI.noPublication)
        let expired = await out(Self.on, Self.reader(Self.copy(freshUntil: "2026-11-01T20:59:00Z")))
        XCTAssertEqual(expired.reason, LakeLevelOutputAPI.stale)
        let noValue = await out(Self.on, Self.reader(Self.copy(elevation: "null")))
        XCTAssertEqual(noValue.reason, LakeLevelOutputAPI.stale)
        let unknownStatus = await out(Self.on, Self.reader(Self.copy(status: "UNKNOWN")))
        XCTAssertEqual(unknownStatus.reason, LakeLevelOutputAPI.noSource)
        let proxyNoTrend = await out(Self.on, Self.reader(Self.copy(status: "ESTIMATE", trend: "UNKNOWN")))
        XCTAssertEqual(proxyNoTrend.reason, LakeLevelOutputAPI.noSource)
        for o in [notListed, noReader, missing, otherLake, otherSchema, expired, noValue, unknownStatus, proxyNoTrend] {
            XCTAssertEqual(o.status, LakeLevelOutput.unknown)
            XCTAssertNil(o.elevationFt)
            XCTAssertNil(o.trend)
        }
    }

    func testObservedLevelIsAvailable() async {
        let o = await out()
        XCTAssertEqual(o.status, LakeLevelOutput.available)
        XCTAssertNil(o.reason)
        XCTAssertEqual(o.elevationFt, 555.62)
        XCTAssertEqual(o.trend, "FALLING")
        XCTAssertEqual(o.change24hFt, -0.15)
        XCTAssertEqual(o.freshUntil, "2026-11-01T21:20:00Z")
        XCTAssertNil(o.limitation)
    }

    func testNearbyGaugeIsATrendOnlyEstimate() async {
        // Even if a copy carried a proxy elevation, the Engine never serves it (Cortex lake.md LC-06).
        let o = await out(Self.on, Self.reader(Self.copy(status: "ESTIMATE")))
        XCTAssertEqual(o.status, LakeLevelOutput.estimate)
        XCTAssertEqual(o.reason, LakeLevelOutputAPI.nearbyGauge)
        XCTAssertEqual(o.limitation, LakeLevelOutputAPI.nearbyGaugeLimitation)
        XCTAssertEqual(o.trend, "FALLING")
        XCTAssertNil(o.elevationFt)
        XCTAssertNil(o.change24hFt)
        XCTAssertNil(o.datum)
    }

    // MARK: - GET /lake/level wiring (LakeLevelRoute): the reader comes from BrainOutputReaderConfig, as /lakes/ready.

    static let bothFlags = ["SECTOR_LAKE_LEVEL_OUTPUT": "1", BrainOutputReaderConfig.envKey: BrainOutputReaderConfig.rtdbValue]
    /// A validated lake (on `validatedLakeIds`), for the route tests.
    static let validated = "Bluestone Lake|WV"

    func testRouteWithFlagsUnsetIsUnchangedUnknown() async {
        let route = LakeLevelRoute.fromEnvironment([:])
        XCTAssertFalse(route.eligibility.enabled)
        XCTAssertNil(route.reader)
        let o = await route.output(lakeId: Self.validated, now: Self.now)
        XCTAssertEqual(o, .unknown(Self.validated, LakeLevelOutputAPI.notEnabled))
        // The output flag alone (reader unset) answers exactly what the route answered before this change: NO_READER.
        let flagOnly = LakeLevelRoute.fromEnvironment(["SECTOR_LAKE_LEVEL_OUTPUT": "1"])
        XCTAssertNil(flagOnly.reader)
        let f = await flagOnly.output(lakeId: Self.validated, now: Self.now)
        XCTAssertEqual(f, .unknown(Self.validated, LakeLevelOutputAPI.noReader))
        // Any reader value other than `rtdb` is no reader.
        XCTAssertNil(LakeLevelRoute.fromEnvironment(["SECTOR_LAKE_LEVEL_OUTPUT": "1", BrainOutputReaderConfig.envKey: "yes"]).reader)
    }

    func testRouteWithBothFlagsGetsTheConfiguredReader() {
        let route = LakeLevelRoute.fromEnvironment(Self.bothFlags)
        XCTAssertTrue(route.eligibility.enabled)
        XCTAssertTrue(route.reader is RTDBCustomerCopyReader)
        XCTAssertEqual(route.eligibility.eligibleLakeIds, LakeLevelEligibility.validatedLakeIds)
    }

    func testRouteServesAValidatedLakesCustomerCopy() async {
        XCTAssertTrue(LakeLevelEligibility.validatedLakeIds.contains(Self.validated))
        let copy = Self.copy(lakeId: Self.validated)
        let fake = Reader(nodes: [LakeLevelOutputAPI.copyPath(Self.validated): copy])
        // The env's gates (both flags set), with the fake standing in for the RTDB reader.
        let route = LakeLevelRoute(eligibility: LakeLevelRoute.fromEnvironment(Self.bothFlags).eligibility, reader: fake)
        let o = await route.output(lakeId: Self.validated, now: Self.now)
        XCTAssertEqual(o.status, LakeLevelOutput.available)
        XCTAssertNil(o.reason)
        XCTAssertEqual(o.lakeId, Self.validated)
        XCTAssertEqual(o.elevationFt, 555.62)
        XCTAssertEqual(o.trend, "FALLING")
    }

    func testRouteLakeNotValidatedIsUnknown() async {
        let lake = "Brookville Lake|IN"   // held: no reviewed binding, never listed
        XCTAssertFalse(LakeLevelEligibility.validatedLakeIds.contains(lake))
        let fake = Reader(nodes: [LakeLevelOutputAPI.copyPath(lake): Self.copy(lakeId: lake)])
        let route = LakeLevelRoute(eligibility: LakeLevelRoute.fromEnvironment(Self.bothFlags).eligibility, reader: fake)
        let o = await route.output(lakeId: lake, now: Self.now)
        XCTAssertEqual(o, .unknown(lake, LakeLevelOutputAPI.notValidatedHere))
    }
}
