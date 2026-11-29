//
//  NightSunAnchorTests.swift
//
//  The 7-night outlook's sun times must be those of each night's LOCAL date, whatever the process time zone is.
//  Follow-up to TonightSunAnchorTests (#262). No CoreLocation, so this runs on Linux CI as well as on device.
//

import XCTest
@testable import SectorEngine

final class NightSunAnchorTests: XCTestCase {
    private func utc(_ s: String) -> Date { ISO8601DateFormatter().date(from: s)! }

    /// At 34 N, 86 W the evening of Nov 28 has its sunset about 22:50Z on Nov 28, not Nov 29's.
    func testNightSunIsTheLocalDatesEvening() throws {
        let sun = try XCTUnwrap(ConditionsForecastService.nightSun(localDay: "2026-11-28", lat: 34.0, lon: -86.0))
        let sunset = try XCTUnwrap(sun.sunset)
        XCTAssertEqual(sunset.timeIntervalSince(utc("2026-11-28T22:50:00Z")), 0, accuracy: 20 * 60,
                       "sunset must be the local date's, not the next day's")
        XCTAssertGreaterThan(try XCTUnwrap(sun.astronomicalDusk), sunset)
    }

    /// The old anchor, 21:00 local as a true instant (a host on US local time), is already Nov 29 in UTC and lands a day late.
    /// The new anchor does not depend on that instant.
    func testOldEveningAnchorWasADayLateOnALocalTimeHost() throws {
        let evening2100CST = utc("2026-11-29T03:00:00Z")
        let old = try XCTUnwrap(Astronomy.sunEvents(on: evening2100CST, lat: 34.0, lon: -86.0).sunset)
        let new = try XCTUnwrap(ConditionsForecastService.nightSun(localDay: "2026-11-28", lat: 34.0, lon: -86.0)?.sunset)
        XCTAssertEqual(old.timeIntervalSince(new), 24 * 3600, accuracy: 10 * 60)
    }

    /// On a UTC host (Cloud Run), `evening` is the local wall clock read as UTC, so the old anchor was already the right day.
    /// The new one must agree with it exactly there: production output is unchanged.
    func testMatchesTheOldAnchorOnAUTCHost() {
        let eveningAsNaiveUTC = utc("2026-11-28T21:00:00Z")
        let old = Astronomy.sunEvents(on: eveningAsNaiveUTC, lat: 34.0, lon: -86.0)
        let new = ConditionsForecastService.nightSun(localDay: "2026-11-28", lat: 34.0, lon: -86.0)
        XCTAssertEqual(old.sunset, new?.sunset)
        XCTAssertEqual(old.sunrise, new?.sunrise)
        XCTAssertEqual(old.astronomicalDusk, new?.astronomicalDusk)
    }

    func testMalformedDateIsNil() {
        XCTAssertNil(ConditionsForecastService.nightSun(localDay: "not-a-date", lat: 34.0, lon: -86.0))
    }
}
