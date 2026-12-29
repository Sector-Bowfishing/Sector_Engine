//
//  TransitionEvaluator.swift
//  Sector — Fish Intelligence, Phase 5.2
//
//  Turns verified evidence plus today's lake observations into a verdict, and
//  refuses in the specific cases where the evidence does not reach.
//
//  OCCUPANCY, NOT THE INSTANT OF ENTRY. A transition's rules describe what is
//  true while the DESTINATION state holds, not the moment it is crossed. That
//  distinction matters because the engine has no memory: it sees one snapshot
//  and has to say where in the year the population is. "Entering winter" is an
//  event a snapshot cannot see; "the water is below the band where spawning
//  has been observed, and falling" is something it can.
//
//  HOW A STATE GETS RULED OUT. Most boundaries in this knowledge base are
//  unknown, so most states can never be positively identified. They can still
//  be EXCLUDED, and that is what makes the engine useful: Wrenn's 59–62°F band
//  has two edges, and a state that sits below the band is excluded when the
//  water is inside it. The edge is not a new number — it is the same number,
//  read the only other way it can be read.
//
//  Trend does the other half. At 61°F rising, every state on the cooling limb
//  is out; at 61°F falling, the spawn window is out. That is the autumn case
//  the plan warned about, and it is now refused by a rule rather than by hope.
//

import Foundation

enum TransitionEvaluator {

    /// How much slack a trend needs before it counts as movement rather than
    /// noise. A thermal model that wobbles a tenth of a degree is not a spring.
    static let trendDeadband: Double = 0.15

    // MARK: One rule

    static func evaluate(_ rule: TransitionRule,
                         in environment: [String: SegmentValue]) -> RuleVerdict {
        if case .unknown(let why) = rule.requirement {
            return .unevaluable("\(rule.driver.label): boundary not established — \(why)")
        }
        guard let observation = environment[rule.driver.rawValue],
              let value = observation.value, observation.origin.isAvailable else {
            return .unevaluable("\(rule.driver.label): no observation")
        }

        switch rule.requirement {
        case .window(let low, let high, let soft, let unit):
            if value >= low && value <= high { return .satisfied }
            if value >= low - soft && value <= high + soft {
                return .marginal("\(rule.driver.label) \(f(value))\(unit) is on the edge "
                               + "of the observed \(f(low))–\(f(high))\(unit) window")
            }
            return .notSatisfied("\(rule.driver.label) \(f(value))\(unit) is outside the "
                               + "observed \(f(low))–\(f(high))\(unit) window")

        case .belowWindow(let edge, let soft, let unit):
            // The marginal band sits OUTSIDE the window, never inside it. A
            // first pass let it straddle the edge, which made "below the band"
            // marginal at the middle of the band — so a fish squarely in the
            // spawning window read as half-way out of pre-spawn.
            if value <= edge - soft { return .satisfied }
            if value <= edge {
                return .marginal("\(rule.driver.label) \(f(value))\(unit) is at the lower "
                               + "edge of the observed window")
            }
            return .notSatisfied("\(rule.driver.label) \(f(value))\(unit) is inside or "
                               + "above the observed window, which this state sits below")

        case .aboveWindow(let edge, let soft, let unit):
            if value >= edge + soft { return .satisfied }
            if value >= edge {
                return .marginal("\(rule.driver.label) \(f(value))\(unit) is at the upper "
                               + "edge of the observed window")
            }
            return .notSatisfied("\(rule.driver.label) \(f(value))\(unit) is inside or "
                               + "below the observed window, which this state sits above")

        case .notBelow(let bound, let unit):
            return value >= bound ? .satisfied
                : .notSatisfied("\(rule.driver.label) \(f(value))\(unit) is below the "
                              + "stated bound of \(f(bound))\(unit)")

        case .notAbove(let bound, let unit):
            return value <= bound ? .satisfied
                : .notSatisfied("\(rule.driver.label) \(f(value))\(unit) is above the "
                              + "stated bound of \(f(bound))\(unit)")

        case .rising:
            if value > trendDeadband { return .satisfied }
            if value >= -trendDeadband {
                return .marginal("\(rule.driver.label) is flat, neither rising nor falling")
            }
            return .notSatisfied("\(rule.driver.label) is falling, and this state is on "
                               + "the warming limb of the year")

        case .falling:
            if value < -trendDeadband { return .satisfied }
            if value <= trendDeadband {
                return .marginal("\(rule.driver.label) is flat, neither rising nor falling")
            }
            return .notSatisfied("\(rule.driver.label) is rising, and this state is on "
                               + "the cooling limb of the year")

        case .unknown:
            return .unevaluable("unreachable")
        }
    }

    // MARK: One transition

    /// A definite NO outranks an unknown. If the water is falling, it does not
    /// matter that nobody has established where summer ends — the population is
    /// not entering a spring state, and saying "unevaluable" would throw away a
    /// fact the evidence does supply.
    static func evaluate(_ transition: StateTransition,
                         in environment: [String: SegmentValue],
                         blockedRelationships: Set<String> = []) -> TransitionVerdict {
        // Evidence is gated per TRANSITION, not per species. Common carp's
        // spawning rests on Swee & McCrimmon, which is verified; its autumn
        // rests on a seasonal claim that is not. Blocking the whole species on
        // the second throws away the first, and the first is the useful half.
        let blocked = transition.requiredRelationshipIds.filter(blockedRelationships.contains)
        if !blocked.isEmpty {
            return .unevaluable(blocked.sorted().map { "evidence not cleared: \($0)" })
        }
        guard !transition.rules.isEmpty else {
            return .unevaluable(["\(transition.id): no rules — the transition contract "
                               + "names evidence but nothing to compute with"])
        }
        var no: [String] = [], unknown: [String] = [], edge: [String] = []
        for rule in transition.rules {
            switch evaluate(rule, in: environment) {
            case .satisfied:            continue
            case .notSatisfied(let w):  no.append(w)
            case .unevaluable(let w):   unknown.append(w)
            case .marginal(let w):      edge.append(w)
            }
        }
        if !no.isEmpty      { return .notSupported(no) }
        if !unknown.isEmpty { return .unevaluable(unknown) }
        if !edge.isEmpty    { return .inTransitionWindow(edge) }
        return .supported
    }

    // MARK: One state

    /// Whether a species is in a state, on this evidence and these readings.
    enum Occupancy: Equatable {
        /// Every rule for holding this state is met.
        case supported
        /// On the edge of the window that defines it.
        case marginal
        /// A rule is definitively violated. This is the useful one — most
        /// states in this knowledge base can only ever be ruled OUT.
        case excluded
        /// A boundary nobody has established. Cannot be confirmed OR ruled out.
        case indeterminate
    }

    struct StateAssessment: Equatable {
        let state: BiologicalState
        let occupancy: Occupancy
        let verdict: TransitionVerdict
        /// The transition whose rules were read, so a resolution can name it.
        let transitionId: String?
    }

    static func assess(_ state: BiologicalState,
                       in model: SpeciesStateModel,
                       environment: [String: SegmentValue],
                       blockedRelationships: Set<String> = []) -> StateAssessment {
        let inbound = model.transitions.filter { $0.to == state }
        guard !inbound.isEmpty else {
            return StateAssessment(state: state, occupancy: .indeterminate,
                                   verdict: .unevaluable(["no transition enters \(state.label)"]),
                                   transitionId: nil)
        }
        // Best verdict across the ways in: a state reachable two ways is held
        // if either way's conditions hold.
        var best: (TransitionVerdict, String)?
        for t in inbound {
            let v = evaluate(t, in: environment, blockedRelationships: blockedRelationships)
            if best == nil || rank(v) > rank(best!.0) { best = (v, t.id) }
        }
        let (verdict, transitionId) = best!
        let occupancy: Occupancy
        switch verdict {
        case .supported:           occupancy = .supported
        case .inTransitionWindow:  occupancy = .marginal
        case .notSupported:        occupancy = .excluded
        case .unevaluable:         occupancy = .indeterminate
        }
        return StateAssessment(state: state, occupancy: occupancy,
                               verdict: verdict, transitionId: transitionId)
    }

    private static func rank(_ v: TransitionVerdict) -> Int {
        switch v {
        case .supported:          return 4
        case .inTransitionWindow: return 3
        case .unevaluable:        return 2
        case .notSupported:       return 1
        }
    }

    private static func f(_ v: Double) -> String {
        v == v.rounded() ? String(Int(v)) : String(format: "%.1f", v)
    }
}
