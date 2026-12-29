//
//  LakeCWMSBreakerTests.swift
//  What a CWMS outage costs a run (`CWMSBreaker`, LakeLevelFeedsCWMS.swift). The fleet tests take every reviewed lake through the real
//  `evaluateLake`, three at a time like a run, with the real CWMS reader on a fake transport and a virtual clock: no network, no waiting.
//

import XCTest
@testable import LakeBrain
@testable import SectorEngine

/// The virtual time of one lake's evaluation. Lakes of a batch each have their own; the next batch starts when the slowest is done.
private final class LaneClock: @unchecked Sendable {
    @TaskLocal static var current: LaneClock?
    var t: TimeInterval
    init(_ t: TimeInterval) { self.t = t }
}

/// CWMS as a function of (location, attempt number of that URL, run time) → does this attempt get an answer?
private final class FakeCWMS: @unchecked Sendable {
    enum Answer { case ok, silent, notFound, slow(TimeInterval) }
    private let lock = NSLock()
    private var attempts: [String: Int] = [:]
    private var urlLog: [String] = [], callLog: [(url: String, timeout: TimeInterval, at: TimeInterval)] = [], timeoutLog: [TimeInterval] = [], waitLog: [TimeInterval] = [], lineLog: [String] = []
    private var okAt: [TimeInterval] = []
    let answer: @Sendable (_ location: String, _ url: String, _ attempt: Int, _ t: TimeInterval) -> Answer
    let level: [String: Double]
    let now: Date
    init(level: [String: Double], now: Date, answer: @escaping @Sendable (String, String, Int, TimeInterval) -> Answer) {
        self.level = level; self.now = now; self.answer = answer
    }
    var urls: [String] { lock.withLock { urlLog } }
    var timeouts: [TimeInterval] { lock.withLock { timeoutLog } }
    var calls: [(url: String, timeout: TimeInterval, at: TimeInterval)] { lock.withLock { callLog } }
    var waits: [TimeInterval] { lock.withLock { waitLog } }
    var lines: [String] { lock.withLock { lineLog } }
    var answeredAt: [TimeInterval] { lock.withLock { okAt } }

    /// "OFFICE Location" and the series or level id of a request.
    static func parse(_ url: String) -> (location: String, id: String) {
        let c = URLComponents(string: url)
        let q = Dictionary((c?.queryItems ?? []).map { ($0.name, $0.value ?? "") }, uniquingKeysWith: { a, _ in a })
        let id = q["name"] ?? (c?.path.components(separatedBy: "/levels/").last?.components(separatedBy: "/").first ?? "")
        return ("\(q["office"] ?? "") \(id.prefix { $0 != "." })", id)
    }

    var transport: CWMSTransport {
        CWMSTransport(
            fetch: { [self] url, _, timeout in
                let (location, id) = Self.parse(url)
                let clock = LaneClock.current!
                let n = lock.withLock { () -> Int in
                    attempts[url, default: 0] += 1; urlLog.append(url); timeoutLog.append(timeout); callLog.append((url, timeout, clock.t))
                    return attempts[url]!
                }
                var seconds = 0.5
                switch answer(location, url, n, clock.t) {
                case .slow(let s) where s >= timeout: clock.t += timeout; return .failure(.timeout)
                case .silent: clock.t += timeout; return .failure(.timeout)
                case .notFound: clock.t += 0.5; return .success(CWMSResponse(status: 404, body: Data(), retryAfter: nil))
                case .slow(let s): seconds = s; fallthrough
                case .ok:
                    clock.t += seconds
                    lock.withLock { okAt.append(clock.t) }
                    return .success(CWMSResponse(status: 200, body: cwmsPage(now: now, ft: level[id] ?? 600), retryAfter: nil))
                }
            },
            sleep: { [self] s in LaneClock.current!.t += s; lock.withLock { waitLog.append(s) } },
            jitter: { 1 },
            log: { [self] l in lock.withLock { lineLog.append(l) } },
            now: { LaneClock.current!.t })
    }
}

/// CWMS through the real reader; every other source answers at once from a fake.
private final class FleetFeeds: LakeLevelFeeds, @unchecked Sendable {
    let cwms: PublicLakeLevelFeeds
    let level: [String: Double]
    init(cwms: PublicLakeLevelFeeds, level: [String: Double]) { self.cwms = cwms; self.level = level }
    func recent(_ ref: LevelSeriesRef, hours: Int, now: Date) async -> FeedResult {
        if ref.provider == .cwms { return await cwms.recent(ref, hours: hours, now: now) }
        return await LedgerFeeds(history: [], liveFt: level[ref.sourceId] ?? 600).recent(ref, hours: hours, now: now)
    }
    func guide(_ source: LakeGuideSource, day: String, timeZone: TimeZone) async -> LakeGuideForDay? {
        switch source {
        case .tvaOperatingGuide: return nil
        case .cwms: return await cwms.guide(source, day: day, timeZone: timeZone)
        case .operatorLevels(var o):
            func keep(_ r: OperatorLevelRef?) -> OperatorLevelRef? { r.flatMap { $0.kind == .a2w ? nil : $0 } }
            o.guide = keep(o.guide); o.zoneTop = keep(o.zoneTop); o.zoneBottom = keep(o.zoneBottom); o.floodPoolBottom = keep(o.floodPoolBottom)
            return await cwms.guide(operator: o, day: day, timeZone: timeZone)
        }
    }
    func daily(_ source: LakeHistorySource, since: String?, now: Date, timeZone: TimeZone) async -> [DailyLevel]? {
        if case .cwmsDaily = source { return await cwms.daily(source, since: since, now: now, timeZone: timeZone) }
        return []
    }
    func archivedHourly(_ source: LakeHistorySource, days: Int, now: Date, timeZone: TimeZone) async -> [LevelObservation] { [] }
}

final class LakeCWMSBreakerTests: XCTestCase {
    static let now = ISO8601DateFormatter().date(from: "2026-12-29T09:56:00Z")!
    /// A usual run: about 8 minutes for the other sources over 98 batches.
    static let otherSourcesSeconds: TimeInterval = 4.9
    static let noLimits = CWMSBreaker.Limits(streakAttempts: .max, streakLocations: .max, failedSeconds: .infinity)

    static let lakes = LakeDirectory.all.filter { LakeSourceBindings.reviewedBinding(for: $0.id) != nil }
    /// A plausible level for every live series: the lake's full pool.
    static let level: [String: Double] = {
        var out: [String: Double] = [:]
        for l in lakes {
            let b = LakeSourceBindings.reviewedBinding(for: l.id)!
            for r in b.live { out[r.sourceId] = l.fullPoolFt ?? 600; if r.provider == .cwms, let s = r.series { out[s] = l.fullPoolFt ?? 600 } }
            for case .cwmsDaily(_, let s) in b.history { out[s] = l.fullPoolFt ?? 600 }
        }
        return out
    }()

    struct Fleet {
        var results: [String: LakeBrainLakeResult] = [:]
        var minutes = 0.0
        var stats = CWMSBreaker.Stats()
        var summary = ""
        fileprivate var cwms: FakeCWMS
        var archive: RecordingArchive
        var stored: [String: Data]
    }

    /// Stored daily history of every lake, ending three days ago, so every daily source is due: the most CWMS requests a run can need.
    static func history() -> [String: Data] {
        Dictionary(uniqueKeysWithValues: lakes.map { l in
            let tz = TimeZone(identifier: LakeSourceBindings.reviewedBinding(for: l.id)!.timeZone)!
            let rows = (3...60).reversed().map { DailyLevel(date: LakeLevelCalendar.dayString(now.addingTimeInterval(-Double($0) * 86_400), timeZone: tz), ft: l.fullPoolFt ?? 600, sourceId: "stored") }
            return (LakeDailyHistory.path(l.id), LakeDailyHistory.encode(rows))
        })
    }

    private func run(limits: CWMSBreaker.Limits = .init(), _ answer: @escaping @Sendable (String, String, Int, TimeInterval) -> FakeCWMS.Answer) async -> Fleet {
        let fake = FakeCWMS(level: Self.level, now: Self.now, answer: answer)
        let reader = PublicLakeLevelFeeds(cwmsTransport: fake.transport, cwmsLimits: limits, usgsMode: .legacy, usgsWaterData: .unreachable())
        let feeds = FleetFeeds(cwms: reader, level: Self.level)
        let stored = Self.history()
        var f = Fleet(cwms: fake, archive: RecordingArchive(seed: stored), stored: stored)
        let archive = f.archive
        var o = LakeBrainRunOptions(); o.force = true
        let options = o
        var t: TimeInterval = 0
        for i in stride(from: 0, to: Self.lakes.count, by: options.concurrency) {
            let start = t
            await withTaskGroup(of: (LakeBrainLakeResult, TimeInterval).self) { g in
                for lake in Self.lakes[i..<min(i + options.concurrency, Self.lakes.count)] {
                    g.addTask {
                        let clock = LaneClock(start + Self.otherSourcesSeconds)
                        let r = await LaneClock.$current.withValue(clock) {
                            await LakeBrainRunner.evaluateLake(lake, feeds: feeds, archive: archive, presence: nil, published: nil, previousProfile: nil, options: options, now: Self.now)
                        }
                        return (r, clock.t)
                    }
                }
                for await (r, end) in g { f.results[r.lakeId] = r; t = max(t, end) }
            }
        }
        f.minutes = t / 60
        f.stats = await reader.cwmsBreaker.stats
        f.summary = await reader.cwmsSummary()
        return f
    }

    /// Every lake's published state. The text that says why the primary source failed is the one thing a skipped request words differently.
    private func encoded(_ f: Fleet) throws -> [String: Data] {
        try f.results.compactMapValues { r in
            guard var state = r.state else { return nil }
            if state.sourceFallback?.primaryError != nil { state.sourceFallback?.primaryError = "failed" }
            return try BrainJSON.encode(state)
        }
    }

    private func assertNoStoredHistoryLost(_ f: Fleet, line: UInt = #line) {
        for (path, before) in f.stored {
            let after = Set(LakeDailyHistory.decode(f.archive.get(path) ?? Data()).map(\.date))
            XCTAssertTrue(after.isSuperset(of: LakeDailyHistory.decode(before).map(\.date)), path, line: line)
        }
    }

    static func onlyCWMS(_ id: String) -> Bool { LakeSourceBindings.reviewedBinding(for: id)!.live.allSatisfy { $0.provider == .cwms } }

    // MARK: healthy

    func testAHealthyRunIsUnchangedRequestForRequest() async throws {
        let with = await run { _, _, _, _ in .ok }
        let without = await run(limits: Self.noLimits) { _, _, _, _ in .ok }
        print("CWMS healthy: \(with.minutes) min; \(with.summary)")
        XCTAssertEqual(with.cwms.urls.sorted(), without.cwms.urls.sorted())
        XCTAssertEqual(Set(with.cwms.timeouts), [20, 30])                      // 30 s: the operator-level requests, as before
        XCTAssertEqual(with.cwms.waits, []); XCTAssertEqual(with.cwms.lines, [])
        XCTAssertEqual(try encoded(with), try encoded(without))
        XCTAssertEqual(with.stats.skipped, 0); XCTAssertEqual(with.stats.answered, with.stats.requests)
        XCTAssertLessThan(with.minutes, 11)
    }

    // MARK: all down

    func testWhenCWMSIsDownTheRunStillFinishesAndEveryLakeEndsAsBefore() async throws {
        let with = await run { _, _, _, _ in .silent }
        let without = await run(limits: Self.noLimits) { _, _, _, _ in .silent }
        print("CWMS down: \(with.minutes) min, before \(without.minutes) min; \(with.summary)")
        XCTAssertGreaterThan(without.minutes, 60, "the outage this limit is for")
        // Three lanes share one breaker, so which lane's failures trip it first varies from run to run: 16.3 min (28 failed attempts)
        // and 17.9 min (32) were both seen on CI for the same code. 20 min is still a tenth of the unlimited run and a third of the job's limit.
        XCTAssertLessThan(with.minutes, 20)
        XCTAssertEqual(with.stats.stops, 1); XCTAssertEqual(with.stats.recoveries, 0)
        // A request that was not sent ends like one that timed out three times: same states, flags, errors and files.
        XCTAssertEqual(try encoded(with), try encoded(without))
        XCTAssertEqual(with.results.mapValues(\.errors), without.results.mapValues(\.errors))
        for (path, _) in with.stored { XCTAssertEqual(with.archive.get(path), without.archive.get(path), path) }
        assertNoStoredHistoryLost(with)
        for (id, r) in with.results {
            if Self.onlyCWMS(id) {
                // Nothing to read: no level at all, marked stale. Never an old or empty value that looks current.
                XCTAssertEqual(r.state?.kind, .unavailable, id); XCTAssertNil(r.state?.currentElevationFt, id); XCTAssertEqual(r.state?.freshness.stale, true, id)
            } else {
                XCTAssertNotNil(r.state?.currentElevationFt, id); XCTAssertEqual(r.state?.freshness.stale, false, id)
            }
        }
        XCTAssertEqual(with.results.keys.filter(Self.onlyCWMS).count, 18)
        XCTAssertTrue(with.cwms.lines.contains { $0.contains("CWMS does not answer, only every 20th request is sent") })
    }

    // MARK: one dead series

    func testOneDeadLocationDoesNotStopCWMSForTheOthers() async {
        let dead = "SAS Hartwell"
        let healthy = await run { _, _, _, _ in .ok }
        let f = await run { l, _, _, _ in l == dead ? .silent : .ok }
        XCTAssertEqual(f.stats.stops, 0); XCTAssertEqual(f.stats.skipped, 0)
        let others = { (u: String) in FakeCWMS.parse(u).location != dead }
        // The same requests with the same timeouts: Hartwell's failures alone cost over 300 s, and the other lakes do not pay for it.
        let sent = { (f: Fleet) in f.cwms.calls.filter { others($0.url) }.map { "\($0.url) \($0.timeout)" }.sorted() }
        XCTAssertEqual(sent(f), sent(healthy))
        XCTAssertGreaterThan(f.stats.failedSeconds, CWMSBreaker.Limits().failedSeconds)
        for (id, r) in f.results where id != "Lake Hartwell|SC" { XCTAssertEqual(r.errors, healthy.results[id]?.errors, id) }
        XCTAssertEqual(f.results["Lake Hartwell|SC"]?.state?.provenance.sources?.first?.sourceId, "usgs:02187010:00062")
    }

    func testNoLakeUsesEnoughLocationsToStopCWMSAlone() {
        for l in Self.lakes {
            let b = LakeSourceBindings.reviewedBinding(for: l.id)!
            var at = Set(b.live.filter { $0.provider == .cwms }.map { PublicLakeLevelFeeds.cwmsLocation(office: $0.station, id: $0.series ?? "") })
            for case .cwmsDaily(let office, let s) in b.history { at.insert(PublicLakeLevelFeeds.cwmsLocation(office: office, id: s)) }
            if case .operatorLevels(let o)? = b.guide {
                for r in [o.guide, o.zoneTop, o.zoneBottom, o.floodPoolBottom].compactMap({ $0 }) where r.kind == .cwmsLevel || r.kind == .cwmsSeries {
                    at.insert(PublicLakeLevelFeeds.cwmsLocation(office: r.office ?? "", id: r.id ?? ""))
                }
            }
            XCTAssertLessThan(at.count, CWMSBreaker.Limits().streakLocations, "\(l.id): \(at)")
        }
    }

    func testNotFoundIsAnAnswer() async {
        let f = await run { _, _, _, _ in .notFound }
        XCTAssertEqual(f.stats.failedAttempts, 0); XCTAssertEqual(f.stats.stops, 0); XCTAssertEqual(f.stats.skipped, 0)
        XCTAssertEqual(f.stats.answered, f.stats.requests)
    }

    // MARK: recovery

    func testCWMSIsUsedAgainWhenItRecoversMidRun() async {
        let back: TimeInterval = 8 * 60
        let f = await run { _, _, _, t in t < back ? .silent : .ok }
        let before = await run(limits: Self.noLimits) { _, _, _, t in t < back ? .silent : .ok }
        print("CWMS back after 8 min: \(f.minutes) min, before \(before.minutes) min; \(f.summary); before \(before.summary)")
        XCTAssertLessThan(f.minutes, before.minutes)
        XCTAssertEqual(f.stats.stops, 1); XCTAssertEqual(f.stats.recoveries, 1)
        XCTAssertLessThan(f.minutes, 16)
        XCTAssertLessThan(f.cwms.answeredAt.min() ?? .infinity, back + 60, "a probe notices it within a minute")
        XCTAssertGreaterThan(f.stats.answered, 80)
        XCTAssertTrue(f.cwms.lines.contains { $0.contains("CWMS answers again") })
        assertNoStoredHistoryLost(f)
        // The last lakes of the directory are read from CWMS again.
        XCTAssertEqual(f.results["Lake Washington|WA"]?.state?.kind, .observed)
    }

    func testACWMSThatComesBackSlowlyIsUsedAgain() async {
        let back: TimeInterval = 8 * 60
        let f = await run { _, _, _, t in t < back ? .silent : .slow(6) }
        let before = await run(limits: Self.noLimits) { _, _, _, t in t < back ? .silent : .slow(6) }
        print("CWMS back after 8 min, 6 s answers: \(f.minutes) min, before \(before.minutes) min; \(f.summary); before \(before.summary)")
        XCTAssertLessThan(f.minutes, before.minutes)
        XCTAssertEqual(f.stats.recoveries, 1)
        XCTAssertGreaterThan(f.stats.answered, 80)
        XCTAssertLessThan(f.minutes, 30)
        let first = f.cwms.answeredAt.min() ?? .infinity
        XCTAssertLessThan(first, back + 90)
        // Lakes of the batch that was running when the probe was answered may still have been skipped; from then on nothing is shortened.
        XCTAssertTrue(f.cwms.calls.filter { $0.at > first + 60 }.allSatisfy { $0.timeout >= 20 })
        XCTAssertEqual(f.results["Lake Washington|WA"]?.state?.kind, .observed)
    }

    func testACWMSThatComesAndGoesDoesNotUseUpTheRun() async {
        let f = await run { _, _, _, t in t.truncatingRemainder(dividingBy: 240) < 180 ? .silent : .ok }      // 3 min down, 1 min up
        let before = await run(limits: Self.noLimits) { _, _, _, t in t.truncatingRemainder(dividingBy: 240) < 180 ? .silent : .ok }
        print("CWMS 3 min down, 1 min up: \(f.minutes) min, before \(before.minutes) min; \(f.summary); before \(before.summary)")
        XCTAssertLessThan(f.minutes, before.minutes)
        XCTAssertGreaterThan(f.stats.recoveries, 0)
        XCTAssertLessThan(f.minutes, 30)
        assertNoStoredHistoryLost(f)
    }

    // MARK: half of the requests fail

    func testWhenHalfOfTheAttemptsFailTheRunFinishesAndStillUsesCWMS() async throws {
        // One of two addresses is dead: each attempt lands on either one (a fixed coin per URL and attempt).
        let coin: @Sendable (String, String, Int, TimeInterval) -> FakeCWMS.Answer = { _, url, n, _ in
            var h: UInt64 = 1_469_598_103_934_665_603
            for b in "\(url)#\(n)".utf8 { h = (h ^ UInt64(b)) &* 1_099_511_628_211 }
            h ^= h >> 33; h = h &* 0xff51_afd7_ed55_8ccd; h ^= h >> 33
            return h & 1 == 0 ? .silent : .ok
        }
        let with = await run(coin), without = await run(limits: Self.noLimits, coin)
        print("CWMS half: \(with.minutes) min, before \(without.minutes) min; \(with.summary); before \(without.summary)")
        XCTAssertLessThan(with.minutes, 25)
        XCTAssertLessThan(with.minutes, without.minutes)
        XCTAssertGreaterThan(Double(with.stats.answered), 0.4 * Double(with.stats.requests))
        XCTAssertTrue(with.cwms.lines.contains { $0.contains("each CWMS request now gets one attempt of 5 s") })
        assertNoStoredHistoryLost(with)
        for (id, r) in with.results where !Self.onlyCWMS(id) { XCTAssertNotNil(r.state?.currentElevationFt, id) }
    }

    // MARK: the rules one by one

    private func get(_ b: CWMSBreaker, _ f: ScriptedCWMS, location: String) async -> CWMSFetch {
        await CWMSRequest.get("https://example.invalid/cwms", accept: "", label: location, transport: f.transport, policy: CWMSRetryPolicy(), breaker: b, location: location)
    }

    func testAStopNeedsBothTheStreakAndTheLocations() async {
        let b = CWMSBreaker(log: { _ in })
        let down = ScriptedCWMS([.failure(.timeout)])
        for _ in 0..<10 { for l in ["A", "B", "C"] { _ = await get(b, down, location: l) } }     // 90 failed attempts, 3 locations
        var stopped = await b.stopped
        XCTAssertFalse(stopped)
        _ = await get(b, down, location: "D")
        stopped = await b.stopped
        XCTAssertTrue(stopped)
        let r = await get(b, down, location: "E")
        XCTAssertEqual(r, .exhausted("CWMS E: skipped, CWMS is not answering this run", attempts: 0))
        XCTAssertEqual(down.calls, 91, "the stop ends D's retries, and E is not sent")
    }

    func testAProbeIsOneAttemptWithTheUsualTimeout() async {
        let b = CWMSBreaker(log: { _ in })
        let down = ScriptedCWMS([.failure(.timeout)])
        for l in ["A", "B", "C", "D"] { _ = await get(b, down, location: l) }
        XCTAssertEqual(down.calls, 12)
        for _ in 0..<60 { _ = await get(b, down, location: "E") }
        XCTAssertEqual(down.calls, 15); XCTAssertEqual(Array(down.timeouts.suffix(3)), [20, 20, 20])
        let up = ScriptedCWMS([ScriptedCWMS.ok()])
        for _ in 0..<22 { _ = await get(b, up, location: "E") }
        XCTAssertEqual(up.calls, 3); XCTAssertEqual(up.timeouts, [20, 20, 20], "after the probe CWMS is read as usual")
    }

    func testShortAttemptsNeedFailuresAtSeveralLocations() async {
        let b = CWMSBreaker(log: { _ in })
        for l in ["A", "B", "C"] { _ = await b.failed(location: l, seconds: 400) }
        var pass = await b.admit()
        XCTAssertEqual(pass, .normal, "1200 s lost at three locations, as many as one lake can have")
        _ = await b.failed(location: "D", seconds: 1)
        pass = await b.admit()
        XCTAssertEqual(pass, .short(5))
    }

    func testShortAttemptsEndAfterTwentyAnswersInARow() async {
        let b = CWMSBreaker(log: { _ in })
        for l in ["A", "B", "C", "D"] { _ = await b.failed(location: l, seconds: 100) }
        for _ in 0..<19 { await b.answered() }
        _ = await b.failed(location: "A", seconds: 1)                                         // not in a row: starts over
        for _ in 0..<19 { await b.answered() }
        var pass = await b.admit()
        XCTAssertEqual(pass, .short(5))
        await b.answered()
        pass = await b.admit()
        XCTAssertEqual(pass, .normal)
    }

    func testAfterFifteenMinutesOfFailuresShortAttemptsStayForTheRun() async {
        let b = CWMSBreaker(log: { _ in })
        for l in ["A", "B", "C", "D"] { _ = await b.failed(location: l, seconds: 225) }
        for _ in 0..<50 { await b.answered() }
        let pass = await b.admit()
        XCTAssertEqual(pass, .short(5))
    }

    func testAnOperatorLevelRequestGoesThroughTheBreaker() async {
        let fake = FakeCWMS(level: [:], now: Self.now) { _, _, _, _ in .silent }
        let feeds = PublicLakeLevelFeeds(cwmsTransport: fake.transport, usgsMode: .legacy, usgsWaterData: .unreachable())
        let lake = LakeSourceBindings.reviewedBinding(for: "Weiss|AL")!
        guard case .operatorLevels(let o)? = lake.guide, let r = [o.guide, o.zoneTop, o.zoneBottom, o.floodPoolBottom].compactMap({ $0 }).first(where: { $0.kind == .cwmsLevel }) else { return XCTFail("no CWMS level") }
        let v = await LaneClock.$current.withValue(LaneClock(0)) { await feeds.operatorLevelValue(r, day: "2026-12-29", timeZone: TimeZone(identifier: lake.timeZone)!) }
        XCTAssertNil(v)
        XCTAssertEqual(fake.timeouts, [30], "one attempt, as before")
        let s = await feeds.cwmsBreaker.stats
        XCTAssertEqual(s.failedAttempts, 1); XCTAssertEqual(s.failedSeconds, 30)
        XCTAssertEqual(FakeCWMS.parse(fake.urls[0]).location, "SAM Weiss")
    }
}
