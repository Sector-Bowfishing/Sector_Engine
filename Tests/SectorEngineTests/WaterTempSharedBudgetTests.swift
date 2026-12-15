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

    // MARK: the shared, cached snapshot fetch never inherits a caller's budget (#293 review LOW, Sector_Ops #51 2026-12-15)

    /// Records each hop's timeout; nil = the hop was not started.
    private actor Hops {
        var timeouts: [TimeInterval?] = []
        func add(_ t: TimeInterval?) { timeouts.append(t) }
    }

    /// A stand-in for the waterTemp input: up to two hops in a row, each running its whole (budget-cut) timeout, as the
    /// slow worst case does. It has a reading only if a hop was started; a budget too short to start any hop gives nil,
    /// which is what a poisoned shared snapshot would have carried for 5 minutes.
    private static func twoHopWaterTemp(cap: TimeInterval, hops: Hops) async -> String? {
        var ran = false
        for _ in 0..<2 {
            let t = FetchDeadline.hopTimeout(cap: cap)
            await hops.add(t)
            guard let t else { break }
            ran = true
            try? await Task.sleep(nanoseconds: UInt64(t * 1_000_000_000))
        }
        return ran ? "reading" : nil
    }

    func testAShortBudgetFirstCallerCannotPoisonTheSharedFetch() async {
        let hops = Hops()
        // the first caller runs under a 0.3 s deadline and is the one that starts the shared fetch
        let task: Task<String?, Never> = FetchDeadline.$current.withValue(Date().addingTimeInterval(0.3)) {
            ConditionsSnapshotProvider.sharedFetch {
                await withDeadline(2.0, "waterTemp-test") { await Self.twoHopWaterTemp(cap: 0.6, hops: hops) }
            }
        }
        // that caller gives up at its own deadline...
        let callerView = await withDeadline(0.3, "caller-test") { await task.value }
        XCTAssertNil(callerView)
        // ...but the shared result (the one that is cached) ran under the input's own 2 s budget: both hops ran
        let shared = await task.value
        XCTAssertEqual(shared, "reading")
        let t = await hops.timeouts
        XCTAssertEqual(t.count, 2)
        XCTAssertEqual(t[0] ?? -1, 0.6, accuracy: 1e-9)
        XCTAssertEqual(t[1] ?? -1, 0.6, accuracy: 0.15)          // 2.0 - 0.6 elapsed - 0.5 margin = 0.9, capped at 0.6
    }

    func testTheSharedFetchSeesNoInheritedDeadline() async {
        let seen: Date? = await FetchDeadline.$current.withValue(Date().addingTimeInterval(0.2)) {
            await ConditionsSnapshotProvider.sharedFetch { FetchDeadline.current }.value
        }
        XCTAssertNil(seen)
    }

    func testTheCombinedDeadlineHoldsInRealTime() async {
        // Two hops that each use their whole timeout, under a real 3.0 s withDeadline with a 1.5 s cap per hop. Without the
        // shared budget they would take 1.5 + 1.5 = 3.0 s and be cut off by the deadline (nil). With it, hop 1 gets 1.5 s and
        // hop 2 only what is left less the margin (about 1.0 s), so the input answers before its deadline. The bounds allow
        // CI timer overshoot (macOS runners oversleep by 0.1-0.3 s).
        let hops = Hops()
        let start = Date()
        let v = await withDeadline(3.0, "waterTemp-realtime-test") { await Self.twoHopWaterTemp(cap: 1.5, hops: hops) }
        let elapsed = Date().timeIntervalSince(start)
        XCTAssertEqual(v, "reading")
        XCTAssertLessThan(elapsed, 3.0)
        let t = await hops.timeouts
        XCTAssertEqual(t.count, 2)
        XCTAssertEqual(t[0] ?? -1, 1.5, accuracy: 1e-9)
        let h2 = try? XCTUnwrap(t[1])
        XCTAssertNotNil(h2)
        XCTAssertLessThanOrEqual(h2 ?? 99, 1.0 + 1e-9)                      // trimmed below the cap to what was left
        XCTAssertGreaterThanOrEqual(h2 ?? 0, FetchDeadline.minHop)
        XCTAssertLessThanOrEqual(1.5 + (h2 ?? 0), 3.0 - FetchDeadline.margin + 1e-9)
    }
}
