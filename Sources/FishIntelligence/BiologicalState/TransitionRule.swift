//
//  TransitionRule.swift
//  Sector — Fish Intelligence, Phase 5.2
//
//  What the evidence actually licenses the engine to compute.
//
//  A verified relationship is not an evaluable rule. Wrenn verified that
//  smallmouth buffalo spawn in Wheeler Reservoir around 59–62°F in mid-April.
//  That sentence supports "the water is in the band where the run has been
//  seen". It does not support "spawning begins at 59.0°F", and the difference
//  between those two readings is the difference between this file and a
//  fabricated threshold.
//
//  So a transition does not carry a number. It carries RULES, and each rule
//  says which KIND of claim its source made:
//
//    OBSERVED WINDOW — a range where the thing has been seen. Soft at both
//      edges, because the edges are sampling limits, not physiology. Outside
//      the window the transition is NOT SUPPORTED; that is not the same as
//      impossible, and nothing here ever says it is.
//
//    PHYSIOLOGICAL THRESHOLD — a bound a source states AS a bound. There is
//      exactly one in this knowledge base: Swee & McCrimmon report that carp
//      spawning "did not occur below 17°C". That is a claim about the animal,
//      so it may exclude. Ranges reported as ranges never get promoted to this.
//
//    TREND REQUIREMENT — the driver must be MOVING. Adams & Parsons measured
//      autumn buffalo swimming at 72% of spring speed at the same temperature,
//      so for this species "the same temperature" is demonstrably not the same
//      animal. Trend is not a refinement; without it the value means nothing.
//
//    UNKNOWN BOUNDARY — checked, and the literature does not put the boundary
//      anywhere. The engine withholds. It does not pick the midpoint.
//
//  A transition may hold several rules of several kinds, and all must hold.
//

import Foundation

/// Which of the four claims a rule rests on.
enum BoundaryKind: String, Codable, Equatable, CaseIterable {
    case observedWindow
    case physiologicalThreshold
    case trendRequirement
    case unknownBoundary

    var label: String {
        switch self {
        case .observedWindow:        return "observed window"
        case .physiologicalThreshold: return "physiological threshold"
        case .trendRequirement:      return "trend requirement"
        case .unknownBoundary:       return "unknown boundary"
        }
    }

    /// Whether a rule of this kind can be computed at all.
    var isEvaluable: Bool { self != .unknownBoundary }
}

/// What has to be true of one driver.
enum Requirement: Equatable {
    /// A range the event has been OBSERVED in. `softEdge` is how far outside
    /// the range still counts as "on the edge of the window" rather than a
    /// clean no — because a window's edges are where sampling stopped.
    case window(low: Double, high: Double, softEdge: Double, unit: String)
    /// An edge of an observed window, used to place the states either side of
    /// it. Carries the same authority as the window it came from and no more.
    case belowWindow(Double, softEdge: Double, unit: String)
    case aboveWindow(Double, softEdge: Double, unit: String)
    /// A bound the source states as a bound. May exclude.
    case notBelow(Double, unit: String)
    case notAbove(Double, unit: String)
    /// The driver must be moving.
    case rising
    case falling
    /// Checked, and nobody has established it.
    case unknown(String)

    var kind: BoundaryKind {
        switch self {
        case .window, .belowWindow, .aboveWindow: return .observedWindow
        case .notBelow, .notAbove:                return .physiologicalThreshold
        case .rising, .falling:                   return .trendRequirement
        case .unknown:                            return .unknownBoundary
        }
    }

    var description: String {
        switch self {
        case .window(let lo, let hi, _, let u):  return "in \(fmt(lo))–\(fmt(hi))\(u)"
        case .belowWindow(let v, _, let u):      return "below \(fmt(v))\(u)"
        case .aboveWindow(let v, _, let u):      return "above \(fmt(v))\(u)"
        case .notBelow(let v, let u):            return "not below \(fmt(v))\(u)"
        case .notAbove(let v, let u):            return "not above \(fmt(v))\(u)"
        case .rising:                            return "rising"
        case .falling:                           return "falling"
        case .unknown(let why):                  return "unknown — \(why)"
        }
    }

    private func fmt(_ v: Double) -> String {
        v == v.rounded() ? String(Int(v)) : String(format: "%.1f", v)
    }
}

/// One condition on one driver, and what licenses it.
struct TransitionRule: Equatable {
    let driver: StateDriver
    let requirement: Requirement
    /// The relationship this rule reads its authority from. Must be one the
    /// transition already requires, so a rule cannot smuggle in evidence the
    /// transition has not declared.
    let relationshipId: String
    /// The source's own words, near enough to check without leaving the file.
    let source: String

    var kind: BoundaryKind { requirement.kind }
}

/// What one rule did against one set of observations.
enum RuleVerdict: Equatable {
    case satisfied
    /// Inside the soft edge of a window — neither a yes nor a no.
    case marginal(String)
    case notSatisfied(String)
    /// The boundary is unknown, or the observation is missing. Distinct from a
    /// no: a no is information.
    case unevaluable(String)

    var isBlocking: Bool { if case .satisfied = self { return false }; return true }
}

/// What all of a transition's rules did together.
enum TransitionVerdict: Equatable {
    case supported
    /// On the edge of a window. The honest answer when the evidence puts the
    /// observation where the source's own sampling ran out.
    case inTransitionWindow([String])
    /// At least one rule is definitively not met.
    case notSupported([String])
    /// At least one boundary is unknown and nothing else settles it.
    case unevaluable([String])

    var reasons: [String] {
        switch self {
        case .supported: return []
        case .inTransitionWindow(let r), .notSupported(let r), .unevaluable(let r):
            return r
        }
    }
}
