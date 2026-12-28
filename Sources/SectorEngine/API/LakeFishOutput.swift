//
//  LakeFishOutput.swift
//  SectorEngine
//
//  Which target fish live in one lake: the customer path for Fish's reviewed presence list
//  (design note docs/architecture/data/CUSTOMER_BRAIN_OUTPUT_PATH_V1.md §8, "Fish"). It follows the Lake level path: the
//  Publisher writes a small CUSTOMER-lane copy (`/customer/lakes/{k}/fish`, schema `sector-customer-lake-fish-v1`), and the
//  Engine serves it through the read-only reader. Every gate fails closed to UNKNOWN. By default the output is off, the
//  server has no route and no reader, and no copy exists.
//
//  A species that is not named is not known to be in the lake. It is never reported as absent.
//

import Foundation

/// What the app receives for one lake. `status` is AVAILABLE (with at least one species) or UNKNOWN.
public struct LakeFishOutput: Codable, Equatable, Sendable {
    public static let available = "AVAILABLE", unknown = "UNKNOWN"

    public struct Species: Codable, Equatable, Sendable {
        public let id: String
        public let name: String
    }

    public let lakeId: String
    public let status: String
    /// Why the output is UNKNOWN; nil when AVAILABLE. A code for logs and tests, never shown to a customer.
    public let reason: String?
    public let species: [Species]
    /// When the list behind this answer was last reviewed.
    public let reviewedAt: String?
    public let brainId: String

    static func unknown(_ lakeId: String, _ reason: String) -> LakeFishOutput {
        LakeFishOutput(lakeId: lakeId, status: unknown, reason: reason, species: [], reviewedAt: nil,
                       brainId: LakeFishOutputAPI.brainId)
    }
}

/// `SECTOR_LAKE_FISH_OUTPUT=1` switches the output on; the reader is the one every customer copy uses.
public struct LakeFishRoute: Sendable {
    public static let envKey = "SECTOR_LAKE_FISH_OUTPUT"
    public let enabled: Bool
    public let reader: BrainOutputReader?

    public init(enabled: Bool, reader: BrainOutputReader?) {
        self.enabled = enabled
        self.reader = reader
    }

    public static func fromEnvironment(_ env: [String: String] = ProcessInfo.processInfo.environment) -> LakeFishRoute {
        LakeFishRoute(enabled: env[envKey] == "1", reader: BrainOutputReaderConfig.reader(from: env))
    }

    public func output(lakeId: String, now: Date = Date()) async -> LakeFishOutput {
        await LakeFishOutputAPI.output(lakeId: lakeId, enabled: enabled, reader: reader, now: now)
    }
}

public enum LakeFishOutputAPI {
    public static let brainId = "biological-state"
    // UNKNOWN reasons (stable strings).
    public static let notEnabled = "NOT_ENABLED", noReader = "NO_READER", noPublication = "NO_PUBLICATION", stale = "STALE",
                      noSpecies = "NO_SPECIES"

    public static let copySchema = "sector-customer-lake-fish-v1"
    /// The same bounds the Publisher applies, checked again on every request.
    public static let maxAgeDays: Double = 730
    static let maxFutureSkew: TimeInterval = 10 * 60

    /// The only species this output may name, in display order. An id that is not here is dropped.
    public static let speciesNames: [(id: String, name: String)] = [
        ("common_carp", "Common carp"), ("grass_carp", "Grass carp"), ("silver_carp", "Silver carp"),
        ("bigmouth_buffalo", "Bigmouth buffalo"), ("smallmouth_buffalo", "Smallmouth buffalo"),
        ("longnose_gar", "Longnose gar"), ("spotted_gar", "Spotted gar"), ("bowfin", "Bowfin"),
    ]

    public static func copyPath(_ lakeId: String) -> String { "customer/lakes/\(BrainPlatform.lakeKey(lakeId))/fish" }

    /// The copy as the Publisher writes it. Unknown fields are ignored.
    struct CustomerCopy: Decodable {
        let schema: String
        let lakeId: String
        let status: String
        let species: [String]?
        let reviewedAt: String?
        let listVersion: String?
        let runner: String?
        let publishId: String?
    }

    public static func output(lakeId: String, enabled: Bool, reader: BrainOutputReader?, now: Date = Date()) async -> LakeFishOutput {
        guard enabled else { return .unknown(lakeId, notEnabled) }
        guard let reader else { return .unknown(lakeId, noReader) }
        guard let data = try? await reader.get(copyPath(lakeId)),
              let c = try? JSONDecoder().decode(CustomerCopy.self, from: data),
              c.schema == copySchema,
              c.lakeId == lakeId,                                    // lake keys are lossy: the stored id must match
              c.status == LakeFishOutput.available else { return .unknown(lakeId, noPublication) }
        guard let reviewedAt = c.reviewedAt, let at = LakeLevelOutputAPI.isoDate(reviewedAt),
              at <= now.addingTimeInterval(maxFutureSkew),
              now.timeIntervalSince(at) <= maxAgeDays * 86_400 else { return .unknown(lakeId, stale) }
        let named = Set(c.species ?? [])
        let species = speciesNames.filter { named.contains($0.id) }.map { LakeFishOutput.Species(id: $0.id, name: $0.name) }
        guard !species.isEmpty else { return .unknown(lakeId, noSpecies) }
        return LakeFishOutput(lakeId: lakeId, status: LakeFishOutput.available, reason: nil, species: species,
                              reviewedAt: reviewedAt, brainId: brainId)
    }
}
