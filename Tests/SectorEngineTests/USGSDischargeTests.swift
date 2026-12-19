//
//  USGSDischargeTests.swift
//  SectorEngineTests
//
//  One gauge's discharge from either USGS service (USGSDischarge). The value tests use the responses recorded from both
//  services at the same moment (Fixtures/USGS, 2026-10-07); the multi-sensor, paging and failure cases are hand-built.
//

import XCTest
@testable import SectorEngine

final class USGSDischargeTests: XCTestCase {

    private final class Calls: @unchecked Sendable {
        private let lock = NSLock()
        private var all: [(url: URL, timeout: TimeInterval)] = []
        func add(_ u: URL, _ t: TimeInterval) { lock.lock(); all.append((u, t)); lock.unlock() }
        var urls: [String] { lock.lock(); defer { lock.unlock() }; return all.map(\.url.absoluteString) }
        var timeouts: [TimeInterval] { lock.lock(); defer { lock.unlock() }; return all.map(\.timeout) }
    }
    private struct Down: Error {}

    /// Answers the calls in order; a nil (or a call past the end) fails.
    private func script(_ calls: Calls, _ bodies: [Data?]) -> USGSDischarge.Fetch {
        { url, timeout in
            calls.add(url, timeout)
            let i = calls.urls.count - 1
            guard i < bodies.count, let d = bodies[i] else { throw Down() }
            return d
        }
    }

    private static let fixtures = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().appendingPathComponent("Fixtures/USGS")

    /// The recorded answer cut down to one gauge, as a site-pinned request returns it.
    private func recorded(_ site: String) throws -> (legacy: Data, v1: Data) {
        func json(_ name: String) throws -> [String: Any] {
            let d = try Data(contentsOf: Self.fixtures.appendingPathComponent(name + ".json"))
            return try XCTUnwrap(try JSONSerialization.jsonObject(with: d) as? [String: Any])
        }
        var l = try json("northalabama-discharge-legacy")
        var value = try XCTUnwrap(l["value"] as? [String: Any])
        value["timeSeries"] = try XCTUnwrap(value["timeSeries"] as? [[String: Any]]).filter {
            let info = $0["sourceInfo"] as? [String: Any]
            return ((info?["siteCode"] as? [[String: Any]])?.first?["value"] as? String) == site
        }
        l["value"] = value
        var o = try json("northalabama-discharge-continuous")
        o["features"] = try XCTUnwrap(o["features"] as? [[String: Any]]).filter {
            ($0["properties"] as? [String: Any])?["monitoring_location_id"] as? String == "USGS-" + site
        }
        return (try JSONSerialization.data(withJSONObject: l), try JSONSerialization.data(withJSONObject: o))
    }

    private func page(_ rows: [(series: String, time: String, value: String)], site: String = "1", unit: String = "ft^3/s",
                      next: String? = nil) throws -> Data {
        let features: [[String: Any]] = rows.map { r in
            ["type": "Feature", "id": UUID().uuidString,
             "properties": ["time_series_id": r.series, "monitoring_location_id": "USGS-" + site, "parameter_code": "00060",
                            "time": r.time, "value": r.value, "unit_of_measure": unit],
             "geometry": ["type": "Point", "coordinates": [-86.0, 34.0]]]
        }
        let links: [[String: Any]] = next.map { [["rel": "next", "href": $0]] } ?? []
        return try JSONSerialization.data(withJSONObject: ["type": "FeatureCollection", "features": features, "links": links])
    }
    private func at(_ s: String) -> Date { USGSWaterData.parseTime(s)! }
    private let t0 = "2026-12-18T10:00:00+00:00", t1 = "2026-12-18T10:15:00+00:00"

    // MARK: Switch

    func testTheSwitchIsLegacyUnlessItNamesAnotherMode() {
        func m(_ v: String?) -> USGSFlowAPIMode { .fromEnvironment(v.map { [USGSFlowAPIMode.environmentKey: $0] } ?? [:]) }
        for v in [nil, "", " ", "ogc", "on", "1", "legacy"] as [String?] { XCTAssertEqual(m(v), .legacy, v ?? "unset") }
        XCTAssertEqual(m(" V1 "), .v1)
        XCTAssertEqual(m("shadow"), .shadow)
    }

    func testLegacyModeSendsTheOldRequestsAndNothingElse() async throws {
        let calls = Calls(), v1 = Calls()
        let body = try recorded("02397000").legacy
        let a = await USGSDischarge.points(site: "02397000", window: .last13Hours, mode: .legacy,
                                           legacy: script(calls, [body, body]), v1: script(v1, []))
        _ = await USGSDischarge.points(site: "02397000", window: .between(at("2026-12-01T13:30:00Z"), at("2026-12-01T19:30:00Z")),
                                       mode: .legacy, legacy: script(calls, [body, body]), v1: script(v1, []))
        XCTAssertEqual(calls.urls, [
            "https://waterservices.usgs.gov/nwis/iv/?format=json&sites=02397000&parameterCd=00060&period=PT13H",
            "https://waterservices.usgs.gov/nwis/iv/?format=json&sites=02397000&parameterCd=00060&startDT=2026-12-01T13:30:00Z&endDT=2026-12-01T19:30:00Z",
        ])
        XCTAssertEqual(calls.timeouts, [HTTP.maxTimeout, HTTP.maxTimeout])
        XCTAssertEqual(v1.urls, [])
        XCTAssertEqual(a.count, 46)
        XCTAssertEqual(a.last?.1, 2460)
    }

    // MARK: v1

    func testV1AsksForThatGaugeAndThatWindow() throws {
        func items(_ w: USGSDischarge.Window) throws -> [String: String] {
            let u = try XCTUnwrap(USGSDischarge.v1URL(site: "03572900", window: w))
            XCTAssertTrue(u.absoluteString.hasPrefix("https://api.waterdata.usgs.gov/ogcapi/v1/collections/continuous/items?"))
            let c = try XCTUnwrap(URLComponents(url: u, resolvingAgainstBaseURL: false)?.queryItems)
            return Dictionary(uniqueKeysWithValues: c.map { ($0.name, $0.value ?? "") })
        }
        let live = try items(.last13Hours)
        XCTAssertEqual(live["monitoring_location_id"], "USGS-03572900")
        XCTAssertEqual(live["parameter_code"], "00060")
        XCTAssertEqual(live["time"], "PT13H")
        XCTAssertEqual(try items(.between(at("2026-12-01T13:30:00Z"), at("2026-12-01T19:30:00Z")))["time"],
                       "2026-12-01T13:30:00Z/2026-12-01T19:30:00Z")
    }

    /// Every recorded gauge, 02400496 included: it reported negative (reverse) flow, which the legacy parser drops.
    func testV1ReadsWhatLegacyReadAtEveryRecordedGauge() async throws {
        let sites = ["02388320", "02397000", "02397530", "02398000", "02398300", "02399200",
                     "02400100", "02400496", "02400680", "02401000", "02401390", "02401895"]
        for site in sites {
            let body = try recorded(site)
            let legacy = Calls()
            let l = await USGSDischarge.points(site: site, window: .last13Hours, mode: .legacy, legacy: script(Calls(), [body.legacy]))
            let o = await USGSDischarge.points(site: site, window: .last13Hours, mode: .v1,
                                               legacy: script(legacy, []), v1: script(Calls(), [body.v1]))
            XCTAssertFalse(l.isEmpty, site)
            XCTAssertEqual(l.map(\.0), o.map(\.0), site)
            XCTAssertEqual(l.map(\.1), o.map(\.1), site)
            XCTAssertEqual(legacy.urls, [], site)
        }
    }

    func testV1NeverMergesSensorsAndTakesThePrimary() async throws {
        let body = try page([("backup", t0, "900"), ("main", t0, "10"), ("backup", t1, "901"), ("main", t1, "11")])
        let meta = Data(#"{"features":[{"id":"backup","properties":{"primary":null,"begin":"2001-01-01T00:00:00Z"}},{"id":"main","properties":{"primary":"Primary","begin":"2020-01-01T00:00:00Z"}}]}"#.utf8)
        let calls = Calls()
        let pts = await USGSDischarge.points(site: "1", window: .last13Hours, mode: .v1,
                                             legacy: script(Calls(), []), v1: script(calls, [body, meta]))
        XCTAssertEqual(pts.map(\.1), [10, 11])
        XCTAssertEqual(calls.urls.count, 2)
        XCTAssertTrue(calls.urls.last?.contains("time-series-metadata") == true)
    }

    func testV1RefusesWhatItCannotTrust() async throws {
        let two = try page([("a", t0, "900"), ("b", t0, "10")])
        let halfMeta = Data(#"{"features":[{"id":"a","properties":{"primary":"Primary"}}]}"#.utf8)
        let one = [(series: "a", time: t0, value: "10")]
        let api = "https://api.waterdata.usgs.gov/ogcapi/v1/collections/continuous/items?offset=1"
        let endless = try page(one, next: api)
        let cases: [(String, [Data?])] = [
            ("sensor details missing", [two, nil]),
            ("sensor details incomplete", [two, halfMeta]),
            ("another gauge", [try page(one, site: "2")]),
            ("another unit", [try page(one, unit: "m^3/s")]),
            ("notice page", [Data("<html>blackout</html>".utf8)]),
            ("second page lost", [endless, nil]),
            ("more pages than the cap", Array(repeating: endless, count: USGSWaterData.maxPages) + [try page(one)]),
            ("page link to another host", [try page(one, next: "https://example.com/next"), try page(one)]),
        ]
        for (why, bodies) in cases {
            do {
                let pts = try await USGSDischarge.readV1(site: "1", window: .last13Hours, fetch: script(Calls(), bodies))
                XCTFail("\(why): read \(pts.count) points")
            } catch {}
        }
    }

    func testV1JoinsItsPages() async throws {
        let first = try page([("a", t0, "10")], next: "https://api.waterdata.usgs.gov/ogcapi/v1/collections/continuous/items?offset=1")
        let pts = try await USGSDischarge.readV1(site: "1", window: .last13Hours,
                                                 fetch: script(Calls(), [first, try page([("a", t1, "11")])]))
        XCTAssertEqual(pts.map(\.1), [10, 11])
    }

    func testV1FallsBackToLegacyWhenItFailsButNotWhenTheGaugeIsQuiet() async throws {
        let body = try recorded("02397000").legacy
        let failed = Calls()
        let a = await USGSDischarge.points(site: "02397000", window: .last13Hours, mode: .v1,
                                           legacy: script(failed, [body]), v1: script(Calls(), [nil]))
        XCTAssertEqual(a.last?.1, 2460)
        XCTAssertEqual(failed.urls.count, 1)
        XCTAssertLessThanOrEqual(try XCTUnwrap(failed.timeouts.first), HTTP.maxTimeout)

        let quiet = Calls()
        let b = await USGSDischarge.points(site: "02397000", window: .last13Hours, mode: .v1,
                                           legacy: script(quiet, [body]), v1: script(Calls(), [try page([])]))
        XCTAssertTrue(b.isEmpty)
        XCTAssertEqual(quiet.urls, [])
    }

    func testTheFallbackGetsOnlyWhatV1LeftOfTheEightSeconds() async throws {
        let body = try recorded("02397000").legacy
        let v1 = Calls(), legacy = Calls()
        let pts = await USGSDischarge.points(site: "02397000", window: .last13Hours, mode: .v1, legacy: script(legacy, [body]),
                                             v1: { url, timeout in
                                                 v1.add(url, timeout)
                                                 try await Task.sleep(nanoseconds: 500_000_000)
                                                 throw Down()
                                             })
        XCTAssertEqual(pts.count, 46)
        XCTAssertLessThanOrEqual(try XCTUnwrap(v1.timeouts.first), WaterLevelService.usgsHopTimeout)
        XCTAssertLessThanOrEqual(try XCTUnwrap(legacy.timeouts.first), HTTP.maxTimeout - 0.49)
    }

    // MARK: Shadow

    func testShadowServesLegacyWhateverV1SaysAndLogsOneLine() async throws {
        let body = try recorded("02397000")
        let wrong = try page([("a", "2026-10-07T19:45:00+00:00", "9")], site: "02397000")
        for (v1, verdict) in [(wrong, "verdict=disagree reason=latest-value legacyN=46 v1N=1 missingInV1=45"), (body.v1, "verdict=agree reason=- legacyN=46 v1N=46 missingInV1=0"), (nil, "verdict=disagree reason=v1-failed")] as [(Data?, String)] {
            let logged = expectation(description: "shadow line")
            let pts = await USGSDischarge.points(site: "02397000", window: .last13Hours, mode: .shadow,
                                                 legacy: script(Calls(), [body.legacy]), v1: script(Calls(), [v1]),
                                                 log: { line in
                                                     XCTAssertTrue(line.contains(verdict), line)
                                                     logged.fulfill()
                                                 })
            XCTAssertEqual(pts.count, 46)
            XCTAssertEqual(pts.last?.1, 2460)
            await fulfillment(of: [logged], timeout: 10)
        }
    }

    func testShadowRule() {
        let d = at(t1)
        let legacy: [USGSDischarge.Point] = [(d.addingTimeInterval(-900), 1000), (d, 1000)]
        func line(_ l: [USGSDischarge.Point]?, _ o: [USGSDischarge.Point]?) -> String {
            USGSDischarge.shadowLine(site: "1", window: .last13Hours, legacy: l, v1: o)
        }
        func check(_ l: [USGSDischarge.Point]?, _ o: [USGSDischarge.Point]?, _ want: String, line n: UInt = #line) {
            let got = line(l, o)
            XCTAssertTrue(got.contains("verdict=" + want), got, line: n)
        }
        check(legacy, legacy, "agree reason=-")
        check(legacy, [legacy[0], (d, 1005)], "agree reason=-")                                         // 0.5 %
        check(legacy, [legacy[0], (d, 1006)], "disagree reason=latest-value")
        check(legacy, [(legacy[0].0, 1100), legacy[1]], "disagree reason=common-values")
        check(legacy, legacy + [(d.addingTimeInterval(7200), 5)], "agree reason=-")                     // newer by 2 h
        check(legacy, legacy + [(d.addingTimeInterval(7201), 5)], "disagree reason=v1-newer-than-2h")
        check(legacy, [legacy[0]], "disagree reason=v1-older")
        check(legacy, [legacy[0], (d.addingTimeInterval(900), 1000)], "disagree reason=latest-time-missing")
        check(legacy, [], "disagree reason=v1-empty")
        check([], legacy, "disagree reason=legacy-empty")
        check([], [], "agree reason=-")
        check(nil, legacy, "legacy-unavailable")
        check(nil, nil, "legacy-unavailable")
    }
}
