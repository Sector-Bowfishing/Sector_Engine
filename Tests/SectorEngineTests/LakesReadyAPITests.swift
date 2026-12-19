//
//  LakesReadyAPITests.swift
//  SectorEngineTests
//
//  Sector_Engine #156: `GET /lakes/ready` lists the lakes with a usable CUSTOMER-lane copy. Flag off by default; no reader
//  means an empty list; statuses and freshness come from the #144 readers; reads never leave `customer/lakes`.
//  #158: each lake also carries `directoryId` and `brainKey`, each ready layer its lake-wide value from the same copy, and
//  `extent.bbox` from the Lake Registry index (synthetic index below; only usable entries give an extent), and (1.2.0) a
//  `wind` layer from the Engine's forecast (LakesReadyWindTests.goldenWind; tested there). The golden
//  response (verification/fixtures/phone-contract/lakes-ready-v1.golden.json) is synthetic and checked against
//  contracts/phone/lakes-ready-v1.json here and in verification/test_lakes_ready_contract.py.
//

import XCTest
@testable import SectorEngine

final class LakesReadyAPITests: XCTestCase {

    // MARK: fixtures

    /// Serves whole nodes by path and records every path it is asked for.
    final class Recording: BrainOutputReader, @unchecked Sendable {
        let nodes: [String: String]
        private let lock = NSLock()
        private var _paths: [String] = []
        var paths: [String] { lock.lock(); defer { lock.unlock() }; return _paths }
        init(_ nodes: [String: String]) { self.nodes = nodes }
        private func record(_ path: String) { lock.lock(); _paths.append(path); lock.unlock() }
        func get(_ path: String) async throws -> Data? {
            record(path)
            return nodes[path].map { Data($0.utf8) }
        }
    }
    struct ReadError: Error {}
    struct Failing: BrainOutputReader { func get(_ path: String) async throws -> Data? { throw ReadError() } }

    static let now = ISO8601DateFormatter().date(from: "2026-11-10T15:30:00Z")!
    static let on = LakesReadyConfig(enabled: true)
    /// The gate is tested against a fixed test list, not the live reviewed list (which changes as lakes are reviewed):
    /// Berlin, Canyon and Flathead are listed; Lake Hartwell is not.
    static let testLevelList: Set<String> = ["Berlin Lake|OH", "Canyon Lake|TX", "Flathead Lake|MT"]
    static let levelOn = LakeLevelEligibility(enabled: true, eligibleLakeIds: testLevelList)
    static let levelOff = LakeLevelEligibility(enabled: false, eligibleLakeIds: testLevelList)

    static func clarity(_ lakeId: String, status: String, observedAt: String, freshUntil: String,
                        centralFt: String = "2.0", range: Bool = true) -> String {
        let r = range ? #","lowFt":1.0,"highFt":3.0"# : ""
        return """
        {"schema":"sector-customer-clarity-v1","lakeId":"\(lakeId)","status":"\(status)","centralFt":\(centralFt)\(r),
         "confidence":"medium","observedAt":"\(observedAt)","freshUntil":"\(freshUntil)","runner":"pulse","publishId":"p-1"}
        """
    }
    static func waterTemp(_ lakeId: String, status: String, kind: String, observedAt: String, freshUntil: String,
                          valueF: String = "60.0") -> String {
        """
        {"schema":"sector-customer-water-temp-v1","lakeId":"\(lakeId)","status":"\(status)","valueF":\(valueF),"kind":"\(kind)",
         "observedAt":"\(observedAt)","freshUntil":"\(freshUntil)","runner":"cloud","publishId":"p-1"}
        """
    }
    static func level(_ lakeId: String, status: String, observationTime: String, freshUntil: String, trend: String = "STABLE") -> String {
        """
        {"schema":"sector-customer-lake-level-v1","lakeId":"\(lakeId)","status":"\(status)","elevationFt":1000.0,"datum":"NGVD29",
         "observationTime":"\(observationTime)","sourceAgeHours":0.5,"trend":"\(trend)","change24hFt":0.1,
         "freshUntil":"\(freshUntil)","brainId":"lake-brain","sourceRelease":"r1","writtenAt":"\(observationTime)"}
        """
    }

    /// The golden scenario: every status the readers know, plus stale, future-dated, unvalidated and off-directory copies.
    static let subtree: String = {
        let berlin = "Berlin Lake|OH", canyon = "Canyon Lake|TX", flathead = "Flathead Lake|MT"
        let hartwell = "Lake Hartwell|SC", martin = "Lake Martin|AL"
        return """
        {
          "\(BrainPlatform.lakeKey(berlin))": {
            "clarity": \(clarity(berlin, status: "AVAILABLE", observedAt: "2026-11-10T14:00:00.250Z", freshUntil: "2026-11-10T20:00:00Z")),
            "waterTemp": \(waterTemp(berlin, status: "UNKNOWN", kind: "measured", observedAt: "2026-11-10T14:00:00Z", freshUntil: "2026-11-10T20:00:00Z")),
            "level": \(level(berlin, status: "AVAILABLE", observationTime: "2026-11-10T15:00:00Z", freshUntil: "2026-11-11T03:00:00Z")),
            "generationBinding": {"schema":"sector-customer-generation-binding-v1","lakeId":"\(berlin)"}
          },
          "\(BrainPlatform.lakeKey(canyon))": {
            "clarity": \(clarity(canyon, status: "AVAILABLE", observedAt: "2026-11-08T12:00:00Z", freshUntil: "2026-11-09T12:00:00Z")),
            "waterTemp": \(waterTemp(canyon, status: "ESTIMATE", kind: "modeled", observedAt: "2026-11-10T12:00:00Z", freshUntil: "2026-11-10T18:00:00Z",
                                    valueF: "58.4")),
            "level": \(level(canyon, status: "ESTIMATE", observationTime: "2026-11-10T13:00:00Z", freshUntil: "2026-11-11T01:00:00Z", trend: "RISING"))
          },
          "\(BrainPlatform.lakeKey(flathead))": {
            "clarity": \(clarity(flathead, status: "ESTIMATE", observedAt: "2026-11-10T06:00:00Z", freshUntil: "2026-11-11T06:00:00Z",
                                  centralFt: "18.5", range: false))
          },
          "\(BrainPlatform.lakeKey(hartwell))": {
            "clarity": \(clarity(hartwell, status: "AVAILABLE", observedAt: "2026-11-09T06:00:00Z", freshUntil: "2026-11-10T06:00:00Z")),
            "waterTemp": \(waterTemp(hartwell, status: "UNKNOWN", kind: "measured", observedAt: "2026-11-10T14:00:00Z", freshUntil: "2026-11-10T20:00:00Z")),
            "level": \(level(hartwell, status: "AVAILABLE", observationTime: "2026-11-10T15:00:00Z", freshUntil: "2026-11-11T03:00:00Z"))
          },
          "\(BrainPlatform.lakeKey(martin))": {
            "waterTemp": \(waterTemp(martin, status: "AVAILABLE", kind: "measured", observedAt: "2026-11-10T17:00:00Z", freshUntil: "2026-11-10T23:00:00Z"))
          },
          "Not_A_Lake_XX": {
            "clarity": \(clarity("Not A Lake|XX", status: "AVAILABLE", observedAt: "2026-11-10T14:00:00Z", freshUntil: "2026-11-10T20:00:00Z"))
          }
        }
        """
    }()

    /// A synthetic Lake Registry index (docs/brains/LAKE_REGISTRY_GEOMETRY_CONTRACT.md §2 shape, made-up boxes): Berlin HIGH and
    /// Flathead MEDIUM give an extent; Canyon is LOW; Guntersville is flagged identity-risk; the others fail one check each.
    static let registryIndex = """
    {"schema":"sector.lake-registry/v1","geometryVersion":"v1","count":8,"lakes":[
     {"lakeId":"Berlin Lake|OH","lakeKey":"Berlin_Lake_OH","bbox":[-81.08,40.98,-80.95,41.07],"geometry":{"source":"usgs-nhd-hr"},
      "geometryConfidence":{"level":"HIGH","score":0.92,"reasons":[]},"pointFlag":"ok"},
     {"lakeId":"Canyon Lake|TX","bbox":[-98.33,29.84,-98.2,29.91],"geometry":{"source":"usgs-nhd-hr"},
      "geometryConfidence":{"level":"LOW","score":0.4,"reasons":["pool-area ratio"]},"pointFlag":"ok"},
     {"lakeId":"Flathead Lake|MT","bbox":[-114.35,47.68,-113.95,48.12],"geometry":{"source":"usgs-nhd-hr"},
      "geometryConfidence":{"level":"MEDIUM","score":0.75,"reasons":["x"]},"location":{"pointFlag":"off-water"}},
     {"lakeId":"Guntersville|AL","bbox":[-86.4,34.28,-85.62,35.04],"geometry":{"source":"usgs-nhd-hr"},
      "geometryConfidence":{"level":"HIGH","score":0.96,"reasons":[]},"pointFlag":"identity-risk"},
     {"lakeId":"Lake Erie|OH","bbox":null,"geometry":null,"geometryConfidence":{"level":"MISSING"}},
     {"lakeId":"Lake Martin|AL","bbox":[-85.8,32.9,-85.9,32.6],"geometry":{"source":"usgs-nhd-hr"},
      "geometryConfidence":{"level":"HIGH"}},
     {"lakeId":"Lake Lanier|GA","bbox":[-84.1,34.1,-83.8],"geometry":{"source":"usgs-nhd-hr"},"geometryConfidence":{"level":"HIGH"}},
     "junk"
    ]}
    """
    static let extents: [String: ReadyLakeExtent] = LakeRegistryExtents.parse(Data(registryIndex.utf8))!

    static func goldenURL() -> URL {
        PhoneContractTests.root.appendingPathComponent("verification/fixtures/phone-contract/lakes-ready-v1.golden.json")
    }
    static let contractFile = "contracts/phone/lakes-ready-v1.json"

    func run(_ reader: BrainOutputReader?, config: LakesReadyConfig = on, level: LakeLevelEligibility = levelOn,
             extents: [String: ReadyLakeExtent] = LakesReadyAPITests.extents,
             wind: [String: LakeWindForecast] = [:]) async -> LakesReadyResponse? {
        await LakesReadyAPI.answer(config: config, reader: reader, extents: extents, wind: wind, levelEligibility: level,
                                   now: Self.now).response
    }

    // MARK: flag

    func testFlagIsOffByDefault() {
        XCTAssertFalse(LakesReadyConfig.fromEnvironment([:]).enabled)
        XCTAssertFalse(LakesReadyConfig.fromEnvironment([LakesReadyConfig.envKey: "true"]).enabled)
        XCTAssertTrue(LakesReadyConfig.fromEnvironment([LakesReadyConfig.envKey: "1"]).enabled)
    }

    func testFlagOffAnswersNothingAndReadsNothing() async {
        let r = Recording(["customer/lakes": Self.subtree])
        let out = await run(r, config: LakesReadyConfig(enabled: false))
        XCTAssertNil(out, "off: no response (the server registers no route: 404)")
        XCTAssertEqual(r.paths, [])
    }

    // MARK: no reader / no copies

    func testFlagOnWithNoReaderIsAnEmptyList() async throws {
        let got = await run(nil)

        let out = try XCTUnwrap(got)
        XCTAssertEqual(out, LakesReadyResponse(version: 1, generatedAt: "2026-11-10T15:30:00Z", lakes: []))
        let json = String(decoding: try SectorEngineAPI.makeEncoder().encode(out), as: UTF8.self)
        XCTAssertEqual(json, #"{"generatedAt":"2026-11-10T15:30:00Z","lakes":[],"version":1}"#)
    }

    func testNoCopiesAreAnEmptyList() async throws {
        for reader: BrainOutputReader in [Recording([:]), Recording(["customer/lakes": "{}"]),
                                          Recording(["customer/lakes": "{\"k\":\"not an object\"}"])] {
            let got = await run(reader)

            let out = try XCTUnwrap(got)
            XCTAssertEqual(out.lakes, [])
            XCTAssertEqual(out.version, 1)
        }
    }

    func testAFailedOrDamagedReadIsUnavailableNeverAnEmptyList() async {
        for reader: BrainOutputReader in [Failing(), Recording(["customer/lakes": "[1,2]"]),
                                          Recording(["customer/lakes": "{\"Berlin_Lake_OH\": {\"clar"])] {
            let direct = await LakesReadyAPI.answer(config: Self.on, reader: reader, levelEligibility: Self.levelOn, now: Self.now)
            XCTAssertEqual(direct, .unavailable)
            let served = await LakesReadyAPI.answer(config: Self.on, cache: LakesReadySnapshotCache(reader: reader),
                                                    levelEligibility: Self.levelOn, now: Self.now)
            XCTAssertEqual(served, .unavailable)
        }
    }

    func testOffAndNoReaderAreNotFailures() async {
        let off = await LakesReadyAPI.answer(config: LakesReadyConfig(enabled: false), cache: LakesReadySnapshotCache(reader: Failing()),
                                             now: Self.now)
        XCTAssertEqual(off, .off)
        let empty = LakesReadyAnswer.lakes(LakesReadyResponse(version: 1, generatedAt: "2026-11-10T15:30:00Z", lakes: []))
        let noReader = await LakesReadyAPI.answer(config: Self.on, cache: nil, now: Self.now)
        XCTAssertEqual(noReader, empty)
        let noCopies = await LakesReadyAPI.answer(config: Self.on, cache: LakesReadySnapshotCache(reader: Recording([:])), now: Self.now)
        XCTAssertEqual(noCopies, empty)
    }

    // MARK: statuses and freshness

    func testMixedCopiesListOnlyReadyLayers() async throws {
        let got = await run(Recording(["customer/lakes": Self.subtree]))

        let out = try XCTUnwrap(got)
        XCTAssertEqual(out.lakes.map(\.lakeId), ["Berlin Lake|OH", "Canyon Lake|TX", "Flathead Lake|MT"])

        let berlin = out.lakes[0]
        XCTAssertEqual(berlin.name, "Berlin Lake")
        XCTAssertEqual(berlin.centroid, ReadyLakeCentroid(lat: 41.03, lon: -81.0))
        XCTAssertEqual(berlin.layers.clarity, ReadyClarityLayer(status: "LIVE", asOf: "2026-11-10T14:00:00Z", valueFt: 2.0,
                                                                lowFt: 1.0, highFt: 3.0), "fractional seconds dropped")
        XCTAssertNil(berlin.layers.waterTemp, "UNKNOWN is not ready")
        XCTAssertEqual(berlin.layers.level, ReadyLayer(status: "LIVE", asOf: "2026-11-10T15:00:00Z"))

        let canyon = out.lakes[1]
        XCTAssertNil(canyon.layers.clarity, "stale is not ready")
        XCTAssertEqual(canyon.layers.waterTemp, ReadyWaterTempLayer(status: "ESTIMATE", asOf: "2026-11-10T12:00:00Z", valueF: 58.4))
        XCTAssertEqual(canyon.layers.level, ReadyLayer(status: "ESTIMATE", asOf: "2026-11-10T13:00:00Z"))

        XCTAssertEqual(out.lakes[2].layers, ReadyLakeLayers(clarity: ReadyClarityLayer(status: "ESTIMATE", asOf: "2026-11-10T06:00:00Z",
                                                                                       valueFt: 18.5, lowFt: nil, highFt: nil),
                                                            waterTemp: nil, level: nil))
        // Lake Hartwell: stale clarity, UNKNOWN temp, and a fresh level that is not on the test level list → not listed.
        // Lake Martin: a time 90 min in the future → not listed. Not_A_Lake_XX: not in the directory → not listed.
    }

    func testLevelNeedsTheLakeLevelGates() async throws {
        let got = await run(Recording(["customer/lakes": Self.subtree]), level: Self.levelOff)

        let out = try XCTUnwrap(got)
        XCTAssertEqual(out.lakes.map(\.lakeId), ["Berlin Lake|OH", "Canyon Lake|TX", "Flathead Lake|MT"])
        XCTAssertTrue(out.lakes.allSatisfy { $0.layers.level == nil })
    }

    func testStatusMapping() {
        let now = Self.now
        XCTAssertEqual(LakesReadyAPI.layer("AVAILABLE", "2026-11-10T15:00:00Z", now: now)?.status, "LIVE")
        XCTAssertEqual(LakesReadyAPI.layer("ESTIMATE", "2026-11-10T15:00:00Z", now: now)?.status, "ESTIMATE")
        XCTAssertNil(LakesReadyAPI.layer("UNKNOWN", "2026-11-10T15:00:00Z", now: now))
        XCTAssertNil(LakesReadyAPI.layer("SOMETHING_NEW", "2026-11-10T15:00:00Z", now: now))
        XCTAssertNil(LakesReadyAPI.layer("AVAILABLE", nil, now: now))
        XCTAssertNil(LakesReadyAPI.layer("AVAILABLE", "yesterday", now: now))
        XCTAssertNil(LakesReadyAPI.layer("AVAILABLE", "2026-11-10T16:00:00Z", now: now), "beyond the 10 min future skew")
        XCTAssertEqual(LakesReadyAPI.layer("AVAILABLE", "2026-11-10T15:35:00Z", now: now)?.asOf, "2026-11-10T15:35:00Z")
        XCTAssertEqual(LakesReadyAPI.layer("AVAILABLE", "2026-11-10T10:00:00-05:00", now: now)?.asOf, "2026-11-10T15:00:00Z")
    }

    // MARK: path refusal

    func testReadsOnlyTheCustomerLakesSubtree() async throws {
        let r = Recording(["customer/lakes": Self.subtree])
        _ = await run(r)
        XCTAssertEqual(r.paths, ["customer/lakes"])
        XCTAssertTrue(r.paths.allSatisfy { $0.hasPrefix("customer/") && !$0.contains("states") && !$0.hasPrefix("brains") })
    }

    func testInternalStateIsNeverRead() async throws {
        // A reader holding only Brain INTERNAL state: nothing is listed, because nothing reads those paths.
        let r = Recording(["lakes/Berlin_Lake_OH/states": "{\"waterClarity\":{\"status\":\"AVAILABLE\"}}",
                           "brains/lake-brain/status": "{\"readiness\":\"BETA\"}"])
        let got = await run(r)

        let out = try XCTUnwrap(got)
        XCTAssertEqual(out.lakes, [])
        XCTAssertEqual(r.paths, ["customer/lakes"])
    }

    func testSnapshotRefusesEveryOtherPath() async throws {
        let snap = try XCTUnwrap(CustomerLakesSnapshot(subtree: Data(Self.subtree.utf8)))
        let k = BrainPlatform.lakeKey("Berlin Lake|OH")
        let clarity = try await snap.get("customer/lakes/\(k)/clarity")
        XCTAssertNotNil(clarity)
        let missing = try await snap.get("customer/lakes/\(BrainPlatform.lakeKey("Flathead Lake|MT"))/level")
        XCTAssertNil(missing, "an absent copy is nil, not an error")
        for bad in ["lakes/\(k)/states", "brains/lake-brain/status", "customer/wind/outlookModel",
                    "customer/lakes/\(k)/generationBinding", "customer/lakes/\(k)/clarity/centralFt", "customer/lakes//clarity",
                    "customer/lakes", "/customer/lakes/\(k)/clarity", "customer/lakes/\(k)/states"] {
            do { _ = try await snap.get(bad); XCTFail("read \(bad)") } catch {}
        }
    }

    func testRTDBReaderIsAskedForTheSubtreeOnly() async throws {
        final class URLs: @unchecked Sendable {
            private var _list: [String] = []; private let lock = NSLock()
            func add(_ s: String) { lock.lock(); _list.append(s); lock.unlock() }
            var list: [String] { lock.lock(); defer { lock.unlock() }; return _list }
        }
        let seen = URLs()
        let body = Data(Self.subtree.utf8)
        let reader = RTDBCustomerCopyReader(fetch: { url, _ in
            seen.add(url.absoluteString)
            return (200, body)
        }, token: { "t" })
        let got = await run(reader)

        let out = try XCTUnwrap(got)
        XCTAssertEqual(out.lakes.count, 3)
        XCTAssertEqual(seen.list, ["\(BrainPlatform.databaseURL)/customer/lakes.json"])
    }

    // MARK: #158: ids, values, extent

    func testDirectoryIdAndBrainKeySitNextToEachOther() async throws {
        let got = await run(Recording(["customer/lakes": Self.subtree]))

        let out = try XCTUnwrap(got)
        for lake in out.lakes {
            XCTAssertEqual(lake.directoryId, lake.lakeId, "directoryId is the app's Name|ST id")
            XCTAssertEqual(lake.brainKey, BrainPlatform.lakeKey(lake.lakeId))
        }
        XCTAssertEqual(out.lakes[0].directoryId, "Berlin Lake|OH")
        XCTAssertEqual(out.lakes[0].brainKey, "Berlin_Lake_OH")
    }

    func testAValueIsNeverPublishedWithoutItsLayer() async throws {
        // A copy with no finite value is refused by its reader (NO_VALUE): no layer, so no value either.
        let k = BrainPlatform.lakeKey("Flathead Lake|MT")
        let tree = """
        {"\(k)": {"clarity": \(Self.clarity("Flathead Lake|MT", status: "AVAILABLE", observedAt: "2026-11-10T14:00:00Z",
                                                 freshUntil: "2026-11-10T20:00:00Z", centralFt: "null")),
                  "waterTemp": \(Self.waterTemp("Flathead Lake|MT", status: "AVAILABLE", kind: "measured",
                                                  observedAt: "2026-11-10T14:00:00Z", freshUntil: "2026-11-10T20:00:00Z", valueF: "null"))}}
        """
        let got = await run(Recording(["customer/lakes": tree]))
        XCTAssertEqual(try XCTUnwrap(got).lakes, [])
    }

    func testRegistryEntriesGiveAnExtentOnlyWhenEveryCheckPasses() {
        let e = Self.extents
        XCTAssertEqual(Set(e.keys), ["Berlin Lake|OH", "Flathead Lake|MT"])
        XCTAssertEqual(e["Berlin Lake|OH"], ReadyLakeExtent(bbox: ReadyLakeBBox(west: -81.08, south: 40.98, east: -80.95, north: 41.07),
                                                             confidence: "HIGH"))
        XCTAssertEqual(e["Flathead Lake|MT"]?.confidence, "MEDIUM")
        XCTAssertNil(LakeRegistryExtents.parse(Data("{}".utf8)), "not the index")
        XCTAssertNil(LakeRegistryExtents.parse(Data(#"{"schema":"sector.lake-registry/v2","lakes":[]}"#.utf8)), "another schema")
        XCTAssertNil(LakeRegistryExtents.parse(Data("not json".utf8)))
    }

    func testListedLakesCarryTheirExtentAndOthersDoNot() async throws {
        let got = await run(Recording(["customer/lakes": Self.subtree]))

        let out = try XCTUnwrap(got)
        XCTAssertEqual(out.lakes.map { $0.extent?.confidence }, ["HIGH", nil, "MEDIUM"], "Canyon's registry entry is LOW")
        let none = await run(Recording(["customer/lakes": Self.subtree]), extents: [:])
        XCTAssertEqual(try XCTUnwrap(none).lakes.map(\.lakeId), out.lakes.map(\.lakeId), "no extents never means no lakes")
        XCTAssertTrue(try XCTUnwrap(none).lakes.allSatisfy { $0.extent == nil })
    }

    func testAnExtentNeverMakesALakeReady() async throws {
        // Every registry lake has an extent, but with no copies nothing is listed.
        let got = await run(Recording([:]))
        XCTAssertEqual(try XCTUnwrap(got).lakes, [])
    }

    final class Fetches: @unchecked Sendable {
        private let lock = NSLock()
        private var _urls: [String] = []
        private var _fail = false
        var urls: [String] { lock.lock(); defer { lock.unlock() }; return _urls }
        func setFail(_ v: Bool) { lock.lock(); _fail = v; lock.unlock() }
        func next(_ url: URL) throws -> Data {
            lock.lock(); defer { lock.unlock() }
            _urls.append(url.absoluteString)
            if _fail { throw ReadError() }
            return Data(LakesReadyAPITests.registryIndex.utf8)
        }
    }

    func testExtentCacheFetchesOncePerTTLAndKeepsAFailureBriefly() async throws {
        let clock = Clock()
        let f = Fetches()
        f.setFail(true)
        let url = URL(string: "https://example.invalid/registry/lakes.v1.json")!
        let cache = LakeRegistryExtentCache(url: url, ttl: 1800, failureTTL: 60, fetch: { try f.next($0) }, clock: { clock.t })
        let failed = await cache.extents()
        XCTAssertEqual(failed, [:])
        f.setFail(false)
        clock.t = clock.t.addingTimeInterval(30)
        _ = await cache.extents()
        XCTAssertEqual(f.urls.count, 1, "inside the failure TTL no new fetch")
        clock.t = clock.t.addingTimeInterval(31)
        let ok = await cache.extents()
        XCTAssertEqual(ok, Self.extents)
        XCTAssertEqual(f.urls, [url.absoluteString, url.absoluteString])
        clock.t = clock.t.addingTimeInterval(1799)
        _ = await cache.extents()
        XCTAssertEqual(f.urls.count, 2, "inside the TTL no new fetch")
        clock.t = clock.t.addingTimeInterval(2)
        f.setFail(true)
        let kept = await cache.extents()
        XCTAssertEqual(f.urls.count, 3)
        XCTAssertEqual(kept, Self.extents, "a failed refresh keeps serving the last good index")
        clock.t = clock.t.addingTimeInterval(30)
        _ = await cache.extents()
        XCTAssertEqual(f.urls.count, 3, "inside the failure TTL no new fetch")
    }

    func testAFileURLIsReadFromDisk() async throws {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("lakes-ready-registry-\(UUID().uuidString).json")
        try Data(Self.registryIndex.utf8).write(to: url)
        defer { try? FileManager.default.removeItem(at: url) }
        let got = await LakeRegistryExtentCache(url: url).extents()
        XCTAssertEqual(got, Self.extents)
    }

    func testAClarityRangeIsServedOnlyWhenItBracketsTheValue() async throws {
        let k = BrainPlatform.lakeKey("Flathead Lake|MT")
        let copy = """
        {"schema":"sector-customer-clarity-v1","lakeId":"Flathead Lake|MT","status":"AVAILABLE","centralFt":5.0,"lowFt":6.0,
         "highFt":9.0,"observedAt":"2026-11-10T14:00:00Z","freshUntil":"2026-11-10T20:00:00Z","runner":"pulse","publishId":"p-1"}
        """
        let got = await run(Recording(["customer/lakes": "{\"\(k)\": {\"clarity\": \(copy)}}"]))
        let layer = try XCTUnwrap(try XCTUnwrap(got).lakes.first?.layers.clarity)
        XCTAssertEqual(layer.valueFt, 5.0)
        XCTAssertNil(layer.lowFt)
        XCTAssertNil(layer.highFt)
    }

    func testANonIndexDocumentIsAFailure() async {
        let clock = Clock()
        let cache = LakeRegistryExtentCache(url: URL(string: "https://example.invalid/x")!, fetch: { _ in Data("<html>".utf8) },
                                            clock: { clock.t })
        let got = await cache.extents()
        XCTAssertEqual(got, [:])
    }

    func testServerFormJoinsTheSnapshotAndTheExtents() async throws {
        let base = Recording(["customer/lakes": Self.subtree])
        let snapshots = LakesReadySnapshotCache(reader: base)
        let extents = LakeRegistryExtentCache(url: URL(string: "https://example.invalid/x")!,
                                              fetch: { _ in Data(LakesReadyAPITests.registryIndex.utf8) })
        let got = await LakesReadyAPI.answer(config: Self.on, cache: snapshots, extents: extents, levelEligibility: Self.levelOn,
                                             now: Self.now).response
        let direct = await run(Recording(["customer/lakes": Self.subtree]))
        XCTAssertEqual(got, direct)
        XCTAssertEqual(base.paths, ["customer/lakes"])
    }

    func testFlagOffFetchesNoRegistry() async {
        let f = Fetches()
        let extents = LakeRegistryExtentCache(url: URL(string: "https://example.invalid/x")!, fetch: { try f.next($0) })
        let out = await LakesReadyAPI.answer(config: LakesReadyConfig(enabled: false), cache: nil, extents: extents, now: Self.now)
        XCTAssertEqual(out, .off)
        XCTAssertEqual(f.urls, [])
    }

    func testRegistryURLDefaultsToThePublicIndex() {
        XCTAssertEqual(LakeRegistryExtents.indexURL([:])?.absoluteString,
                       "https://storage.googleapis.com/sector-lake-registry/registry/lakes.v1.json")
        XCTAssertEqual(LakeRegistryExtents.indexURL([LakeRegistryExtents.envKey: "file:///tmp/lakes.v1.json"])?.absoluteString,
                       "file:///tmp/lakes.v1.json")
    }

    // MARK: cache

    final class Clock: @unchecked Sendable { var t = Date(timeIntervalSince1970: 0) }

    /// Fails while `failing` is set, then serves the subtree; counts reads.
    final class Flaky: BrainOutputReader, @unchecked Sendable {
        private let lock = NSLock()
        private var _reads = 0, _failing = true
        var reads: Int { lock.lock(); defer { lock.unlock() }; return _reads }
        func setFailing(_ v: Bool) { lock.lock(); _failing = v; lock.unlock() }
        private func next() -> Bool { lock.lock(); defer { lock.unlock() }; _reads += 1; return _failing }
        func get(_ path: String) async throws -> Data? {
            if next() { throw ReadError() }
            return Data(LakesReadyAPITests.subtree.utf8)
        }
    }

    func testSnapshotCacheReadsOncePerTTL() async throws {
        let clock = Clock()
        let base = Recording(["customer/lakes": Self.subtree])
        let cache = LakesReadySnapshotCache(reader: base, ttl: 60, clock: { clock.t })
        let a = await LakesReadyAPI.answer(config: Self.on, cache: cache, levelEligibility: Self.levelOn, now: Self.now)
        let b = await LakesReadyAPI.answer(config: Self.on, cache: cache, levelEligibility: Self.levelOn, now: Self.now)
        XCTAssertEqual(a.response?.lakes.count, 3)
        XCTAssertEqual(a, b)
        XCTAssertEqual(base.paths, ["customer/lakes"])
        clock.t = clock.t.addingTimeInterval(61)
        _ = await cache.snapshot()
        XCTAssertEqual(base.paths.count, 2)
    }

    func testSnapshotCacheKeepsAFailedReadOnlyBriefly() async throws {
        let clock = Clock()
        let flaky = Flaky()
        let cache = LakesReadySnapshotCache(reader: flaky, ttl: 60, failureTTL: 5, clock: { clock.t })
        let failed = await LakesReadyAPI.answer(config: Self.on, cache: cache, levelEligibility: Self.levelOn, now: Self.now)
        XCTAssertEqual(failed, .unavailable)
        flaky.setFailing(false)
        clock.t = clock.t.addingTimeInterval(2)
        let still = await LakesReadyAPI.answer(config: Self.on, cache: cache, levelEligibility: Self.levelOn, now: Self.now)
        XCTAssertEqual(still, .unavailable, "the kept failure answers 503 too, never an empty list")
        XCTAssertEqual(flaky.reads, 1, "within the failure TTL no new read is started")
        clock.t = clock.t.addingTimeInterval(4)
        let ok = await LakesReadyAPI.answer(config: Self.on, cache: cache, levelEligibility: Self.levelOn, now: Self.now)
        XCTAssertEqual(ok.response?.lakes.count, 3, "after the failure TTL, well inside the 60 s TTL, the next request reads again")
        XCTAssertEqual(flaky.reads, 2)
    }

    /// Answers after a short delay; counts reads.
    final class Slow: BrainOutputReader, @unchecked Sendable {
        private let lock = NSLock()
        private var _reads = 0
        var reads: Int { lock.lock(); defer { lock.unlock() }; return _reads }
        private func count() { lock.lock(); _reads += 1; lock.unlock() }
        func get(_ path: String) async throws -> Data? {
            count()
            try await Task.sleep(nanoseconds: 200_000_000)
            return Data(LakesReadyAPITests.subtree.utf8)
        }
    }

    func testConcurrentRequestsShareOneRead() async throws {
        let slow = Slow()
        let cache = LakesReadySnapshotCache(reader: slow)
        let counts = await withTaskGroup(of: Int.self) { group -> [Int] in
            for _ in 0..<8 {
                group.addTask {
                    await LakesReadyAPI.answer(config: Self.on, cache: cache, levelEligibility: Self.levelOn, now: Self.now)
                        .response?.lakes.count ?? -1
                }
            }
            var out: [Int] = []
            for await c in group { out.append(c) }
            return out
        }
        XCTAssertEqual(counts, Array(repeating: 3, count: 8))
        XCTAssertEqual(slow.reads, 1)
    }

    func testReaderTimeoutReachesTheFetch() {
        let r = BrainOutputReaderConfig.reader(from: [BrainOutputReaderConfig.envKey: "rtdb"], timeoutSeconds: 5)
        XCTAssertEqual((r as? RTDBCustomerCopyReader)?.timeoutSeconds, 5)
        XCTAssertEqual((BrainOutputReaderConfig.reader(from: [BrainOutputReaderConfig.envKey: "rtdb"]) as? RTDBCustomerCopyReader)?
            .timeoutSeconds, RTDBCustomerCopyReader.timeoutSeconds)
    }

    func testFlagOffWithACacheReadsNothing() async {
        let base = Recording(["customer/lakes": Self.subtree])
        let cache = LakesReadySnapshotCache(reader: base)
        let out = await LakesReadyAPI.answer(config: LakesReadyConfig(enabled: false), cache: cache, now: Self.now)
        XCTAssertEqual(out, .off)
        XCTAssertEqual(base.paths, [])
    }

    // MARK: lossy keys and junk copies

    func testACopyUnderADirectoryKeyWithAnotherLakeIdIsNotListed() async throws {
        // Same key as "Berlin Lake|OH" (keys are lossy), different stored lakeId: the readers refuse it.
        let key = BrainPlatform.lakeKey("Berlin Lake|OH")
        XCTAssertEqual(BrainPlatform.lakeKey("Berlin Lake OH"), key)
        let tree = """
        {"\(key)": {"clarity": \(Self.clarity("Berlin Lake OH", status: "AVAILABLE", observedAt: "2026-11-10T14:00:00Z",
                                                  freshUntil: "2026-11-10T20:00:00Z"))}}
        """
        let got = await run(Recording(["customer/lakes": tree]))
        XCTAssertEqual(try XCTUnwrap(got).lakes, [])
    }

    func testNonObjectCopiesAreIgnored() async throws {
        let k = BrainPlatform.lakeKey("Flathead Lake|MT")
        let tree = """
        {"\(k)": {"clarity": 5, "waterTemp": "x", "level": [1], "other": {}}, "\(BrainPlatform.lakeKey("Berlin Lake|OH"))": 7}
        """
        let got = await run(Recording(["customer/lakes": tree]))
        XCTAssertEqual(try XCTUnwrap(got).lakes, [])
    }

    // MARK: contract and golden

    func testGoldenMatchesTheEngineOutput() async throws {
        let got = await run(Recording(["customer/lakes": Self.subtree]), wind: LakesReadyWindTests.goldenWind)

        let out = try XCTUnwrap(got)
        let produced = try JSONSerialization.jsonObject(with: SectorEngineAPI.makeEncoder().encode(out))
        let golden = try JSONSerialization.jsonObject(with: Data(contentsOf: Self.goldenURL()))
        XCTAssertNil(PhoneContractTests.difference(golden, produced), "regenerate the golden from this scenario if the change is intended")
    }

    func testGoldenAndOutputMeetTheContract() async throws {
        let fields = try PhoneContractTests.loadContract(Self.contractFile)
        let golden = try JSONSerialization.jsonObject(with: Data(contentsOf: Self.goldenURL()))
        XCTAssertEqual(PhoneContractTests.validate(golden, fields), [])
        for r: BrainOutputReader? in [nil, Recording(["customer/lakes": Self.subtree])] {
            let got = await run(r, wind: LakesReadyWindTests.goldenWind)

            let out = try XCTUnwrap(got)
            let doc = try JSONSerialization.jsonObject(with: SectorEngineAPI.makeEncoder().encode(out))
            XCTAssertEqual(PhoneContractTests.validate(doc, fields), [])
        }
    }

    /// Every contract path has evidence in the golden, and the Engine emits nothing the contract does not describe.
    func testGoldenExercisesEveryContractPathAndNothingElse() throws {
        let fields = try PhoneContractTests.loadContract(Self.contractFile)
        var seen = Set<String>()
        func walk(_ v: Any, _ path: String) {
            if v is NSNull { return }
            if !path.isEmpty { seen.insert(path) }
            if let o = v as? [String: Any] { for (k, c) in o { walk(c, path.isEmpty ? k : "\(path).\(k)") } }
            else if let a = v as? [Any] { for e in a { walk(e, path + "[]") } }
        }
        walk(try JSONSerialization.jsonObject(with: Data(contentsOf: Self.goldenURL())), "")
        seen = seen.filter { !$0.hasSuffix("[]") }   // array elements ("lakes[]", "…hourly[]") are not contract paths
        XCTAssertEqual(seen, Set(fields.keys))
    }

    func testValidatorCatchesBreakingChanges() throws {
        let fields = try PhoneContractTests.loadContract(Self.contractFile)
        let base = try JSONSerialization.jsonObject(with: Data(contentsOf: Self.goldenURL())) as! [String: Any]
        func lake0(_ mutate: (inout [String: Any]) -> Void) -> [String: Any] {
            var doc = base, lakes = base["lakes"] as! [[String: Any]]
            mutate(&lakes[0]); doc["lakes"] = lakes
            return doc
        }
        var v = base; v["version"] = "1"
        XCTAssertFalse(PhoneContractTests.validate(v, fields).isEmpty)
        var g = base; g["generatedAt"] = "2026-11-10T15:30:00.000Z"
        XCTAssertFalse(PhoneContractTests.validate(g, fields).isEmpty)
        var n = base; n["lakes"] = NSNull()
        XCTAssertFalse(PhoneContractTests.validate(n, fields).isEmpty)
        XCTAssertFalse(PhoneContractTests.validate(lake0 { $0.removeValue(forKey: "centroid") }, fields).isEmpty)
        XCTAssertFalse(PhoneContractTests.validate(lake0 { $0["centroid"] = ["lat": 1.0] }, fields).isEmpty)
        XCTAssertFalse(PhoneContractTests.validate(lake0 { $0["layers"] = ["clarity": ["status": "LIVE"]] }, fields).isEmpty)
        XCTAssertFalse(PhoneContractTests.validate(lake0 { $0.removeValue(forKey: "directoryId") }, fields).isEmpty)
        XCTAssertFalse(PhoneContractTests.validate(lake0 { $0.removeValue(forKey: "brainKey") }, fields).isEmpty)
        XCTAssertFalse(PhoneContractTests.validate(lake0 {
            $0["layers"] = ["clarity": ["status": "LIVE", "asOf": "2026-11-10T14:00:00Z"]]
        }, fields).isEmpty, "a ready clarity layer carries its value")
        XCTAssertFalse(PhoneContractTests.validate(lake0 { $0["extent"] = ["confidence": "HIGH"] }, fields).isEmpty)
        XCTAssertFalse(PhoneContractTests.validate(lake0 {
            $0["layers"] = ["wind": ["status": "ESTIMATE", "asOf": "2026-11-10T15:00:00Z", "fromDeg": 225, "hourly": [Any]()]]
        }, fields).isEmpty, "a wind layer carries its speed")
        XCTAssertFalse(PhoneContractTests.validate(lake0 {
            $0["layers"] = ["wind": ["status": "ESTIMATE", "asOf": "2026-11-10T15:00:00Z", "speedMph": 9.4, "fromDeg": 225.5,
                                     "hourly": [Any]()] as [String: Any]]
        }, fields).isEmpty, "fromDeg is whole degrees")
        XCTAssertFalse(PhoneContractTests.validate(lake0 {
            $0["layers"] = ["wind": ["status": "ESTIMATE", "asOf": "2026-11-10T15:00:00Z", "speedMph": 9.4, "fromDeg": 225,
                                     "hourly": [["time": "2026-11-10T15:00:00Z", "speedMph": 9.4]]] as [String: Any]]
        }, fields).isEmpty, "every hour carries its direction")
        XCTAssertFalse(PhoneContractTests.validate(lake0 {
            $0["extent"] = ["confidence": "HIGH", "bbox": ["west": -81.0, "south": 40.9, "east": -80.9]] as [String: Any]
        }, fields).isEmpty)
        XCTAssertTrue(PhoneContractTests.validate(lake0 { $0.removeValue(forKey: "extent") }, fields).isEmpty, "extent is optional")
        XCTAssertTrue(PhoneContractTests.validate(lake0 { $0["layers"] = [String: Any]() }, fields).isEmpty, "every layer is optional")
        XCTAssertTrue(PhoneContractTests.validate(lake0 { $0["newField"] = 1 }, fields).isEmpty, "additive field must be allowed")
    }
}
