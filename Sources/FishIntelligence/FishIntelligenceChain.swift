//
//  FishIntelligenceChain.swift
//  Sector: Fish Intelligence, server side
//
//  The pure half of the iPhone's `FishIntelMapModel`: which species answers
//  tonight, the per-bank recommendation, and the 0...1 values the map paints.
//  Moved unchanged from iOS_Sector `Sector/FishIntel/MapStyle/FishIntelMapModel.swift`
//  (see PORT.md for the commit). The one difference: the date is a parameter
//  instead of `Date()`, so the same inputs always give the same answer.
//
//  Nothing in the customer server calls this yet.
//

import Foundation
import SectorEngine

enum FishIntelligenceChain {

    /// Tonight's rating for one stretch of bank, 0…1, or nil where Sector
    /// could not place the habitat.
    ///
    /// The attraction percentile — where this bank ranks among the lake's
    /// placeable habitat that can be hunted (solid mat is left out; see
    /// `SectorIntelligence.rankedAmongHuntable`) — damped by tonight's
    /// conditions, so a rough night
    /// cools the whole lake instead of leaving it looking like a good one.
    /// Raised to 1.35 so the field has hot spots rather than a lake of
    /// middling green: a percentile is uniform by construction, and averaged
    /// over a cove it regresses to the middle of the scale.
    ///
    /// CONDITIONS CAN TAKE THE HEAT ALL THE WAY OUT. They used to scale it
    /// between 0.4 and 1, so a bank capped as unworkable — a solid mat, a
    /// whitecapped shore — still kept 40% of its habitat and glowed yellow
    /// over water nobody can hunt. Poor (below 25) is now cold whatever the
    /// habitat, and Good or better (80+) keeps all of it.
    /// Unsafe is cold: there is no habitat argument that answers it. In
    /// conditions-only mode there is no habitat to rank, and the rating is
    /// how workable the bank is, which is what that mode's areas mean.
    static func answerValue(_ r: SegmentRecommendation, conditionsOnly: Bool) -> Double? {
        let conditions = conditionsFactor(r)
        switch r.recommendation {
        case .unsafeTonight:  return 0
        case .habitatUnknown: return conditionsOnly ? conditions : nil
        default:
            if conditionsOnly { return conditions }
            let habitat = r.attraction.percentile ?? r.attraction.relativeSignal
            return pow(habitat, 1.35) * conditions
        }
    }

    /// Tonight's workability, 0…1: Poor (25 and under) is 0, Good or better
    /// (80+) is 1. The same factor the answer is damped by, so the Conditions
    /// view shows exactly what tonight did to the Answer.
    static func conditionsFactor(_ r: SegmentRecommendation) -> Double {
        min(1, max(0, (Double(r.huntability.score) - 25) / 55))
    }

    /// Where the fish live, with tonight left out: the lake-wide habitat rank
    /// (mat included — a mat is habitat even when nobody can hunt it), with
    /// the answer's 1.35 lift so the two views share a contrast. Nil where
    /// Sector could not place the habitat, which the field paints grey.
    static func habitatValue(_ r: SegmentRecommendation) -> Double? {
        guard r.recommendation != .habitatUnknown,
              let p = r.lakeWideHabitat.percentile else { return nil }
        return pow(p, 1.35)
    }

    /// How workable the bank is tonight, whatever lives there, spread over
    /// the dashboard's bands: Poor (under 50) in the blues, Fair (50) at the
    /// blue-green turn, Good (65) yellow-green, Prime (80) orange, red past
    /// 90. Unsafe is 0, as it is in the answer.
    ///
    /// NOT THE ANSWER'S DAMPING FACTOR. That one is flat from 80 up by design
    /// — Good or better keeps all of a bank's habitat — and an 8 mph night on
    /// Guntersville put 4,638 of 6,504 banks at the top of it: drawn as-is
    /// the view was a solid red lake with nothing to read in it. This is the
    /// score itself, spread across the scale the rest of the app uses.
    static func conditionsValue(_ r: SegmentRecommendation) -> Double {
        r.recommendation == .unsafeTonight
            ? 0 : min(1, max(0, (Double(r.huntability.score) - 23) / 68))
    }

    /// How much haze: clear where Sector is as sure as it gets, fog where it
    /// is least sure.
    ///
    /// MODERATE IS CLEAR. It is the baseline on this lake — no bank reached
    /// high on the night this was built, 5,771 of 6,504 were moderate — and
    /// hazing it laid one even fog over the whole map, which says nothing
    /// about where to doubt it.
    static func confidenceValue(_ r: SegmentRecommendation) -> Double {
        r.confidence.overall == .low ? 1 : 0
    }

    /// ASKS EVERY SPECIES SECTOR MODELS, not just the first one.
    ///
    /// Resolution stays strict, per the Phase 8 brief — a permissively
    /// resolved state never reaches the map.
    ///
    /// This used to name `SmallmouthBuffaloSpawnModel.speciesId` twice, so
    /// even after `AttractionModelRegistry` existed and a grass carp model was
    /// written, nothing ever asked for it. The twelve-month check made the
    /// cost obvious: one month of the year had a habitat answer and the other
    /// eleven fell through to conditions-only, all naming the same creek with
    /// no reason attached.
    ///
    /// Species are tried in registry order and the FIRST whose biological
    /// state resolves AND whose model covers that state wins. No blending, no
    /// scoring two species and picking the higher number — that would be a
    /// comparison across incommensurable habitat models, which is the same
    /// mistake as averaging attraction with huntability.
    static func buildIntelligence(segments: [ShorelineSegment],
                                              tributaries: [Tributary],
                                              conditions: HuntabilityConditions,
                                              waterbodyId: String,
                                              preferring preference: String? = nil,
                                              lakeEnvironment env: [String: SegmentValue]? = nil,
                                              findingAlternatives: Bool = true,
                                              on date: Date = Date())
    -> [SegmentRecommendation]? {
        let context = AttractionContext(tributaries: Dictionary(
            uniqueKeysWithValues: tributaries.map { ($0.id, $0) }))
        let hunt = HuntabilityEngine.assess(segments: segments, conditions: conditions)
        let environment = env ?? lakeEnvironment(conditions, on: date)

        /// One species' answer, from the registry rows it is allowed.
        func answer(_ species: String,
                    specs: [ResolvedAttractionModelSpec]) -> [SegmentRecommendation]? {
            let state = BiologicalStateEngine.resolve(
                speciesId: species,
                waterbodyId: waterbodyId, on: date,
                lakeEnvironment: environment, mode: .live,
                strictness: .requireExclusion)
            // The engine decides whether the state — resolved or a covered
            // transition window — is one this model may answer for. Deciding
            // it here and handing `rank` a manufactured `.resolved` would be
            // laundering a window into a certainty, which is the one thing
            // this layer must never do.
            guard case .ranked(let ranking) = AttractionEngine.rank(
                    speciesId: species, segments: segments,
                    state: state, context: context, specs: specs)
            else { return nil }
            // Provenance is OPTIONAL, and demanding it here silently discarded
            // half the year. A ranking built on unseparated candidates — "it
            // is one of these and one model covers all of them" — has no
            // transition to cite, so `state.provenance` is nil and a
            // `let provenance = …` guard threw the whole answer away. What the
            // user is owed there is the candidate list, which `state` carries
            // and `SectorIntelligence` reports.
            return SectorIntelligence.recommend(ranking: ranking, huntability: hunt,
                                                segments: segments,
                                                stateProvenance: state.provenance,
                                                findingAlternatives: findingAlternatives)
        }

        // Pinned to a group — or to one species, which is a group of one.
        if let preference {
            let members = SpeciesGroup.group(preference)?.members ?? [preference]
            return merged(members.compactMap { answer($0, specs: AttractionModelRegistry.all) })
        }
        // THE AUTOMATIC CHOICE: the first registry row that answers ON ITS OWN,
        // in priority order — a spawning run before a seasonal pattern before
        // a year-round association. One row at a time, so a species' later
        // year-round row cannot jump the queue through its earlier seasonal
        // row: the year-round rows sit after the gar on purpose.
        for spec in AttractionModelRegistry.all {
            guard let found = answer(spec.speciesId, specs: [spec]) else { continue }
            // Then answered as the menu names it — "Tonight: Gar" is both gar.
            guard let group = SpeciesGroup.group(containing: spec.speciesId),
                  group.members.count > 1 else { return found }
            let others = group.members.filter { $0 != spec.speciesId }
                .compactMap { answer($0, specs: AttractionModelRegistry.all) }
            return merged([found] + others)
        }
        return nil
    }

    /// A group's answer: each bank taken from the member that rates it
    /// highest, so "Gar" is the backwater where spotted gar are AND the open
    /// bank where longnose are. Each member was already ranked among its own
    /// huntable water; the comparison is of those percentiles, a placeable
    /// reading always beating none.
    ///
    /// ONE FISH, ONE TENTH. Taking the better percentile made a bank Prime
    /// when EITHER gar had it in its top tenth, and the two share almost no
    /// water — 7 of some 600 Prime banks on Guntersville — so "Gar" came out
    /// with nearly a fifth of the lake Prime, twice what any one fish shows,
    /// and its top area was twelve miles of longnose channel at the far end
    /// of the lake. The menu offers "Gar" as one fish, so it is ranked as one:
    /// banks in the order of the better member's own percentile, Prime again
    /// the top tenth of that order. Both axes are recounted — the rank among
    /// huntable water, and the lake-wide one the Habitat view draws — so they
    /// keep the relation a single species' axes have.
    static func merged(_ answers: [[SegmentRecommendation]])
    -> [SegmentRecommendation]? {
        guard let first = answers.first else { return nil }
        guard answers.count > 1 else { return first }
        var best: [String: SegmentRecommendation] = [:]
        for recs in answers {
            for r in recs {
                if let current = best[r.segmentId],
                   (current.attraction.percentile ?? -1) >= (r.attraction.percentile ?? -1) {
                    continue
                }
                best[r.segmentId] = r
            }
        }
        let picked = first.map { best[$0.segmentId] ?? $0 }

        func recounted(_ pool: [SegmentAttraction]) -> [String: SegmentAttraction] {
            Dictionary(uniqueKeysWithValues: AttractionEngine.rankByPercentile(
                pool.filter { $0.percentile != nil }, by: { $0.percentile ?? 0 })
                .map { ($0.segmentId, $0) })
        }
        let lakeWide = recounted(picked.map(\.lakeWideHabitat))
        // Solid mat stays out of the huntable pool, as it does for one fish.
        let huntable = recounted(picked.filter { !$0.huntability.isUnworkable }
            .map(\.attraction))
        return picked.map { rec in
            let habitat = lakeWide[rec.segmentId] ?? rec.lakeWideHabitat
            let attraction = huntable[rec.segmentId] ?? habitat
            let reranked = attraction != habitat
            var out = SectorIntelligence.recommend(
                attraction: attraction, huntability: rec.huntability,
                stateProvenance: rec.stateProvenance, rankedAmongHuntable: reranked)
            if reranked { out.habitat = habitat }
            return out
        }
    }

    /// The half of the answer that does not need a biological state.
    ///
    /// `HuntabilityEngine.assess` takes conditions and geometry and nothing
    /// else — no species, no season — so it works every night of the year.
    /// This runs it and marks the habitat half as an explicit refusal rather
    /// than a low score, which is what `AttractionBand.insufficientEvidence`
    /// is for.
    static func conditionsOnlyIntelligence(segments: [ShorelineSegment],
                                                       conditions: HuntabilityConditions)
    -> [SegmentRecommendation] {
        SectorIntelligence.conditionsOnly(
            huntability: HuntabilityEngine.assess(segments: segments, conditions: conditions),
            speciesId: SmallmouthBuffaloSpawnModel.speciesId,
            state: .indeterminate)
    }

    /// Why there is no habitat answer tonight, IN WORDS FOR A PERSON ON THE
    /// WATER.
    ///
    /// `WithheldReason.summary` and `.remedy` are research-facing and were
    /// reaching the panel verbatim — "No source places the boundary between:
    /// Fall transition, Summer feeding, Winter Find a source that places this
    /// boundary in a comparable system. Do not interpolate one." Two sentences
    /// run together, and both of them addressed to whoever maintains the
    /// evidence base rather than to a bowfisher deciding where to launch.
    ///
    /// They stay exactly as they are, for the diagnostics sheet, which is who
    /// they were written for. This is what the map says: the window, the
    /// actual water, and what is on screen instead.
    static func habitatUnavailableCopy(conditions: HuntabilityConditions,
                                                   species: String? = nil,
                                                   options: [SpeciesAnswerOption] = [])
    -> String {
        guard let tempF = conditions.waterTempF else {
            return "No water temperature for this lake yet, so Sector cannot tell what "
                 + "the fish are doing. These are the most workable banks tonight."
        }
        // THE TEMPERATURE IS THE POINT, NOT DECORATION. It is the input the
        // whole habitat half turns on, and a refusal that does not say what
        // the water is reads as an app that has stopped working rather than
        // as a lake sitting between two published windows.
        let water = "The water is \(Int(tempF.rounded()))°F"
        // Pinned to one species that cannot answer: say which, and say who can.
        if let species, let row = options.first(where: { $0.groupId == species }) {
            let others = options.filter { $0.answersTonight }
            let alt = others.isEmpty ? ""
                : " Sector can read " + list(others.map(\.commonName).map { $0.lowercased() })
                + " tonight."
            return "\(water). No habitat reading for \(row.commonName.lowercased()) "
                 + "tonight — "
                 + "\(row.refusal.isEmpty ? "the season could not be established" : lowerFirst(row.refusal))."
                 + "\(alt) These are the most workable banks."
        }
        // Nothing at all could answer. Name what Sector tried, so quiet reads
        // as a known gap rather than a broken screen.
        let tried = options.map(\.commonName).map { $0.lowercased() }
        if tried.isEmpty {
            return "\(water). No habitat model answers tonight. These are the most "
                 + "workable banks."
        }
        return "\(water), and Sector could not place \(list(tried)) at it — for each "
             + "of them the season sits where no source draws a boundary. These are "
             + "the most workable banks."
    }

    private static func list(_ items: [String]) -> String {
        switch items.count {
        case 0:  return ""
        case 1:  return items[0]
        case 2:  return "\(items[0]) or \(items[1])"
        default: return items.dropLast().joined(separator: ", ") + " or \(items.last!)"
        }
    }

    private static func lowerFirst(_ s: String) -> String {
        s.isEmpty ? s : s.prefix(1).lowercased() + s.dropFirst()
    }

    /// The research-facing refusal, for the diagnostics sheet.
    ///
    /// Reports EVERY species with a model rather than smallmouth buffalo's
    /// alone. The old version named one species and then asserted it was "the
    /// only state Sector models", which stopped being true the day the
    /// registry landed and would have gone on reassuring a developer that a
    /// six-model engine had one model.
    static func stateRefusal(conditions: HuntabilityConditions,
                                         waterbodyId: String,
                                         on date: Date = Date()) -> String {
        var seen: Set<String> = []
        var lines: [String] = []
        for spec in AttractionModelRegistry.all where !seen.contains(spec.speciesId) {
            seen.insert(spec.speciesId)
            let name = SpeciesKnowledgeBase.species(spec.speciesId)?.commonName
                ?? spec.speciesId
            let state = BiologicalStateEngine.resolve(
                speciesId: spec.speciesId, waterbodyId: waterbodyId, on: date,
                lakeEnvironment: lakeEnvironment(conditions, on: date), mode: .live,
                strictness: .requireExclusion)
            if case .withheld(let why) = state {
                lines.append("\(name): \(why.summary) \(why.remedy)")
            } else {
                lines.append("\(name): state resolved, but no habitat model covers it")
            }
        }
        return lines.joined(separator: "\n")
    }

    /// The lake-scale drivers Sector CAN supply, and nothing else.
    ///
    /// This used to loop `StateDriver.allCases` and write `value: 0,
    /// origin: .modelled("lake-wide")` into every one of them, then overwrite
    /// two. Eleven drivers, nine of them invented. It was not a placeholder
    /// that sat harmlessly unread either: `TransitionEvaluator` reads a zero
    /// trend as "flat", so a fabricated `tributaryFlowTrend` of 0.0 satisfied
    /// Hessler's `.falling` rule and put the lake in a migration state in
    /// August on the strength of a number nobody measured.
    ///
    /// Three of the eleven are ARITHMETIC and are therefore exact: day of
    /// year, photoperiod, and whether photoperiod is lengthening. They are not
    /// measurements and they cannot be unavailable. They are also load-bearing
    /// — Snedden names increasing photoperiod alongside temperature as what
    /// initiates spotted gar spawning, and Hawthorne reports longnose gar
    /// spawning in December in Florida spring water that barely changes
    /// temperature at all, so photoperiod is the only cue that survives there.
    ///
    /// Everything else is omitted unless a caller passes it. An omitted driver
    /// makes the transitions that need it unevaluable and leaves the rest
    /// alone, which is what the per-transition gate in `BiologicalStateEngine`
    /// is for.
    static func lakeEnvironment(
        _ c: HuntabilityConditions,
        on date: Date = Date(),
        latitude: Double = LakeEvidenceFrame.guntersville.latitude,
        longitude: Double = referenceLongitude,
        supplied: [StateDriver: SegmentValue] = [:]) -> [String: SegmentValue] {

        var env: [String: SegmentValue] = [:]

        func put(_ d: StateDriver, _ value: Double, unit: String,
                 origin: ObservationOrigin, quality: Double,
                 uncertainty: Double? = nil) {
            env[d.rawValue] = SegmentValue(variable: d.rawValue, value: value, unit: unit,
                                           origin: origin, coverage: .lakeWide,
                                           quality: quality, uncertainty: uncertainty)
        }

        // NO TEMPERATURE MEANS NO TEMPERATURE. Leaving these out makes the
        // state engine withhold and the map say why, which is the honest
        // outcome; supplying a placeholder would put a number in front of a
        // rule that exists to decide on numbers.
        //
        // THE LEVEL AND THE SLOPE ARE NOT THE SAME CLAIM, so they do not carry
        // the same quality. The 2026-09-23 recalibration replaced the air-only
        // EWMA with a surface energy balance (absorbed shortwave, evaporative
        // loss, thermal mass, freeze floor) fit on 17 USGS lake gauges. It is a
        // LEVEL correction, and the two numbers move differently because of it.
        //
        // Quality is the measured fraction of held-out lake-days the model
        // lands inside the band width the state rules actually test — 3 °F at
        // the tightest (Wrenn's 59–62 °F buffalo window) out to 20 °F (spotted
        // gar's 59–79 °F), so ~4 °F is the honest middle. On warm-temperate
        // held-out lakes that is 77% of days, against 46% for the old model —
        // which is where the old 0.55 came from, and why it does not survive
        // the recalibration.
        if let t = c.waterTempF {
            put(.waterTempF, t, unit: "F",
                origin: .modelled("surface energy balance, 17-gauge calibration"),
                quality: 0.75, uncertainty: 3.4)
        }
        // The slope keeps 0.55. Measured against the same gauges, the 3-day
        // trend the engine reads agrees with the real lake's DIRECTION on 82%
        // of moving days — and that is 82% for BOTH models. Fixing the level
        // did not make the lake's direction easier to call; above 0.3 °F/day it
        // is fractionally worse (86% new, 88% old). A number that did not
        // improve does not get a better score because the one beside it did.
        if let trend = c.waterTempTrendFPerDay {
            put(.waterTempTrend, trend, unit: "F/day",
                origin: .modelled("3-day slope of the energy-balance model"),
                quality: 0.55, uncertainty: 0.77)
        }

        // Arithmetic. Exact, free, and never unavailable.
        put(.dayOfYear, Double(dayOfYear(date)), unit: "day",
            origin: .derived("calendar arithmetic"), quality: 1.0)
        let today = daylightHours(on: date, latitude: latitude, longitude: longitude)
        if let today {
            put(.photoperiodHours, today, unit: "h",
                origin: .derived("solar geometry"), quality: 1.0)
            // Per day, from a week's separation rather than yesterday's: at
            // the solstices the day-to-day change is under a second and rounds
            // into noise, which would read as "not lengthening" in exactly the
            // months a photoperiod rule is asked about.
            let weekAgo = date.addingTimeInterval(-7 * 86_400)
            if let then = daylightHours(on: weekAgo, latitude: latitude,
                                        longitude: longitude) {
                put(.photoperiodTrend, (today - then) / 7, unit: "h/day",
                    origin: .derived("solar geometry"), quality: 1.0)
            }
        }

        for (driver, value) in supplied { env[driver.rawValue] = value }
        return env
    }

    /// Guntersville's approximate longitude. Only used to place solar noon; a
    /// day's LENGTH does not depend on it, so a degree either way is immaterial
    /// and a per-lake value is not worth carrying for this.
    static let referenceLongitude = -86.29

    static func dayOfYear(_ date: Date) -> Int {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(identifier: "America/Chicago") ?? .current
        return cal.ordinality(of: .day, in: .year, for: date) ?? 1
    }

    /// Hours between sunrise and sunset. nil above the Arctic circle on a day
    /// with no sunrise, which Sector has no lakes in and should still not
    /// pretend about.
    static func daylightHours(on date: Date, latitude: Double,
                                          longitude: Double) -> Double? {
        let e = Astronomy.sunEvents(on: date, lat: latitude, lon: longitude)
        guard let rise = e.sunrise, let set = e.sunset else { return nil }
        return set.timeIntervalSince(rise) / 3_600
    }
}
