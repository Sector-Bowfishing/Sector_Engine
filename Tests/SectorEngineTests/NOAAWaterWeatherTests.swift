import XCTest
@testable import SectorEngine

/// The NOAA weather file for the water-temperature model: off by default, refused when old or foreign, and the same physics as Open-Meteo.
final class NOAAWaterWeatherTests: XCTestCase {
    private let iso = ISO8601DateFormatter()
    private var now: Date { iso.date(from: "2026-07-15T03:00:00Z")! }           // still 14 July at the lake

    private func file(generatedAt: String = "2026-07-15T01:00:00Z", issue: String = "2026-07-14T12:00:00Z",
                      n: Int = 50, schema: String = NOAAWaterWeather.schema, sourceId: String = NOAAWaterWeather.sourceId) -> Data {
        let start = iso.date(from: "2026-05-30T00:00:00Z")!                         // 45 days back from 14 July; n = 50 is 4 days ahead
        let days = (0..<n).map { String(iso.string(from: start.addingTimeInterval(Double($0) * 86400)).prefix(10)) }
        let daily: [String: Any] = ["time": days, "temperature_2m_mean": (0..<n).map { 70 + Double($0) / 10 },
                                    "shortwave_radiation_sum": Array(repeating: 24.0, count: n),
                                    "wind_speed_10m_mean": Array(repeating: 9.0, count: n),
                                    "relative_humidity_2m_mean": Array(repeating: 65.0, count: n)]
        return try! JSONSerialization.data(withJSONObject: [
            "schema": schema, "sourceId": sourceId, "generatedAt": generatedAt, "issue": issue,
            "lakes": ["34.4000,-86.3000": ["timezone": "America/Chicago", "daily": daily]]])
    }

    func testSwitchedOffByDefault() {
        XCTAssertNil(ProcessInfo.processInfo.environment[NOAAWaterWeather.environmentKey])
        XCTAssertNil(NOAAWaterWeather.configured)
        XCTAssertNil(WaterTempModel(currentF: 70, series: []).weatherSourceId)
    }

    func testLakeIsFoundByTheCoordinateSentToOpenMeteoAndModelled() throws {
        let f = try XCTUnwrap(NOAAWaterWeather(data: file()))
        XCTAssertNil(f.daily(latitude: "34.4001", longitude: "-86.3000", now: now), "a lake not in the file keeps Open-Meteo")
        let d = try XCTUnwrap(f.daily(latitude: "34.4000", longitude: "-86.3000", now: now))
        let m = try XCTUnwrap(WaterTemperatureService.model(from: d, now: now))
        XCTAssertEqual(m.series.count, 49)
        XCTAssertEqual(m.currentLocalDate, "2026-07-14")
        XCTAssertEqual(m.timeZoneIdentifier, "America/Chicago")
        // the shared physics, computed here by hand
        var tw: Double = 70.3                                                       // mean of the first 7 days: 70.0 ... 70.6
        let gain: Double = 5 + 0.11 * 24 - 9 * 0.35
        for i in 0...45 {
            let air: Double = 70 + Double(i) / 10
            tw += 0.09 * (air + gain - tw)
        }
        XCTAssertEqual(m.currentF, tw, accuracy: 1e-9)
    }

    func testLocalMidnightKeepsThreeDaysAheadOrGoesBackToOpenMeteo() throws {
        let after = iso.date(from: "2026-07-15T06:00:00Z")!                        // 01:00 on 15 July at the lake
        let ask = { (n: Int, t: Date) in NOAAWaterWeather(data: self.file(n: n))?.daily(latitude: "34.4000", longitude: "-86.3000", now: t) }
        for (t, first, last) in [(now, "2026-05-30", "2026-07-17"), (after, "2026-05-31", "2026-07-18")] {
            let d = try XCTUnwrap(ask(50, t)).daily
            XCTAssertEqual([d.time.count, d.temperature_2m_mean?.count, d.shortwave_radiation_sum?.count], [49, 49, 49])
            XCTAssertEqual([d.time.first, d.time.last], [first, last])
        }
        XCTAssertNotNil(ask(49, now))
        XCTAssertNil(ask(49, after), "no spare day: three days ahead are no longer covered")
    }

    func testOldOrForeignFilesAreNotUsed() throws {
        let ask = { (d: Data) in NOAAWaterWeather(data: d)?.daily(latitude: "34.4000", longitude: "-86.3000", now: self.now) }
        XCTAssertNotNil(ask(file()))
        XCTAssertNil(ask(file(generatedAt: "2026-07-14T02:59:00Z")), "file older than a day")
        XCTAssertNil(ask(file(issue: "2026-07-13T12:00:00Z")), "forecast issue older than 36 h")
        XCTAssertNil(ask(file(generatedAt: "2026-07-15T09:00:00Z")), "file from the future")
        XCTAssertNil(NOAAWaterWeather(data: file(schema: "other")))
        XCTAssertNil(NOAAWaterWeather(data: file(sourceId: "other")))
        XCTAssertNil(NOAAWaterWeather(data: Data("{}".utf8)))
    }
}
