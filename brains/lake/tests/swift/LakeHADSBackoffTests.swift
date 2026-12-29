//
//  LakeHADSBackoffTests.swift
//  Lake Brain: HTTP 429 from the IEM HADS archive. One waiting budget per run, shared by every lake; once it is spent the other pulls fail
//  without a request; a failed pull leaves the lake's stored history and baseline as they are. Fake HTTP and a fake clock: no network, no waiting.
//

import XCTest
@testable import SectorEngine
@testable import LakeBrain

/// A clock that moves only when someone sleeps on it, and records every sleep.
private final class FakeClock: @unchecked Sendable {
    private let lock = NSLock()
    private var time = Date(timeIntervalSince1970: 1_798_000_000)
    private var slept: [TimeInterval] = []
    /// What must have happened before a sleep of this length ends (a long wait outlasts what the other lakes do meanwhile).
    var during: @Sendable (TimeInterval) async -> Void = { _ in }
    var sleeps: [TimeInterval] { lock.withLock { slept } }
    private func pass(_ s: TimeInterval) { lock.withLock { slept.append(s); time.addTimeInterval(s) } }
    var clock: LakeUSGSShadowClock {
        LakeUSGSShadowClock(now: { self.lock.withLock { self.time } }, sleep: { s in self.pass(s); await self.during(s) })
    }
}

/// Holds each caller until `size` of them have arrived, so that many requests are in flight at the same time.
private actor Barrier {
    let size: Int
    private var waiting: [CheckedContinuation<Void, Never>] = []
    init(_ size: Int) { self.size = size }
    func arrive() async {
        if waiting.count + 1 == size {
            let w = waiting; waiting = []
            w.forEach { $0.resume() }
            return
        }
        await withCheckedContinuation { waiting.append($0) }
    }
}

/// `recent` and `guide` from FakeFeeds; the HADS history from the real reader over a fake transport.
private final class HADSFeeds: LakeLevelFeeds, @unchecked Sendable {
    let base = FakeFeeds()
    let fleet: LakeFleetClients
    init(_ fleet: LakeFleetClients) { self.fleet = fleet }
    func recent(_ ref: LevelSeriesRef, hours: Int, now: Date) async -> FeedResult { await base.recent(ref, hours: hours, now: now) }
    func guide(_ source: LakeGuideSource, day: String, timeZone: TimeZone) async -> LakeGuideForDay? { await base.guide(source, day: day, timeZone: timeZone) }
    func daily(_ source: LakeHistorySource, since: String?, now: Date, timeZone: TimeZone) async -> [DailyLevel]? {
        guard case .hadsDaily(let lid, let pe, let off) = source else { return nil }
        return await fleet.hadsDaily(lid: lid, pe: pe, offsetFt: off, since: since, now: now, timeZone: timeZone)
    }
    func archivedHourly(_ source: LakeHistorySource, days: Int, now: Date, timeZone: TimeZone) async -> [LevelObservation] { [] }
}

final class LakeHADSBackoffTests: XCTestCase {

    private typealias Answer = @Sendable (_ url: String) async -> LakeFeedHTTP.Response?

    let utc = TimeZone(identifier: "UTC")!
    let now = ISO8601DateFormatter().date(from: "2026-06-01T12:30:00Z")!
    static let refused = LakeFeedHTTP.Response(status: 429, body: Data())

    static func rows(_ days: [String], ft: Double = 594) -> LakeFeedHTTP.Response {
        let lines = days.map { "X,\($0) 12:00:00,\(ft)" }
        return LakeFeedHTTP.Response(status: 200, body: Data((["station,utc_valid,HPIRGZZ"] + lines).joined(separator: "\n").utf8))
    }

    private func fleet(_ clock: FakeClock, lines: URLRecorder = URLRecorder(), answer: @escaping Answer) -> LakeFleetClients {
        LakeFleetClients(transport: { url, _, _ in await answer(url) }, usgsMode: .legacy, waterData: .unreachable(), shadowLog: { _ in },
                         shadowGovernor: LakeUSGSShadowGovernor(hasKey: false), hads: HADSGate(clock: clock.clock, log: { lines.add($0) }))
    }

    private func pull(_ fleet: LakeFleetClients, _ lid: String, since: String? = "2026-05-11") async -> [DailyLevel]? {
        await fleet.hadsDaily(lid: lid, pe: "HP", offsetFt: 0, since: since, now: now, timeZone: utc)
    }

    // MARK: no 429: as before

    func testWithoutA429ThePullIsUnchanged() async throws {
        let clock = FakeClock(), rec = URLRecorder(), lines = URLRecorder()
        let f = fleet(clock, lines: lines) { url in
            rec.add(url)
            switch rec.urls.count {
            case 1: return Self.rows(["2026-05-30", "2026-05-31"])
            case 2: return Self.rows(["2022-01-01"])
            default: return Self.rows([])
            }
        }
        let pulled = await pull(f, "KAWO2", since: nil)
        XCTAssertEqual(try XCTUnwrap(pulled).map(\.date), ["2022-01-01", "2026-05-30", "2026-05-31"])
        XCTAssertEqual(pulled?.first?.sourceId, "hads:KAWO2:HP")
        let base = "https://mesonet.agron.iastate.edu/cgi-bin/request/hads.py?stations=KAWO2"
        XCTAssertEqual(rec.urls, ["\(base)&sts=2024-01-01T00:00Z&ets=2026-06-01T12:30Z&what=txt&delim=comma",
                                  "\(base)&sts=2021-01-01T00:00Z&ets=2024-01-01T00:00Z&what=txt&delim=comma",
                                  "\(base)&sts=2018-01-01T00:00Z&ets=2021-01-01T00:00Z&what=txt&delim=comma"])
        XCTAssertEqual(clock.sleeps, [15, 15], "only the 15 s between two requests")
        let stats = await f.hads.stats
        XCTAssertEqual(stats, HADSBackoffStats())
        XCTAssertEqual(lines.urls, [])
    }

    func testAnotherFailureIsStillOneRequestAndClosesNothing() async {
        let clock = FakeClock(), rec = URLRecorder()
        let f = fleet(clock) { url in rec.add(url); return rec.urls.count == 1 ? LakeFeedHTTP.Response(status: 503, body: Data()) : nil }
        let first = await pull(f, "AAAA1"), second = await pull(f, "BBBB1")
        XCTAssertNil(first); XCTAssertNil(second)
        XCTAssertEqual(rec.urls.count, 2, "the next lake still asks")
        let stats = await f.hads.stats
        XCTAssertEqual(stats, HADSBackoffStats())
    }

    // MARK: 429

    func testOne429ThenSuccessWaitsOnceAndKeepsTheRows() async {
        let clock = FakeClock(), rec = URLRecorder(), lines = URLRecorder()
        let f = fleet(clock, lines: lines) { url in rec.add(url); return rec.urls.count == 1 ? Self.refused : Self.rows(["2026-05-31"]) }
        let pulled = await pull(f, "KAWO2")
        XCTAssertEqual(pulled?.map(\.date), ["2026-05-31"])
        XCTAssertEqual(Set(rec.urls).count, 1, "the same request again")
        XCTAssertEqual(clock.sleeps, [60], "the 60 s wait already covers the 15 s gap")
        let stats = await f.hads.stats
        XCTAssertEqual(stats, HADSBackoffStats(refusals: 1, waitedSeconds: 60))
        XCTAssertEqual(lines.urls, ["HADS (IEM): 1 x HTTP 429, waited 60 of at most 300 s, 0 pulls given up, 0 skipped; waiting 60 s"])
    }

    func testWhenEveryRequestIsRefusedTheOtherLakesAskNothing() async {
        let clock = FakeClock(), rec = URLRecorder(), lines = URLRecorder()
        let f = fleet(clock, lines: lines) { url in rec.add(url); return Self.refused }
        for i in 0..<34 {
            let pulled = await pull(f, "LAKE\(i)")
            XCTAssertNil(pulled)
        }
        XCTAssertEqual(rec.urls.count, 3, "asked at 0, 60 and 180 s, then never again")
        XCTAssertTrue(rec.urls.allSatisfy { $0.contains("stations=LAKE0&") })
        XCTAssertEqual(clock.sleeps, [60, 120])
        let stats = await f.hads.stats
        XCTAssertEqual(stats, HADSBackoffStats(refusals: 3, waitedSeconds: 180, pullsGivenUp: 1, pullsSkipped: 33, closed: true))
        XCTAssertEqual(lines.urls.count, 3, "one line per wait and one when the source is closed")
        let summary = await f.hads.summary
        XCTAssertEqual(summary, "HADS (IEM): 3 x HTTP 429, waited 180 of at most 300 s, 1 pulls given up, 33 skipped")
    }

    func testSeveralLakesAtOnceShareTheBudget() async {
        let clock = FakeClock(), rec = URLRecorder(), lines = URLRecorder(), together = Barrier(3)
        clock.during = { s in
            // The 120 s wait is still running when the other two lakes find that theirs no longer fits.
            while s == 120, !lines.urls.contains(where: { $0.contains("no more HADS requests") }) { await Task.yield() }
        }
        let f = fleet(clock, lines: lines) { url in
            rec.add(url)
            if url.contains("stations=EARLY&") { return Self.rows(["2026-05-31"]) }
            await together.arrive()   // all three are refused at the same moment, both times
            return Self.refused
        }
        let early = await pull(f, "EARLY")
        XCTAssertEqual(early?.count, 1)
        let answered = await withTaskGroup(of: Bool.self) { g in
            for lid in ["AAAA1", "BBBB1", "CCCC1"] { g.addTask { await self.pull(f, lid) != nil } }
            return await g.reduce(into: 0) { $0 += $1 ? 1 : 0 }
        }
        XCTAssertEqual(answered, 0)
        let late = await pull(f, "LATE1")
        XCTAssertNil(late)
        XCTAssertEqual(rec.urls.count, 1 + 6, "two rounds of three, then nobody asks again")
        XCTAssertEqual(clock.sleeps.filter { $0 > 15 }.sorted(), [60, 60, 60, 120], "180 s in round one; only one 120 s wait still fits")
        let stats = await f.hads.stats
        XCTAssertEqual(stats, HADSBackoffStats(refusals: 6, waitedSeconds: 300, pullsGivenUp: 3, pullsSkipped: 1, closed: true))
    }

    func testAnyNumberOfLakesAtOnceStaysInsideTheBudget() async {
        let clock = FakeClock(), rec = URLRecorder()
        let f = fleet(clock) { url in rec.add(url); await Task.yield(); return Self.refused }
        await withTaskGroup(of: Void.self) { g in for i in 0..<34 { g.addTask { _ = await self.pull(f, "LAKE\(i)") } } }
        let stats = await f.hads.stats
        XCTAssertLessThanOrEqual(stats.waitedSeconds, HADSGate.defaultBackoffBudget)
        XCTAssertEqual(clock.sleeps.filter { $0 >= 60 }.reduce(0, +), stats.waitedSeconds)
        XCTAssertEqual(stats.pullsGivenUp + stats.pullsSkipped, 34)
        XCTAssertEqual(stats.refusals, rec.urls.count)
        XCTAssertTrue(stats.closed)
    }

    // MARK: what a failed pull does to a lake

    func testARefusedPullKeepsTheStoredHistoryAndBaseline() async throws {
        let id = "Kaw Lake|OK"   // HADS is its only history source
        let lake = try XCTUnwrap(LakeDirectory.all.first { $0.id == id })
        let binding = try XCTUnwrap(LakeSourceBindings.reviewedBinding(for: id))
        XCTAssertEqual(binding.history.count, 1)
        guard case .hadsDaily = binding.history[0] else { return XCTFail("not a HADS lake any more") }

        // Six complete years, ending five days ago: behind, so the run pulls.
        var stored: [DailyLevel] = []
        var day = "2020-01-01"
        while day <= "2026-05-27" {
            stored.append(DailyLevel(date: day, ft: 594 + Double(stored.count % 7) / 10, sourceId: "hads:KAWO2:HP"))
            day = try XCTUnwrap(LakeLevelCalendar.nextDay(day))
        }
        let csv = LakeDailyHistory.encode(stored)
        let archive = LocalLakeBrainArchive(directory: NSTemporaryDirectory() + "lb-hads-\(UUID().uuidString)")
        try await archive.write(LakeDailyHistory.path(id), csv, contentType: "text/csv")
        let expected = LakeBaselineBuilder.build(lakeId: id, daily: LakeDailyHistory.decode(csv), today: "2026-06-01",
                                                 poolBasisIsFullPool: lake.poolBasis == .fullPool, fullPoolFt: lake.fullPoolFt)

        let rec = URLRecorder()
        let feeds = HADSFeeds(fleet(FakeClock()) { url in rec.add(url); return Self.refused })
        let r = await LakeBrainRunner.evaluateLake(lake, feeds: feeds, archive: archive, presence: nil, published: nil, previousProfile: nil,
                                                    options: LakeBrainRunOptions(), now: now)
        XCTAssertEqual(rec.urls.count, 3)
        let after = try await archive.read(LakeDailyHistory.path(id))
        XCTAssertEqual(after, csv, "not one byte of the stored history changed")
        XCTAssertFalse(r.historyWritten)
        XCTAssertEqual(r.historyRows, stored.count)
        XCTAssertEqual(r.baseline, expected, "the baseline is the one the stored history gives")
        XCTAssertEqual(r.baseline?.status, .sufficient)
        XCTAssertEqual(r.state?.kind, .observed, "the live level is still published")
        XCTAssertEqual(r.errors, ["history: hads:KAWO2:HP (IEM HADS archive, daily median) unavailable"], "and the failure is reported")

        // The same lake skipped without a request ends the same way.
        let again = await LakeBrainRunner.evaluateLake(lake, feeds: feeds, archive: archive, presence: nil, published: nil, previousProfile: nil,
                                                        options: LakeBrainRunOptions(), now: now)
        XCTAssertEqual(rec.urls.count, 3, "no further request")
        XCTAssertEqual(again.baseline, r.baseline)
        XCTAssertEqual(again.errors, r.errors)

        // With no stored history either, nothing is written: no empty history file and no empty baseline.
        let empty = LocalLakeBrainArchive(directory: NSTemporaryDirectory() + "lb-hads-\(UUID().uuidString)")
        let bare = await LakeBrainRunner.evaluateLake(lake, feeds: feeds, archive: empty, presence: nil, published: nil, previousProfile: nil,
                                                       options: LakeBrainRunOptions(), now: now)
        XCTAssertFalse(bare.historyWritten)
        XCTAssertEqual(bare.baseline?.status, LakeBaselineStatus.none)
        XCTAssertFalse(FileManager.default.fileExists(atPath: empty.uri), "nothing written")
    }
}
