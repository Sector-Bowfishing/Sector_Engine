//
//  WaterbodySpecies.swift
//  Sector — Fish Intelligence, Phase 4
//
//  Which species live in which water — a separate registry, on purpose.
//
//  Having a model for a species is not evidence the species is there. Keeping
//  presence in its own file, keyed by waterbody, is what stops a generic
//  catalogue quietly becoming a claim about Guntersville. The join is explicit
//  and it can return `unknown`, which is a real answer.
//
//  Alligator gar is the worked example. The plan is explicit: do not include it
//  as a Guntersville target unless reliable modern evidence establishes presence.
//  It has no `SpeciesKnowledge` here at all, and if one were added the presence
//  registry would still have to say `unknown` before anything could target it.
//

import Foundation

enum WaterbodySpeciesRegistry {

    /// Presence for one waterbody, or an empty list when the lake has not been
    /// assessed. Empty means "not assessed" — never "nothing lives there".
    static func presence(in waterbodyId: String) -> [WaterbodyPresence] {
        byWaterbody[waterbodyId] ?? []
    }

    /// A registry, not a switch. Occurrence is a fact about a waterbody and
    /// never transfers between them — Wheeler is one dam downstream and its
    /// list is still unknown until somebody surveys it — so adding a lake means
    /// adding a row here, not editing a branch.
    static let byWaterbody: [String: [WaterbodyPresence]] = [
        "Guntersville|AL": guntersville,
    ]

    static func presence(of speciesId: String, in waterbodyId: String) -> WaterbodyPresence? {
        presence(in: waterbodyId).first { $0.speciesId == speciesId }
    }

    /// A lake nobody has assessed is not a lake with no fish.
    static func isAssessed(_ waterbodyId: String) -> Bool {
        !presence(in: waterbodyId).isEmpty
    }

    // MARK: Guntersville

    private static func regionalFauna(_ finding: String,
                                      strength: EvidenceStrength = .moderate) -> Evidence {
        Evidence(citation: "Boschung, H.T. & Mayden, R.L. (2004). Fishes of Alabama. "
                         + "Smithsonian Books; Etnier, D.A. & Starnes, W.C. (1993). "
                         + "The Fishes of Tennessee. University of Tennessee Press.",
                 studyGeography: "Alabama and the Tennessee River drainage",
                 systemType: .multiSystemReview, studyYear: 2004, strength: strength,
                 transferability: .high,
                 transferabilityNote: "Statewide and drainage-level distribution accounts. "
                                    + "They establish that a species occurs in this "
                                    + "drainage; they do not establish abundance in this "
                                    + "reservoir at a modern date.",
                 finding: finding, method: "Distributional synthesis",
                 verification: .needsVerification)
    }

    static let guntersville: [WaterbodyPresence] = [
        WaterbodyPresence(
            waterbodyId: "Guntersville|AL", speciesId: "smallmouth_buffalo",
            presence: .present,
            basis: [regionalFauna("Ictiobus bubalus occurs through the Tennessee River "
                                + "drainage including Alabama reaches.", strength: .strong)],
            note: "Presence is well supported. Abundance relative to the other two buffalo "
                + "species in this reservoir, at a modern date, is not — which matters "
                + "because they do not share habitat.",
            abundanceKnown: false),

        WaterbodyPresence(
            waterbodyId: "Guntersville|AL", speciesId: "grass_carp",
            presence: .present,
            basis: [regionalFauna("Introduced and stocked in Alabama waters for aquatic "
                                + "vegetation control.", strength: .strong)],
            note: "Present through stocking. Whether the population is triploid, naturally "
                + "reproducing, or both is unresolved, and it changes what age structure "
                + "to expect.",
            abundanceKnown: false),

        WaterbodyPresence(
            waterbodyId: "Guntersville|AL", speciesId: "common_carp",
            presence: .present,
            basis: [regionalFauna("Cyprinus carpio is established throughout Alabama and "
                                + "the Tennessee River drainage.", strength: .strong)],
            note: nil, abundanceKnown: false),

        WaterbodyPresence(
            waterbodyId: "Guntersville|AL", speciesId: "longnose_gar",
            presence: .present,
            basis: [regionalFauna("Lepisosteus osseus is widely distributed in Alabama "
                                + "waters including the Tennessee River.", strength: .strong)],
            note: nil, abundanceKnown: false),

        WaterbodyPresence(
            waterbodyId: "Guntersville|AL", speciesId: "spotted_gar",
            presence: .present,
            basis: [regionalFauna("Lepisosteus oculatus occurs in Alabama; Tennessee River "
                                + "drainage distribution described.")],
            note: "Distribution within the drainage is patchier than longnose gar, and "
                + "reservoir-level abundance is not established.",
            abundanceKnown: false),

        WaterbodyPresence(
            waterbodyId: "Guntersville|AL", speciesId: "bigmouth_buffalo",
            presence: .unknown,
            basis: [regionalFauna("Ictiobus cyprinellus is recorded in Alabama, but "
                                + "reservoir-level occurrence in Guntersville is not "
                                + "established by these sources.", strength: .weak)],
            note: "The plan warns against assuming Wisconsin-style bigmouth dominance "
                + "transfers here. Until a modern Guntersville survey says otherwise this "
                + "stays unknown — targeting it would be inventing a fishery.",
            abundanceKnown: false),

        WaterbodyPresence(
            waterbodyId: "Guntersville|AL", speciesId: "black_buffalo",
            presence: .unknown,
            basis: [regionalFauna("Ictiobus niger is recorded in the drainage but is the "
                                + "least common of the three and is routinely "
                                + "misidentified as smallmouth buffalo.", strength: .weak)],
            note: "Even a positive record would be unreliable at species level without "
                + "verification — the identification problem affects presence and habitat "
                + "accounts alike.",
            abundanceKnown: false),

        // Explicitly recorded as unknown rather than omitted. An absent row reads
        // as an oversight; this reads as a decision, and it is the decision the
        // plan asks for.
        WaterbodyPresence(
            waterbodyId: "Guntersville|AL", speciesId: "alligator_gar",
            presence: .unknown,
            basis: [],
            note: "No reliable modern evidence of presence in Guntersville has been "
                + "located. The plan says not to include it as a target unless such "
                + "evidence exists. It has no species model, and this row exists so its "
                + "exclusion is visible rather than accidental.",
            abundanceKnown: false),
    ]
}

// MARK: - The join

extension SpeciesKnowledgeBase {

    /// A species model paired with whether it belongs in this water.
    struct Available: Identifiable {
        var id: String { knowledge.speciesId }
        let knowledge: SpeciesKnowledge
        /// nil when the lake has no presence record for this species — which is
        /// different from a record saying `absent`.
        let presence: WaterbodyPresence?

        /// Whether a later phase may rank shoreline for this species here.
        /// Requires an affirmative presence record; `unknown` is not a yes.
        var isTargetable: Bool { presence?.presence == .present }

        /// Why not, when not — for a UI that has to explain an empty list.
        var exclusionReason: String? {
            guard !isTargetable else { return nil }
            switch presence?.presence {
            case .absent:  return "Not present in this water"
            case .unknown: return presence?.note ?? "Presence not established"
            case .present: return nil
            case nil:      return "This water has not been assessed for this species"
            }
        }
    }

    /// Every modelled species, with its presence in this water attached.
    ///
    /// Returns them all rather than filtering, so a caller can show what was
    /// considered and excluded. Filtering silently is how a species disappears
    /// without anyone noticing it was dropped.
    static func available(in waterbodyId: String) -> [Available] {
        all.map { Available(knowledge: $0,
                            presence: WaterbodySpeciesRegistry.presence(of: $0.speciesId,
                                                                       in: waterbodyId)) }
    }

    /// Only the species a later phase may act on here.
    static func targetable(in waterbodyId: String) -> [Available] {
        available(in: waterbodyId).filter(\.isTargetable)
    }
}
