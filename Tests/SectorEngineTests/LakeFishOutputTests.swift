import XCTest
@testable import SectorEngine

/// The Fish presence output reads only the CUSTOMER-lane copy and fails closed at every gate. Every copy here is made up.
final class LakeFishOutputTests: XCTestCase {
    struct Reader: BrainOutputReader {
        let nodes: [String: String]
        func get(_ path: String) async throws -> Data? { nodes[path].map { Data($0.utf8) } }
    }
    struct Failing: BrainOutputReader {
        func get(_ path: String) async throws -> Data? { throw URLError(.timedOut) }
    }

    static let lake = "Test Lake|ZZ"
    static let now = ISO8601DateFormatter().date(from: "2027-01-01T00:00:00Z")!

    static func copy(status: String = "AVAILABLE", schema: String = LakeFishOutputAPI.copySchema, lakeId: String = lake,
                     species: String = #"["bowfin","common_carp","walleye"]"#, reviewedAt: String = "2026-12-28T00:00:00Z") -> String {
        """
        {"schema":"\(schema)","lakeId":"\(lakeId)","status":"\(status)","species":\(species),"reviewedAt":"\(reviewedAt)",
         "listVersion":"1","runner":"pulse","publishId":"p","futureField":1}
        """
    }

    func out(_ copy: String = copy(), enabled: Bool = true) async -> LakeFishOutput {
        await LakeFishOutputAPI.output(lakeId: Self.lake, enabled: enabled,
                                       reader: Reader(nodes: [LakeFishOutputAPI.copyPath(Self.lake): copy]), now: Self.now)
    }

    func testDefaultsAreOffWithNoReader() async {
        let route = LakeFishRoute.fromEnvironment([:])
        XCTAssertFalse(route.enabled)
        XCTAssertNil(route.reader)
        XCTAssertFalse(LakeFishRoute.fromEnvironment([LakeFishRoute.envKey: "true"]).enabled)
        let off = await out(enabled: false)
        XCTAssertEqual(off, .unknown(Self.lake, LakeFishOutputAPI.notEnabled))
        let on = LakeFishRoute.fromEnvironment([LakeFishRoute.envKey: "1"])
        XCTAssertTrue(on.enabled)
        let o = await on.output(lakeId: Self.lake)
        XCTAssertEqual(o.reason, LakeFishOutputAPI.noReader)
    }

    func testNamesOnlyKnownSpeciesInDisplayOrder() async {
        let o = await out()
        XCTAssertEqual(o.status, LakeFishOutput.available)
        XCTAssertNil(o.reason)
        XCTAssertEqual(o.species.map(\.name), ["Common carp", "Bowfin"])
        XCTAssertEqual(o.reviewedAt, "2026-12-28T00:00:00Z")
    }

    func testEveryBrokenCopyIsUnknownAndNamesNothing() async {
        let cases: [(String, String)] = [
            (Self.copy(status: "UNKNOWN"), LakeFishOutputAPI.noPublication),
            (Self.copy(schema: "other"), LakeFishOutputAPI.noPublication),
            (Self.copy(lakeId: "Test_Lake|ZZ"), LakeFishOutputAPI.noPublication),
            ("not json", LakeFishOutputAPI.noPublication),
            (Self.copy(species: "[]"), LakeFishOutputAPI.noSpecies),
            (Self.copy(species: "null"), LakeFishOutputAPI.noSpecies),
            (Self.copy(species: #"["walleye"]"#), LakeFishOutputAPI.noSpecies),
            (Self.copy(reviewedAt: "2024-12-01T00:00:00Z"), LakeFishOutputAPI.stale),
            (Self.copy(reviewedAt: "2027-01-02T00:00:00Z"), LakeFishOutputAPI.stale),
            (Self.copy(reviewedAt: "2026-12-28"), LakeFishOutputAPI.stale),
        ]
        for (copy, reason) in cases {
            let o = await out(copy)
            XCTAssertEqual(o, .unknown(Self.lake, reason), copy)
        }
        let failed = await LakeFishOutputAPI.output(lakeId: Self.lake, enabled: true, reader: Failing(), now: Self.now)
        XCTAssertEqual(failed.reason, LakeFishOutputAPI.noPublication)
    }
}
