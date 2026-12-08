//
//  LakeBrainECCCTests.swift
//  Lake Brain: the ECCC / Water Survey of Canada Datamart hydrometric reader (LakeLevelFeedsECCC.swift). No network.
//
//  Fixtures (tests/fixtures/eccc/):
//    • ON_05PD029_hourly_hydrometric.csv, ON_05PD029_daily_hydrometric.csv: rows read from the live Datamart on 2026-11-29
//      (Lake of the Woods at Cyclone Island, 05PD029; latest 322.775 m at 2026-11-29T20:25-05:00), trimmed (the hourly file to
//      36 of 534 rows; the daily file to the 12:00 row of each of its 30 days). They are transcribed through the session's web
//      fetch tool, not byte-for-byte captures (the shell could not reach the host); the leading byte-order mark is assumed
//      from the rendering of the header.
//    • traps_hourly.csv: made for the tests (CRLF line ends, an empty level, a missing and an unknown QA/QC code, another
//      station's row, a bad date).
//

import XCTest
@testable import SectorEngine
@testable import LakeBrain

final class LakeBrainECCCTests: XCTestCase {

    let chicago = TimeZone(identifier: "America/Chicago")!
    func iso(_ s: String) -> Date { ISO8601DateFormatter().date(from: s)! }
    /// About when the fixtures were read.
    var now: Date { iso("2026-11-30T02:40:00Z") }

    static func fixture(_ name: String) throws -> Data {
        try Data(contentsOf: URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("fixtures/eccc/\(name)"))
    }

    final class Seen: @unchecked Sendable {
        private let lock = NSLock()
        private var xs: [String] = []
        func add(_ u: String) { lock.lock(); xs.append(u); lock.unlock() }
        var urls: [String] { lock.lock(); defer { lock.unlock() }; return xs }
    }

    func client(_ seen: Seen, _ answer: @escaping @Sendable (String) -> LakeFeedHTTP.Response?) -> LakeECCCHydrometricClient {
        LakeECCCHydrometricClient(fetch: { url in seen.add(url); return answer(url) }, gate: HADSGate(), gapSeconds: 0)
    }

    static func ok(_ d: Data) -> LakeFeedHTTP.Response { LakeFeedHTTP.Response(status: 200, body: d) }

    // MARK: ids and URLs

    func testStationIsProvinceAndWSCNumber() {
        XCTAssertEqual(LakeECCCHydrometricClient.station("ON:05PD029")?.prov, "ON")
        XCTAssertEqual(LakeECCCHydrometricClient.station("on:05pd029")?.id, "05PD029", "case is normalised")
        XCTAssertNil(LakeECCCHydrometricClient.station("05PD029"), "the province picks the folder: required")
        XCTAssertNil(LakeECCCHydrometricClient.station("MN:05PD029"), "not a Canadian province or territory")
        XCTAssertNil(LakeECCCHydrometricClient.station("ON:5PD029"))
        XCTAssertNil(LakeECCCHydrometricClient.station("ON:05PD02X"))
        XCTAssertEqual(LakeECCCHydrometricClient.url(prov: "ON", id: "05PD029", .hourly),
                       "https://dd.weather.gc.ca/today/hydrometric/csv/ON/hourly/ON_05PD029_hourly_hydrometric.csv")
        XCTAssertEqual(LakeECCCHydrometricClient.url(prov: "ON", id: "05PD029", .daily),
                       "https://dd.weather.gc.ca/today/hydrometric/csv/ON/daily/ON_05PD029_daily_hydrometric.csv")
        XCTAssertEqual(LakeECCCHydrometricClient.sourceId("on:05PD029"), "eccc:ON:05PD029:level")
    }

    // MARK: parser

    func testRecordedHourlyFileParsesToFeetWithOffsetStamps() throws {
        guard case .rows(let rows) = LakeECCCHydrometricClient.parse(try Self.fixture("ON_05PD029_hourly_hydrometric.csv"), station: "05PD029") else {
            return XCTFail("expected rows")
        }
        XCTAssertEqual(rows.count, 36)
        XCTAssertEqual(rows.first?.at, iso("2026-11-28T05:00:00Z"), "-05:00 offset applied")
        XCTAssertEqual(rows.last?.at, iso("2026-11-30T01:25:00Z"))
        XCTAssertEqual(rows.last?.metres, 322.775)
        let obs = LakeECCCHydrometricClient.observations(rows)
        XCTAssertEqual(obs.last!.ft, 1058.973, accuracy: 0.001, "metres converted to feet")
        XCTAssertEqual(obs.count, 36)
    }

    func testTrapsEmptyLevelUnknownQualityOtherStationAndBadDateAreDropped() throws {
        guard case .rows(let rows) = LakeECCCHydrometricClient.parse(try Self.fixture("traps_hourly.csv"), station: "05PD029") else {
            return XCTFail("expected rows")
        }
        XCTAssertEqual(rows.map(\.metres), [322.770, 322.776, 322.775], "empty level, no QA/QC, QA/QC 9, 05PE014 and a bad date dropped")
        XCTAssertEqual(rows.map(\.qaqc), [1, 2, 1], "reviewed (2) is kept")
    }

    func testHeaderThatIsNotMetresFailsTheWholeAnswer() {
        let csv = "ID,Date,Water Level / Niveau d'eau (ft),Grade,Symbol / Symbole,QA/QC,Discharge / Débit (cms),Grade,Symbol / Symbole,QA/QC\n"
            + "05PD029,2026-11-29T20:25:00-05:00,1058.97,,,1,,,,\n"
        guard case .failed(let e) = LakeECCCHydrometricClient.parse(Data(csv.utf8), station: "05PD029") else { return XCTFail("expected failure") }
        XCTAssertTrue(e.contains("not water level in metres"), e)
    }

    func testNonCSVAndWrongStationFail() {
        guard case .failed = LakeECCCHydrometricClient.parse(Data("<html><body>Not Found</body></html>".utf8), station: "05PD029") else {
            return XCTFail("HTML is not a hydrometric CSV")
        }
        let other = "ID,Date,Water Level / Niveau d'eau (m),Grade,Symbol / Symbole,QA/QC,Discharge / Débit (cms),Grade,Symbol / Symbole,QA/QC\n"
            + "05PE014,2026-11-29T20:25:00-05:00,322.697,,,1,,,,\n"
        guard case .failed(let e) = LakeECCCHydrometricClient.parse(Data(other.utf8), station: "05PD029") else { return XCTFail("expected failure") }
        XCTAssertTrue(e.contains("no row for this station"), e)
    }

    // MARK: live

    func testRecentReadsTheHourlyFileAndKeepsTheWindow() async throws {
        let seen = Seen()
        let body = try Self.fixture("ON_05PD029_hourly_hydrometric.csv")
        let r = await client(seen) { _ in Self.ok(body) }.recent(station: "ON:05PD029", series: nil, hours: 3, now: now)
        XCTAssertNil(r.error)
        XCTAssertEqual(seen.urls, ["https://dd.weather.gc.ca/today/hydrometric/csv/ON/hourly/ON_05PD029_hourly_hydrometric.csv"])
        XCTAssertEqual(r.observations.first?.at, iso("2026-11-29T23:40:00Z"), "only the last 3 h")
        XCTAssertEqual(r.observations.count, 22)
    }

    func testRecentBeyondTwoDaysReadsTheDailyFile() async throws {
        let seen = Seen()
        let body = try Self.fixture("ON_05PD029_daily_hydrometric.csv")
        let r = await client(seen) { _ in Self.ok(body) }.recent(station: "ON:05PD029", series: "level", hours: 24 * 7, now: now)
        XCTAssertNil(r.error)
        XCTAssertTrue(seen.urls.first?.contains("/daily/") ?? false)
        XCTAssertEqual(r.observations.count, 7, "the 12:00 rows of 11-23 .. 11-29")
    }

    func testWindowsUpTo24HoursReadTheHourlyFileAndLongerOnesTheDailyFile() async throws {
        // review 2026-11-30: the transcribed hourly file held about 1 complete day + today, so 25-48 h windows no longer read it
        let seen = Seen(), seen2 = Seen()
        let hourly = try Self.fixture("ON_05PD029_hourly_hydrometric.csv")
        let daily = try Self.fixture("ON_05PD029_daily_hydrometric.csv")
        _ = await client(seen) { _ in Self.ok(hourly) }.recent(station: "ON:05PD029", series: nil, hours: 24, now: now)
        _ = await client(seen2) { _ in Self.ok(daily) }.recent(station: "ON:05PD029", series: nil, hours: 25, now: now)
        XCTAssertTrue(seen.urls.first?.contains("/hourly/") ?? false, "\(seen.urls)")
        XCTAssertTrue(seen2.urls.first?.contains("/daily/") ?? false, "\(seen2.urls)")
    }

    func testRecentRefusesDischargeAndMalformedStationsWithoutARequest() async {
        let seen = Seen()
        let c = client(seen) { _ in Self.ok(Data()) }
        let a = await c.recent(station: "ON:05PD029", series: "discharge", hours: 3, now: now)
        let b = await c.recent(station: "05PD029", series: nil, hours: 3, now: now)
        XCTAssertNotNil(a.error); XCTAssertNotNil(b.error)
        XCTAssertTrue(seen.urls.isEmpty)
    }

    func testRecentReportsHTTPErrorsAndStaleFiles() async throws {
        let seen = Seen()
        let notFound = await client(seen) { _ in LakeFeedHTTP.Response(status: 404, body: Data()) }.recent(station: "ON:05PD029", series: nil, hours: 3, now: now)
        XCTAssertEqual(notFound.error, "ECCC 05PD029: HTTP 404")
        let down = await client(seen) { _ in nil }.recent(station: "ON:05PD029", series: nil, hours: 3, now: now)
        XCTAssertEqual(down.error, "ECCC 05PD029 unreachable")
        let body = try Self.fixture("ON_05PD029_hourly_hydrometric.csv")
        let stale = await client(seen) { _ in Self.ok(body) }.recent(station: "ON:05PD029", series: nil, hours: 3, now: iso("2026-12-03T00:00:00Z"))
        XCTAssertNotNil(stale.error, "a file whose rows are all older than the window is no reading")
    }

    // MARK: history

    func testDailyIsTheMedianOfEachLakeLocalDayWithOffset() async throws {
        let seen = Seen()
        let body = try Self.fixture("ON_05PD029_daily_hydrometric.csv")
        let c = client(seen) { _ in Self.ok(body) }
        let got = await c.daily(station: "ON:05PD029", offsetFt: 0, since: nil, now: now, timeZone: chicago)
        let d = try XCTUnwrap(got)
        XCTAssertEqual(d.count, 30)
        XCTAssertEqual(d.first?.date, "2026-10-31")
        XCTAssertEqual(d.last?.date, "2026-11-29")
        XCTAssertEqual(d.last!.ft, 322.777 * LakeFeedHTTP.feetPerMetre, accuracy: 1e-9)
        XCTAssertEqual(d.last?.sourceId, "eccc:ON:05PD029:level")
        let got2 = await c.daily(station: "ON:05PD029", offsetFt: 0.5, since: "2026-11-28", now: now, timeZone: chicago)
        let shifted = try XCTUnwrap(got2)
        XCTAssertEqual(shifted.map(\.date), ["2026-11-28", "2026-11-29"])
        XCTAssertEqual(shifted.last!.ft, 322.777 * LakeFeedHTTP.feetPerMetre + 0.5, accuracy: 1e-9)
        XCTAssertTrue(seen.urls.allSatisfy { $0.hasSuffix("/ON/daily/ON_05PD029_daily_hydrometric.csv") })
    }

    func testDailyFailsOnAFailedRequest() async {
        let c = client(Seen()) { _ in LakeFeedHTTP.Response(status: 500, body: Data()) }
        let d = await c.daily(station: "ON:05PD029", offsetFt: 0, since: nil, now: now, timeZone: chicago)
        XCTAssertNil(d)
    }

    // MARK: inert

    /// ECCC is not a provider yet: no enum case and no binding. Adding the case is a packaged-file change (a Lake release).
    func testECCCIsNotAProviderAndNoLakeUsesIt() {
        XCTAssertNil(LevelSeriesRef.Provider(rawValue: "eccc"))
        for b in LakeSourceBindings.all {
            XCTAssertFalse(b.live.contains { LakeECCCHydrometricClient.station($0.station) != nil }, b.lakeId)
        }
    }
}
