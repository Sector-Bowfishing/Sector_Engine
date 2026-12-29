import XCTest
@testable import SectorEngine

/// The optional `sectorIntelligence` and `fish` objects on `/conditions` (Sector_Ops #51 comment 8173827447, item 2): off means the
/// same bytes and no read; on means a real, fresh, correct copy or no key. Every lake, list and copy here is made up.
final class ConditionsBrainFeedTests: XCTestCase {
    static let lake = "Test Lake|ZZ"
    static let now = ISO8601DateFormatter().date(from: "2027-01-01T12:00:00Z")!
    static let siPath = SectorIntelligenceOutputAPI.copyPath(lake), fishPath = LakeFishOutputAPI.copyPath(lake)
    static let bothOn = ConditionsBrainFeed(intelligence: true, fish: true)

    /// Answers from `nodes`, failing or stalling on the paths told to, and records every path read.
    final class Reader: BrainOutputReader, @unchecked Sendable {
        private let lock = NSLock()
        private var paths: [String] = []
        let nodes: [String: String], failing: Set<String>, slow: Set<String>
        init(_ nodes: [String: String] = [:], failing: Set<String> = [], slow: Set<String> = []) {
            self.nodes = nodes; self.failing = failing; self.slow = slow
        }
        var read: [String] { lock.withLock { paths.sorted() } }
        func get(_ path: String) async throws -> Data? {
            lock.withLock { paths.append(path) }
            if failing.contains(path) { throw URLError(.timedOut) }
            if slow.contains(path) { try await Task.sleep(nanoseconds: 20_000_000_000) }
            return nodes[path].map { Data($0.utf8) }
        }
    }

    /// The SI copy as the Publisher writes it, with `over` applied (a nil value removes the key).
    static func intelligence(_ over: [String: Any?] = [:]) -> String {
        json(["schema": "sector-customer-intelligence-v1", "lakeId": lake, "status": "AVAILABLE", "validationStatus": "NOT_VALIDATED",
              "readiness": "BETA", "evaluationStatus": "EVALUATED_PILOT", "evaluationVersion": "intelligence-eval-v1",
              "brainVersion": "sector-intelligence-brain-0.1.0", "evaluatedAt": "2027-01-01T11:00:00Z",
              "oldestInputAt": "2027-01-01T10:00:00Z", "inputsFresh": 4, "inputsDegraded": 1,
              "inputs": ["lake": "PUBLISHED", "waterTemp": "PUBLISHED", "waterClarity": "PUBLISHED", "wind": "PUBLISHED", "biology": "DEGRADED"],
              "runner": "pulse", "publishId": "p", "futureField": 1], over)
    }

    static func fish(_ over: [String: Any?] = [:]) -> String {
        json(["schema": "sector-customer-lake-fish-v1", "lakeId": lake, "status": "AVAILABLE", "species": ["bowfin", "common_carp"],
              "reviewedAt": "2026-12-28T00:00:00Z", "listVersion": "private-list-version", "runner": "pulse", "publishId": "p"], over)
    }

    static func json(_ base: [String: Any], _ over: [String: Any?]) -> String {
        var d = base
        for (k, v) in over { if let v { d[k] = v } else { d.removeValue(forKey: k) } }
        return String(decoding: try! JSONSerialization.data(withJSONObject: d), as: UTF8.self)
    }

    static func responses() throws -> [(String, ConditionsResponse)] {
        let decoder = JSONDecoder(); decoder.dateDecodingStrategy = .iso8601
        return try PhoneContractTests.goldenFiles().map {
            var r = try decoder.decode(ConditionsResponse.self, from: Data(contentsOf: $0))
            r.sectorIntelligence = nil
            r.fish = nil
            return ($0.lastPathComponent, r)
        }
    }

    /// One response through the feed, encoded by the server's own encoder.
    static func feed(_ feed: ConditionsBrainFeed, _ reader: BrainOutputReader?, lakeId: String? = lake,
                     into r: ConditionsResponse) async throws -> Data {
        var r = r
        await ConditionsBrainFeed.apply(feed.start(lakeId: lakeId, reader: reader, now: now), to: &r)
        return try SectorEngineAPI.makeEncoder().encode(r)
    }

    static func object(_ data: Data) throws -> [String: Any] { try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any]) }

    /// One spelling per value, so two JSON values compare the same way on macOS and Linux.
    static func canonical(_ v: Any) throws -> String {
        String(decoding: try JSONSerialization.data(withJSONObject: v, options: [.sortedKeys, .withoutEscapingSlashes]), as: UTF8.self)
    }

    // MARK: the whole request

    /// One `/conditions` request at a directory lake, with one made-up gauge reading as its only live input and no network.
    static func request(_ lakeId: String, _ feed: ConditionsBrainFeed, _ reader: BrainOutputReader) async throws -> [String: Any] {
        let at = try XCTUnwrap(LakeDirectory.all.first { $0.id == lakeId }).coordinate
        let gauge = WaterLevelReading(siteCode: "00000001", siteName: "Synthetic gauge", parameterCode: "00065", parameterName: "Gage height, ft",
                                      value: 5, unit: "ft", dateTime: now, latitude: at.latitude, longitude: at.longitude, trend: .steady, change: 0)
        var p = ConditionsTileProviders(reader: reader, nwsReading: { _, _ in nil }, boundDam: { _ in nil }, boundGeneration: { _, _, _, _ in nil },
                                        now: { Self.now }, breaker: TileBreakerRegistry(log: { _ in }), shadowRunner: TileShadowRunner(), log: { _ in })
        p.brainFeed = feed
        p.inputs = ConditionsLiveInputs(
            flags: { .allOff }, config: { .default },
            snapshot: { _ in
                ConditionsSnapshot(weather: nil, water: gauge, discharge: nil, waterTemp: nil, waterTempModel: nil, turbidity: nil,
                                   generation: nil, alerts: [], mrms: nil, fetchedAt: Self.now)
            },
            forecast: { _, _, _ in nil })
        let response = await SectorEngineAPI.conditions(lat: at.latitude, lon: at.longitude, date: now, providers: p)
        var o = try object(SectorEngineAPI.makeEncoder().encode(try XCTUnwrap(response)))
        XCTAssertEqual((o["resolvedLake"] as? [String: Any])?["id"] as? String, lakeId)
        XCTAssertNotNil(o.removeValue(forKey: "generatedAt"), "the request's own clock time, the one value that differs between two requests")
        return o
    }

    func testAWholeRequestFollowsTheSwitchesAndItsOwnLake() async throws {
        let lakes = ["Guntersville|AL", "Wheeler|AL"]
        // Real lake ids, made-up copies: every species the output knows, so this says nothing about either lake.
        let species = LakeFishOutputAPI.speciesNames.map(\.id)
        var nodes: [String: String] = [:]
        for id in lakes {
            nodes[SectorIntelligenceOutputAPI.copyPath(id)] = Self.intelligence(["lakeId": id])
            nodes[LakeFishOutputAPI.copyPath(id)] = Self.fish(["lakeId": id, "species": species])
        }
        for id in lakes {
            let si = SectorIntelligenceOutputAPI.copyPath(id), fish = LakeFishOutputAPI.copyPath(id)
            let quiet = Reader(nodes)
            let off = try await Self.request(id, ConditionsBrainFeed(), quiet)
            XCTAssertEqual(quiet.read, [], "off reads nothing")
            for (feed, keys, paths) in [(ConditionsBrainFeed(), [], []), (ConditionsBrainFeed(intelligence: true), ["sectorIntelligence"], [si]),
                                        (ConditionsBrainFeed(fish: true), ["fish"], [fish]),
                                        (Self.bothOn, ["fish", "sectorIntelligence"], [fish, si])] as [(ConditionsBrainFeed, [String], [String])] {
                let reader = Reader(nodes)
                var o = try await Self.request(id, feed, reader)
                XCTAssertEqual(reader.read, paths)
                XCTAssertEqual(Set(o.keys).subtracting(off.keys).sorted(), keys)
                for k in keys { XCTAssertEqual((o.removeValue(forKey: k) as? [String: Any])?["lakeId"] as? String, id, k) }
                let rest = try Self.canonical(o), before = try Self.canonical(off)
                XCTAssertEqual(rest, before, "nothing else in the response changes")
            }
        }
    }

    // MARK: off

    func testBothSwitchesAreOffUnlessExactlyOne() {
        for value in [nil, "", "0", "true", "on", " 1", "2"] as [String?] {
            var env: [String: String] = [:]
            if let value { env = [ConditionsBrainFeed.intelligenceKey: value, ConditionsBrainFeed.fishKey: value] }
            let f = ConditionsBrainFeed.fromEnvironment(env)
            XCTAssertFalse(f.intelligence || f.fish, value ?? "unset")
        }
        let si = ConditionsBrainFeed.fromEnvironment(["SECTOR_CONDITIONS_INTELLIGENCE_OUTPUT": "1"])
        XCTAssertTrue(si.intelligence && !si.fish)
        let fish = ConditionsBrainFeed.fromEnvironment(["SECTOR_CONDITIONS_FISH_OUTPUT": "1", "SECTOR_LAKE_FISH_OUTPUT": "0"])
        XCTAssertTrue(fish.fish && !fish.intelligence)
        let route = ConditionsBrainFeed.fromEnvironment(["SECTOR_LAKE_FISH_OUTPUT": "1"])
        XCTAssertFalse(route.fish, "the /lake/fish route's switch does not open the feed")
        let live = ConditionsTileProviders.live.brainFeed
        XCTAssertFalse(live.intelligence || live.fish)
    }

    func testOffIsTheSameBytesAndReadsNothing() async throws {
        let reader = Reader([Self.siPath: Self.intelligence(), Self.fishPath: Self.fish()])
        for (name, r) in try Self.responses() {
            let before = try SectorEngineAPI.makeEncoder().encode(r)
            let after = try await Self.feed(ConditionsBrainFeed(), reader, into: r)
            XCTAssertEqual(before, after, name)
            let o = try Self.object(after)
            XCTAssertNil(o["sectorIntelligence"])
            XCTAssertNil(o["fish"])
        }
        XCTAssertNil(ConditionsBrainFeed().start(lakeId: Self.lake, reader: reader, now: Self.now), "nothing is started")
        XCTAssertEqual(reader.read, [])
    }

    func testOnWithNoReaderOrNoLakeIsTheSameBytesAndReadsNothing() async throws {
        let (_, r) = try XCTUnwrap(Self.responses().first)
        let before = try SectorEngineAPI.makeEncoder().encode(r)
        let noReader = try await Self.feed(Self.bothOn, nil, into: r)
        XCTAssertEqual(noReader, before)
        let reader = Reader([Self.siPath: Self.intelligence()])
        let noLake = try await Self.feed(Self.bothOn, reader, lakeId: nil, into: r)
        XCTAssertEqual(noLake, before)
        XCTAssertEqual(reader.read, [])
    }

    // MARK: on

    func testOnAddsExactlyTheTwoObjects() async throws {
        let decoder = JSONDecoder(); decoder.dateDecodingStrategy = .iso8601
        let fields = try PhoneContractTests.loadContract()
        for (name, r) in try Self.responses() {
            let reader = Reader([Self.siPath: Self.intelligence(), Self.fishPath: Self.fish()])
            let bytes = try await Self.feed(Self.bothOn, reader, into: r)
            XCTAssertEqual(reader.read, [Self.fishPath, Self.siPath])
            var o = try Self.object(bytes)
            let si = try Self.canonical(XCTUnwrap(o["sectorIntelligence"]))
            XCTAssertEqual(si, #"{"brainId":"sector-intelligence","brainVersion":"sector-intelligence-brain-0.1.0","evaluatedAt":"2027-01-01T11:00:00Z","#
                + #""evaluationStatus":"EVALUATED_PILOT","evaluationVersion":"intelligence-eval-v1","inputs":{"biology":"DEGRADED","lake":"PUBLISHED","#
                + #""waterClarity":"PUBLISHED","waterTemp":"PUBLISHED","wind":"PUBLISHED"},"inputsDegraded":1,"inputsFresh":4,"lakeId":"Test Lake|ZZ","#
                + #""oldestInputAt":"2027-01-01T10:00:00Z","readiness":"BETA","status":"AVAILABLE","validationStatus":"NOT_VALIDATED"}"#)
            let fish = try Self.canonical(XCTUnwrap(o["fish"]))
            XCTAssertEqual(fish, #"{"brainId":"biological-state","lakeId":"Test Lake|ZZ","reviewedAt":"2026-12-28T00:00:00Z","#
                + #""species":[{"id":"common_carp","name":"Common carp"},{"id":"bowfin","name":"Bowfin"}],"status":"AVAILABLE","validationStatus":"NOT_VALIDATED"}"#)
            XCTAssertFalse(String(decoding: bytes, as: UTF8.self).contains("private-list-version"))
            // Every other key keeps its value, the contract holds and iOS build 28 still decodes the response.
            o["sectorIntelligence"] = nil
            o["fish"] = nil
            let rest = try Self.canonical(o)
            let before = try Self.canonical(Self.object(SectorEngineAPI.makeEncoder().encode(r)))
            XCTAssertEqual(rest, before, name)
            XCTAssertEqual(PhoneContractTests.validate(try JSONSerialization.jsonObject(with: bytes), fields), [], name)
            XCTAssertNoThrow(try decoder.decode(Build28.Response.self, from: bytes), name)
        }
    }

    func testEachSwitchReadsAndAddsOnlyItsOwnObject() async throws {
        let (_, r) = try XCTUnwrap(Self.responses().first)
        for (feed, path, key, other) in [(ConditionsBrainFeed(intelligence: true), Self.siPath, "sectorIntelligence", "fish"),
                                         (ConditionsBrainFeed(fish: true), Self.fishPath, "fish", "sectorIntelligence")] {
            let reader = Reader([Self.siPath: Self.intelligence(), Self.fishPath: Self.fish()])
            let o = try Self.object(await Self.feed(feed, reader, into: r))
            XCTAssertNotNil(o[key])
            XCTAssertNil(o[other])
            XCTAssertEqual(reader.read, [path])
        }
    }

    func testAnyBrokenIntelligenceCopyLeavesTheKeyOut() async throws {
        let inputs = ["lake": "PUBLISHED", "waterTemp": "PUBLISHED", "waterClarity": "PUBLISHED", "wind": "PUBLISHED", "biology": "DEGRADED"]
        let cases: [(String, String)] = [
            ("not json", "not json"), ("null", "null"), ("a list", "[]"),
            ("withdrawn", Self.json(["schema": "sector-customer-intelligence-v1", "lakeId": Self.lake, "status": "UNKNOWN", "runner": "pulse", "publishId": "p"], [:])),
            ("status", Self.intelligence(["status": "UNKNOWN"])), ("schema", Self.intelligence(["schema": "sector-customer-intelligence-v2"])),
            ("another lake with the same key", Self.intelligence(["lakeId": "Test_Lake|ZZ"])),
            ("claims validation", Self.intelligence(["validationStatus": "VALIDATED"])),
            ("below BETA", Self.intelligence(["readiness": "CALIBRATION"])),
            ("not evaluated", Self.intelligence(["evaluationStatus": "NOT_EVALUATED"])),
            ("evaluation version", Self.intelligence(["evaluationVersion": "intelligence-eval-v2"])),
            ("no Brain version", Self.intelligence(["brainVersion": ""])),
            ("older than 24 h", Self.intelligence(["evaluatedAt": "2026-12-31T11:59:59Z"])),
            ("in the future", Self.intelligence(["evaluatedAt": "2027-01-01T12:10:01Z"])),
            ("time without a zone", Self.intelligence(["evaluatedAt": "2027-01-01T11:00:00"])),
            ("no time", Self.intelligence(["evaluatedAt": nil])),
            ("unreadable input time", Self.intelligence(["oldestInputAt": "yesterday"])),
            ("input time in year 1", Self.intelligence(["oldestInputAt": "0001-01-01T00:00:00Z"])),
            ("input over 7 days before the evaluation", Self.intelligence(["oldestInputAt": "2026-12-25T10:59:59Z"])),
            ("input after the evaluation", Self.intelligence(["oldestInputAt": "2027-01-01T11:00:01Z"])),
            ("retyped count", Self.intelligence(["inputsFresh": "4"])),
            ("count does not match the inputs", Self.intelligence(["inputsFresh": 5, "inputsDegraded": 0])),
            ("degraded count does not match", Self.intelligence(["inputsDegraded": 0])),
            ("abstained", Self.intelligence(["inputsFresh": 2, "inputsDegraded": 3,
                                             "inputs": inputs.merging(["wind": "STALE", "lake": "NOT_PUBLISHED"]) { $1 }])),
            ("unknown input status", Self.intelligence(["inputs": inputs.merging(["biology": "GOOD"]) { $1 }])),
            ("unknown input", Self.intelligence(["inputsDegraded": 2, "inputs": inputs.merging(["moon": "STALE"]) { $1 }])),
            ("no inputs", Self.intelligence(["inputs": nil])),
        ]
        for (name, copy) in cases {
            let o = await SectorIntelligenceOutputAPI.output(lakeId: Self.lake, reader: Reader([Self.siPath: copy]), now: Self.now)
            XCTAssertNil(o, name)
        }
        let edge = await SectorIntelligenceOutputAPI.output(
            lakeId: Self.lake, reader: Reader([Self.siPath: Self.intelligence(["evaluatedAt": "2026-12-31T12:00:00Z", "oldestInputAt": nil])]), now: Self.now)
        XCTAssertNotNil(edge, "exactly 24 h old is still served, and the input time is optional")
        XCTAssertNil(edge?.oldestInputAt)
        for oldest in ["2026-12-25T11:00:00Z", "2027-01-01T11:00:00Z"] {
            let o = await SectorIntelligenceOutputAPI.output(
                lakeId: Self.lake, reader: Reader([Self.siPath: Self.intelligence(["oldestInputAt": oldest])]), now: Self.now)
            XCTAssertEqual(o?.oldestInputAt, ISO8601DateFormatter().date(from: oldest))
        }
    }

    func testAnyBrokenFishCopyLeavesTheKeyOut() async {
        for (name, copy) in [("not json", "not json"), ("status", Self.fish(["status": "UNKNOWN"])), ("schema", Self.fish(["schema": "x"])),
                             ("lake", Self.fish(["lakeId": "Test_Lake|ZZ"])), ("stale", Self.fish(["reviewedAt": "2024-12-01T00:00:00Z"])),
                             ("no species", Self.fish(["species": [String]()])), ("unknown species", Self.fish(["species": ["walleye"]]))] {
            let o = await ConditionsBrainFeed.fishOutput(lakeId: Self.lake, reader: Reader([Self.fishPath: copy]), now: Self.now)
            XCTAssertNil(o, name)
        }
    }

    func testAMissingOrFailedCopyIsTheSameBytesAndNeverCostsTheOther() async throws {
        let (_, r) = try XCTUnwrap(Self.responses().first)
        let before = try SectorEngineAPI.makeEncoder().encode(r)
        let missing = try await Self.feed(Self.bothOn, Reader(), into: r)
        XCTAssertEqual(missing, before)
        let failed = try await Self.feed(Self.bothOn, Reader(failing: [Self.siPath, Self.fishPath]), into: r)
        XCTAssertEqual(failed, before)
        let one = try Self.object(await Self.feed(Self.bothOn, Reader([Self.fishPath: Self.fish()], failing: [Self.siPath]), into: r))
        XCTAssertNil(one["sectorIntelligence"])
        XCTAssertNotNil(one["fish"])
    }

    func testASlowCopyIsDroppedAtTheBudget() async throws {
        let (_, r) = try XCTUnwrap(Self.responses().first)
        let quick = ConditionsBrainFeed(intelligence: true, fish: true, budget: 0.3)
        let started = Date()
        let o = try Self.object(await Self.feed(quick, Reader([Self.siPath: Self.intelligence(), Self.fishPath: Self.fish()], slow: [Self.fishPath]), into: r))
        XCTAssertLessThan(Date().timeIntervalSince(started), 5, "a 20 s read must not hold the response")
        XCTAssertNotNil(o["sectorIntelligence"])
        XCTAssertNil(o["fish"])
        XCTAssertLessThanOrEqual(ConditionsBrainFeed.readBudget, 1)
    }
}
