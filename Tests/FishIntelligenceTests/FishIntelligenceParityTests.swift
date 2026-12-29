//
//  The moved fish engines must answer exactly as the iPhone does.
//
//  Each fixture is one night's answer exported from the iPhone's own engines
//  (iOS_Sector, 2026-10-13): 14 nights x 6,504 banks on Guntersville. Text,
//  classes and scores must match exactly. Fractions may differ by 1e-9, because
//  Linux and Apple round `pow` and the sun's position differently at the last bit.
//

import Foundation
import XCTest
@testable import FishIntelligence

final class FishIntelligenceParityTests: XCTestCase {

    private static let fixtures = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().appendingPathComponent("Fixtures")

    private static func file(_ name: String) throws -> Data {
        try Data(contentsOf: fixtures.appendingPathComponent(name))
    }

    private static let lake = Result {
        try LakeShoreline(segmentsGzip: file("Guntersville.segments.json.gz"),
                          tributariesGzip: file("Guntersville.tributaries.json.gz"))
    }

    private static func nights() throws -> [String] {
        try FileManager.default.contentsOfDirectory(atPath: fixtures.path)
            .filter { $0.hasPrefix("night-") }.sorted()
    }

    /// The nights are split so `swift test --parallel` can run them side by side.
    private static let parts = 5

    func testAllFourteenNightsArePresent() throws {
        XCTAssertEqual(try Self.lake.get().segments.count, 6504)
        XCTAssertEqual(try Self.nights().count, 14, "a missing night would pass silently")
    }

    func testNightsMatchTheIPhonePart1() throws { try checkPart(0) }
    func testNightsMatchTheIPhonePart2() throws { try checkPart(1) }
    func testNightsMatchTheIPhonePart3() throws { try checkPart(2) }
    func testNightsMatchTheIPhonePart4() throws { try checkPart(3) }
    func testNightsMatchTheIPhonePart5() throws { try checkPart(4) }

    private func checkPart(_ part: Int) throws {
        let lake = try Self.lake.get()
        for (i, name) in try Self.nights().enumerated() where i % Self.parts == part {
            let night = try XCTUnwrap(JSONSerialization.jsonObject(
                with: Gunzip.inflate(Self.file(name))) as? [String: Any])
            try check(night, name, lake)
        }
    }

    private func check(_ night: [String: Any], _ name: String, _ lake: LakeShoreline) throws {
        let c = try XCTUnwrap(night["conditions"] as? [String: Any])
        func num(_ k: String) -> Double? { (c[k] as? NSNumber)?.doubleValue }
        let clarity = num("clarityFt")
        let conditions = HuntabilityConditions(
            windMph: num("windMph"), windFromDeg: num("windFromDeg"), gustMph: num("gustMph"),
            clarityFt: clarity,
            clarityOrigin: clarity == nil ? .unavailable(.noSourceExists)
                                          : .modelled("conditions engine clarity estimate"),
            turbidityType: .sediment, precipitationInchNow: num("precipitationInchNow"),
            cloudCoverPct: num("cloudCoverPct"), moonIlluminationPct: num("moonIlluminationPct"),
            humidityPct: num("humidityPct"), severeAlert: c["severeAlert"] as? String,
            waterTempF: num("waterTempF"), waterTempTrendFPerDay: num("waterTempTrendFPerDay"))
        let date = Date(timeIntervalSince1970: try XCTUnwrap(night["epochSeconds"] as? Double))
        let lakeId = try XCTUnwrap(night["lakeId"] as? String)
        XCTAssertEqual(lake.lakeId, lakeId)

        // The lake-wide inputs.
        let env = FishIntelligenceChain.lakeEnvironment(conditions, on: date)
        let wantEnv = try XCTUnwrap(night["environment"] as? [String: Double])
        XCTAssertEqual(Set(env.keys), Set(wantEnv.keys), name)
        for (k, v) in wantEnv { XCTAssertEqual(env[k]?.value ?? .nan, v, accuracy: 1e-9, "\(name) \(k)") }

        // The species menu.
        let options = SpeciesAnswerOptions.build(
            segments: lake.segments, tributaries: lake.tributaries, conditions: conditions,
            waterbodyId: lakeId, lakeEnvironment: env, on: date)
        let wantOptions = try XCTUnwrap(night["options"] as? [[String: Any]])
        XCTAssertEqual(options.count, wantOptions.count, name)
        for (got, want) in zip(options, wantOptions) {
            XCTAssertEqual(got.groupId, want["groupId"] as? String, name)
            XCTAssertEqual(got.commonName, want["commonName"] as? String, name)
            XCTAssertEqual(got.answersTonight, want["answersTonight"] as? Bool, name)
            XCTAssertEqual(got.statePhrase, want["statePhrase"] as? String, name)
            XCTAssertEqual(got.refusal, want["refusal"] as? String, name)
            XCTAssertEqual(got.modelSummary, want["modelSummary"] as? String, name)
            XCTAssertEqual(got.whereToLook, want["whereToLook"] as? String, name)
            XCTAssertEqual(got.placedShare, try XCTUnwrap(want["placedShare"] as? Double), accuracy: 1e-9, name)
        }

        // Every bank.
        let found = FishIntelligenceChain.buildIntelligence(
            segments: lake.segments, tributaries: lake.tributaries, conditions: conditions,
            waterbodyId: lakeId, preferring: night["group"] as? String,
            lakeEnvironment: env, findingAlternatives: false, on: date)
        let conditionsOnly = night["basis"] as? String == "conditionsOnly"
        XCTAssertEqual(found == nil, conditionsOnly, name)
        let recs = found ?? FishIntelligenceChain.conditionsOnlyIntelligence(
            segments: lake.segments, conditions: conditions)
        let rows = try XCTUnwrap(night["segments"] as? [[Any]])
        XCTAssertEqual(recs.count, rows.count, name)
        XCTAssertEqual(rows.count, night["segmentCount"] as? Int, name)

        var wrong: [String] = []
        for (r, row) in zip(recs, rows) {
            let texts: [(Int, String)] = [
                (0, r.segmentId), (1, r.speciesId), (2, r.recommendation.rawValue),
                (8, "\(r.confidence.overall)"), (12, "\(r.state)"),
                (13, "\(r.attractionTier)"), (14, "\(r.huntabilityTier)")]
            let numbers: [(Int, Double?)] = [
                (3, r.attraction.percentile), (4, r.attraction.relativeSignal),
                (5, r.lakeWideHabitat.percentile),
                (9, FishIntelligenceChain.answerValue(r, conditionsOnly: conditionsOnly)),
                (10, FishIntelligenceChain.habitatValue(r)),
                (11, FishIntelligenceChain.conditionsValue(r))]
            var bad = texts.filter { $0.1 != row[$0.0] as? String }.map(\.0)
            bad += numbers.filter { i, got in
                switch (got, row[i] as? NSNumber) {
                case (nil, nil): return false
                case let (g?, w?): return abs(g - w.doubleValue) > 1e-9
                default: return true
                }
            }.map(\.0)
            if r.huntability.score != row[6] as? Int { bad.append(6) }
            if r.huntability.isUnworkable != row[7] as? Bool { bad.append(7) }
            if !bad.isEmpty { wrong.append("\(r.segmentId) columns \(bad)") }
        }
        XCTAssertTrue(wrong.isEmpty, "\(name): \(wrong.count) banks differ, first \(wrong.prefix(3))")
    }

    func testTheSameInputsGiveTheSameAnswerOnAnyDay() throws {
        let night = HuntabilityConditions(waterTempF: 70, waterTempTrendFPerDay: -0.4)
        let october = Date(timeIntervalSince1970: 1_791_912_074)
        let a = FishIntelligenceChain.lakeEnvironment(night, on: october)
        XCTAssertEqual(a["dayOfYear"]?.value, 286)
        XCTAssertEqual(a.mapValues(\.value), FishIntelligenceChain.lakeEnvironment(night, on: october).mapValues(\.value))
    }

    func testADamagedLakeFileThrows() throws {
        var bytes = try Self.file("Guntersville.tributaries.json.gz")
        XCTAssertNoThrow(try Gunzip.inflate(bytes))
        XCTAssertThrowsError(try Gunzip.inflate(bytes.prefix(bytes.count / 2)))
        XCTAssertThrowsError(try Gunzip.inflate(Data("not a gzip file at all".utf8)))
        bytes[bytes.count - 6] ^= 0xff
        XCTAssertThrowsError(try Gunzip.inflate(bytes)) { XCTAssertEqual($0 as? Gunzip.Failure, .badChecksum) }
    }
}
