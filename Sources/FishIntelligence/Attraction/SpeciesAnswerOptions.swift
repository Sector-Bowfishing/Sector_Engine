//
//  SpeciesAnswerOptions.swift
//  Sector — Fish Intelligence, Phase 6
//
//  Which fish Sector can answer for tonight, and for the ones it cannot, why.
//
//  WHY THIS FILE EXISTS. `AttractionModelRegistry` is ordered, and
//  `buildIntelligence` takes the first model that answers. That was fine when
//  there was one model. With six it means a bowfisher after longnose gar is
//  shown spotted gar water and is never told, because spotted gar sits above
//  it in the list and answers on the same nights.
//
//  A BOWFISHER IS AFTER A PARTICULAR FISH. That is the whole premise of the
//  species knowledge base, and the map was the one place it did not reach. So
//  the registry stops being a priority order that silently decides for people
//  and becomes a menu with the reasons attached: this one answers tonight,
//  this one does not and here is what is missing.
//
//  THE REFUSALS ARE THE POINT, NOT THE PADDING. A species that cannot answer
//  is listed with the state engine's own words — "no source places the end of
//  winter", "the species is not established in this water" — because a person
//  who knows why Sector is quiet can tell a gap in the evidence from a broken
//  app, and the two look identical when a row is simply missing.
//

import Foundation

/// The fish a bowfisher actually picks from.
///
/// GAR IS ONE FISH TO THE PERSON HOLDING THE BOW, and so is buffalo: which gar
/// it was is settled after the shot, not before the trip (Michael, 2026-09-25).
/// The models stay per species, because the evidence is per species and the
/// two gar live in different water; a group answers with the best of its
/// members, bank by bank, so "Gar" shows the grassy backwater spotted gar hold
/// in AND the open bank longnose gar use.
///
/// A member with no model, or not established on the lake, simply adds
/// nothing — bigmouth and black buffalo are listed so the group is right on a
/// lake where they ARE established, not so Guntersville invents them.
struct SpeciesGroup: Identifiable, Equatable {
    let id: String
    let name: String
    let members: [String]

    static let all: [SpeciesGroup] = [
        SpeciesGroup(id: "gar", name: "Gar", members: ["spotted_gar", "longnose_gar"]),
        SpeciesGroup(id: "buffalo", name: "Buffalo Carp",
                     members: ["smallmouth_buffalo", "bigmouth_buffalo", "black_buffalo"]),
        SpeciesGroup(id: "commonCarp", name: "Common Carp", members: ["common_carp"]),
        SpeciesGroup(id: "grassCarp", name: "Grass Carp", members: ["grass_carp"]),
    ]

    static func group(_ id: String) -> SpeciesGroup? { all.first { $0.id == id } }

    static func group(containing speciesId: String) -> SpeciesGroup? {
        all.first { $0.members.contains(speciesId) }
    }
}

/// One fish in the species menu, and what Sector can say about it tonight.
struct SpeciesAnswerOption: Identifiable, Equatable {
    var id: String { groupId }
    /// A `SpeciesGroup` id.
    let groupId: String
    let commonName: String
    /// What the models describe — "all year, where the habitat is".
    let modelSummary: String
    /// True when at least one member would produce a ranking right now.
    let answersTonight: Bool
    /// The state, or the unseparated candidates, in words. Empty when the
    /// group cannot answer.
    let statePhrase: String
    /// Why not, in the engine's own terms. Empty when it can.
    let refusal: String
    /// How much of the lake the group can place, 0…1 — the best member's
    /// share, which is what a bank-by-bank best-of places at the least.
    ///
    /// THE DIFFERENCE BETWEEN TWO FISH THAT BOTH ANSWER IS USUALLY THIS.
    /// Models that require a vegetation reading place only the part of the
    /// lake the Sentinel-2 derivation covers; geometry is everywhere.
    let placedShare: Double
    /// Where each answering member's model sends a bowfisher tonight — the
    /// "why here, this time of year" line in the menu. Changes with the
    /// season: a spawning run's model says so when it is the one answering.
    let whereToLook: String
}

enum SpeciesAnswerOptions {

    /// Every species group with a model, with tonight's verdict.
    ///
    /// Runs the state engine once per member and `rank` on a SINGLE segment —
    /// enough to learn whether a ranking is possible without paying for 6,504
    /// of them — then ranks the lake once for each member that answers, for
    /// its coverage.
    static func build(segments: [ShorelineSegment],
                      tributaries: [Tributary],
                      conditions: HuntabilityConditions,
                      waterbodyId: String,
                      lakeEnvironment: [String: SegmentValue],
                      on date: Date = Date()) -> [SpeciesAnswerOption] {
        let context = AttractionContext(tributaries: Dictionary(
            uniqueKeysWithValues: tributaries.map { ($0.id, $0) }))
        let probe = segments.first.map { [$0] } ?? []

        var out: [SpeciesAnswerOption] = []
        for group in SpeciesGroup.all {
            let members = group.members.filter { AttractionModelRegistry.hasModel(speciesId: $0) }
            guard !members.isEmpty else { continue }
            let states = AttractionModelRegistry.all
                .filter { members.contains($0.speciesId) }
                .flatMap { $0.states }
            let summary = Set(states).count >= 4
                ? "all year, where the habitat is"
                : Set(states).sorted { $0.rawValue < $1.rawValue }
                        .map { $0.label.lowercased() }.joined(separator: ", ")

            var phrase = ""
            var answered = false
            var looks: [String] = []
            var placed = 0.0
            var firstRefusal = ""
            for id in members {
                let name = SpeciesKnowledgeBase.species(id)?.commonName ?? id
                let state = BiologicalStateEngine.resolve(
                    speciesId: id, waterbodyId: waterbodyId, on: date,
                    lakeEnvironment: lakeEnvironment, mode: .live,
                    strictness: .requireExclusion)
                switch AttractionEngine.rank(speciesId: id, segments: probe,
                                             state: state, context: context) {
                case .ranked(let r):
                    answered = true
                    if phrase.isEmpty {
                        phrase = r.results.first?.shortStatePhrase ?? r.state.label
                    }
                    if !r.whereToLook.isEmpty { looks.append(r.whereToLook) }
                    // The probe ranked ONE segment, which cannot measure
                    // coverage. Rank the lake for each member that answers.
                    if case .ranked(let full) = AttractionEngine.rank(
                        speciesId: id, segments: segments,
                        state: state, context: context) {
                        placed = max(placed, Double(full.rankedCount)
                                     / Double(max(1, full.rankedCount + full.unrankedCount)))
                    }
                case .unavailable(let why):
                    if firstRefusal.isEmpty {
                        firstRefusal = why.userFacing(speciesName: name)
                    }
                }
            }

            out.append(SpeciesAnswerOption(
                groupId: group.id, commonName: group.name, modelSummary: summary,
                answersTonight: answered,
                statePhrase: phrase,
                refusal: answered ? "" : firstRefusal,
                placedShare: placed,
                whereToLook: looks.joined(separator: " ")))
        }
        return out
    }
}
