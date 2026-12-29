//
//  RecommendationClass.swift
//  Sector — Fish Intelligence, Phase 8 (Sector Intelligence)
//
//  What to tell someone, given two answers that must not be averaged.
//
//  WHY NOT Prime / Good / Fair / Poor. The obvious move is to reuse the band
//  words the two axes already use, and it is wrong, because the SAME WORD
//  ALREADY MEANS TWO DIFFERENT THINGS:
//
//    Attraction "Prime"   = top decile of the PLACEABLE HABITAT ON THIS LAKE.
//                           Relative, comparative, and it moves when the lake's
//                           data changes even if the bank does not.
//    Huntability "Prime"  = 80 or better on the app's ABSOLUTE conditions
//                           scale. Nothing to do with other segments.
//
//  A combined "Prime" would be a third meaning of a word that already carries
//  two, and a reader has no way to tell which one they were handed. Worse, the
//  two are not commensurable: a percentile and a 0–100 absolute score cannot be
//  averaged into anything, and a blended number would quietly assert that they
//  can. So Phase 8 has its own vocabulary, and it is deliberately made of
//  sentences rather than grades.
//
//  THE CLASSES ARE ACTIONS, NOT SCORES. Each one says what to do and which axis
//  is driving it, because the single most useful thing this layer can do is let
//  a user tell "the fish are less likely here" from "the fish may well be here
//  and tonight is rough for shooting them". Those are opposite problems with
//  opposite responses — the first means go somewhere else, the second means go
//  another night, or find the lee.
//

import Foundation
import SectorEngine

/// What Sector recommends for one segment tonight.
enum RecommendationClass: String, Equatable, CaseIterable {
    /// Strong habitat evidence AND workable conditions.
    case startHere
    /// Strong habitat evidence, rough conditions. The fish reason is NOT
    /// demoted — this is a statement about tonight, not about the bank.
    case fishLikelyConditionsPoor
    /// Middling habitat, workable conditions. Where you go when the better
    /// water is blown out.
    case secondaryOption
    /// Easy water, weak biological reason. Explicitly NOT promoted for being
    /// easy to see into.
    case easyWaterWeakReason
    /// Neither axis is arguing for it.
    case lowPriority
    /// Not enough habitat evidence to place the segment at all. Good
    /// huntability does not substitute for it.
    case habitatUnknown
    /// A safety gate is active. Overrides presentation whatever the habitat says.
    case unsafeTonight

    var headline: String {
        switch self {
        case .startHere:                return "Start here"
        case .fishLikelyConditionsPoor: return "Fish likely — tough night for it"
        case .secondaryOption:          return "Worth a look"
        case .easyWaterWeakReason:      return "Easy water, weak reason"
        case .lowPriority:              return "Low priority"
        case .habitatUnknown:           return "Not enough habitat data"
        case .unsafeTonight:            return "Not tonight"
        }
    }

    /// The sentence that tells a user WHICH problem they have.
    var meaning: String {
        switch self {
        case .startHere:
            return "Strong habitat evidence and conditions you can work."
        case .fishLikelyConditionsPoor:
            return "The habitat evidence here is strong and has not been reduced. "
                 + "Tonight's conditions on this bank are the problem, not the fish."
        case .secondaryOption:
            return "Moderate habitat evidence and workable conditions — the water to "
                 + "take when the better habitat is unhuntable."
        case .easyWaterWeakReason:
            return "Conditions are good here, but the habitat evidence for this species "
                 + "is weak. Good visibility is not a reason to expect fish."
        case .lowPriority:
            return "Neither the habitat evidence nor tonight's conditions argue for it."
        case .habitatUnknown:
            return "Sector cannot place this segment's habitat, so it makes no "
                 + "recommendation — however good the conditions are."
        case .unsafeTonight:
            return "A safety restriction or severe weather is active. That decides it."
        }
    }

    /// Which axis a user should read first to understand this class.
    var drivenBy: RecommendationStatement.Axis {
        switch self {
        case .startHere, .lowPriority:      return .combined
        case .fishLikelyConditionsPoor:     return .huntability
        case .secondaryOption:              return .combined
        case .easyWaterWeakReason:          return .attraction
        case .habitatUnknown:               return .attraction
        case .unsafeTonight:                return .safety
        }
    }

    /// Ordering for a list. NOT a score — there is no arithmetic here, and no
    /// distance between two classes. It exists so a list can be sorted.
    var priority: Int {
        switch self {
        case .startHere:                return 0
        case .fishLikelyConditionsPoor: return 1
        case .secondaryOption:          return 2
        case .easyWaterWeakReason:      return 3
        case .lowPriority:              return 4
        case .habitatUnknown:           return 5
        case .unsafeTonight:            return 6
        }
    }
}

/// One line of the explanation, tagged with where it came from.
///
/// The tag is the requirement. A recommendation a user cannot decompose into
/// "this part is about the fish, this part is about tonight" is a black box
/// wearing a sentence.
struct RecommendationStatement: Equatable {
    enum Axis: String, Equatable {
        case attraction
        case huntability
        case safety
        /// A statement about the two together. Never a number.
        case combined
    }
    let axis: Axis
    let text: String

    var line: String { "[\(axis.rawValue)] \(text)" }
}

// MARK: - The decision matrix

/// How strong the habitat argument is. Derived from the attraction BAND, which
/// is itself a percentile among placeable segments.
enum AttractionTier: String, Equatable, CaseIterable {
    case strong        // Prime or Good
    case moderate      // Fair
    case weak          // Poor
    case unplaceable   // not enough habitat data to rank at all

    init(_ band: AttractionBand) {
        switch band {
        case .prime, .good:          self = .strong
        case .fair:                  self = .moderate
        case .poor:                  self = .weak
        case .insufficientEvidence:  self = .unplaceable
        }
    }
}

/// Whether tonight is workable here. Two tiers, cut where the app's own band
/// scheme already cuts: Poor is the only band that means "do not bother", and
/// Fair upward means "you can hunt it".
enum HuntabilityTier: String, Equatable, CaseIterable {
    case workable   // Fair, Good or Prime — score 50+
    case poor       // below 50

    init(_ band: ConditionsBand) {
        self = band == .poor ? .poor : .workable
    }
}

/// The matrix, written out rather than computed, so it can be read and argued
/// with. `testTheMatrixIsTotal` asserts every cell exists.
enum DecisionMatrix {

    static func classify(attraction: AttractionTier,
                         huntability: HuntabilityTier,
                         hasSafetyGate: Bool) -> RecommendationClass {
        // Overrides first, in the order that a person would apply them.
        //
        // Safety outranks everything, including excellent habitat: there is no
        // habitat argument that answers a severe thunderstorm warning.
        if hasSafetyGate { return .unsafeTonight }
        // Then absent habitat evidence. Good huntability must not be allowed to
        // stand in for it — this is the case the brief calls out, and it is the
        // easiest one to get wrong, because the segment LOOKS fine.
        if attraction == .unplaceable { return .habitatUnknown }

        switch (attraction, huntability) {
        case (.strong,   .workable): return .startHere
        case (.strong,   .poor):     return .fishLikelyConditionsPoor
        case (.moderate, .workable): return .secondaryOption
        case (.moderate, .poor):     return .lowPriority
        case (.weak,     .workable): return .easyWaterWeakReason
        case (.weak,     .poor):     return .lowPriority
        case (.unplaceable, _):      return .habitatUnknown
        }
    }

    /// Every cell, for the test that asserts the matrix is total and for the
    /// handoff table. Order is stable.
    static var allCells: [(AttractionTier, HuntabilityTier, RecommendationClass)] {
        AttractionTier.allCases.flatMap { a in
            HuntabilityTier.allCases.map { h in
                (a, h, classify(attraction: a, huntability: h, hasSafetyGate: false))
            }
        }
    }
}
