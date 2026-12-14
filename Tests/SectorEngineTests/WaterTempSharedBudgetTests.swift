import XCTest
@testable import SectorEngine

/// Sector_Ops #51, #281 review MEDIUM (2026-12-14): the water-temperature reads share one withDeadline budget.
final class WaterTempSharedBudgetTests: XCTestCase {
    let t0 = Date(timeIntervalSince1970: 1_800_000_000)
    var deadline: Date { t0.addingTimeInterval(9) }          // the snapshot's / Brain's 9 s waterTemp deadline

    func testWorstCaseTwoFullLegacyHopsNeverPassTheDeadline() {
        let cap = WaterLevelService.usgsWaterTempHopTimeout   // 7 s
        // hop 1 (lake sensor, sites=) starts at once and runs its whole cap
        let h1 = FetchDeadline.hopTimeout(cap: cap, deadline: deadline, now: t0)
        XCTAssertEqual(h1, 7)
        // hop 2 (LK box) starts when hop 1 timed out: only what is left, less the margin
        let h2 = FetchDeadline.hopTimeout(cap: cap, deadline: deadline, now: t0.addingTimeInterval(h1!))
        XCTAssertEqual(h2!, 1.5, accuracy: 1e-9)
        XCTAssertLessThanOrEqual(h1! + h2!, 9 - FetchDeadline.margin)
    }

    func testEveryStartTimeKeepsTheTotalInsideTheDeadline() {
        let cap = WaterLevelService.usgsWaterTempHopTimeout
        for startMs in stride(from: 0, through: 9_000, by: 50) {
            let start = t0.addingTimeInterval(Double(startMs) / 1000)
            if let h = FetchDeadline.hopTimeout(cap: cap, deadline: deadline, now: start) {
                XCTAssertLessThanOrEqual(start.addingTimeInterval(h), deadline.addingTimeInterval(-FetchDeadline.margin), "start \(startMs) ms")
                XCTAssertGreaterThanOrEqual(h, FetchDeadline.minHop)
            }
        }
    }

    func testTooLittleLeftStartsNoHop() {
        XCTAssertNil(FetchDeadline.hopTimeout(cap: 7, deadline: deadline, now: t0.addingTimeInterval(8.1)))
        XCTAssertNil(FetchDeadline.hopTimeout(cap: 7, deadline: deadline, now: t0.addingTimeInterval(10)))
        XCTAssertNotNil(FetchDeadline.hopTimeout(cap: 7, deadline: deadline, now: t0.addingTimeInterval(8.0)))
    }

    func testNoDeadlineKeepsTheCap() {
        XCTAssertEqual(FetchDeadline.hopTimeout(cap: 7, deadline: nil, now: t0), 7)
    }

    func testWithDeadlinePublishesItsDeadlineToTheWork() async {
        XCTAssertNil(FetchDeadline.current)
        let before = Date()
        let seen = await withDeadline(9, "test.waterTemp") { FetchDeadline.current }
        let d = try? XCTUnwrap(seen)
        XCTAssertNotNil(d)
        if let d { XCTAssertEqual(d.timeIntervalSince(before), 9, accuracy: 0.5) }
    }

    func testANestedDeadlineNeverExtendsTheOuterOne() async {
        let seen = await withDeadline(3, "outer") { () -> Date? in
            await withDeadline(9, "inner") { FetchDeadline.current }
        }
        if let d = seen { XCTAssertLessThanOrEqual(d.timeIntervalSinceNow, 3.1) } else { XCTFail("no deadline seen") }
    }
}
