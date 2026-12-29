//
//  SpeciesKnowledge.swift
//  Sector — Fish Intelligence, Phase 4
//
//  What is known about a species, kept strictly apart from where it lives.
//
//  A `SpeciesKnowledge` describes the animal: thermal thresholds, habitat
//  associations, life-stage differences, what the literature disagrees about. It
//  says nothing about Guntersville, or about any lake.
//
//  `WaterbodyPresence` is the other half, and it lives in its own registry per
//  waterbody. That separation is deliberate and load-bearing: a universal
//  species list puts alligator gar on Guntersville, and a model that assumes a
//  species is present because it has a model for it will happily rank shoreline
//  for a fish that is not there.
//
//  Joining the two is an explicit act — `SpeciesKnowledgeBase.available(in:)` — and it
//  returns `unknown` rather than guessing.
//

import Foundation

/// The animal, anywhere.
struct SpeciesKnowledge: Codable, Equatable, Identifiable {
    var id: String { speciesId }

    let speciesId: String
    let commonName: String
    let scientificName: String
    /// The key this species uses in the REGULATIONS catalogue, which groups by
    /// what the law regulates rather than by species — "buffalo" covers all
    /// three, "longnose_spotted_gar" covers two. Several knowledge entries can
    /// therefore share one regulation key, and that is correct: the law lumps
    /// them, the biology does not, and the join has to survive both.
    let regulationKey: String?

    /// Names that get used interchangeably and shouldn't be. Recorded so a
    /// search or a user report can be disambiguated rather than merged.
    let alsoCalled: [String]

    /// Why this species is in scope for bowfishing at all.
    let priority: Priority
    enum Priority: String, Codable { case primary, secondary, exploratory }

    /// Life stages the literature treats differently for this species.
    ///
    /// Not decoration. Guntersville telemetry reportedly showed immature and
    /// mature grass carp behaving very differently, so one universal habitat
    /// rule set would be wrong for both — this is where that separation starts.
    let lifeStages: [LifeStage]
    struct LifeStage: Codable, Equatable {
        let id: String
        let label: String
        /// Rough size band, where the literature gives one. nil when it does not.
        let approxLengthInches: ClosedRange<Double>?
        let note: String

        private enum CodingKeys: String, CodingKey {
            case id, label, lengthLower, lengthUpper, note
        }
        init(id: String, label: String,
             approxLengthInches: ClosedRange<Double>? = nil, note: String) {
            self.id = id; self.label = label
            self.approxLengthInches = approxLengthInches; self.note = note
        }
        init(from d: Decoder) throws {
            let c = try d.container(keyedBy: CodingKeys.self)
            id = try c.decode(String.self, forKey: .id)
            label = try c.decode(String.self, forKey: .label)
            note = try c.decode(String.self, forKey: .note)
            if let lo = try c.decodeIfPresent(Double.self, forKey: .lengthLower),
               let hi = try c.decodeIfPresent(Double.self, forKey: .lengthUpper) {
                approxLengthInches = lo...hi
            } else { approxLengthInches = nil }
        }
        func encode(to e: Encoder) throws {
            var c = e.container(keyedBy: CodingKeys.self)
            try c.encode(id, forKey: .id); try c.encode(label, forKey: .label)
            try c.encode(note, forKey: .note)
            try c.encodeIfPresent(approxLengthInches?.lowerBound, forKey: .lengthLower)
            try c.encodeIfPresent(approxLengthInches?.upperBound, forKey: .lengthUpper)
        }
    }

    let relationships: [BiologicalRelationship]

    /// Things we know we do not know. Written down so they are researchable
    /// rather than rediscovered.
    let knownUnknowns: [String]

    /// Bumped whenever a relationship or its evidence changes, so a stored
    /// recommendation can be tied to the biology that produced it.
    let evidenceVersion: String

    // MARK: Derived

    func relationships(driver: String) -> [BiologicalRelationship] {
        relationships.filter { $0.driver == driver }
    }

    /// Where the literature disagrees. Surfaced rather than resolved.
    var conflicts: [BiologicalRelationship] {
        relationships.filter { $0.direction == .conflicting }
    }

    /// Relationships a later phase could act on. Zero today, by design —
    /// everything still needs verification.
    var actionable: [BiologicalRelationship] { relationships.filter(\.isActionable) }

    var unverifiedEvidenceCount: Int {
        relationships.reduce(0) { $0 + $1.unverifiedCount }
    }

    var totalEvidenceCount: Int {
        relationships.reduce(0) { $0 + $1.evidence.count }
    }
}

/// Whether a species lives in one particular water — independent of any model.
struct WaterbodyPresence: Codable, Equatable, Identifiable {
    var id: String { "\(waterbodyId)|\(speciesId)" }

    let waterbodyId: String
    let speciesId: String
    let presence: Presence
    enum Presence: String, Codable, CaseIterable {
        case present
        case absent
        /// No reliable modern evidence either way. The default, and the reason
        /// alligator gar is not a Guntersville target.
        case unknown
    }

    /// What the call rests on. Required — a presence with no basis is a guess
    /// wearing a type.
    let basis: [Evidence]
    /// Free text where the basis needs qualifying, e.g. abundance is unknown
    /// even though presence is not.
    let note: String?
    /// Whether relative abundance is established, separately from presence.
    /// Knowing a species is here is not knowing it is worth targeting.
    let abundanceKnown: Bool

    var isTargetable: Bool { presence == .present }
}
