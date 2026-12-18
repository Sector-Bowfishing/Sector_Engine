//
//  USGSSiteSeriesTests.swift
//  SectorEngineTests
//
//  Named gauges and site-type boxes from either USGS service (USGSSiteSeries). The discharge comparison uses the responses
//  recorded from both services at the same moment (Fixtures/USGS, 2026-10-07); no water-temperature answer was recorded, so
//  those are hand-built.
//

import XCTest
@testable import SectorEngine

final class USGSSiteSeriesTests: XCTestCase {

    private struct Down: Error {}

    /// Answers by collection name; a collection without a body fails.
    private final class Server: @unchecked Sendable {
        private let lock = NSLock()
        private var seen: [(url: URL, timeout: TimeInterval)] = []
        private var bodies: [String: [Data]]
        init(_ bodies: [String: [Data]]) { self.bodies = bodies }
        var urls: [URL] { lock.lock(); defer { lock.unlock() }; return seen.map(\.url) }
        var timeouts: [TimeInterval] { lock.lock(); defer { lock.unlock() }; return seen.map(\.timeout) }
        func count(_ collection: String) -> Int { urls.filter { $0.path.contains("/\(collection)/") }.count }
        private func next(_ url: URL, _ timeout: TimeInterval) -> Data? {
            lock.lock(); defer { lock.unlock() }
            seen.append((url, timeout))
            guard let key = bodies.keys.first(where: { url.path.contains("/\($0)/") }), let body = bodies[key]?.first else { return nil }
            if bodies[key]!.count > 1 { bodies[key]!.removeFirst() }     // the last body keeps answering
            return body
        }
        var fetch: USGSSiteSeries.Fetch {
            { url, timeout in
                guard let d = self.next(url, timeout) else { throw Down() }
                return d
            }
        }
    }

    private final class Lines: @unchecked Sendable {
        private let lock = NSLock()
        private var all: [String] = []
        func add(_ s: String) { lock.lock(); all.append(s); lock.unlock() }
        var lines: [String] { lock.lock(); defer { lock.unlock() }; return all }
    }

    private let t0 = "2026-12-18T10:00:00+00:00", t1 = "2026-12-18T10:15:00+00:00"
    private func at(_ s: String) -> Date { USGSWaterData.parseTime(s)! }

    private func json(_ features: [[String: Any]], next: String? = nil) throws -> Data {
        let links: [[String: Any]] = next.map { [["rel": "next", "href": $0]] } ?? []
        return try JSONSerialization.data(withJSONObject: ["type": "FeatureCollection", "features": features, "links": links])
    }
    private func readings(_ rows: [(series: String, site: String, time: String, value: String)], param: String = "00010",
                          unit: String = "degC", next: String? = nil) throws -> Data {
        try json(rows.map { r in
            ["type": "Feature", "id": UUID().uuidString,
             "properties": ["time_series_id": r.series, "monitoring_location_id": "USGS-" + r.site, "parameter_code": param,
                            "time": r.time, "value": r.value, "unit_of_measure": unit],
             "geometry": ["type": "Point", "coordinates": [-86.0, 34.0]]]
        }, next: next)
    }
    private func locations(_ rows: [(site: String, name: String, type: String?)]) throws -> Data {
        try json(rows.map { r in
            ["type": "Feature", "id": "USGS-" + r.site,
             "properties": ["monitoring_location_name": r.name, "site_type_code": r.type.map { $0 as Any } ?? NSNull()]]
        })
    }
    private func details(_ rows: [(series: String, primary: String?, sub: String?, description: String?)]) throws -> Data {
        func v(_ s: String?) -> Any { s.map { $0 as Any } ?? NSNull() }
        return try json(rows.map { r in
            ["type": "Feature", "id": r.series,
             "properties": ["primary": v(r.primary), "sublocation_identifier": v(r.sub), "begin": "2020-01-01T00:00:00Z",
                            "web_description": v(r.description)]]
        })
    }

    private let sensor = USGSSiteSeries.Query(sites: ["1"], parameterCodes: "00010", lookback: "P2D")
    private let lakeBox = USGSSiteSeries.Query(west: -86.1, south: 33.9, east: -85.9, north: 34.1, siteType: "LK",
                                               parameterCodes: "00010", lookback: "PT12H")

    private func v1(_ q: USGSSiteSeries.Query, _ s: Server, cache: USGSSiteSeries.Cache = .init()) async throws
        -> (series: [USGSSeries], complete: Bool) {
        try await USGSSiteSeries.readV1(q, fetch: s.fetch, cache: cache)
    }
    private func refused(_ q: USGSSiteSeries.Query, _ s: Server, _ why: String, line: UInt = #line) async {
        do { _ = try await v1(q, s); XCTFail("served: \(why)", line: line) } catch {}
    }
    private func series(_ site: String, _ points: [(Double, String)], param: String = "00010", unit: String = "deg C") -> USGSSeries {
        USGSSeries(siteCode: site, siteName: "S", parameterCode: param, parameterName: "P", unit: unit, latitude: 34, longitude: -86,
                   points: points.map { (value: $0.0, at: at($0.1)) })
    }

    // MARK: Switch

    func testTheSwitchIsLegacyUnlessItNamesAnotherMode() {
        func m(_ v: String?) -> USGSSiteAPIMode { .fromEnvironment(v.map { [USGSSiteAPIMode.environmentKey: $0] } ?? [:]) }
        for v in [nil, "", " ", "ogc", "on", "1", "legacy"] as [String?] { XCTAssertEqual(m(v), .legacy, v ?? "unset") }
        XCTAssertEqual(m(" V1 "), .v1)
        XCTAssertEqual(m("shadow"), .shadow)
    }

    func testLegacyModeAsksOnlyTheOldService() async throws {
        let s = Server([:]), old = series("1", [(5, t0)])
        let a = try await USGSSiteSeries.read(sensor, mode: .legacy, legacy: { _ in [old] }, v1: s.fetch, cache: .init())
        XCTAssertEqual(a.series, [old])
        XCTAssertTrue(a.complete)
        XCTAssertEqual(a.api, "legacy")
        XCTAssertEqual(s.urls, [])
        do {
            _ = try await USGSSiteSeries.read(sensor, mode: .legacy, legacy: { _ in throw Down() }, v1: s.fetch, cache: .init())
            XCTFail("a failed legacy read must still fail")
        } catch { XCTAssertTrue(error is Down) }
        XCTAssertEqual(s.urls, [])
    }

    // MARK: v1 requests

    func testANamedGaugeIsAskedForByNameAndABoxByBox() throws {
        func items(_ q: USGSSiteSeries.Query) throws -> [String: String] {
            let u = try XCTUnwrap(USGSSiteSeries.v1URL(q))
            XCTAssertTrue(u.absoluteString.hasPrefix("https://api.waterdata.usgs.gov/ogcapi/v1/collections/continuous/items?"))
            let c = try XCTUnwrap(URLComponents(url: u, resolvingAgainstBaseURL: false)?.queryItems)
            return Dictionary(uniqueKeysWithValues: c.map { ($0.name, $0.value ?? "") })
        }
        let named = try items(.init(west: 1, south: 2, east: 3, north: 4, sites: ["405356112205601", "2"], parameterCodes: "00010", lookback: "P2D"))
        XCTAssertEqual(named["monitoring_location_id"], "USGS-405356112205601,USGS-2")
        XCTAssertEqual(named["time"], "P2D")
        XCTAssertEqual(named["parameter_code"], "00010")
        XCTAssertNil(named["bbox"])
        let box = try items(lakeBox)
        XCTAssertEqual(box["bbox"], "-86.10000,33.90000,-85.90000,34.10000")
        XCTAssertEqual(box["time"], "PT12H")
        XCTAssertNil(box["monitoring_location_id"])
    }

    // MARK: v1 answers

    func testALakeSensorReadsInTheLegacyShape() async throws {
        let s = Server(["continuous": [try readings([("a", "1", t1, "6.5"), ("a", "1", t0, "6.1")])],
                        "monitoring-locations": [try locations([("1", "MY LAKE", "LK")])],
                        "time-series-metadata": [try details([("a", "Primary", nil, nil)])]])
        let cache = USGSSiteSeries.Cache()
        let a = try await v1(sensor, s, cache: cache)
        XCTAssertTrue(a.complete)
        XCTAssertEqual(a.series, [USGSSeries(siteCode: "1", siteName: "MY LAKE", parameterCode: "00010",
                                             parameterName: "Temperature, water, &#176;C", unit: "deg C", latitude: 34, longitude: -86,
                                             points: [(value: 6.1, at: at(t0)), (value: 6.5, at: at(t1))])])
        XCTAssertTrue(s.timeouts.allSatisfy { $0 <= WaterLevelService.usgsHopTimeout })
        // Names and sensor details are asked for once per process.
        _ = try await v1(sensor, s, cache: cache)
        XCTAssertEqual(s.count("continuous"), 2)
        XCTAssertEqual(s.count("monitoring-locations"), 1)
        XCTAssertEqual(s.count("time-series-metadata"), 1)
    }

    func testADeepSensorIsNeverTheLakeTemperature() async throws {
        for d in [("a", "Primary", "Bottom", nil), ("a", "Primary", nil, "20 m depth"), ("a", "Primary", nil, "near bottom")] as [(String, String?, String?, String?)] {
            let s = Server(["continuous": [try readings([("a", "1", t0, "4.0")])],
                            "monitoring-locations": [try locations([("1", "L", "LK")])], "time-series-metadata": [try details([d])]])
            let a = try await v1(sensor, s)
            XCTAssertEqual(a.series, [], "\(d)")
        }
        // With a surface one beside it, that one is read although the deep one is Primary.
        let s = Server(["continuous": [try readings([("deep", "1", t0, "4.0"), ("top", "1", t0, "9.0")])],
                        "monitoring-locations": [try locations([("1", "L", "LK")])],
                        "time-series-metadata": [try details([("deep", "Primary", nil, "10 m below surface"), ("top", nil, "0.5 m below surface", nil)])]])
        let a = try await v1(sensor, s)
        XCTAssertEqual(a.series.map { $0.points.map(\.value) }, [[9.0]])
    }

    func testATemperatureWithUnknownDepthDetailsIsRefused() async throws {
        let body = try readings([("a", "1", t0, "4.0")]), names = try locations([("1", "L", "LK")])
        await refused(sensor, Server(["continuous": [body], "monitoring-locations": [names]]), "details did not load")
        await refused(sensor, Server(["continuous": [body], "monitoring-locations": [names],
                                      "time-series-metadata": [try details([("other", nil, nil, nil)])]]), "details of another series")
    }

    func testABoxKeepsOnlyTheAskedSiteType() async throws {
        let body = try readings([("a", "1", t0, "4.0"), ("b", "2", t0, "9.0")])
        let d = try details([("a", nil, nil, nil), ("b", nil, nil, nil)])
        let a = try await v1(lakeBox, Server(["continuous": [body], "time-series-metadata": [d],
                                              "monitoring-locations": [try locations([("1", "RIVER", "ST"), ("2", "LAKE", "LK")])]]))
        XCTAssertEqual(a.series.map(\.siteCode), ["2"])
        await refused(lakeBox, Server(["continuous": [body], "time-series-metadata": [d]]), "no site types")
        await refused(lakeBox, Server(["continuous": [body], "time-series-metadata": [d],
                                       "monitoring-locations": [try locations([("1", "RIVER", nil), ("2", "LAKE", "LK")])]]), "one type missing")
    }

    func testMissingNamesAreServedButMarkedIncomplete() async throws {
        let q = USGSSiteSeries.Query(sites: ["1"], parameterCodes: "00060", lookback: "PT12H")
        let s = Server(["continuous": [try readings([("a", "1", t0, "100")], param: "00060", unit: "ft^3/s")]])
        let a = try await v1(q, s)
        XCTAssertEqual(a.series.map(\.siteName), ["USGS 1"])
        XCTAssertFalse(a.complete)
        XCTAssertEqual(s.count("time-series-metadata"), 0, "a single discharge sensor needs no details")
    }

    func testAnswersThatCannotBeTrustedAreRefused() async throws {
        let names = try locations([("1", "L", "LK")]), d = try details([("a", nil, nil, nil), ("b", nil, nil, nil)])
        func server(_ bodies: [Data]) -> Server { Server(["continuous": bodies, "monitoring-locations": [names], "time-series-metadata": [d]]) }
        await refused(sensor, server([try readings([("a", "2", t0, "4")])]), "another gauge")
        await refused(sensor, server([try readings([("a", "1", t0, "40")], unit: "degF")]), "another unit")
        await refused(sensor, server([try readings([("a", "1", t0, "4")], param: "00060", unit: "ft^3/s")]), "another parameter")
        await refused(sensor, server([Data("<html>".utf8)]), "not JSON")
        await refused(sensor, server([try readings([("a", "1", "yesterday", "4")])]), "no readable time is not 'no readings'")
        await refused(sensor, server([try readings([("a", "1", t0, "4")], next: "")]), "a next page without a link")
        let undescribed = try json([["type": "Feature", "id": "a", "properties": ["primary": "Primary"]]])
        await refused(sensor, Server(["continuous": [try readings([("a", "1", t0, "4")])], "monitoring-locations": [names],
                                      "time-series-metadata": [undescribed]]), "details without the depth field")
        let elsewhere = server([try readings([("a", "1", t0, "4")], next: "https://example.test/next")])
        await refused(sensor, elsewhere, "a page on another host")
        XCTAssertEqual(elsewhere.urls.count, 1, "the key must not be sent there")
        let again = "https://api.waterdata.usgs.gov/ogcapi/v1/collections/continuous/items?offset=1"
        let endless = server([try readings([("a", "1", t0, "4")], next: again)])
        await refused(sensor, endless, "cut short")
        XCTAssertEqual(endless.count("continuous"), USGSWaterData.maxPages)
    }

    func testPagesAreJoined() async throws {
        let more = "https://api.waterdata.usgs.gov/ogcapi/v1/collections/continuous/items?offset=1"
        let s = Server(["continuous": [try readings([("a", "1", t0, "4")], next: more), try readings([("a", "1", t1, "5")])],
                        "monitoring-locations": [try locations([("1", "L", "LK")])], "time-series-metadata": [try details([("a", nil, nil, nil)])]])
        let a = try await v1(sensor, s)
        XCTAssertEqual(a.series.first?.points.map(\.value), [4, 5])
    }

    func testTheCallersDeadlineIsKept() async throws {
        let s = Server(["continuous": [try readings([])]])
        await FetchDeadline.$current.withValue(Date().addingTimeInterval(0.6)) { await refused(sensor, s, "no time left") }
        XCTAssertEqual(s.urls, [])
        _ = try await FetchDeadline.$current.withValue(Date().addingTimeInterval(2)) { try await v1(sensor, s) }
        XCTAssertLessThanOrEqual(try XCTUnwrap(s.timeouts.first), 1.5)
    }

    // MARK: v1 mode

    func testV1ModeFallsBackToLegacyOnlyWhenV1Fails() async throws {
        let old = series("1", [(5, t0)]), lines = Lines()
        let quiet = try await USGSSiteSeries.read(sensor, mode: .v1, legacy: { _ in XCTFail("asked legacy"); return [old] },
                                                  v1: Server(["continuous": [try readings([])]]).fetch, cache: .init(), log: { lines.add($0) })
        XCTAssertEqual(quiet.series, [])
        XCTAssertEqual(quiet.api, "v1")
        XCTAssertEqual(lines.lines, [])
        let down = try await USGSSiteSeries.read(sensor, mode: .v1, legacy: { afterV1 in XCTAssertTrue(afterV1); return [old] }, v1: Server([:]).fetch, cache: .init(), log: { lines.add($0) })
        XCTAssertEqual(down.series, [old])
        XCTAssertEqual(down.api, "legacy-after-v1")
        XCTAssertEqual(lines.lines.count, 1)
        XCTAssertTrue(lines.lines[0].hasPrefix("[usgs-site] param=00010 sites=1 type=- v1=rejected reason="), lines.lines[0])
    }

    /// Clarity's gauge has 3 s. After a stalled v1 read the legacy hop must not start, so the read fails in time for the last
    /// good reading. Without a v1 read before it, the legacy hop keeps its flat limit.
    func testTheLegacyHopAfterV1KeepsTheCallersDeadline() {
        FetchDeadline.$current.withValue(Date().addingTimeInterval(0.6)) {
            XCTAssertNil(WaterLevelService.legacyTimeout(parameterCodes: "00060", keepDeadline: true))
            XCTAssertEqual(WaterLevelService.legacyTimeout(parameterCodes: "00060", keepDeadline: false), 2.5)
            XCTAssertNil(WaterLevelService.legacyTimeout(parameterCodes: "00010", keepDeadline: false))
        }
        XCTAssertEqual(WaterLevelService.legacyTimeout(parameterCodes: "00060", keepDeadline: true), 2.5)
        XCTAssertEqual(WaterLevelService.legacyTimeout(parameterCodes: "00010", keepDeadline: false), 7)
    }

    func testACancelledReadDoesNotAskLegacy() async throws {
        let q = sensor
        let task = Task { () -> Bool in
            while !Task.isCancelled { await Task.yield() }
            do {
                _ = try await USGSSiteSeries.read(q, mode: .v1, legacy: { _ in XCTFail("asked legacy"); return [] },
                                                  v1: { _, _ in throw Down() }, cache: .init(), log: { _ in })
                return false
            } catch { return error is CancellationError }
        }
        task.cancel()
        let cancelled = await task.value
        XCTAssertTrue(cancelled)
    }

    // MARK: Shadow

    private func shadow(_ s: Server, legacy: @escaping () async throws -> [USGSSeries]) async throws -> (Result<[USGSSeries], Error>, String) {
        let lines = Lines(), done = expectation(description: "logged")
        let r: Result<[USGSSeries], Error>
        do {
            r = .success(try await USGSSiteSeries.read(sensor, mode: .shadow, legacy: { _ in try await legacy() }, v1: s.fetch, cache: .init(),
                                                       log: { lines.add($0); done.fulfill() }).series)
        } catch { r = .failure(error) }
        await fulfillment(of: [done], timeout: 10)
        return (r, lines.lines.joined(separator: "\n"))
    }

    func testShadowServesLegacyAndLogsTheComparison() async throws {
        let old = series("1", [(6.1, t0), (6.5, t1)])
        func server(_ v: String) throws -> Server {
            Server(["continuous": [try readings([("a", "1", t0, "6.1"), ("a", "1", t1, v)])],
                    "monitoring-locations": [try locations([("1", "L", "LK")])], "time-series-metadata": [try details([("a", nil, nil, nil)])]])
        }
        let same = try await shadow(try server("6.5")) { [old] }
        XCTAssertEqual(try same.0.get(), [old])
        XCTAssertEqual(same.1, "[usgs-site-shadow] site=1 param=00010 type=- verdict=agree reason=- legacyN=2 v1N=2 missingInV1=0 maxAbsDelta=0.000 tsDeltaS=0")
        let other = try await shadow(try server("9.9")) { [old] }
        XCTAssertEqual(try other.0.get(), [old], "v1 is never served")
        XCTAssertTrue(other.1.contains("verdict=disagree reason=latest-value"), other.1)
        let v1Down = try await shadow(Server([:])) { [old] }
        XCTAssertEqual(try v1Down.0.get(), [old])
        XCTAssertTrue(v1Down.1.contains("verdict=disagree reason=v1-failed"), v1Down.1)
        XCTAssertTrue(v1Down.1.contains(" v1Error="), v1Down.1)
        let legacyDown = try await shadow(try server("6.5")) { throw Down() }
        XCTAssertThrowsError(try legacyDown.0.get())
        XCTAssertTrue(legacyDown.1.contains("verdict=legacy-unavailable"), legacyDown.1)
    }

    func testTheAgreementRule() {
        func verdict(_ l: [(Double, String)], _ o: [(Double, String)], param: String = "00010", unit: String = "deg C") -> String {
            let line = USGSSiteSeries.shadowLines(sensor, legacy: [series("1", l, param: param, unit: unit)],
                                                  v1: [series("1", o, param: param, unit: unit)]).joined()
            return line.components(separatedBy: " ").first { $0.hasPrefix("reason=") } ?? line
        }
        let late = "2026-12-18T12:00:00+00:00", later = "2026-12-18T12:30:00+00:00"
        XCTAssertEqual(verdict([(6, t0)], [(6.05, t0)]), "reason=-")
        XCTAssertEqual(verdict([(6, t0)], [(6.06, t0)]), "reason=latest-value")
        XCTAssertEqual(verdict([(1000, t0)], [(1005, t0)], param: "00060", unit: "ft3/s"), "reason=-")
        XCTAssertEqual(verdict([(1000, t0)], [(1006, t0)], param: "00060", unit: "ft3/s"), "reason=latest-value")
        XCTAssertEqual(verdict([(10, t0)], [(11, t0)], param: "00060", unit: "ft3/s"), "reason=-")
        XCTAssertEqual(verdict([(6, t0)], [(6, t0), (7, late)]), "reason=-")
        XCTAssertEqual(verdict([(6, t0)], [(6, t0), (7, later)]), "reason=v1-newer-than-2h")
        XCTAssertEqual(verdict([(6, t0), (6, t1)], [(6, t0)]), "reason=v1-older")
        XCTAssertEqual(verdict([(6, t0)], [(6, t1)]), "reason=latest-time-missing")
        XCTAssertEqual(verdict([(5, t0), (6, t1)], [(5.5, t0), (6, t1)]), "reason=common-values")
        XCTAssertTrue(USGSSiteSeries.shadowLines(sensor, legacy: [series("1", [(6, t0)])], v1: []).joined().contains("reason=v1-empty"))
        XCTAssertTrue(USGSSiteSeries.shadowLines(sensor, legacy: [], v1: [series("1", [(6, t0)])]).joined().contains("reason=legacy-empty"))
        XCTAssertTrue(USGSSiteSeries.shadowLines(sensor, legacy: [], v1: []).joined().contains("verdict=agree reason=both-empty"))
    }

    // MARK: Recorded answers

    /// Clarity's arm gauge read (00060 by site): both services' recorded answers, cut down to one gauge as a named request
    /// returns them, agree under the plan's rule.
    func testRecordedDischargeAgreesGaugeByGauge() async throws {
        let dir = URL(fileURLWithPath: #filePath).deletingLastPathComponent().appendingPathComponent("Fixtures/USGS")
        let legacy = try WaterLevelService.decodeLegacy(Data(contentsOf: dir.appendingPathComponent("northalabama-discharge-legacy.json")))
        let whole = try XCTUnwrap(try JSONSerialization.jsonObject(
            with: Data(contentsOf: dir.appendingPathComponent("northalabama-discharge-continuous.json"))) as? [String: Any])
        let features = try XCTUnwrap(whole["features"] as? [[String: Any]])
        let names = try Data(contentsOf: dir.appendingPathComponent("northalabama-discharge-locations.json"))
        XCTAssertGreaterThan(legacy.count, 5)
        for old in legacy {
            let mine = features.filter { ($0["properties"] as? [String: Any])?["monitoring_location_id"] as? String == "USGS-" + old.siteCode }
            let q = USGSSiteSeries.Query(sites: [old.siteCode], parameterCodes: "00060", lookback: "PT12H")
            let a = try await v1(q, Server(["continuous": [try json(mine)], "monitoring-locations": [names]]))
            let new = try XCTUnwrap(a.series.first, old.siteCode)
            let line = USGSSiteSeries.shadowLines(q, legacy: [old], v1: a.series).joined()
            XCTAssertTrue(line.contains("verdict=agree"), line)
            XCTAssertEqual(new.unit, old.unit)
            XCTAssertEqual(new.parameterName, old.parameterName)
            XCTAssertEqual(new.siteName, old.siteName)
        }
    }
}
