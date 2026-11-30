//
//  WaterTempSmartRefreshTests.swift
//  Water Temperature Brain — smart refresh (checklist nw4): each lake at least every 6 h, sooner when the Weather Brain's change signal
//  for that lake changes (CHANGE or WATCH). With no usable Weather signal the cadence is exactly the former 6 h.
//

import XCTest
@testable import SectorEngine
@testable import WaterTemperatureBrain

final class WaterTempSmartRefreshTests: XCTestCase {
    static let t0 = ISO8601DateFormatter().date(from: "2026-07-15T03:00:00Z")!
    static let lakes = ["Guntersville|AL", "Wheeler|AL"]
    static let gunt = "Guntersville_AL", wheeler = "Wheeler_AL"

    /// Counts which lakes were fetched (a skipped lake must not be fetched).
    final class Fetches: @unchecked Sendable {
        private let lock = NSLock()
        private var ids: [String] = []
        func add(_ id: String) { lock.withLock { ids.append(id) } }
        var lakes: [String] { lock.withLock { ids.sorted() } }
    }

    static func options() -> WaterTemperatureBrainRunOptions {
        var o = WaterTemperatureBrainRunOptions()
        o.lakeIds = lakes
        o.artifactMode = true            // the central path (no health/*); partial scope still writes the registry
        return o
    }

    @discardableResult
    static func run(_ store: InMemoryBrainStore, at now: Date, options: WaterTemperatureBrainRunOptions = options(),
                    fetches: Fetches = Fetches()) async -> (WaterTemperatureBrainRunResult, [String]) {
        let r = await WaterTemperatureBrainRunner.run(store: store, options: options, now: now, fetchInputs: { lake in
            fetches.add(lake.id)
            return await WaterTemperaturePublicationFixtureTests.inputs(lake)
        }, generationClock: { now })
        return (r, fetches.lakes)
    }

    static func iso(_ d: Date) -> String { BrainPlatform.iso(d) }

    /// A Weather state as the Weather Brain publishes it (contract weather-state-v1: generatedAt, weatherChange, freshness).
    static func weather(_ level: String, _ sig: String, generatedAt: Date, freshUntil: Date? = nil, stale: Bool = false) -> [String: Any] {
        ["lakeId": "x", "kind": "observation", "generatedAt": iso(generatedAt),
         "weatherChange": ["level": level, "events": [], "signature": sig],
         "freshness": ["tier": level, "freshUntil": iso(freshUntil ?? generatedAt.addingTimeInterval(150 * 60)), "stale": stale,
                       "generatedAt": iso(generatedAt)]]
    }

    /// `tree` with `/lakes/{key}/states/weather` set to `doc` (nil removes it).
    static func withWeather(_ tree: [String: Any], _ key: String, _ doc: Any?) -> [String: Any] {
        var t = tree
        var lakes = (t["lakes"] as? [String: Any]) ?? [:]
        var lake = (lakes[key] as? [String: Any]) ?? [:]
        var states = (lake["states"] as? [String: Any]) ?? [:]
        states["weather"] = doc
        lake["states"] = states; lakes[key] = lake; t["lakes"] = lakes
        return t
    }

    static func writtenState(_ store: InMemoryBrainStore, _ key: String) throws -> WaterTemperatureBrain.State? {
        let d = store.patches.last { $0["lakes/\(key)/states/waterTemp"] != nil }?["lakes/\(key)/states/waterTemp"]
        return try d.map { try JSONDecoder().decode(WaterTemperatureBrain.State.self, from: $0) }
    }

    /// Per-lake nodes the run wrote. The protected lakes' documented validation (`lakes/{k}/validation/water-temp`) is static evidence the
    /// runner writes on every run, unchanged by this planner, so it is not counted.
    static func lakePathsWritten(_ store: InMemoryBrainStore) -> Set<String> {
        Set(store.patches.flatMap(\.keys).filter { ($0.hasPrefix("lakes/") || $0.hasPrefix("lakeFleet/") || $0.hasPrefix("snapshots/")) && !$0.contains("/validation/") })
    }

    // MARK: no Weather signal = the 6 h cadence, exactly

    func testNoSignalGivesTheSixHourCadence() async throws {
        let s1 = InMemoryBrainStore(brainId: "water-temp")
        let (r1, f1) = await Self.run(s1, at: Self.t0)
        XCTAssertTrue(r1.ok, r1.writeError ?? "")
        XCTAssertEqual(f1, Self.lakes.sorted(), "first run: nothing published, every lake is computed")
        XCTAssertNil(try Self.writtenState(s1, Self.gunt)?.provenance.consumedSignals, "no Weather state: no signal recorded")

        for (minutes, due) in [(60, false), (300, false), (349, false), (350, true), (360, true), (420, true)] {
            let s = InMemoryBrainStore(tree: s1.tree, brainId: "water-temp")
            let (r, f) = await Self.run(s, at: Self.t0.addingTimeInterval(Double(minutes) * 60))
            XCTAssertTrue(r.ok, r.writeError ?? "")
            XCTAssertEqual(f, due ? Self.lakes.sorted() : [], "\(minutes) min after the last compute")
            XCTAssertEqual(r.computedLakes, due ? 2 : 0)
            XCTAssertEqual(r.lakes, 2, "skipped lakes still count in the run")
            XCTAssertEqual(r.states.count, 2)
            XCTAssertNotEqual(r.health, "FAILED", "a run in which no lake was due is not a failure")
            XCTAssertEqual(r.readinessCounts, r1.readinessCounts, "fleet counts stay stable across skipped runs")
            if !due {
                XCTAssertTrue(Self.lakePathsWritten(s).isEmpty, "a lake that is not due writes no node")
                XCTAssertNotNil(s.patches.first { $0["brains/water-temp"] != nil }, "the registry (lastSuccessfulRun) is still written")
                XCTAssertTrue(r.plans.allSatisfy { $0.action == .skip && $0.weatherIgnored == "no Weather state" })
            }
        }
    }

    // MARK: Weather signal

    func testSignatureChangeGivesAnEarlyRefresh() async throws {
        let seeded = Self.withWeather([:], Self.gunt, Self.weather("CHANGE", "aaaa000000000001", generatedAt: Self.t0.addingTimeInterval(-600)))
        let s1 = InMemoryBrainStore(tree: seeded, brainId: "water-temp")
        await Self.run(s1, at: Self.t0)
        let recorded = try XCTUnwrap(try Self.writtenState(s1, Self.gunt)?.provenance.consumedSignals)
        XCTAssertEqual(recorded, [BrainConsumedSignal(brainId: "weather", field: "weatherChange", level: "CHANGE", signature: "aaaa000000000001",
                                                      generatedAt: Self.iso(Self.t0.addingTimeInterval(-600)))])
        XCTAssertNil(try Self.writtenState(s1, Self.wheeler)?.provenance.consumedSignals)

        let t1 = Self.t0.addingTimeInterval(3600)
        let s2 = InMemoryBrainStore(tree: Self.withWeather(s1.tree, Self.gunt, Self.weather("CHANGE", "bbbb000000000002", generatedAt: t1.addingTimeInterval(-300))),
                                    brainId: "water-temp")
        let (r2, f2) = await Self.run(s2, at: t1)
        XCTAssertEqual(f2, ["Guntersville|AL"], "only the lake whose signal changed is recomputed an hour later")
        XCTAssertEqual(r2.plans.first { $0.lakeId == "Guntersville|AL" }?.reasons, ["weather CHANGE: signature aaaa000000000001 → bbbb000000000002"])
        XCTAssertEqual(try Self.writtenState(s2, Self.gunt)?.provenance.consumedSignals?.first?.signature, "bbbb000000000002", "the new signature is recorded")
        XCTAssertFalse(Self.lakePathsWritten(s2).contains { $0.contains(Self.wheeler) })

        // the same CHANGE signature again: nothing more to do
        let s3 = InMemoryBrainStore(tree: s2.tree, brainId: "water-temp")
        let (_, f3) = await Self.run(s3, at: t1.addingTimeInterval(1800))
        XCTAssertEqual(f3, [])
    }

    func testWatchWithANewSignatureAlsoRefreshesEarly() async throws {
        let s1 = InMemoryBrainStore(tree: Self.withWeather([:], Self.gunt, Self.weather("STEADY", "s1", generatedAt: Self.t0)), brainId: "water-temp")
        await Self.run(s1, at: Self.t0)
        XCTAssertEqual(try Self.writtenState(s1, Self.gunt)?.provenance.consumedSignals?.first?.level, "STEADY", "a STEADY signal is recorded too")
        let t1 = Self.t0.addingTimeInterval(3600)
        let s2 = InMemoryBrainStore(tree: Self.withWeather(s1.tree, Self.gunt, Self.weather("WATCH", "w1", generatedAt: t1)), brainId: "water-temp")
        let (_, f2) = await Self.run(s2, at: t1)
        XCTAssertEqual(f2, ["Guntersville|AL"])
    }

    func testSteadyGivesNoEarlyRefresh() async throws {
        let s1 = InMemoryBrainStore(tree: Self.withWeather([:], Self.gunt, Self.weather("STEADY", "s1", generatedAt: Self.t0)), brainId: "water-temp")
        await Self.run(s1, at: Self.t0)
        let t1 = Self.t0.addingTimeInterval(3600)
        // STEADY with the same signature, and STEADY with a different one: neither refreshes early
        for sig in ["s1", "s2"] {
            let s = InMemoryBrainStore(tree: Self.withWeather(s1.tree, Self.gunt, Self.weather("STEADY", sig, generatedAt: t1)), brainId: "water-temp")
            let (r, f) = await Self.run(s, at: t1)
            XCTAssertEqual(f, [], "STEADY \(sig)")
            XCTAssertEqual(r.plans.first { $0.lakeId == "Guntersville|AL" }?.weather?.level, "STEADY")
        }
        // and the 6 h floor still applies under a STEADY signal
        let t6 = Self.t0.addingTimeInterval(6 * 3600)
        let s6 = InMemoryBrainStore(tree: Self.withWeather(s1.tree, Self.gunt, Self.weather("STEADY", "s1", generatedAt: t6)), brainId: "water-temp")
        let (_, f6) = await Self.run(s6, at: t6)
        XCTAssertEqual(f6, Self.lakes.sorted())
    }

    func testStaleOrUnreadableSignalIsIgnored() async throws {
        let s1 = InMemoryBrainStore(tree: Self.withWeather([:], Self.gunt, Self.weather("CHANGE", "aaaa", generatedAt: Self.t0)), brainId: "water-temp")
        await Self.run(s1, at: Self.t0)
        let t1 = Self.t0.addingTimeInterval(2 * 3600)
        let cases: [(String, Any?, String)] = [
            ("older than 3 h", Self.weather("CHANGE", "bbbb", generatedAt: t1.addingTimeInterval(-4 * 3600), freshUntil: t1.addingTimeInterval(600)), "Weather state is stale (4.0 h old > 3 h)"),
            ("freshUntil passed", Self.weather("CHANGE", "bbbb", generatedAt: t1.addingTimeInterval(-2 * 3600), freshUntil: t1.addingTimeInterval(-60)), "Weather state is stale (freshUntil passed or missing)"),
            ("marked stale", Self.weather("CHANGE", "bbbb", generatedAt: t1.addingTimeInterval(-600), stale: true), "Weather state is stale (freshness.stale)"),
            ("not an object", "garbage", "Weather state unreadable"),
            ("unknown level", Self.weather("STORM", "bbbb", generatedAt: t1), "Weather state has no weatherChange signal"),
            ("absent", nil, "no Weather state"),
        ]
        for (name, doc, why) in cases {
            let s = InMemoryBrainStore(tree: Self.withWeather(s1.tree, Self.gunt, doc), brainId: "water-temp")
            let (r, f) = await Self.run(s, at: t1)
            XCTAssertTrue(r.ok, name)
            XCTAssertEqual(f, [], "\(name): an unusable signal never refreshes early")
            XCTAssertEqual(r.plans.first { $0.lakeId == "Guntersville|AL" }?.weatherIgnored, why, name)
            // ...and never blocks the 6 h refresh
            let s6 = InMemoryBrainStore(tree: Self.withWeather(s1.tree, Self.gunt, doc), brainId: "water-temp")
            let (_, f6) = await Self.run(s6, at: Self.t0.addingTimeInterval(6 * 3600))
            XCTAssertEqual(f6, Self.lakes.sorted(), "\(name): the 6 h refresh still runs")
        }
    }

    // MARK: missing or unreadable state, force

    func testMissingStateGivesAFullCompute() async throws {
        let s1 = InMemoryBrainStore(brainId: "water-temp")
        await Self.run(s1, at: Self.t0)
        // Wheeler's state removed, Guntersville's replaced by something this version cannot read
        var tree = s1.tree
        var lakes = tree["lakes"] as! [String: Any]
        var w = lakes[Self.wheeler] as! [String: Any]; var ws = w["states"] as! [String: Any]; ws["waterTemp"] = nil; w["states"] = ws; lakes[Self.wheeler] = w
        var g = lakes[Self.gunt] as! [String: Any]; var gs = g["states"] as! [String: Any]; gs["waterTemp"] = ["lakeId": 7]; g["states"] = gs; lakes[Self.gunt] = g
        tree["lakes"] = lakes
        let s2 = InMemoryBrainStore(tree: tree, brainId: "water-temp")
        let (r2, f2) = await Self.run(s2, at: Self.t0.addingTimeInterval(3600))
        XCTAssertEqual(f2, Self.lakes.sorted())
        XCTAssertEqual(r2.plans.map(\.reasons), [["published state unreadable"], ["nothing published yet"]])
        XCTAssertNotNil(try Self.writtenState(s2, Self.wheeler))
    }

    func testForceRecomputesEveryLake() async throws {
        let s1 = InMemoryBrainStore(brainId: "water-temp")
        await Self.run(s1, at: Self.t0)
        var o = Self.options(); o.force = true
        let (r, f) = await Self.run(InMemoryBrainStore(tree: s1.tree, brainId: "water-temp"), at: Self.t0.addingTimeInterval(600), options: o)
        XCTAssertEqual(f, Self.lakes.sorted())
        XCTAssertEqual(r.plans.map(\.reasons), [["forced (--force)"], ["forced (--force)"]])
    }

    // MARK: pure planner

    func testPlannerRules() throws {
        let now = Self.t0
        var st = try XCTUnwrap(try JSONDecoder().decode(WaterTemperatureBrain.State.self, from: Data("""
            {"lakeId":"L","kind":"modeled","observationType":"MODELED","evidenceClass":"modeled","unit":"degF","spatialSupport":"lake",
             "evidenceStale":false,"stale":false,"provenance":{"brainId":"water-temp","brainVersion":"1.0","generatedAt":"\(Self.iso(now.addingTimeInterval(-3600)))"}}
            """.utf8)))
        let change = WaterTempRefreshPlanner.WeatherRead.usable(.init(level: "CHANGE", signature: "x", generatedAt: Self.iso(now)))
        // first signal after a compute without one: the signature differs from none
        XCTAssertEqual(WaterTempRefreshPlanner.plan(lakeId: "L", published: st, publishedPresent: true, weather: change, now: now).action, .compute)
        st.provenance.consumedSignals = [BrainConsumedSignal(brainId: "weather", field: "weatherChange", level: "CHANGE", signature: "x")]
        XCTAssertEqual(WaterTempRefreshPlanner.plan(lakeId: "L", published: st, publishedPresent: true, weather: change, now: now).action, .skip)
        XCTAssertEqual(WaterTempRefreshPlanner.plan(lakeId: "L", published: st, publishedPresent: true, weather: .ignored("no Weather state"), now: now).action, .skip)
        st.provenance.brainVersion = "0.9"
        XCTAssertEqual(WaterTempRefreshPlanner.plan(lakeId: "L", published: st, publishedPresent: true, weather: change, now: now).reasons, ["brain version 0.9 → 1.0"])
    }

    /// The recorded field is additive: a state without it decodes, and one with it round-trips (the next run reads it back).
    func testConsumedSignalRoundTrips() throws {
        var p = BrainProvenance(brainId: "water-temp")
        XCTAssertFalse(String(decoding: try BrainJSON.encode(p), as: UTF8.self).contains("consumedSignals"), "absent when unused")
        p.consumedSignals = [BrainConsumedSignal(brainId: "weather", field: "weatherChange", level: "WATCH", signature: "abc", generatedAt: "2026-07-15T03:00:00Z")]
        XCTAssertEqual(try JSONDecoder().decode(BrainProvenance.self, from: try BrainJSON.encode(p)), p)
    }
}
