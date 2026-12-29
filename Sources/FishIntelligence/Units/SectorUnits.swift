//
//  SectorUnits.swift
//  Sector — measurement presentation
//
//  One place that turns stored values into what a US user reads.
//
//  THE RULE. Geospatial and scientific values are STORED in their native units —
//  metres, square metres, °C where a source reports °C — because that is what
//  the sources publish, what the maths wants, and what keeps provenance
//  meaningful. Presentation is a separate concern and happens here. No view
//  performs its own conversion, because ad-hoc conversion is how a lake ends up
//  quoting two different depths for the same water.
//
//  Nothing in this file mutates stored data. It formats and returns strings, or
//  returns converted Doubles for a caller that needs one.
//
//  Debug surfaces can ask for the raw value alongside the display value; that is
//  what `debugAnnotated` is for.
//

import Foundation

enum SectorUnits {

    /// Where a number is going. Picks the sensible unit AND the sensible
    /// precision — a shoreline length of "656.168 ft" is not more accurate than
    /// "656 ft", it is just harder to read.
    enum Style {
        /// Rounded for a tile or a row.
        case display
        /// A little more precision, for a detail sheet.
        case detail
        /// Everything, for a developer.
        case diagnostic
    }

    // MARK: - Distance

    /// Metres → feet or miles, whichever suits the magnitude.
    ///
    /// The crossover is a quarter mile. Below it people think in feet ("about
    /// 200 feet off the bank"); above it they think in miles ("two miles up the
    /// creek"). Quoting 6,000 ft is technically right and reads as noise.
    static let feetPerMetre = 3.280839895
    static let metresPerMile = 1609.344
    static let distanceCrossoverMetres = 402.336      // ¼ mile

    static func distance(metres: Double?, style: Style = .display) -> String {
        guard let m = metres else { return "—" }
        if m < distanceCrossoverMetres {
            let ft = m * feetPerMetre
            switch style {
            case .display:    return "\(Int(ft.rounded())) ft"
            case .detail:     return String(format: "%.0f ft", ft)
            case .diagnostic: return String(format: "%.1f ft (%.1f m)", ft, m)
            }
        }
        let mi = m / metresPerMile
        switch style {
        case .display:    return mi < 10 ? String(format: "%.1f mi", mi)
                                         : "\(Int(mi.rounded())) mi"
        case .detail:     return String(format: "%.2f mi", mi)
        case .diagnostic: return String(format: "%.2f mi (%.0f m)", mi, m)
        }
    }

    /// Always feet, whatever the magnitude — for a value a reader compares
    /// against other feet, like a segment's offshore extent.
    static func feet(metres: Double?, style: Style = .display) -> String {
        guard let m = metres else { return "—" }
        let ft = m * feetPerMetre
        switch style {
        case .display, .detail: return "\(Int(ft.rounded())) ft"
        case .diagnostic:       return String(format: "%.1f ft (%.1f m)", ft, m)
        }
    }

    static func miles(metres: Double?, style: Style = .display) -> String {
        guard let m = metres else { return "—" }
        let mi = m / metresPerMile
        switch style {
        case .display:    return String(format: "%.1f mi", mi)
        case .detail:     return String(format: "%.2f mi", mi)
        case .diagnostic: return String(format: "%.2f mi (%.0f m)", mi, m)
        }
    }

    // MARK: - Area

    static let sqFeetPerSqMetre = 10.763910417
    static let sqMetresPerAcre = 4046.8564224

    /// Square metres → square feet or acres.
    ///
    /// Crosses over at a quarter acre, for the same reason distance crosses at a
    /// quarter mile: a littoral polygon of "594,000 sq ft" means nothing, and
    /// "13.6 acres" is a size anyone who fishes can picture.
    static func area(squareMetres: Double?, style: Style = .display) -> String {
        guard let m2 = squareMetres else { return "—" }
        if m2 < sqMetresPerAcre / 4 {
            let ft2 = m2 * sqFeetPerSqMetre
            return style == .diagnostic
                ? String(format: "%.0f sq ft (%.0f m²)", ft2, m2)
                : "\(Int(ft2.rounded())) sq ft"
        }
        let acres = m2 / sqMetresPerAcre
        switch style {
        case .display:    return String(format: "%.1f acres", acres)
        case .detail:     return String(format: "%.2f acres", acres)
        case .diagnostic: return String(format: "%.2f acres (%.0f m²)", acres, m2)
        }
    }

    // MARK: - Depth

    /// Depth is always feet in US inland water — nobody sounds a reservoir in
    /// metres — even though the charts publish metres.
    static func depth(metres: Double?, style: Style = .display) -> String {
        guard let m = metres else { return "—" }
        let ft = m * feetPerMetre
        switch style {
        case .display:    return "\(Int(ft.rounded())) ft"
        case .detail:     return String(format: "%.1f ft", ft)
        case .diagnostic: return String(format: "%.1f ft (%.2f m)", ft, m)
        }
    }

    // MARK: - Temperature

    static func celsiusToFahrenheit(_ c: Double) -> Double { c * 9 / 5 + 32 }
    static func fahrenheitToCelsius(_ f: Double) -> Double { (f - 32) * 5 / 9 }

    /// A value already in °F — most of the Conditions pipeline.
    static func temperature(fahrenheit: Double?, style: Style = .display) -> String {
        guard let f = fahrenheit else { return "—" }
        switch style {
        case .display:    return "\(Int(f.rounded()))°F"
        case .detail:     return String(format: "%.1f°F", f)
        case .diagnostic: return String(format: "%.1f°F (%.1f°C)", f, fahrenheitToCelsius(f))
        }
    }

    /// A value stored in °C — a USGS 00010 reading, or a literature threshold,
    /// which is published in °C almost without exception.
    static func temperature(celsius: Double?, style: Style = .display) -> String {
        guard let c = celsius else { return "—" }
        return temperature(fahrenheit: celsiusToFahrenheit(c), style: style)
    }

    /// A °C range, as °F — the shape most spawning windows arrive in.
    static func temperatureRange(celsius lower: Double?, _ upper: Double?,
                                 style: Style = .display) -> String {
        switch (lower, upper) {
        case let (l?, u?):
            let lf = celsiusToFahrenheit(l), uf = celsiusToFahrenheit(u)
            let base = "\(Int(lf.rounded()))–\(Int(uf.rounded()))°F"
            return style == .diagnostic
                ? base + String(format: " (%.1f–%.1f°C)", l, u) : base
        case let (l?, nil): return "above \(temperature(celsius: l, style: style))"
        case let (nil, u?): return "below \(temperature(celsius: u, style: style))"
        default:            return "—"
        }
    }

    // MARK: - Water

    /// Discharge. Already cfs throughout the pipeline; this exists so no view
    /// hand-rolls the thousands separator.
    static func flow(cfs: Double?, style: Style = .display) -> String {
        guard let v = cfs else { return "—" }
        let n = NumberFormatter()
        n.numberStyle = .decimal
        n.maximumFractionDigits = v < 100 ? 1 : 0
        let s = n.string(from: NSNumber(value: v)) ?? "\(Int(v))"
        return "\(s) cfs"
    }

    /// Reservoir pool or gage height. Already feet.
    static func elevation(feet: Double?, style: Style = .display) -> String {
        guard let ft = feet else { return "—" }
        switch style {
        case .display:            return String(format: "%.1f ft", ft)
        case .detail, .diagnostic: return String(format: "%.2f ft", ft)
        }
    }

    /// Rainfall. Already inches.
    static func rainfall(inches: Double?, style: Style = .display) -> String {
        guard let inches else { return "—" }
        if inches < 0.01 && inches > 0 { return "trace" }
        return String(format: style == .display ? "%.2f\"" : "%.3f\"", inches)
    }

    /// Wind. Already mph.
    static func speed(mph: Double?, style: Style = .display) -> String {
        guard let v = mph else { return "—" }
        return style == .display ? "\(Int(v.rounded())) mph" : String(format: "%.1f mph", v)
    }

    // MARK: - Debug

    /// "656 ft · 200.0 m" — for a developer surface that has to show both.
    /// Never used in user-facing copy.
    static func debugAnnotated(_ display: String, raw: Double?, rawUnit: String) -> String {
        guard let raw else { return display }
        return "\(display) · \(String(format: "%.2f", raw)) \(rawUnit)"
    }
}
