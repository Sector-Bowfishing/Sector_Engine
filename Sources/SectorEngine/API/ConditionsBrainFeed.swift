//
//  ConditionsBrainFeed.swift
//  Sector — Sector Intelligence and Fish in the app data feed: two optional top-level objects on `/conditions`,
//  `sectorIntelligence` and `fish` (owner approval: Sector_Ops #51 comment 8173827447, item 2). No app shows either yet.
//
//  Each has its own switch, off by default. Off: nothing is read and the response bytes are unchanged. On: the Engine reads
//  the Publisher's CUSTOMER-lane copy (never a Brain's internal state) and adds the object only when a real, fresh copy
//  passes every check. Any failure, a missing copy or a slow read leaves the key out; there is no placeholder and no reason.
//  Neither Brain is validated, and both objects say so.
//
//  Reads start with the request and may use `readBudget` seconds of it, so they normally finish while the live inputs are
//  still loading.
//

import Foundation

/// `sectorIntelligence`: that Sector Intelligence evaluated this lake, on how complete a set of inputs. It carries no rating
/// or advice (the Brain makes none) and none of the specialist Brains' values, which have their own copies and rules.
public struct SectorIntelligenceDTO: Codable, Equatable, Sendable {
    public let lakeId: String
    public let brainId: String
    /// Always AVAILABLE: with anything else the object is left out.
    public let status: String
    /// The Brain's own validation status. Only NOT_VALIDATED is accepted today.
    public let validationStatus: String
    public let readiness: String
    public let evaluationStatus: String
    public let evaluationVersion: String
    public let brainVersion: String
    /// When the Brain made this evaluation.
    public let evaluatedAt: Date
    /// The oldest input the evaluation used; nil when no input it used states a time.
    public let oldestInputAt: Date?
    public let inputsFresh: Int
    public let inputsDegraded: Int
    /// Input name -> PUBLISHED, DEGRADED, STALE or NOT_PUBLISHED.
    public let inputs: [String: String]
}

/// `fish`: the target fish confirmed in this lake (`LakeFishOutput`). A species that is not named is not known to be here; it
/// is never reported as absent.
public struct LakeFishDTO: Codable, Equatable, Sendable {
    public let lakeId: String
    public let brainId: String
    /// Always AVAILABLE: with anything else the object is left out.
    public let status: String
    /// Always NOT_VALIDATED: Fish has no adopted validation, and the copy carries no status of its own.
    public let validationStatus: String
    /// When the list behind this answer was last reviewed.
    public let reviewedAt: Date
    public let species: [LakeFishOutput.Species]
}

public enum SectorIntelligenceOutputAPI {
    public static let brainId = "sector-intelligence"
    public static let copySchema = "sector-customer-intelligence-v1"
    /// The same bounds the Publisher applies (customer_intelligence.py), checked again on every request.
    public static let maxAgeHours: Double = 24
    /// An input older than this before the evaluation can't be real: the Brain uses none older than about a day.
    static let maxInputAgeHours: Double = 168
    static let evaluationStatus = "EVALUATED_PILOT", evaluationVersion = "intelligence-eval-v1", notValidated = "NOT_VALIDATED"
    /// The only readiness that fits NOT_VALIDATED: below BETA nothing is published, and above it a new copy version is needed.
    static let readinessServed = "BETA"
    static let inputStatuses: Set<String> = ["PUBLISHED", "DEGRADED", "STALE", "NOT_PUBLISHED"]
    static let inputNames: Set<String> = ["lake", "waterTemp", "waterClarity", "wind", "biology"]
    /// Below this the Brain abstains, so there is no evaluation to serve.
    static let minFreshInputs = 3

    public static func copyPath(_ lakeId: String) -> String { "customer/lakes/\(BrainPlatform.lakeKey(lakeId))/intelligence" }

    /// The copy as the Publisher writes it. Unknown fields are ignored; a missing or retyped one fails the decode.
    struct CustomerCopy: Decodable {
        let schema: String
        let lakeId: String
        let status: String
        let validationStatus: String
        let readiness: String
        let evaluationStatus: String
        let evaluationVersion: String
        let brainVersion: String
        let evaluatedAt: String
        let oldestInputAt: String?
        let inputsFresh: Int
        let inputsDegraded: Int
        let inputs: [String: String]
        let runner: String
        let publishId: String
    }

    /// The object to serve, or nil for every way the copy can fail.
    public static func output(lakeId: String, reader: BrainOutputReader?, now: Date = Date()) async -> SectorIntelligenceDTO? {
        guard !lakeId.isEmpty,
              case .success(let c) = await BrainCopyRead.copy(CustomerCopy.self, path: copyPath(lakeId), schema: copySchema,
                                                              schemaOf: \.schema, reader: reader),
              c.lakeId == lakeId,                                    // lake keys are lossy: the stored id must match
              c.status == LakeLevelOutput.available, c.validationStatus == notValidated, c.readiness == readinessServed,
              c.evaluationStatus == evaluationStatus, c.evaluationVersion == evaluationVersion, !c.brainVersion.isEmpty,
              let evaluatedAt = BrainCopyRead.past(c.evaluatedAt, now: now),
              now.timeIntervalSince(evaluatedAt) <= maxAgeHours * 3600,
              Set(c.inputs.keys) == inputNames, inputStatuses.isSuperset(of: c.inputs.values),
              c.inputsFresh == c.inputs.values.filter({ $0 == "PUBLISHED" }).count, c.inputsFresh >= minFreshInputs,
              c.inputsDegraded == c.inputs.count - c.inputsFresh else { return nil }
        var oldest: Date?
        if let stated = c.oldestInputAt {
            // A wrong input time means the copy can't be trusted, so the whole object goes, not just this field.
            guard let at = BrainCopyRead.date(stated), at <= evaluatedAt,
                  evaluatedAt.timeIntervalSince(at) <= maxInputAgeHours * 3600 else { return nil }
            oldest = at
        }
        return SectorIntelligenceDTO(lakeId: lakeId, brainId: brainId, status: c.status, validationStatus: c.validationStatus,
                                     readiness: c.readiness, evaluationStatus: c.evaluationStatus,
                                     evaluationVersion: c.evaluationVersion, brainVersion: c.brainVersion, evaluatedAt: evaluatedAt,
                                     oldestInputAt: oldest, inputsFresh: c.inputsFresh, inputsDegraded: c.inputsDegraded, inputs: c.inputs)
    }
}

/// The two switches and the reads behind them.
struct ConditionsBrainFeed: Sendable {
    static let intelligenceKey = "SECTOR_CONDITIONS_INTELLIGENCE_OUTPUT", fishKey = "SECTOR_CONDITIONS_FISH_OUTPUT"
    /// The most a request spends on both reads together, counted from the start of the request.
    static let readBudget: Double = 1

    var intelligence = false
    var fish = false
    var budget = Self.readBudget

    /// A switch is on only when its variable is exactly "1".
    static func fromEnvironment(_ env: [String: String] = ProcessInfo.processInfo.environment) -> ConditionsBrainFeed {
        ConditionsBrainFeed(intelligence: env[intelligenceKey] == "1", fish: env[fishKey] == "1")
    }

    /// The reads of one request. Each is bounded on its own, so one slow copy never costs the other.
    struct Reads: Sendable {
        let intelligence: Task<SectorIntelligenceDTO?, Never>?
        let fish: Task<LakeFishDTO?, Never>?
    }

    /// Starts the reads that are switched on; nil, with nothing started, when none is or there is no lake or no reader.
    func start(lakeId: String?, reader: BrainOutputReader?, now: Date) -> Reads? {
        guard intelligence || fish, let lakeId, let reader else { return nil }
        let budget = budget
        return Reads(
            intelligence: !intelligence ? nil : Task {
                await withDeadline(budget, "sector-intelligence-copy") {
                    await SectorIntelligenceOutputAPI.output(lakeId: lakeId, reader: reader, now: now)
                }
            },
            fish: !fish ? nil : Task {
                await withDeadline(budget, "fish-copy") { await Self.fishOutput(lakeId: lakeId, reader: reader, now: now) }
            })
    }

    /// Adds what arrived. A read that failed or ran out of time adds nothing.
    static func apply(_ reads: Reads?, to response: inout ConditionsResponse) async {
        guard let reads else { return }
        response.sectorIntelligence = await reads.intelligence?.value
        response.fish = await reads.fish?.value
    }

    static func fishOutput(lakeId: String, reader: BrainOutputReader, now: Date) async -> LakeFishDTO? {
        let o = await LakeFishOutputAPI.output(lakeId: lakeId, enabled: true, reader: reader, now: now)
        guard o.status == LakeFishOutput.available, let reviewedAt = BrainCopyRead.date(o.reviewedAt) else { return nil }
        return LakeFishDTO(lakeId: o.lakeId, brainId: o.brainId, status: o.status,
                           validationStatus: SectorIntelligenceOutputAPI.notValidated, reviewedAt: reviewedAt, species: o.species)
    }
}
