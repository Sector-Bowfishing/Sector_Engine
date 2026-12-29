//
//  CanonicalClarityLookup.swift
//  Sector: Fish Intelligence, server side
//
//  Per-bank clarity for Huntability, when a caller has it. nil on
//  `HuntabilityConditions` (the shipped behaviour) means one lake-wide number.
//
//  The iPhone builds this by reading its Current Clarity satellite field. Here
//  the caller supplies the values: Water Clarity owns that reading, and this
//  library must not hold a second copy of it.
//
//  UNKNOWN IS NOT POOR. A bank with no current number is unknown: not muddy,
//  not clear, and never a neutral stand-in.
//

import Foundation

struct CanonicalClarityLookup: Equatable {

    enum Confidence: String, Equatable {
        case none, low, moderate, high
        var label: String { rawValue.prefix(1).uppercased() + rawValue.dropFirst() }
    }

    struct Bank: Equatable {
        let supported: Bool
        let ft: Double?
        let confidence: Confidence
        let why: String
    }

    struct Anchor: Hashable { let lat: Double; let lon: Double }

    /// Keyed by the bank's own anchor (`ShorelineSegment.anchorLat/anchorLon`).
    let banks: [Anchor: Bank]

    func bank(lat: Double, lon: Double) -> Bank {
        banks[Anchor(lat: lat, lon: lon)]
            ?? Bank(supported: false, ft: nil, confidence: .none, why: "no clarity evidence at this bank")
    }
}
