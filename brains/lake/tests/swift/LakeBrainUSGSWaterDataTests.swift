//
//  LakeBrainUSGSWaterDataTests.swift
//  Lake Brain: the USGS Water Data API (v1) readers and the LAKE_USGS_API switch (LakeLevelFeedsUSGSWaterData.swift). No network.
//
//  Fixtures: `tests/fixtures/usgs-waterdata-v1/` are HAND-BUILT from the published OGC API docs, not recordings (see its README).
//  The multi-sensor tests use the REAL 2026-10-07 recordings in `Tests/SectorEngineTests/Fixtures/USGS/fortworth-level-*.json`.
//

import XCTest
@testable import SectorEngine
@testable import LakeBrain

/// The legacy readers with the USGS switch pinned: test suites never read `LAKE_USGS_API` or `USGS_API_KEY` from the environment.
extension LakeFleetClients {
    static func legacy(transport: @escaping @Sendable (_ url: String, _ accept: String, _ timeout: TimeInterval) async -> LakeFeedHTTP.Response?) -> LakeFleetClients {
        LakeFleetClients(transport: transport, usgsMode: .legacy, waterData: .unreachable(), shadowLog: { _ in },
                         shadowGovernor: LakeUSGSShadowGovernor(hasKey: false))
    }
}

extension LakeUSGSStageClient {
    static func legacy(fetch: @escaping @Sendable (_ url: String, _ accept: String) async -> LakeFeedHTTP.Response?, cache: USGSSiteCache) -> LakeUSGSStageClient {
        LakeUSGSStageClient(fetch: fetch, cache: cache, mode: .legacy, waterData: .unreachable(), shadowLog: { _ in },
                            governor: LakeUSGSShadowGovernor(hasKey: false))
    }
}

extension PublicLakeLevelFeeds {
    static func legacyUSGS(cwmsTransport: CWMSTransport = .live()) -> PublicLakeLevelFeeds {
        PublicLakeLevelFeeds(cwmsTransport: cwmsTransport, usgsMode: .legacy, usgsWaterData: .unreachable())
    }
}

/// A fake v1 transport: answers by URL, records URLs and headers.
final class WaterDataFake: @unchecked Sendable {
    private let lock = NSLock()
    private var seen: [(url: String, headers: [String: String])] = []
    private var pauses = 0
    let route: @Sendable (String, Int) -> LakeFeedHTTP.Response?

    /// `route(url, n)`: `n` is how many earlier requests went to the same URL.
    init(_ route: @escaping @Sendable (String, Int) -> LakeFeedHTTP.Response?) { self.route = route }

    var urls: [String] { lock.lock(); defer { lock.unlock() }; return seen.map(\.url) }
    var headers: [[String: String]] { lock.lock(); defer { lock.unlock() }; return seen.map(\.headers) }
    var pauseCount: Int { lock.lock(); defer { lock.unlock() }; return pauses }

    /// `delay`: every answer arrives this late (honours cancellation). `governor`: told of every 429.
    func client(apiKey: String? = nil, maxPages: Int = 20, delay: TimeInterval = 0, governor: LakeUSGSShadowGovernor? = nil) -> LakeUSGSWaterDataClient {
        LakeUSGSWaterDataClient(transport: { url, headers, _ in
            self.lock.lock()
            let n = self.seen.filter { $0.url == url }.count
            self.seen.append((url, headers))
            self.lock.unlock()
            if delay > 0 {
                do { try await Task.sleep(nanoseconds: UInt64(delay * 1_000_000_000)) } catch { return nil }
            }
            return self.route(url, n)
        }, apiKey: apiKey, maxPages: maxPages, pause: { _ in
            self.lock.lock(); self.pauses += 1; self.lock.unlock()
        }, onRateLimited: { _ = governor?.note429() })
    }
}

final class LineLog: @unchecked Sendable {
    private let lock = NSLock()
    private var all: [String] = []
    func add(_ s: String) { lock.lock(); all.append(s); lock.unlock() }
    var lines: [String] { lock.lock(); defer { lock.unlock() }; return all }

    /// The first line matching `pred`, waiting up to `timeout` for a detached shadow task to log it.
    func waitFor(_ timeout: TimeInterval = 5, _ pred: (String) -> Bool) async -> String? {
        let end = Date().addingTimeInterval(timeout)
        while Date() < end {
            if let l = lines.first(where: pred) { return l }
            try? await Task.sleep(nanoseconds: 20_000_000)
        }
        return lines.first(where: pred)
    }
}

final class LakeBrainUSGSWaterDataTests: XCTestCase {

    func iso(_ s: String) -> Date { ISO8601DateFormatter().date(from: s)! }
    let utc = TimeZone(identifier: "UTC")!

    static func v1(_ name: String) throws -> Data {
        try Data(contentsOf: URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("fixtures/usgs-waterdata-v1/\(name)"))
    }
    static func stageFixture(_ name: String) throws -> Data {
        try Data(contentsOf: URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("fixtures/usgs-stage/\(name)"))
    }
    /// The real 2026-10-07 recordings of the Engine's OGC client tests.
    static func recorded(_ name: String) throws -> Data {
        var u = URL(fileURLWithPath: #filePath)
        for _ in 0..<5 { u = u.deletingLastPathComponent() }
        return try Data(contentsOf: u.appendingPathComponent("Tests/SectorEngineTests/Fixtures/USGS/\(name).json"))
    }

    static func ok(_ d: Data) -> LakeFeedHTTP.Response { LakeFeedHTTP.Response(status: 200, body: d) }
    static func status(_ s: Int) -> LakeFeedHTTP.Response { LakeFeedHTTP.Response(status: s, body: Data()) }

    static func collection(_ features: [String], next: String? = nil) -> Data {
        let links = next.map { #"[{"rel":"next","href":"\#($0)"}]"# } ?? "[]"
        return Data(#"{"type":"FeatureCollection","features":[\#(features.joined(separator: ","))],"links":\#(links)}"#.utf8)
    }
    static func feature(_ ts: String, site: String, param: String, time: String, value: String, stat: String = "00011",
                        unit: String = "ft", qualifier: String = "null") -> String {
        #"{"type":"Feature","id":"x","properties":{"time_series_id":"\#(ts)","monitoring_location_id":"USGS-\#(site)","parameter_code":"\#(param)","statistic_id":"\#(stat)","time":"\#(time)","value":\#(value),"unit_of_measure":"\#(unit)","qualifier":\#(qualifier)}}"#
    }

    // MARK: switch and key

    func testSwitchDefaultsToLegacy() {
        XCTAssertEqual(LakeUSGSAPIMode.fromEnvironment([:]), .legacy)
        XCTAssertEqual(LakeUSGSAPIMode.fromEnvironment(["LAKE_USGS_API": ""]), .legacy)
        XCTAssertEqual(LakeUSGSAPIMode.fromEnvironment(["LAKE_USGS_API": "ogc"]), .legacy, "unknown value: legacy")
        XCTAssertEqual(LakeUSGSAPIMode.fromEnvironment(["LAKE_USGS_API": " V1 "]), .v1)
        XCTAssertEqual(LakeUSGSAPIMode.fromEnvironment(["LAKE_USGS_API": "shadow"]), .shadow)
        XCTAssertEqual(LakeUSGSStageClient(fetch: { _, _ in nil }, cache: USGSSiteCache()).mode, .legacy)
    }

    func testAPIKeyIsAnOptionalHeaderAndNeverInTheURL() async throws {
        XCTAssertNil(LakeUSGSWaterDataClient.live(env: [:]).apiKey)
        let api = LakeUSGSWaterDataClient.base + "/continuous/items?f=json"
        XCTAssertEqual(LakeUSGSWaterDataClient.live(env: ["USGS_API_KEY": " "]).headers(for: api), [:])
        XCTAssertEqual(LakeUSGSWaterDataClient.live(env: ["USGS_API_KEY": "k-123"]).headers(for: api), ["X-Api-Key": "k-123"])
        XCTAssertEqual(LakeUSGSWaterDataClient.live(env: ["USGS_API_KEY": "k-123"]).headers(for: "https://example.org/x"), [:])
        let empty = try Self.v1("empty.json")
        let fake = WaterDataFake { _, _ in Self.ok(empty) }
        _ = await fake.client(apiKey: "k-123").recentLevel(site: "03351700", parameter: "62614", hours: 24)
        _ = await fake.client().recentLevel(site: "03351700", parameter: "62614", hours: 24)
        XCTAssertEqual(fake.headers, [["X-Api-Key": "k-123"], [:]])
        XCTAssertFalse(fake.urls.contains { $0.contains("k-123") || $0.contains("api_key") })
    }

    // MARK: D1 several series per site

    func recordedFortWorth() throws -> WaterDataFake {
        let cont = try Self.recorded("fortworth-level-continuous"), meta = try Self.recorded("fortworth-level-metadata")
        return WaterDataFake { url, _ in url.contains("/time-series-metadata/") ? Self.ok(meta) : Self.ok(cont) }
    }

    func testRecordedMultiSensorSiteReadsOnlyThePrimarySeries() async throws {
        let fake = try recordedFortWorth()
        let r = await fake.client().recentLevel(site: "08062095", parameter: "00065", hours: 12)
        XCTAssertNil(r.result.error)
        XCTAssertEqual(r.result.observations.count, 47)
        XCTAssertEqual(r.result.observations.last?.ft ?? 0, 7.80, accuracy: 1e-9, "the Primary sensor")
        XCTAssertEqual(r.result.observations.last?.at, iso("2026-10-07T20:00:00Z"))
        XCTAssertFalse(r.result.observations.contains { $0.ft == 12.68 }, "never the secondary sensor, never merged")
        let m = try XCTUnwrap(fake.urls.first { $0.contains("/time-series-metadata/") })
        XCTAssertTrue(m.contains("0a00e4fb42604397be6c101535b01355") && m.contains("79d6eedeb0d44f2890566ef2677f75ff"), m)
    }

    func testRecordedSiteWithTwoPrimarySeriesIsRefused() async throws {
        let r = try await recordedFortWorth().client().recentLevel(site: "08048890", parameter: "00065", hours: 12)
        XCTAssertTrue(r.result.error?.contains("2 marked Primary; ambiguous") ?? false, r.result.error ?? "")
        XCTAssertTrue(r.result.observations.isEmpty)
    }

    func testSeveralSeriesWithoutReadableMetadataAreRefused() async throws {
        let cont = try Self.recorded("fortworth-level-continuous")
        let fake = WaterDataFake { url, _ in url.contains("/time-series-metadata/") ? Self.status(500) : Self.ok(cont) }
        let r = await fake.client().recentLevel(site: "08062095", parameter: "00065", hours: 12)
        XCTAssertTrue(r.result.error?.contains("refused rather than merged") ?? false, r.result.error ?? "")
    }

    func testOneSeriesNeedsNoMetadata() async throws {
        let fake = try recordedFortWorth()
        let r = await fake.client().recentLevel(site: "07332610", parameter: "62614", hours: 12)   // Lk Bonham elevation: one series
        XCTAssertNil(r.result.error)
        XCTAssertEqual(r.result.observations.count, 47)
        XCTAssertEqual(r.result.observations.first?.ft ?? 0, 562.58, accuracy: 1e-9)
        XCTAssertFalse(fake.urls.contains { $0.contains("/time-series-metadata/") })
    }

    func testANamedGaugeReadsOnlyItsNamedSeries() async throws {
        func f(_ id: String, _ value: String) -> String {
            Self.feature(id, site: "02441390", param: "72020", time: "2026-12-19T04:45:00+00:00", value: "\"\(value)\"")
        }
        let tail = f("052cd2bf00", "136.47"), head = f("d6888d0a00", "163.44")
        func read(_ features: [String]) async -> (LakeUSGSV1Read, WaterDataFake) {
            let fake = WaterDataFake { _, _ in Self.ok(Self.collection(features)) }
            return (await fake.client().recentLevel(site: "02441390", parameter: "72020", hours: 24, explain: true), fake)
        }
        let (both, fake) = await read([tail, head])
        XCTAssertNil(both.result.error)
        XCTAssertEqual(both.result.observations.map(\.ft), [163.44], "the headwater, never the tailwater, never merged")
        XCTAssertEqual(fake.urls.count, 1, "a named series needs no metadata")
        XCTAssertEqual(both.evidence?.series.count, 2)

        let (other, _) = await read([tail])
        XCTAssertEqual(other.failure?.code, .pinnedMissing, "the other sensor alone is refused, not served as the lake")
        XCTAssertTrue(other.result.observations.isEmpty)
        let (twice, _) = await read([head, f("d6888d0a11", "163.50")])
        XCTAssertEqual(twice.failure?.code, .pinnedMissing, "the short id must name one series")
        let (none, _) = await read([])
        XCTAssertEqual(none.failure?.code, .noReadings)
    }

    func testMarionReadsTheSeriesLegacyServes() async throws {
        let a = Self.feature("957711b4", site: "02169921", param: "00062", time: "2026-12-19T04:15:00+00:00", value: #""73.59""#)
        let b = Self.feature("afa2f4a7", site: "02169921", param: "00062", time: "2026-12-19T04:15:00+00:00", value: #""74.66""#)
        let fake = WaterDataFake { _, _ in Self.ok(Self.collection([a, b])) }
        let r = await fake.client().recentLevel(site: "02169921", parameter: "00062", hours: 24)
        XCTAssertEqual(r.result.observations.map(\.ft), [73.59])
    }

    func testConroeAndLivingstonReadTheSeriesLegacyServesNotThePrimaryOne() async throws {
        for (site, legacy, primary) in [("08067600", "6d11217d", "174e4850"), ("08066190", "2f692bf6", "073537eb")] {
            let time = "2026-12-19T04:45:00+00:00"
            let a = Self.feature(primary + "00", site: site, param: "62614", time: time, value: #""130.17""#)
            let b = Self.feature(legacy + "00", site: site, param: "62614", time: time, value: #""130.00""#)
            let both = WaterDataFake { _, _ in Self.ok(Self.collection([a, b])) }
            let r = await both.client().recentLevel(site: site, parameter: "62614", hours: 24)
            XCTAssertEqual(r.result.observations.map(\.ft), [130.00], site)
            XCTAssertFalse(both.urls.contains { $0.contains("/time-series-metadata/") }, "USGS's Primary mark is not consulted")
            let gone = WaterDataFake { _, _ in Self.ok(Self.collection([a])) }
            let g = await gone.client().recentLevel(site: site, parameter: "62614", hours: 24)
            XCTAssertEqual(g.failure?.code, .pinnedMissing, "refused, never the Primary one instead")
        }
    }

    func testNamedSeriesAreUniquePerGauge() {
        let live = LakeUSGSWaterDataClient.livePins, daily = LakeUSGSWaterDataClient.dailyPins
        XCTAssertEqual(Set(live.map { "\($0.site):\($0.parameter)" }).count, live.count)
        XCTAssertEqual(Set(daily.map { "\($0.site):\($0.parameter):\($0.statistic ?? "-")" }).count, daily.count)
        XCTAssertTrue((live + daily).allSatisfy { $0.idPrefix.count == 8 })
        XCTAssertTrue(live.allSatisfy { $0.statistic == nil } && daily.allSatisfy { $0.statistic != nil })
    }

    /// Monona's two daily means are both marked Primary: the history comes from the one that begins in 1915, or is refused.
    func testMononaDailyHistoryReadsOnlyItsNamedSeries() async throws {
        func f(_ id: String, _ day: String, _ value: String, _ stat: String = "00003") -> String {
            Self.feature(id, site: "05429000", param: "00065", time: day, value: "\"\(value)\"", stat: stat)
        }
        let long = [f("e681beb400", "1915-09-23", "4.10"), f("e681beb400", "2026-12-19", "3.63")], short = f("550b351a00", "2026-12-19", "3.99")
        let max = f("0a0a0a0a00", "2026-12-18", "3.70", "00001")
        func read(_ features: [String], stat: String = "dv", singleSeries: Bool = false) async -> (LakeUSGSV1Daily, WaterDataFake) {
            let fake = WaterDataFake { _, _ in Self.ok(Self.collection(features)) }
            return (await fake.client().daily(site: "05429000", param: "00065", stat: stat, offsetFt: 839.86, since: nil, now: iso("2026-12-21T00:10:00Z"),
                                              timeZone: utc, src: "s", singleSeries: singleSeries, explain: true), fake)
        }
        let (both, fake) = await read([short] + long + [max])
        XCTAssertEqual(both.levels?.map(\.date), ["1915-09-23", "2026-12-18", "2026-12-19"], "the other statistics still fill missing dates")
        XCTAssertEqual(both.levels?.last?.ft ?? 0, 843.49, accuracy: 1e-9, "never the 2023 series")
        XCTAssertTrue(both.droppedStatistics.isEmpty)
        XCTAssertEqual(fake.urls.count, 1, "a named series needs no metadata")
        XCTAssertEqual(both.evidence?.series.count, 3)
        let (named, _) = await read([short] + long, stat: "00003")
        XCTAssertEqual(named.levels?.count, 2)

        let (gone, _) = await read([short, max])
        XCTAssertNil(gone.levels, "refused, neither the other series nor another statistic instead")
        XCTAssertEqual(gone.failure?.code, .pinnedMissing)
        let (strict, _) = await read([short] + long, singleSeries: true)
        XCTAssertEqual(strict.failure?.code, .severalSeries, "the gage-height reader still refuses several series")
    }

    /// Murray's older daily mean posts its newest day late: that day waits for it, rather than coming from the daily maximum (Sector_Ops #51, 12-22).
    func testMurrayDailyHistoryWaitsForItsNamedSeries() async throws {
        func f(_ id: String, _ day: String, _ value: String, _ stat: String = "00003") -> String {
            Self.feature(id, site: "02168500", param: "00062", time: day, value: "\"\(value)\"", stat: stat)
        }
        let named = [f("2fcf5b8100", "2026-12-19", "351.30"), f("2fcf5b8100", "2026-12-20", "351.35")]
        let spillway = [f("bdaf7b5300", "2026-12-20", "351.35"), f("bdaf7b5300", "2026-12-21", "351.26")]
        let max = [f("faffdfb000", "2026-12-18", "351.40", "00001"), f("faffdfb000", "2026-12-21", "351.29", "00001")]
        func read(_ features: [String]) async -> LakeUSGSV1Daily {
            let fake = WaterDataFake { _, _ in Self.ok(Self.collection(features)) }
            return await fake.client().daily(site: "02168500", param: "00062", stat: "dv", offsetFt: 0, since: nil, now: iso("2026-12-22T05:10:00Z"),
                                             timeZone: utc, src: "s", singleSeries: false)
        }
        let r = await read(spillway + named + max)
        XCTAssertNil(r.failure)
        XCTAssertEqual(r.levels?.map(\.date), ["2026-12-18", "2026-12-19", "2026-12-20"], "12-21 waits for the named series; 12-18 is still filled")
        XCTAssertEqual(r.levels?.last?.ft ?? 0, 351.35, accuracy: 1e-9)

        let caughtUp = await read(spillway + named + [f("2fcf5b8100", "2026-12-21", "351.26")] + max)
        XCTAssertEqual(caughtUp.levels?.last?.date, "2026-12-21")
        XCTAssertEqual(caughtUp.levels?.last?.ft ?? 0, 351.26, accuracy: 1e-9, "the named mean, never the maximum")

        let gone = await read(spillway + max)
        XCTAssertEqual(gone.failure?.code, .pinnedMissing, "refused, never the spillway series instead")
    }

    // MARK: D2 timestamps

    func testTimestampsWithAndWithoutFractionalSeconds() {
        let a = LakeUSGSWaterDataClient.parseTime("2026-10-07T08:30:00+00:00")
        XCTAssertNotNil(a)
        XCTAssertEqual(LakeUSGSWaterDataClient.parseTime("2026-10-07T08:30:00Z"), a)
        XCTAssertEqual(LakeUSGSWaterDataClient.parseTime("2026-10-07T03:30:00.000-05:00"), a)
        XCTAssertNil(LakeUSGSWaterDataClient.parseTime("2026-10-07"))
    }

    // MARK: D4 no data, nulls, sentinels

    func testNullAndSentinelValuesAreSkippedAndQualifiersCounted() async throws {
        let body = Self.collection([
            Self.feature("s", site: "03351700", param: "62614", time: "2026-11-22T09:00:00+00:00", value: #""745.10""#),
            Self.feature("s", site: "03351700", param: "62614", time: "2026-11-22T09:15:00+00:00", value: "null"),
            Self.feature("s", site: "03351700", param: "62614", time: "2026-11-22T09:30:00+00:00", value: #""-999999""#),
            Self.feature("s", site: "03351700", param: "62614", time: "2026-11-22T09:45:00Z", value: "745.12", qualifier: #"["ICE"]"#),
        ])
        let r = await WaterDataFake { _, _ in Self.ok(body) }.client().recentLevel(site: "03351700", parameter: "62614", hours: 2)
        XCTAssertEqual(r.result.observations.map(\.ft), [745.10, 745.12])
        XCTAssertEqual(r.qualifiers, ["ICE": 1])
    }

    func testEmpty200IsNoReadingsLiveAndAnEmptyHistory() async throws {
        let empty = try Self.v1("empty.json")
        let fake = WaterDataFake { _, _ in Self.ok(empty) }
        let c = fake.client()
        let live = await c.recentLevel(site: "03351700", parameter: "62614", hours: 24)
        XCTAssertEqual(live.result.error, "USGS 03351700 62614: no readings")
        let dv = await c.daily(site: "03351700", param: "62614", stat: "dv", offsetFt: 0, since: nil, now: iso("2026-11-22T12:00:00Z"),
                               timeZone: utc, src: "usgs:03351700:62614:dv", singleSeries: false).levels
        XCTAssertEqual(dv, [])
        let before = fake.urls.count
        let iv = await c.daily(site: "03351700", param: "62614", stat: "iv", offsetFt: 0, since: nil, now: iso("2026-11-22T12:00:00Z"),
                               timeZone: utc, src: "usgs:03351700:62614:iv", singleSeries: false).levels
        XCTAssertEqual(iv, [])
        XCTAssertEqual(fake.urls.count - before, 2, "two empty years stop the walk, as the legacy 404s did")
    }

    func testBlackoutPageIsAFailureNotData() async throws {
        let html = try Self.v1("blackout.html")
        let c = WaterDataFake { _, _ in Self.ok(html) }.client()
        let live = await c.recentLevel(site: "03351700", parameter: "62614", hours: 24)
        XCTAssertEqual(live.failure?.code, .html)
        XCTAssertTrue(live.result.error?.contains("HTML page") ?? false, live.result.error ?? "")
        let garbage = await WaterDataFake { _, _ in Self.ok(Data("{\"oops\":1}".utf8)) }.client().recentLevel(site: "03351700", parameter: "62614", hours: 24)
        XCTAssertEqual(garbage.failure?.code, .nonJSON)
        let dv = await c.daily(site: "03351700", param: "62614", stat: "dv", offsetFt: 0, since: nil, now: iso("2026-11-22T12:00:00Z"),
                               timeZone: utc, src: "x", singleSeries: false).levels
        XCTAssertNil(dv)
    }

    // MARK: paging and rate limit

    func testPagingFollowsNextAndRefusesBeyondThePageLimit() async throws {
        let p1 = try Self.v1("continuous_395540082291600_page1.json"), p2 = try Self.v1("continuous_395540082291600_page2.json")
        let fake = WaterDataFake { url, _ in Self.ok(url.contains("offset=2") ? p2 : p1) }
        let r = await fake.client().recentLevel(site: "395540082291600", parameter: "62614", hours: 24)
        XCTAssertEqual(r.result.observations.map(\.ft), [891.02, 891.03, 891.05])
        XCTAssertEqual(r.qualifiers, ["ICE": 1])
        XCTAssertEqual(fake.urls.count, 2)
        XCTAssertTrue(fake.urls[0].contains("monitoring_location_id=USGS-395540082291600") && fake.urls[0].contains("time=PT24H"), fake.urls[0])
        let capped = await WaterDataFake { url, _ in Self.ok(url.contains("offset=2") ? p2 : p1) }.client(maxPages: 1)
            .recentLevel(site: "395540082291600", parameter: "62614", hours: 24)
        XCTAssertTrue(capped.result.error?.contains("more than 1 pages") ?? false, "a truncated answer is refused, never served")
    }

    func testA429IsRetriedAfterAPauseThenGivesUp() async throws {
        let p2 = try Self.v1("continuous_395540082291600_page2.json")
        let fake = WaterDataFake { _, n in n < 2 ? Self.status(429) : Self.ok(p2) }
        let r = await fake.client().recentLevel(site: "395540082291600", parameter: "62614", hours: 24)
        XCTAssertEqual(r.result.observations.count, 1)
        XCTAssertEqual(fake.pauseCount, 2)
        let never = WaterDataFake { _, _ in Self.status(429) }
        let f = await never.client().recentLevel(site: "395540082291600", parameter: "62614", hours: 24)
        XCTAssertTrue(f.result.error?.contains("HTTP 429") ?? false, f.result.error ?? "")
        XCTAssertEqual(never.urls.count, 3)
    }

    // MARK: D3 daily statistics

    func testDailyStatisticsKeepTheLegacyPrecedence() async throws {
        let d = try Self.v1("daily_01314500_62614.json")
        let fake = WaterDataFake { _, _ in Self.ok(d) }
        let out = await fake.client().daily(site: "01314500", param: "62614", stat: "dv", offsetFt: -0.01, since: nil,
                                            now: iso("2026-11-22T12:00:00Z"), timeZone: utc, src: "usgs:01314500:62614:dv", singleSeries: false).levels
        let got = try XCTUnwrap(out)
        XCTAssertEqual(got.map(\.date), ["2026-11-18", "2026-11-19", "2026-11-20", "2026-11-21"])
        XCTAssertEqual(got.map(\.ft)[0], 1556.19, accuracy: 1e-9)
        XCTAssertEqual(got.map(\.ft)[1], 1556.30, accuracy: 1e-9, "a null 00003 is filled by 30800")
        XCTAssertEqual(got.map(\.ft)[2], 1556.23, accuracy: 1e-9, "00003 before 30800")
        XCTAssertEqual(got.map(\.ft)[3], 1556.34, accuracy: 1e-9)
        XCTAssertEqual(Set(got.map(\.sourceId)), ["usgs:01314500:62614:dv"])
        let u = try XCTUnwrap(fake.urls.first)
        XCTAssertTrue(u.contains("/daily/items") && !u.contains("statistic_id=") && u.contains("time=1900-01-01/2026-11-22"),
                      "dv asks for every statistic, as legacy did without statCd: \(u)")
    }

    func testANamedStatisticTakesOnlyThatStatistic() async throws {
        let d = try Self.v1("daily_01314500_62614.json")
        let out = await WaterDataFake { _, _ in Self.ok(d) }.client().daily(site: "01314500", param: "62614", stat: "30800", offsetFt: 0,
            since: nil, now: iso("2026-11-22T12:00:00Z"), timeZone: utc, src: "s", singleSeries: false).levels
        XCTAssertEqual(out?.map(\.ft), [1556.31, 1556.33, 1556.35])
    }

    func testAStatisticTheAPIDoesNotServeIsRefusedNeverSubstituted() async throws {
        let empty = try Self.v1("empty.json"), meta = try Self.v1("tsmeta_01314500_30800.json")
        let now = iso("2026-11-22T12:00:00Z")
        // 32400 at 01314500: /daily has nothing and time-series-metadata lists no daily 32400 series.
        let none = WaterDataFake { _, _ in Self.ok(empty) }
        let a = await none.client().daily(site: "01314500", param: "62614", stat: "32400", offsetFt: 0, since: "2026-11-01", now: now,
                                          timeZone: utc, src: "s", singleSeries: false).levels
        XCTAssertNil(a)
        XCTAssertTrue(none.urls.contains { $0.contains("/time-series-metadata/") && $0.contains("statistic_id=32400") })
        // 30800 is served but nothing is new since the last pull: an empty increment, not a refusal.
        let served = WaterDataFake { url, _ in Self.ok(url.contains("/time-series-metadata/") ? meta : empty) }
        let b = await served.client().daily(site: "01314500", param: "62614", stat: "30800", offsetFt: 0, since: "2026-11-21", now: now,
                                            timeZone: utc, src: "s", singleSeries: false).levels
        XCTAssertEqual(b, [])
        // A full-history pull that is empty is refused even when the series is listed.
        let c = await served.client().daily(site: "01314500", param: "62614", stat: "30800", offsetFt: 0, since: nil, now: now,
                                            timeZone: utc, src: "s", singleSeries: false).levels
        XCTAssertNil(c)
        // "dv" never asks whether one statistic is served: it merges what exists.
        let dv = await served.client().daily(site: "01314500", param: "62614", stat: "dv", offsetFt: 0, since: "2026-11-21", now: now,
                                             timeZone: utc, src: "s", singleSeries: false).levels
        XCTAssertEqual(dv, [])
    }

    func testTwoSeriesOfOneDailyStatisticArePickedByPrimaryOrRefused() async throws {
        let body = Self.collection([
            Self.feature("a", site: "10297000", param: "00062", time: "2026-11-20", value: #""1.00""#, stat: "32400"),
            Self.feature("b", site: "10297000", param: "00062", time: "2026-11-20", value: #""9.00""#, stat: "32400"),
        ])
        let meta = Data(#"{"type":"FeatureCollection","features":[{"id":"a","properties":{"primary":"Primary"}},{"id":"b","properties":{"primary":null}}]}"#.utf8)
        let fake = WaterDataFake { url, _ in Self.ok(url.contains("/time-series-metadata/") ? meta : body) }
        let now = iso("2026-11-22T12:00:00Z")
        let picked = await fake.client().daily(site: "10297000", param: "00062", stat: "32400", offsetFt: 4899.97, since: "2026-11-01",
                                               now: now, timeZone: utc, src: "s", singleSeries: false).levels
        XCTAssertEqual(picked?.first?.ft ?? 0, 4900.97, accuracy: 1e-9)
        let strict = await fake.client().daily(site: "10297000", param: "00062", stat: "32400", offsetFt: 4899.97, since: "2026-11-01",
                                               now: now, timeZone: utc, src: "s", singleSeries: true).levels
        XCTAssertNil(strict, "the gage-height reader refuses several series outright")
    }

    // MARK: history walk (stat "iv")

    func testInstantaneousHistoryWalksLakeLocalYearsInUTCWindows() async throws {
        let p2 = try Self.v1("continuous_395540082291600_page2.json"), empty = try Self.v1("empty.json")
        let fake = WaterDataFake { url, _ in Self.ok(url.contains("time=2026-") ? p2 : empty) }
        let ny = TimeZone(identifier: "America/New_York")!
        let out = await fake.client().daily(site: "395540082291600", param: "62614", stat: "iv", offsetFt: 0, since: nil,
                                            now: iso("2026-11-22T12:00:00Z"), timeZone: ny, src: "usgs:395540082291600:62614:iv",
                                            singleSeries: false).levels
        XCTAssertEqual(out?.map(\.date), ["2026-11-22"])
        XCTAssertEqual(fake.urls.count, 3, "2026 with data, then 2025 and 2024 empty")
        XCTAssertTrue(fake.urls[0].contains("time=2026-01-01T05:00:00Z/2026-11-23T04:59:59Z"), fake.urls[0])
        XCTAssertTrue(fake.urls[1].contains("time=2025-01-01T05:00:00Z/2026-01-01T04:59:59Z"), fake.urls[1])
    }

    // MARK: gage height + site altitude (v1)

    func stageClient(mode: LakeUSGSAPIMode, legacy: URLRecorder, v1: WaterDataFake, log: LineLog) throws -> LakeUSGSStageClient {
        let rdb = try Self.stageFixture("04082500_site.rdb"), iv = try Self.stageFixture("04082500_iv_00065.json")
        return LakeUSGSStageClient(fetch: { url, _ in
            legacy.add(url)
            return Self.ok(url.contains("/nwis/site/") ? rdb : iv)
        }, cache: USGSSiteCache(), mode: mode, waterData: v1.client(), shadowLog: { log.add($0) },
           governor: LakeUSGSShadowGovernor(hasKey: true))
    }

    func v1Stage(location: Data? = nil, stage: Data? = nil) throws -> WaterDataFake {
        let loc = try location ?? Self.v1("location_04082500.json"), st = try stage ?? Self.v1("stage_04082500_continuous_00065.json")
        return WaterDataFake { url, _ in Self.ok(url.contains("/monitoring-locations/") ? loc : st) }
    }

    func ref(_ datum: String?) -> LevelSeriesRef {
        LevelSeriesRef(provider: .usgsStage, capability: .directLakeGauge, station: "04082500", series: datum, cadenceMin: 60, lagMin: 60)
    }

    func testV1StageMatchesTheLegacyReader() async throws {
        let legacyRec = URLRecorder(), log = LineLog()
        let legacy = try stageClient(mode: .legacy, legacy: legacyRec, v1: try v1Stage(), log: log)
        let fake = try v1Stage()
        let v1 = try stageClient(mode: .v1, legacy: URLRecorder(), v1: fake, log: log)
        let a = await legacy.recent(ref("NAVD88"), hours: 24), b = await v1.recent(ref("NAVD88"), hours: 24)
        XCTAssertNil(b.error)
        XCTAssertEqual(a.observations, b.observations)
        XCTAssertEqual(b.observations.first?.ft ?? 0, 746.75, accuracy: 1e-9)
        XCTAssertTrue(fake.urls.contains { $0.hasSuffix("/monitoring-locations/items/USGS-04082500?f=json") })
        XCTAssertTrue(fake.urls.contains { $0.contains("/continuous/items") && $0.contains("parameter_code=00065") })
        XCTAssertTrue(log.lines.isEmpty, "only shadow logs")
    }

    func testV1SiteRecordRefusals() async throws {
        let loc = String(decoding: try Self.v1("location_04082500.json"), as: UTF8.self)
        func refusal(_ body: String) -> String? {
            if case .refused(let why) = LakeUSGSWaterDataClient.parseLocation(Data(body.utf8), site: "04082500") { return why }
            return nil
        }
        XCTAssertTrue(refusal(loc.replacingOccurrences(of: #""altitude": 743.91"#, with: #""altitude": null"#))?.contains("no published altitude") ?? false)
        XCTAssertTrue(refusal(loc.replacingOccurrences(of: #""vertical_datum": "NAVD88""#, with: #""vertical_datum": null"#))?.contains("vertical_datum") ?? false)
        XCTAssertTrue(refusal(loc.replacingOccurrences(of: "USGS-04082500\"", with: "USGS-04084445\""))?.contains("not found") ?? false)
        guard case .ok(let d) = LakeUSGSWaterDataClient.parseLocation(Data(loc.utf8), site: "04082500") else { return XCTFail() }
        XCTAssertEqual(d.altitudeFt, 743.91)
        XCTAssertEqual(d.datum, "NAVD88")
        XCTAssertEqual(d.siteType, "LK")
        XCTAssertEqual(d.accuracyFt ?? 0, 0.01, accuracy: 1e-9)

        let log = LineLog()
        let ngvd = Data(loc.replacingOccurrences(of: #""vertical_datum": "NAVD88""#, with: #""vertical_datum": "NGVD29""#).utf8)
        let other = try await stageClient(mode: .v1, legacy: URLRecorder(), v1: try v1Stage(location: ngvd), log: log).recent(ref("NAVD88"), hours: 24)
        XCTAssertTrue(other.error?.contains("datum is NGVD29") ?? false, other.error ?? "")
        let gone = WaterDataFake { _, _ in Self.status(404) }
        let missing = try await stageClient(mode: .v1, legacy: URLRecorder(), v1: gone, log: log).recent(ref("NAVD88"), hours: 24)
        XCTAssertTrue(missing.error?.contains("site record not found") ?? false, missing.error ?? "")
    }

    func testV1StageRefusesSeveralSeriesAndNonFeet() async throws {
        let log = LineLog()
        let two = Self.collection([
            Self.feature("a", site: "04082500", param: "00065", time: "2026-11-22T10:00:00+00:00", value: #""2.84""#),
            Self.feature("b", site: "04082500", param: "00065", time: "2026-11-22T10:00:00+00:00", value: #""9.10""#),
        ])
        let r = try await stageClient(mode: .v1, legacy: URLRecorder(), v1: try v1Stage(stage: two), log: log).recent(ref("NAVD88"), hours: 24)
        XCTAssertTrue(r.error?.contains("sub-locations") ?? false, r.error ?? "")
        let metres = Self.collection([Self.feature("a", site: "04082500", param: "00065", time: "2026-11-22T10:00:00+00:00", value: #""0.87""#, unit: "m")])
        let m = try await stageClient(mode: .v1, legacy: URLRecorder(), v1: try v1Stage(stage: metres), log: log).recent(ref("NAVD88"), hours: 24)
        XCTAssertTrue(m.error?.contains("not feet") ?? false, m.error ?? "")
    }

    // MARK: shadow

    func testShadowStageServesLegacyAndLogsAgreement() async throws {
        let legacyRec = URLRecorder(), log = LineLog()
        let shadow = try stageClient(mode: .shadow, legacy: legacyRec, v1: try v1Stage(), log: log)
        let legacy = try stageClient(mode: .legacy, legacy: URLRecorder(), v1: try v1Stage(), log: LineLog())
        let s = await shadow.recent(ref("NAVD88"), hours: 24), l = await legacy.recent(ref("NAVD88"), hours: 24)
        XCTAssertEqual(s.observations, l.observations)
        XCTAssertEqual(s.error, l.error)
        // The site comparison is a detached task (it never holds up the legacy read), so its line may follow the live one.
        let site = await log.waitFor { $0.hasPrefix("[usgs-shadow] site=04082500 param=00065 kind=site verdict=agree") }
        XCTAssertNotNil(site, "\(log.lines)")
        XCTAssertTrue(log.lines.contains { $0.hasPrefix("[usgs-shadow] site=04082500 param=00065 kind=live verdict=agree") }, "\(log.lines)")
    }

    func testShadowServesLegacyEvenWhenV1Disagrees() async throws {
        let log = LineLog()
        let off = Self.collection([Self.feature("a", site: "04082500", param: "00065", time: "2026-11-22T10:45:00+00:00", value: #""3.83""#)])
        let s = try await stageClient(mode: .shadow, legacy: URLRecorder(), v1: try v1Stage(stage: off), log: log).recent(ref("NAVD88"), hours: 24)
        XCTAssertEqual(s.observations.last?.ft ?? 0, 746.74, accuracy: 1e-9, "the legacy value is served")
        XCTAssertTrue(log.lines.contains { $0.contains("kind=live verdict=disagree reason=latest-delta") }, "\(log.lines)")
    }

    func testRoutingCallsOnlyWhatTheSwitchSays() async {
        let calls = LineLog()
        let gov = LakeUSGSShadowGovernor(hasKey: true)
        func run(_ m: LakeUSGSAPIMode) async -> Int {
            await LakeUSGSRouting.run(m, governor: gov, legacy: { () -> Int in calls.add("legacy"); return 1 },
                                      v1: { @Sendable () -> String in calls.add("v1"); return "2" },
                                      adopt: { (s: String) -> Int in Int(s)! }, compare: { (l: Int, o: String?) -> String in "cmp \(l) \(o ?? "nil")" },
                                      log: { calls.add($0) })
        }
        let a = await run(.legacy)
        XCTAssertEqual(a, 1); XCTAssertEqual(calls.lines, ["legacy"])
        let b = await run(.v1)
        XCTAssertEqual(b, 2); XCTAssertEqual(calls.lines, ["legacy", "v1"])
        let c = await run(.shadow)
        XCTAssertEqual(c, 1, "shadow returns the legacy answer")
        XCTAssertEqual(calls.lines.count, 5)
        XCTAssertEqual(Set(calls.lines[2...3]), ["legacy", "v1"], "shadow reads both, concurrently")
        XCTAssertEqual(calls.lines.last, "cmp 1 2")
    }

    func testLiveAgreementRule() {
        func feed(_ xs: [(String, Double)]) -> FeedResult { FeedResult(observations: xs.map { LevelObservation(at: iso($0.0), ft: $0.1) }, error: nil) }
        let l = feed([("2026-11-22T10:00:00Z", 745.10), ("2026-11-22T11:00:00Z", 745.12)])
        XCTAssertEqual(LakeUSGSShadow.compareLive(legacy: l, ogc: l).verdict, "agree")
        let newer = LakeUSGSShadow.compareLive(legacy: l, ogc: feed([("2026-11-22T10:00:00Z", 745.10), ("2026-11-22T11:00:00Z", 745.12), ("2026-11-22T12:30:00Z", 745.2)]))
        XCTAssertEqual(newer.verdict, "agree"); XCTAssertEqual(newer.reason, "ogc-newer"); XCTAssertEqual(newer.tsDelta, 5400)
        let late = LakeUSGSShadow.compareLive(legacy: l, ogc: feed([("2026-11-22T11:00:00Z", 745.12), ("2026-11-22T13:30:00Z", 745.2)]))
        XCTAssertEqual(late.verdict, "agree"); XCTAssertEqual(late.reason, "legacy-late-over-2h"); XCTAssertEqual(late.tsDelta, 9000)
        XCTAssertEqual(LakeUSGSShadow.compareLive(legacy: l, ogc: feed([("2026-11-22T11:00:00Z", 745.13), ("2026-11-22T13:30:00Z", 745.2)])).reason, "ogc-newer-over-2h",
                       "a shared reading differs by 0.01 ft: within the usual tolerance, but the late rule needs identical values")
        XCTAssertEqual(LakeUSGSShadow.compareLive(legacy: l, ogc: feed([("2026-11-22T10:00:00Z", 745.10), ("2026-11-22T13:30:00Z", 745.2)])).reason, "ogc-newer-over-2h",
                       "legacy's newest reading is not shared")
        XCTAssertEqual(LakeUSGSShadow.compareLive(legacy: l, ogc: feed([("2026-11-22T13:30:00Z", 745.2)])).reason, "ogc-newer-over-2h", "nothing shared")
        XCTAssertEqual(LakeUSGSShadow.compareLive(legacy: l, ogc: feed([("2026-11-22T10:00:00Z", 745.11), ("2026-11-22T11:00:00Z", 745.12), ("2026-11-22T14:00:00Z", 745.2)])).reason,
                       "ogc-newer-over-2h", "an older shared reading differs")
        XCTAssertEqual(LakeUSGSShadow.compareLive(legacy: l, ogc: feed([("2026-11-22T10:00:00Z", 745.10)])).reason, "ogc-older")
        XCTAssertEqual(LakeUSGSShadow.compareLive(legacy: l, ogc: feed([("2026-11-22T10:00:00Z", 745.10), ("2026-11-22T11:00:00Z", 745.14)])).reason, "latest-delta")
        XCTAssertEqual(LakeUSGSShadow.compareLive(legacy: .failed("x"), ogc: l).verdict, "legacy-unavailable")
        XCTAssertEqual(LakeUSGSShadow.compareLive(legacy: l, ogc: .failed("x")).reason, "ogc-failed:unknown")
    }

    // MARK: explaining a live disagreement (shadow only)

    /// Legacy's own answer for a site and parameter in the 2026-10-07 recording, read the way `usgs` reads it (last series wins).
    func recordedLegacy(site: String, parameter: String) throws -> FeedResult {
        let obj = try XCTUnwrap(try JSONSerialization.jsonObject(with: Self.recorded("fortworth-level-legacy")) as? [String: Any])
        let series = try XCTUnwrap((obj["value"] as? [String: Any])?["timeSeries"] as? [[String: Any]])
        var out: [LevelObservation] = []
        for s in series {
            let code = (((s["sourceInfo"] as? [String: Any])?["siteCode"] as? [[String: Any]])?.first?["value"]) as? String
            let param = (((s["variable"] as? [String: Any])?["variableCode"] as? [[String: Any]])?.first?["value"]) as? String
            guard code == site, param == parameter else { continue }
            for block in (s["values"] as? [[String: Any]]) ?? [] {
                for v in (block["value"] as? [[String: Any]]) ?? [] {
                    guard let t = v["dateTime"] as? String, let at = LakeUSGSWaterDataClient.parseTime(t),
                          let ft = Double((v["value"] as? String) ?? "") else { continue }
                    out.append(LevelObservation(at: at, ft: ft))
                }
            }
        }
        return FeedResult(observations: LakeLevelSeries.merge(out), error: nil)
    }

    func testATwoPrimaryRefusalNamesBothSeriesAndWhichOneLegacyServed() async throws {
        let legacy = try recordedLegacy(site: "08048890", parameter: "00065")
        let fake = try recordedFortWorth()
        let r = await fake.client().recentLevel(site: "08048890", parameter: "00065", hours: 12, explain: true)
        XCTAssertEqual(r.failure?.code, .ambiguousPrimary, "explaining does not change the refusal")
        XCTAssertEqual(fake.urls.count, 2, "the metadata read that refused it is reused")
        let v = LakeUSGSShadow.compareLive(legacy: legacy, ogc: r.result, ogcFailure: r.failure)
        let d = try XCTUnwrap(LakeUSGSShadow.describe(r.evidence, verdict: v, legacy: legacy))
        XCTAssertEqual(d, "legacyExplained=44/44"
            + "; 1ae43aac n=44 last=2026-10-07T19:15:00Z ft=12.92 same=0/44 maxDelta=7.220 primary=Primary sub=none begin=2023-01-02T00:00:00_00:00"
            + "; abcd9dd4 n=44 last=2026-10-07T19:15:00Z ft=5.71 same=44/44 maxDelta=0.000 primary=Primary sub=none begin=2022-05-12T15:15:00_00:00")
        let line = LakeUSGSShadow.line(site: "08048890", param: "00065", kind: "live", v, series: d)
        XCTAssertTrue(line.hasSuffix(" ogcSeries=\"\(d)\""), line)
    }

    /// Fern Ridge OR on 2026-12-20 and 12-21: legacy's newest reading is not in v1. The line names every such reading.
    func testADisagreementListsTheReadingsOnlyLegacyHas() async throws {
        func f(_ minute: String, _ value: String) -> String {
            Self.feature("fr", site: "14168000", param: "62614", time: "2026-12-20T23:\(minute):00+00:00", value: value)
        }
        let body = Self.collection([f("00", #""353.10""#), f("10", "null"), f("30", #""353.12""#)])
        let r = await WaterDataFake { _, _ in Self.ok(body) }.client().recentLevel(site: "14168000", parameter: "62614", hours: 24, explain: true)
        let legacy = FeedResult(observations: [("2026-12-20T22:50:00Z", 353.09), ("2026-12-20T23:00:00Z", 353.10), ("2026-12-20T23:10:00Z", 353.11),
                                               ("2026-12-20T23:20:00Z", 353.12)].map { LevelObservation(at: iso($0.0), ft: $0.1) }, error: nil)
        let v = LakeUSGSShadow.compareLive(legacy: legacy, ogc: r.result)
        XCTAssertEqual(v.reason, "legacy-latest-missing-in-ogc", "3 of 4 readings missing is over the 5 % cap")
        let d = LakeUSGSShadow.Verdict(verdict: "disagree", reason: "legacy-latest-missing-in-ogc", legacyN: 4, ogcN: 2)
        XCTAssertEqual(LakeUSGSShadow.describe(r.evidence, verdict: d, legacy: legacy), "legacyExplained=1/1"
            + "; legacyOnly=3/4 2026-12-20T22:50:00Z=353.09 2026-12-20T23:10:00Z=353.11(null) 2026-12-20T23:20:00Z=353.12"
            + "; fr n=2 last=2026-12-20T23:30:00Z ft=353.12 same=1/1 maxDelta=0.000")
    }

    /// The Fern Ridge allowance is narrow: each case shares 88 identical quarter-hour readings (00:00–21:45), so only its tail decides.
    func testAMissingNewestReadingStillDisagreesUnlessEveryConditionHolds() {
        let start = iso("2026-12-22T00:00:00Z")
        let base = (0..<88).map { LevelObservation(at: start.addingTimeInterval(Double($0) * 900), ft: 354.90) }
        func obs(_ pairs: [(String, Double)]) -> FeedResult {
            FeedResult(observations: base + pairs.map { LevelObservation(at: iso("2026-12-22T\($0.0):00Z"), ft: $0.1) }, error: nil)
        }
        func reason(_ legacy: FeedResult, _ ogc: FeedResult) -> String { LakeUSGSShadow.compareLive(legacy: legacy, ogc: ogc).reason }
        let ogc = obs([("22:00", 354.90), ("22:15", 354.90), ("22:30", 354.91), ("22:45", 354.91), ("23:00", 354.91)])
        let fernRidge = obs([("22:00", 354.90), ("22:15", 354.90), ("22:30", 354.91), ("22:35", 354.91), ("22:40", 354.91)])
        XCTAssertEqual(reason(fernRidge, ogc), "legacy-latest-off-grid", "Fern Ridge 12-22 22:40Z: 2 of 93 missing, both off the quarter-hour")

        let onGridMissing = obs([("22:00", 354.90), ("22:15", 354.90), ("22:30", 354.91), ("22:40", 354.91)])
        let ogcWithoutOneGridTime = obs([("22:00", 354.90), ("22:30", 354.91), ("22:45", 354.91)])
        XCTAssertEqual(reason(onGridMissing, ogcWithoutOneGridTime), "legacy-latest-missing-in-ogc", "22:15 is on the quarter-hour and v1 lacks it")

        let sharedDiffers = obs([("22:00", 354.90), ("22:15", 354.92), ("22:30", 354.91), ("22:40", 354.91)])
        XCTAssertEqual(reason(sharedDiffers, ogc), "legacy-latest-missing-in-ogc", "one common reading off by 0.02 ft")

        let newestDiffers = obs([("22:00", 354.90), ("22:15", 354.90), ("22:30", 354.91), ("22:40", 354.95)])
        XCTAssertEqual(reason(newestDiffers, ogc), "legacy-latest-missing-in-ogc", "no v1 reading within 15 min equals legacy's newest")

        let farNeighbour = obs([("22:00", 354.90), ("22:15", 354.90), ("22:40", 354.91)])
        let sparseOgc = obs([("22:00", 354.90), ("22:15", 354.90), ("23:00", 354.91)])
        XCTAssertEqual(reason(farNeighbour, sparseOgc), "legacy-latest-missing-in-ogc", "the nearest v1 reading is 20 min away")

        let noCommon = FeedResult(observations: [("22:05", 354.90), ("22:40", 354.91)].map { LevelObservation(at: iso("2026-12-22T\($0.0):00Z"), ft: $0.1) },
                                  error: nil)
        XCTAssertEqual(reason(noCommon, ogc), "legacy-latest-missing-in-ogc", "nothing shared")

        let fiveMinute = FeedResult(observations: (0..<48).map { LevelObservation(at: start.addingTimeInterval(Double($0) * 300 + 600), ft: 354.90) },
                                    error: nil)
        let quarterHour = FeedResult(observations: (0..<18).map { LevelObservation(at: start.addingTimeInterval(Double($0) * 900), ft: 354.90) },
                                     error: nil)
        XCTAssertEqual(reason(fiveMinute, quarterHour), "legacy-latest-missing-in-ogc", "two-thirds of legacy's readings missing is over the 5 % cap")
    }

    func testTheListOfReadingsOnlyLegacyHasIsBounded() throws {
        let start = iso("2026-12-20T00:00:00Z"), limit = LakeUSGSShadow.legacyOnlyLimit
        let all = (0...(limit + 5)).map { LevelObservation(at: start.addingTimeInterval(Double($0) * 600), ft: 353.10) }
        let e = LakeUSGSSeriesEvidence(series: [.init(id: "a", meta: nil, observations: [all[0]])])
        let v = LakeUSGSShadow.Verdict(verdict: "disagree", reason: "ogc-older", legacyN: all.count, ogcN: 1)
        let d = try XCTUnwrap(LakeUSGSShadow.describe(e, verdict: v, legacy: FeedResult(observations: all, error: nil)))
        let part = try XCTUnwrap(d.components(separatedBy: "; ").first { $0.hasPrefix("legacyOnly=") })
        XCTAssertTrue(part.hasPrefix("legacyOnly=\(limit + 5)/\(limit + 6) 2026-12-20T01:00:00Z=353.10 "), part)
        XCTAssertEqual(part.components(separatedBy: " ").count, limit + 1, "the newest ones")
    }

    func testAnAgreementIsNotExplainedAndExplainIsOffByDefault() async throws {
        let legacy = try recordedLegacy(site: "08062095", parameter: "00065")
        let r = try await recordedFortWorth().client().recentLevel(site: "08062095", parameter: "00065", hours: 12, explain: true)
        let v = LakeUSGSShadow.compareLive(legacy: legacy, ogc: r.result)
        XCTAssertEqual(v.verdict, "agree")
        XCTAssertNil(LakeUSGSShadow.describe(r.evidence, verdict: v, legacy: legacy))
        let plain = try await recordedFortWorth().client().recentLevel(site: "08062095", parameter: "00065", hours: 12)
        XCTAssertNil(plain.evidence)
        XCTAssertEqual(plain.result.observations, r.result.observations, "the answer is the same with and without it")
    }

    func testDescribeTellsMixedSeriesFromDifferentValues() throws {
        func obs(_ xs: [(String, Double)]) -> [LevelObservation] { xs.map { LevelObservation(at: iso($0.0), ft: $0.1) } }
        let t = ["2026-12-19T01:00:00Z", "2026-12-19T02:00:00Z"]
        let a = obs([(t[0], 200.00), (t[1], 200.10)]), b = obs([(t[0], 200.05), (t[1], 200.17)])
        let disagree = LakeUSGSShadow.Verdict(verdict: "disagree", reason: "common-points", legacyN: 2, ogcN: 2)
        let two = LakeUSGSSeriesEvidence(series: [.init(id: "a", meta: nil, observations: a), .init(id: "b", meta: nil, observations: b)])
        let mixed = try XCTUnwrap(LakeUSGSShadow.describe(two, verdict: disagree, legacy: FeedResult(observations: [a[0], b[1]], error: nil)))
        XCTAssertTrue(mixed.hasPrefix("legacyExplained=2/2; a n=2 ") && mixed.contains("same=1/2"), mixed)
        let one = LakeUSGSSeriesEvidence(series: [.init(id: "a", meta: nil, observations: a)])
        let other = try XCTUnwrap(LakeUSGSShadow.describe(one, verdict: disagree, legacy: FeedResult(observations: b, error: nil)))
        XCTAssertTrue(other.hasPrefix("legacyExplained=0/2; ") && other.contains("same=0/2 maxDelta=0.070"), other)
        XCTAssertNil(LakeUSGSShadow.describe(nil, verdict: disagree, legacy: FeedResult(observations: a, error: nil)))
    }

    func testAnEmptyAnswerSaysWhatTheSiteLists() async throws {
        let empty = try Self.v1("empty.json")
        func read(_ meta: LakeFeedHTTP.Response, explain: Bool = true) async -> (LakeUSGSV1Read, WaterDataFake) {
            let fake = WaterDataFake { url, _ in url.contains("/time-series-metadata/") ? meta : Self.ok(empty) }
            return (await fake.client().recentLevel(site: "08148000", parameter: "00062", hours: 24, explain: explain), fake)
        }
        func m(_ id: String, _ param: String, end: String) -> String {
            #"{"id":"\#(id)","properties":{"parameter_code":"\#(param)","statistic_id":"00011","primary":"Primary","begin":"2007-10-01T05:00:00+00:00","end":"\#(end)"}}"#
        }
        let disagree = LakeUSGSShadow.Verdict(verdict: "disagree", reason: "ogc-failed:no-readings", legacyN: 1, ogcN: 0)
        let legacy = FeedResult(observations: [LevelObservation(at: iso("2026-12-19T01:00:00Z"), ft: 1019.5)], error: nil)

        let (ended, f1) = await read(Self.ok(Self.collection([m("0123456789", "00062", end: "2026-09-30T05:00:00+00:00"), m("z", "00010", end: "x")])))
        XCTAssertEqual(ended.failure?.code, .noReadings)
        XCTAssertEqual(f1.urls.count, 2)
        XCTAssertEqual(LakeUSGSShadow.describe(ended.evidence, verdict: disagree, legacy: legacy),
                       "01234567 n=0 primary=Primary sub=none begin=2007-10-01T05:00:00_00:00 end=2026-09-30T05:00:00_00:00 stat=00011")

        let (moved, _) = await read(Self.ok(Self.collection([m("y", "62614", end: "x"), m("z", "00010", end: "x")])))
        XCTAssertEqual(LakeUSGSShadow.describe(moved.evidence, verdict: disagree, legacy: legacy), "00062 not listed; site lists 00010 62614")
        let (none, _) = await read(Self.ok(empty))
        XCTAssertEqual(none.evidence?.note, "site lists no series")

        let (limited, f2) = await read(Self.status(429))
        XCTAssertEqual(limited.evidence?.note, "metadata rate-limited")
        XCTAssertEqual(limited.failure?.code, .noReadings, "a failed explanation leaves the read's own reason")
        XCTAssertEqual(f2.urls.count, 2); XCTAssertEqual(f2.pauseCount, 0, "not retried")

        let (_, off) = await read(Self.ok(empty), explain: false)
        XCTAssertEqual(off.urls.count, 1, "v1 mode asks nothing more")
    }

    func testARateLimitedExplanationDoesNotCountTowardsTurningShadowOff() async throws {
        let empty = try Self.v1("empty.json")
        let governor = LakeUSGSShadowGovernor(hasKey: false)
        let fake = WaterDataFake { url, _ in url.contains("/time-series-metadata/") ? Self.status(429) : Self.ok(empty) }
        for _ in 0..<4 { _ = await fake.client(governor: governor).recentLevel(site: "08148000", parameter: "00062", hours: 24, explain: true) }
        XCTAssertEqual(governor.rateLimitedCount, 0)
        XCTAssertNil(governor.skipReason())
    }

    func testDailyAndSiteAgreementRules() {
        func days(_ xs: [(String, Double)]) -> [DailyLevel] { xs.map { DailyLevel(date: $0.0, ft: $0.1, sourceId: "s") } }
        let l = days([("2026-11-19", 1.0), ("2026-11-20", 1.1), ("2026-11-21", 1.2)])
        XCTAssertEqual(LakeUSGSShadow.compareDaily(legacy: l, ogc: l).verdict, "agree")
        XCTAssertEqual(LakeUSGSShadow.compareDaily(legacy: l, ogc: l + days([("2026-11-22", 1.3)])).reason, "ogc-newer")
        XCTAssertEqual(LakeUSGSShadow.compareDaily(legacy: l, ogc: Array(l.prefix(2))).reason, "ogc-older")
        XCTAssertEqual(LakeUSGSShadow.compareDaily(legacy: l, ogc: days([("2026-11-21", 1.2)])).reason, "missing-dates")
        XCTAssertEqual(LakeUSGSShadow.compareDaily(legacy: l, ogc: days([("2026-11-19", 1.0), ("2026-11-20", 1.5), ("2026-11-21", 1.2)])).reason, "common-dates")
        XCTAssertEqual(LakeUSGSShadow.compareDaily(legacy: nil, ogc: l).verdict, "legacy-unavailable")
        XCTAssertEqual(LakeUSGSShadow.compareDaily(legacy: l, ogc: nil).reason, "ogc-failed:unknown")

        // Late newest day (Murray SC 02168500, 12-21 to 12-23): v1 is exactly one day behind and otherwise identical.
        let m = days((1...21).map { (String(format: "2026-12-%02d", $0), 351.0 + Double($0) / 100) })
        let late = Array(m.dropLast())
        let ok = LakeUSGSShadow.compareDaily(legacy: m, ogc: late)
        XCTAssertEqual(ok.verdict, "agree")
        XCTAssertEqual(ok.reason, "ogc-newest-day-late")
        XCTAssertEqual(ok.tsDelta, -86_400)
        // Two days behind.
        XCTAssertEqual(LakeUSGSShadow.compareDaily(legacy: m, ogc: Array(m.dropLast(2))).reason, "ogc-older")
        // One common date differs by more than 0.01 ft (all must match, not 99.5 %).
        var off = late; off[5].ft += 0.02
        XCTAssertEqual(LakeUSGSShadow.compareDaily(legacy: m, ogc: off).reason, "ogc-older")
        // Another date missing as well as the newest.
        var gap = late; gap.remove(at: 10)
        XCTAssertEqual(LakeUSGSShadow.compareDaily(legacy: m, ogc: gap).reason, "ogc-older")
        // v1 has a date legacy lacks.
        XCTAssertEqual(LakeUSGSShadow.compareDaily(legacy: m.filter { $0.date != "2026-12-01" }, ogc: late).reason, "ogc-older")
        // Fewer than 7 common dates.
        XCTAssertEqual(LakeUSGSShadow.compareDaily(legacy: Array(m.suffix(7)), ogc: Array(m.suffix(7).dropLast())).reason, "ogc-older")
        XCTAssertEqual(LakeUSGSShadow.compareDaily(legacy: Array(m.suffix(8)), ogc: Array(m.suffix(8).dropLast())).reason, "ogc-newest-day-late")

        let a = USGSSiteDatum(site: "04082500", name: nil, siteType: "LK", altitudeFt: 743.91, accuracyFt: 0.01, datum: "NAVD88")
        var b = a; b.datum = " navd88 "
        XCTAssertEqual(LakeUSGSShadow.compareSite(legacy: .ok(a), ogc: .ok(b)).verdict, "agree")
        b.datum = "NGVD29"
        XCTAssertEqual(LakeUSGSShadow.compareSite(legacy: .ok(a), ogc: .ok(b)).verdict, "disagree")
        b = a; b.altitudeFt = 743.95
        XCTAssertEqual(LakeUSGSShadow.compareSite(legacy: .ok(a), ogc: .ok(b)).reason, "altitude")
        XCTAssertEqual(LakeUSGSShadow.compareSite(legacy: .refused("USGS x: site service unreachable"), ogc: .ok(a)).verdict, "legacy-unavailable")
    }

    // MARK: legacy is unchanged

    func testLegacySwitchMakesExactlyTheLegacyRequestsAndAnswers() async throws {
        let dv = Data(#"{"value":{"timeSeries":[{"name":"USGS:01314500:62614:00003","variable":{"noDataValue":-999999.0,"options":{"option":[{"optionCode":"00003"}]}},"values":[{"value":[{"value":"1556.20","dateTime":"2026-11-20T00:00:00.000"}]}]}]}}"#.utf8)
        let rec = URLRecorder(), v1 = WaterDataFake { _, _ in nil }, log = LineLog()
        let fleet = LakeFleetClients(transport: { url, _, _ in rec.add(url); return Self.ok(dv) }, usgsMode: .legacy,
                                     waterData: v1.client(), shadowLog: { log.add($0) }, shadowGovernor: LakeUSGSShadowGovernor(hasKey: true))
        let now = iso("2026-11-22T12:00:00Z")
        let out = await fleet.usgsDaily(site: "01314500", param: "62614", stat: "30800", offsetFt: -0.01, since: "2026-11-01", now: now, timeZone: utc)
        XCTAssertEqual(out, LakeFleetClients.parseUSGSDV(dv, offsetFt: -0.01, src: "usgs:01314500:62614:30800"))
        XCTAssertEqual(rec.urls, ["https://waterservices.usgs.gov/nwis/dv/?format=json&sites=01314500&parameterCd=62614&startDT=2026-11-01&endDT=2026-11-22&siteStatus=all&statCd=30800"])
        XCTAssertTrue(v1.urls.isEmpty)
        XCTAssertTrue(log.lines.isEmpty)

        // Shadow: the same legacy request and answer, plus one v1 read and one comparison line.
        let srec = URLRecorder(), sv1 = WaterDataFake { _, _ in Self.ok(Self.collection([])) }, slog = LineLog()
        let shadow = LakeFleetClients(transport: { url, _, _ in srec.add(url); return Self.ok(dv) }, usgsMode: .shadow,
                                      waterData: sv1.client(), shadowLog: { slog.add($0) }, shadowGovernor: LakeUSGSShadowGovernor(hasKey: true))
        let s = await shadow.usgsDaily(site: "01314500", param: "62614", stat: "30800", offsetFt: -0.01, since: "2026-11-01", now: now, timeZone: utc)
        XCTAssertEqual(s, out)
        XCTAssertEqual(srec.urls, rec.urls)
        XCTAssertFalse(sv1.urls.isEmpty)
        XCTAssertEqual(slog.lines.count, 1)
        XCTAssertTrue(slog.lines[0].hasPrefix("[usgs-shadow] site=01314500 param=62614 kind=daily verdict=disagree reason=ogc-failed:statistic-not-served"), slog.lines[0])
        XCTAssertTrue(slog.lines[0].contains(#"ogcWhy="statistic 30800 of 62614 is not served as a daily series at USGS 01314500""#), slog.lines[0])
    }
}
