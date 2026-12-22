//
//  ConditionsHistoryLengthTests.swift
//  SectorEngineTests
//
//  Longer chart histories in /conditions (Owner approval, Sector_Ops #51
//  comment 7937134807): ~92 past days of modeled water temp and ~56 days of
//  rain. Only the length of the two histories may change. These tests pin
//  that the scored water temp (`currentF`, `series`) is built from exactly
//  the same days as before, however long the response, and that the rain
//  chart merge never touches the recent window the 72 h numbers come from.
//

import Foundation
import XCTest
#if canImport(CoreLocation)
import CoreLocation
#endif
@testable import SectorEngine

final class ConditionsHistoryLengthTests: XCTestCase {

    // MARK: - Water temp

    /// An Open-Meteo-shaped daily response: `count` days ending on
    /// 2026-12-25 (today 12-22 plus three forecast days), smooth autumn
    /// cooling with some day-to-day noise, a few missing values.
    private func response(days count: Int) -> Data {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(identifier: "UTC")!
        let fmt = DateFormatter()
        fmt.locale = Locale(identifier: "en_US_POSIX")
        fmt.timeZone = cal.timeZone
        fmt.dateFormat = "yyyy-MM-dd"
        let last = cal.date(from: DateComponents(year: 2026, month: 12, day: 25))!
        let total = 96
        var time: [String] = [], air: [Double?] = [], solar: [Double?] = []
        var wind: [Double?] = [], rh: [Double?] = []
        for i in 0..<total {
            let date = cal.date(byAdding: .day, value: i - (total - 1), to: last)!
            time.append(fmt.string(from: date))
            let x = Double(i)
            air.append(i == 30 ? nil : 78 - 0.4 * x + 4 * sin(x * 1.7))
            solar.append(i == 60 ? nil : 20 - 0.12 * x + 2 * cos(x * 0.9))
            wind.append(8 + 3 * sin(x * 0.7))
            rh.append(65 + 10 * cos(x * 1.3))
        }
        let keep = (total - count)..<total
        let body: [String: Any] = [
            "timezone": "America/Chicago",
            "utc_offset_seconds": -21600,
            "daily": [
                "time": Array(time[keep]),
                "temperature_2m_mean": json(air[keep]),
                "shortwave_radiation_sum": json(solar[keep]),
                "wind_speed_10m_mean": json(wind[keep]),
                "relative_humidity_2m_mean": json(rh[keep]),
            ] as [String: Any],
        ]
        return try! JSONSerialization.data(withJSONObject: body)
    }

    private func json(_ values: ArraySlice<Double?>) -> [Any] {
        values.map { v -> Any in
            if let v { return v }
            return NSNull()
        }
    }

    private let now = ISO8601DateFormatter().date(from: "2026-12-22T18:00:00Z")!

    func testScoredWaterTempIsTheSameWithTheLongerHistory() throws {
        let scoredDays = WaterTemperatureService.pastDays + WaterTemperatureService.forecastDays
        let short = try XCTUnwrap(WaterTemperatureService.model(decoding: response(days: scoredDays), now: now))
        let long = try XCTUnwrap(WaterTemperatureService.model(
            decoding: response(days: WaterTemperatureService.historyPastDays + WaterTemperatureService.forecastDays),
            now: now))

        // Everything a score reads is identical, to the bit.
        XCTAssertEqual(long.currentF, short.currentF)
        XCTAssertEqual(long.series, short.series)
        XCTAssertEqual(long.currentLocalDate, short.currentLocalDate)
        XCTAssertEqual(long.timeZoneIdentifier, short.timeZoneIdentifier)
        XCTAssertEqual(short.currentLocalDate, "2026-12-22")

        // Only the chart history is longer.
        XCTAssertNil(short.historySeries)
        let history = try XCTUnwrap(long.historySeries)
        XCTAssertEqual(history.count, 95)                     // 96 days, one with no air temp
        XCTAssertEqual(history.first?.localDate, "2026-09-21")
        XCTAssertEqual(history.last?.localDate, short.series.last?.localDate)

        // The longer run is the same physics: by the end of the scored window
        // it agrees with the scored run to within the leftover spin-up error
        // (this made-up series cools fast, so it is a little above the
        // header's 0.05 °F).
        let recent = Dictionary(uniqueKeysWithValues: short.series.suffix(4).map { ($0.localDate!, $0.waterF) })
        var compared = 0
        for day in history where recent[day.localDate!] != nil {
            XCTAssertEqual(day.waterF, recent[day.localDate!]!, accuracy: 0.25, day.localDate!)
            compared += 1
        }
        XCTAssertEqual(compared, 4)
    }

    func testResponseCarriesTheLongerHistoryButTheSameCurrentValue() throws {
        let long = try XCTUnwrap(WaterTemperatureService.model(
            decoding: response(days: WaterTemperatureService.historyPastDays + WaterTemperatureService.forecastDays),
            now: now))
        let dto = SectorEngineAPI.waterTempModelDTO(long)
        XCTAssertEqual(dto.currentF, long.currentF)
        XCTAssertEqual(dto.series.count, long.historySeries?.count)
        XCTAssertEqual(dto.series.first?.localDate, "2026-09-21")
        XCTAssertEqual(dto.currentLocalDate, "2026-12-22")

        // Without a longer history the response is what it was.
        let scoredDays = WaterTemperatureService.pastDays + WaterTemperatureService.forecastDays
        let short = try XCTUnwrap(WaterTemperatureService.model(decoding: response(days: scoredDays), now: now))
        XCTAssertEqual(SectorEngineAPI.waterTempModelDTO(short).series.count, short.series.count)
    }

    func testTheHistoryRequestAsksForNinetyTwoPastDays() {
        let c = CLLocationCoordinate2D(latitude: 34.4, longitude: -86.2)
        let items = WaterTemperatureService.queryItems(near: c, pastDays: WaterTemperatureService.historyPastDays)
        XCTAssertEqual(items.first { $0.name == "past_days" }?.value, "92")
        XCTAssertEqual(items.first { $0.name == "forecast_days" }?.value, "4")
        XCTAssertEqual(WaterTemperatureService.pastDays, 45, "the scored window must not move")
    }

    // MARK: - Rain

    private func day(_ offset: Int) -> Date {
        Date(timeIntervalSince1970: 1_766_400_000 + Double(offset) * 86_400)
    }

    func testRainChartPutsOlderDaysFirstAndKeepsTheRecentWindow() {
        let older = (-55 ... -14).map { MrmsPrecip.DailyRain(date: day($0), inches: 0.1) }
        let recent = (-13 ... -1).map { MrmsPrecip.DailyRain(date: day($0), inches: 0.5) }
        let merged = MrmsPrecipService.chartSeries(older: older, recent: recent)
        XCTAssertEqual(merged.count, 55)
        XCTAssertEqual(merged.first?.date, day(-55))
        XCTAssertEqual(merged.suffix(recent.count).map(\.inches), recent.map(\.inches))
        XCTAssertEqual(MrmsPrecipService.chartDays, 56)
    }

    func testRainChartDropsOlderDaysThatOverlapTheRecentWindow() {
        let older = (-20 ... -10).map { MrmsPrecip.DailyRain(date: day($0), inches: 9) }
        let recent = (-13 ... -1).map { MrmsPrecip.DailyRain(date: day($0), inches: 0.5) }
        let merged = MrmsPrecipService.chartSeries(older: older, recent: recent)
        XCTAssertEqual(merged.map(\.date), (-20 ... -1).map(day))
        XCTAssertFalse(merged.suffix(13).contains { $0.inches == 9 }, "the recent request wins")
    }

    func testRainChartWithoutOlderDaysIsTheRecentWindow() {
        let recent = (-13 ... -1).map { MrmsPrecip.DailyRain(date: day($0), inches: 0.5) }
        let merged = MrmsPrecipService.chartSeries(older: [], recent: recent)
        XCTAssertEqual(merged.map(\.date), recent.map(\.date))
    }
}
