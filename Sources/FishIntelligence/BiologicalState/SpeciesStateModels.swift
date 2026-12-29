//
//  SpeciesStateModels.swift
//  Sector — Fish Intelligence, Phase 5 (structure) / 5.2 (rules)
//
//  Per-species state sets, transition contracts, and the rules that make them
//  computable.
//
//  State sets are NOT universal, which is why each species declares its own.
//  Grass carp in a reservoir where reproduction is doubtful should not have a
//  spawn state it can never enter; the buffalo do, because the run is the
//  defining event of their year here.
//
//  PHASE 5.1 separated population state from habitat selection. Before it,
//  eighteen of thirty-two transitions rested on habitat — substrate, a
//  vegetation layer that does not exist, turbidity, dissolved oxygen nobody
//  measures, habitat openness. All of it moved to Phase 6.
//
//  PHASE 5.2 adds the rules. Every transition below now says what has to be
//  true of the lake AND which kind of claim each condition rests on. Three
//  things are worth knowing before reading them:
//
//  MOST BOUNDARIES ARE UNKNOWN, AND THEY STAY UNKNOWN. Eight named
//  verifications were worked through. They produced real numbers for the
//  spawning and feeding windows and NOTHING for the summer, autumn and winter
//  boundaries. Those transitions carry `.unknown` and the engine withholds
//  rather than splitting the difference.
//
//  A WINDOW HAS TWO EDGES, AND BOTH ARE EVIDENCE. Wrenn's 59–62°F is the band
//  where the buffalo run has been seen. The states either side of it are
//  "below the band" and "above the band". That is the same number read the
//  only other way it can be read, not a second number invented to fill a gap —
//  and it is what lets the engine exclude six states it could never confirm.
//
//  TREND IS NOT A REFINEMENT. Adams & Parsons measured autumn smallmouth
//  buffalo swimming at 72% of spring speed with 53% of spring active metabolic
//  rate AT THE SAME TEMPERATURES. For this species, a temperature without a
//  direction is not a weaker signal; it is not a signal.
//

import Foundation

enum SpeciesStateModels {

    static let all: [SpeciesStateModel] = [
        smallmouthBuffalo, grassCarp, commonCarp, spottedGar, longnoseGar,
    ]

    static func model(_ speciesId: String) -> SpeciesStateModel? {
        all.first { $0.speciesId == speciesId }
    }

    // MARK: - Rule helpers
    //
    // Named so a reader can see at a glance which of the four kinds a rule is,
    // without decoding an enum case at every call site.

    private static func temp(_ r: Requirement, _ rel: String, _ src: String) -> TransitionRule {
        TransitionRule(driver: .waterTempF, requirement: r, relationshipId: rel, source: src)
    }
    private static func warming(_ rel: String, _ src: String) -> TransitionRule {
        TransitionRule(driver: .waterTempTrend, requirement: .rising,
                       relationshipId: rel, source: src)
    }
    private static func cooling(_ rel: String, _ src: String) -> TransitionRule {
        TransitionRule(driver: .waterTempTrend, requirement: .falling,
                       relationshipId: rel, source: src)
    }
    private static func unknownBoundary(_ rel: String, _ why: String) -> TransitionRule {
        TransitionRule(driver: .waterTempF, requirement: .unknown(why),
                       relationshipId: rel, source: "checked in Phase 5.2; no source found")
    }
    private static func rule(_ d: StateDriver, _ r: Requirement,
                             _ rel: String, _ src: String) -> TransitionRule {
        TransitionRule(driver: d, requirement: r, relationshipId: rel, source: src)
    }

    // Wrenn (1968), Wheeler Reservoir: the peak run at 59–62°F in mid-April.
    // The soft edge is 1.5°F — narrow, because this is a single reservoir's
    // observation on the same river, not a range-wide compilation.
    /// Readable so the map can tell a user WHICH window they are outside of.
    /// One source for the number — a second copy in the copy layer would
    /// eventually disagree with the evidence it claims to quote.
    static let wrennLowF = 59.0
    static let wrennHighF = 62.0
    private static let wrennSoftF = 1.5
    private static let wrenn = "smallmouth_buffalo|waterTempF|adult"
    private static let wrennSource =
        "Wrenn (1968): peak spawning mid-April in Wheeler Reservoir around 59–62°F"
    private static let buffaloSeasonal = "smallmouth_buffalo|waterTempF|all"
    private static let adamsParsons =
        "Adams & Parsons (1998): autumn buffalo at 72% of spring critical swimming "
      + "speed and 53% of spring active metabolic rate AT THE SAME TEMPERATURES"

    // USFWS (2024) quoting Krupauer, Stroganov, Opuszyński and others: steady
    // plant consumption begins at 10–16°C (50–61°F) and intensive feeding at
    // 20°C (68°F) or higher. The "begins" figure is a six-degree band in the
    // source and is carried at that width.
    private static let feedBeginsLowF = 50.0
    private static let feedBeginsHighF = 61.0
    private static let intensiveFeedF = 68.0
    private static let grassThermal = "grass_carp|waterTempF|all"
    private static let feedSource =
        "USFWS (2024): steady plant consumption begins at 10–16°C, intensive feeding "
      + "at 20°C or higher; three sources give three different optima"
    private static let hessler = "grass_carp|tributaryFlowCfs|all"
    private static let hesslerSource =
        "Hessler et al. (2023): migrations at 15–28°C on high and increasing discharge"

    // Swee & McCrimmon (1966): the one source here that states a bound as a
    // bound — spawning did not occur below 17°C (63°F) — plus an observed
    // optimum of 19–23°C (66–73°F) that decreased above 26°C (79°F) and ceased
    // at 28°C (82°F).
    private static let carpFloorF = 63.0
    private static let carpOptLowF = 66.0
    private static let carpOptHighF = 73.0
    private static let carpCeilingF = 82.0
    private static let carpSpawn = "common_carp|waterTempF|adult"
    private static let carpThermal = "common_carp|waterTempF|all"
    private static let sweeSource =
        "Swee & McCrimmon (1966): no spawning below 17°C, optimum 19–23°C, decreasing "
      + "above 26°C, ceasing at 28°C; season 16 May–1 August in 1965"

    // Snedden et al. (1999) via COSEWIC: increasing photoperiod and water
    // temperature at 15°C (59°F) initiated spawning. Cudmore-Vokey & Minns
    // (2002) give 21–26°C (70–79°F) for where spawning has been recorded. The
    // window spans both because they measure different things.
    private static let garSpawnLowF = 59.0
    private static let garSpawnHighF = 79.0
    private static let garSpawn = "spotted_gar|waterTempF|adult"
    private static let garMovement = "spotted_gar|waterTempTrend|all"
    private static let garThermal = "spotted_gar|waterTempF|all"
    private static let sneddenSpawn =
        "Snedden et al. (1999): increasing photoperiod and water temperature at 15°C "
      + "initiated spring spawning; Cudmore-Vokey & Minns (2002): 21–26°C"
    private static let sneddenMovement =
        "Snedden et al. (1999): spring movement into flooded and backwater habitat as "
      + "temperature and stage rise together"

    // Netsch & Witt (1962) via Fishes of Texas: 17.8–21.1°C (64–70°F) in
    // Missouri. Hawthorne et al. (2024): Florida spawning begins in December,
    // cued by increasing photoperiod, water level and temperature.
    private static let lgLowF = 64.0
    private static let lgHighF = 70.0
    private static let lgSpawn = "longnose_gar|waterTempF|adult"
    private static let lgThermal = "longnose_gar|waterTempF|all"
    private static let netschSource =
        "Netsch & Witt (1962): spawning typically at 17.8–21.1°C (64–70°F) in Missouri; "
      + "breeding may occur as late as August depending on geography"
    private static let hawthorneSource =
        "Hawthorne et al. (2024): spawning cued by INCREASING photoperiods, water levels "
      + "and temperatures; in Florida it begins in December and January"

    // MARK: Smallmouth buffalo

    /// The species with the most computable year, because Wrenn's band is a
    /// real observation on this river and its two edges place the states on
    /// either side. Four of seven transitions are fully evaluable.
    ///
    /// The three that are not are summer, autumn and winter. Adams & Parsons
    /// establish that those seasons differ physiologically; they do not say
    /// WHERE the boundaries fall, and neither does anything else. Those
    /// transitions carry `.unknown` and the engine refuses in August.
    static let smallmouthBuffalo = SpeciesStateModel(
        speciesId: "smallmouth_buffalo",
        states: [.winter, .lateWinterTransition, .preSpawn, .spawn, .postSpawn,
                 .summerFeeding, .fallTransition],
        transitions: [
            StateTransition(
                speciesId: "smallmouth_buffalo", from: .winter, to: .lateWinterTransition,
                drivers: [.waterTempF, .waterTempTrend, .dayOfYear],
                requiredRelationshipIds: [wrenn, buffaloSeasonal],
                rules: [
                    warming(buffaloSeasonal, adamsParsons),
                    temp(.belowWindow(wrennLowF, softEdge: wrennSoftF, unit: "°F"),
                         wrenn, wrennSource + " — this state sits below that band"),
                    unknownBoundary(buffaloSeasonal,
                                    "nothing places the end of winter; a January thaw "
                                  + "and a sustained March rise look identical to a "
                                  + "snapshot"),
                ],
                description: "Water begins a sustained rise off winter minimum.",
                caveat: "The lower edge is where the evidence runs out. The engine can "
                      + "rule this state OUT once the water is in the spawning band; it "
                      + "can never confirm it."),
            StateTransition(
                speciesId: "smallmouth_buffalo", from: .lateWinterTransition, to: .preSpawn,
                drivers: [.waterTempF, .waterTempTrend, .photoperiodHours],
                requiredRelationshipIds: [wrenn, buffaloSeasonal],
                rules: [
                    warming(wrenn, wrennSource + " — the window is entered on a rise"),
                    temp(.belowWindow(wrennLowF, softEdge: wrennSoftF, unit: "°F"),
                         wrenn, wrennSource + " — staging happens below the band"),
                    unknownBoundary(buffaloSeasonal,
                                    "no source separates late winter from staging; both "
                                  + "are 'warming, below the run'"),
                ],
                description: "Approach to the spawning window — staging, with fish "
                           + "moving toward shallow and tributary water.",
                caveat: "Indistinguishable from late winter on present evidence, and "
                      + "the engine says so rather than picking one."),
            StateTransition(
                speciesId: "smallmouth_buffalo", from: .preSpawn, to: .spawn,
                drivers: [.waterTempF, .waterTempTrend, .dayOfYear],
                requiredRelationshipIds: [wrenn],
                rules: [
                    temp(.window(low: wrennLowF, high: wrennHighF,
                                 softEdge: wrennSoftF, unit: "°F"), wrenn, wrennSource),
                    warming(wrenn, wrennSource
                          + "; the relationship is conditional on RISE as well as value"),
                ],
                description: "Entry to the spawning window. Wrenn recorded the peak in "
                           + "mid-April in Wheeler Reservoir around 59–62°F.",
                caveat: "FULLY EVALUABLE, and the only such transition into a spawn "
                      + "state that rests on an observation from this drainage. It is "
                      + "still a window and not a switch: 57.5–59°F and 62–63.5°F return "
                      + "a transition window, not a yes or a no."),
            StateTransition(
                speciesId: "smallmouth_buffalo", from: .spawn, to: .postSpawn,
                drivers: [.dayOfYear, .waterTempF],
                requiredRelationshipIds: [wrenn, buffaloSeasonal],
                rules: [
                    temp(.aboveWindow(wrennHighF, softEdge: wrennSoftF, unit: "°F"),
                         wrenn, wrennSource + " — past the band the run has been seen in"),
                    warming(buffaloSeasonal, adamsParsons
                          + "; still on the warming limb, so this is after the run and "
                          + "not before it"),
                ],
                description: "Spawning finishes and fish disperse off the shallows.",
                caveat: "Reads the upper edge of Wrenn's band. That is the same "
                      + "observation, not a new claim — but the DURATION of the run in "
                      + "this drainage is genuinely unrecorded, so a fish above 62°F may "
                      + "have finished days or weeks earlier."),
            StateTransition(
                speciesId: "smallmouth_buffalo", from: .postSpawn, to: .summerFeeding,
                drivers: [.waterTempF, .dayOfYear],
                requiredRelationshipIds: [wrenn, buffaloSeasonal],
                rules: [
                    temp(.aboveWindow(wrennHighF, softEdge: wrennSoftF, unit: "°F"),
                         wrenn, wrennSource + " — summer sits above the band"),
                    unknownBoundary(buffaloSeasonal,
                                    "no source separates post-spawn dispersal from "
                                  + "settled summer feeding"),
                ],
                description: "Settled summer activity as water reaches its seasonal "
                           + "plateau.",
                caveat: "Before Phase 5.1 this waited on a SUBSTRATE preference, which "
                      + "describes where a buffalo feeds rather than what month it is."),
            StateTransition(
                speciesId: "smallmouth_buffalo", from: .summerFeeding, to: .fallTransition,
                drivers: [.waterTempF, .waterTempTrend, .photoperiodHours],
                requiredRelationshipIds: [buffaloSeasonal],
                rules: [
                    cooling(buffaloSeasonal, adamsParsons),
                    unknownBoundary(buffaloSeasonal,
                                    "autumn gonadal recrudescence is measured; its onset "
                                  + "temperature is not"),
                ],
                description: "Cooling water, with the same temperatures as spring but "
                           + "falling rather than rising.",
                caveat: "The case the plan warned about, now refused by a rule: at 61°F "
                      + "FALLING the spawn window is excluded outright, because its own "
                      + "trend rule is violated. Adams & Parsons is why that exclusion "
                      + "is evidence rather than intuition."),
            StateTransition(
                speciesId: "smallmouth_buffalo", from: .fallTransition, to: .winter,
                drivers: [.waterTempF, .dayOfYear],
                requiredRelationshipIds: [buffaloSeasonal],
                rules: [
                    cooling(buffaloSeasonal, adamsParsons),
                    unknownBoundary(buffaloSeasonal,
                                    "no winter observation for this species in this "
                                  + "drainage"),
                ],
                description: "Winter holding.",
                caveat: "Indistinguishable from the autumn transition on present "
                      + "evidence. In October the engine returns both as candidates."),
        ],
        evidenceVersion: "2026-09-19.4")

    // MARK: Grass carp

    /// Still no spawn state, on instruction and on the evidence.
    ///
    /// What it has instead is `springTributaryMigration` from Hessler et al.,
    /// and note what is NOT in its rules: April and May. Hessler's calendar is
    /// a Missouri calendar, four degrees of latitude north under a
    /// flood-control operating rule, and importing it would be exactly the
    /// invented threshold this phase exists to avoid. The rules use the
    /// MECHANISM the paper names — high and rising discharge inside a
    /// temperature band — and let the date fall where Guntersville puts it.
    static let grassCarp = SpeciesStateModel(
        speciesId: "grass_carp",
        states: [.winter, .lateWinterTransition, .springTributaryMigration,
                 .earlySummer, .summerFeeding, .lateSummer, .fallTransition],
        transitions: [
            StateTransition(
                speciesId: "grass_carp", from: .winter, to: .lateWinterTransition,
                drivers: [.waterTempF, .waterTempTrend],
                requiredRelationshipIds: [grassThermal],
                rules: [
                    temp(.window(low: feedBeginsLowF, high: feedBeginsHighF,
                                 softEdge: 2, unit: "°F"), grassThermal, feedSource),
                    warming(grassThermal, feedSource),
                ],
                description: "Feeding resumes as water warms off winter minimum.",
                caveat: "The 10–16°C band in the source is SIX DEGREES WIDE and is "
                      + "carried as a window at that width. Narrowing it to a single "
                      + "figure would be inventing precision the sources decline to "
                      + "offer — three of them put the feeding optimum in three "
                      + "different places."),
            StateTransition(
                speciesId: "grass_carp", from: .lateWinterTransition,
                to: .springTributaryMigration,
                drivers: [.waterTempF, .waterTempTrend, .dayOfYear,
                          .tributaryFlowCfs, .tributaryFlowTrend, .rainWatershed72hIn],
                requiredRelationshipIds: [hessler],
                rules: [
                    temp(.window(low: 59, high: 82, softEdge: 3, unit: "°F"),
                         hessler, hesslerSource),
                    rule(.tributaryFlowTrend, .rising, hessler,
                         "Hessler et al. (2023): migrations occurred during HIGH AND "
                       + "INCREASING discharge — two facts, and a level cannot carry "
                       + "the second"),
                    warming(hessler, hesslerSource),
                ],
                description: "A portion of the population moves upstream into tributary "
                           + "and riverine arms on high and rising discharge, at "
                           + "15–28°C (59–82°F).",
                caveat: "THIS STATE IS A WINDOW, NOT A HEADCOUNT. Hessler recorded 11 of "
                      + "43 diploids and 9 of 43 triploids migrating — roughly a quarter "
                      + "of tracked fish. The state means the lake is in the period when "
                      + "upstream migration occurs, not that the population has moved. "
                      + "Guntersville also has two live tributary gauges for 48 systems, "
                      + "so 'rising discharge' is a basin-scale inference."),
            StateTransition(
                speciesId: "grass_carp", from: .lateWinterTransition, to: .earlySummer,
                drivers: [.waterTempF, .photoperiodHours],
                requiredRelationshipIds: [grassThermal],
                rules: [
                    temp(.window(low: feedBeginsHighF, high: intensiveFeedF,
                                 softEdge: 2, unit: "°F"), grassThermal, feedSource),
                    warming(grassThermal, feedSource),
                ],
                description: "The alternative path: warming continues without a "
                           + "migration-triggering rise in discharge.",
                caveat: "Two edges leave lateWinterTransition and they overlap on "
                      + "purpose — only a quarter of the population migrates, so both "
                      + "can be true at once. When both hold the engine returns a "
                      + "transition between them rather than choosing."),
            StateTransition(
                speciesId: "grass_carp", from: .springTributaryMigration, to: .earlySummer,
                drivers: [.dayOfYear, .waterTempF, .tributaryFlowTrend],
                requiredRelationshipIds: [hessler, grassThermal],
                rules: [
                    rule(.tributaryFlowTrend, .falling, hessler,
                         "Hessler et al. (2023): the cue is rising discharge, so the "
                       + "window closes as discharge recedes"),
                    temp(.aboveWindow(feedBeginsHighF, softEdge: 2, unit: "°F"),
                         grassThermal, feedSource),
                ],
                description: "The migration window closes as discharge recedes.",
                caveat: "Hessler reports when migrations HAPPENED, not when migrants "
                      + "returned. The closing edge is inferred from the cue, which is "
                      + "weaker than the opening edge and is recorded as such."),
            StateTransition(
                speciesId: "grass_carp", from: .earlySummer, to: .summerFeeding,
                drivers: [.waterTempF, .dayOfYear],
                requiredRelationshipIds: [grassThermal],
                rules: [
                    temp(.aboveWindow(intensiveFeedF, softEdge: 2, unit: "°F"),
                         grassThermal, feedSource),
                    warming(grassThermal, feedSource),
                ],
                description: "Peak herbivory as water reaches its summer plateau.",
                caveat: "Before Phase 5.1 this depended on vegetation density and on "
                      + "Bain's life-stage split — both of which describe WHERE a grass "
                      + "carp feeds, not when the season turns."),
            StateTransition(
                speciesId: "grass_carp", from: .summerFeeding, to: .lateSummer,
                drivers: [.waterTempF, .dayOfYear, .photoperiodHours],
                requiredRelationshipIds: [grassThermal],
                rules: [
                    temp(.aboveWindow(intensiveFeedF, softEdge: 2, unit: "°F"),
                         grassThermal, feedSource),
                    unknownBoundary(grassThermal,
                                    "the ~35°C consumption ceiling is a physiological "
                                  + "limit, not a season; nothing marks late summer"),
                ],
                description: "Late-season decline in growth and feeding rate.",
                caveat: "What actually moves vegetation on this lake is treatment and "
                      + "harvest, and those records are not available — a Phase 6 "
                      + "problem now, not a Phase 5 blocker."),
            StateTransition(
                speciesId: "grass_carp", from: .lateSummer, to: .fallTransition,
                drivers: [.waterTempF, .waterTempTrend],
                requiredRelationshipIds: [grassThermal],
                rules: [
                    cooling(grassThermal, feedSource
                          + "; a sudden temperature DROP is separately reported to "
                          + "disrupt feeding, independently of the level reached"),
                    unknownBoundary(grassThermal,
                                    "no source places the summer/autumn boundary"),
                ],
                description: "Feeding rate declines with cooling water.",
                caveat: nil),
            StateTransition(
                speciesId: "grass_carp", from: .fallTransition, to: .winter,
                drivers: [.waterTempF],
                requiredRelationshipIds: [grassThermal],
                rules: [
                    temp(.belowWindow(feedBeginsLowF, softEdge: 2, unit: "°F"),
                         grassThermal, feedSource
                       + " — below the band where steady consumption begins"),
                ],
                description: "Winter holding, with feeding much reduced.",
                caveat: "Deliberately NOT conditioned on trend. For this species winter "
                      + "is defined by being below the feeding band, which is true on "
                      + "the way down and on the way back up."),
        ],
        evidenceVersion: "2026-09-19.4")

    // MARK: Common carp

    /// The re-entrant species, and the only one whose evidence states a bound
    /// AS a bound: Swee & McCrimmon report that spawning "did not occur below
    /// 17°C". That is the single `physiologicalThreshold` in the knowledge
    /// base, and it is allowed to exclude. The 19–23°C optimum beside it is an
    /// observed window and is not.
    ///
    /// Its soft edge is unusually wide — 6°F above the optimum — because the
    /// same source describes spawning DECREASING above 26°C and only CEASING
    /// at 28°C. That decline is what a soft edge is for.
    static let commonCarp = SpeciesStateModel(
        speciesId: "common_carp",
        states: [.winter, .lateWinterTransition, .preSpawn, .spawn, .postSpawn,
                 .summerFeeding, .fallTransition],
        transitions: [
            StateTransition(
                speciesId: "common_carp", from: .winter, to: .lateWinterTransition,
                drivers: [.waterTempF, .waterTempTrend],
                requiredRelationshipIds: [carpThermal, carpSpawn],
                rules: [
                    warming(carpThermal, "activity follows the annual thermal cycle"),
                    temp(.notAbove(carpFloorF, unit: "°F"), carpSpawn, sweeSource),
                    unknownBoundary(carpThermal,
                                    "no source places a winter boundary for carp in a "
                                  + "southern reservoir"),
                ],
                description: "Water rises off winter minimum.", caveat: nil),
            StateTransition(
                speciesId: "common_carp", from: .lateWinterTransition, to: .preSpawn,
                drivers: [.waterTempF, .waterTempTrend, .photoperiodHours],
                requiredRelationshipIds: [carpSpawn, carpThermal],
                rules: [
                    warming(carpSpawn, sweeSource),
                    temp(.notAbove(carpFloorF, unit: "°F"), carpSpawn,
                         sweeSource + " — below that bound the fish are not spawning"),
                    unknownBoundary(carpThermal,
                                    "nothing separates winter from staging; both are "
                                  + "'warming, below 63°F'"),
                ],
                description: "Staging ahead of the first spawning bout.",
                caveat: "Where the fish stage — flooded and vegetated margin — is a "
                      + "Phase 6 question and is no longer a precondition for saying "
                      + "the population is staging."),
            StateTransition(
                speciesId: "common_carp", from: .preSpawn, to: .spawn,
                drivers: [.waterTempF, .waterTempTrend],
                requiredRelationshipIds: [carpSpawn],
                rules: [
                    temp(.notBelow(carpFloorF, unit: "°F"), carpSpawn,
                         "Swee & McCrimmon (1966): spawning DID NOT OCCUR below 17°C "
                       + "(63°F) — stated as a bound, so it may exclude"),
                    temp(.notAbove(carpCeilingF, unit: "°F"), carpSpawn,
                         "Swee & McCrimmon (1966): spawning ceased at 28°C (82°F)"),
                    temp(.window(low: carpOptLowF, high: carpOptHighF,
                                 softEdge: 6, unit: "°F"), carpSpawn,
                         "Swee & McCrimmon (1966): optimum 19–23°C (66–73°F), "
                       + "decreasing above 26°C (79°F) — hence the wide upper edge"),
                    warming(carpSpawn, sweeSource),
                ],
                description: "A spawning bout begins.",
                caveat: "Spawning is episodic. This transition can fire more than once "
                      + "in a season and the model declares `spawn` recurrent so that "
                      + "the second bout is representable rather than lost. Swee & "
                      + "McCrimmon watched it run from 16 May to 1 August in one year."),
            StateTransition(
                speciesId: "common_carp", from: .spawn, to: .postSpawn,
                drivers: [.dayOfYear, .waterTempF, .waterTempTrend],
                requiredRelationshipIds: [carpSpawn],
                rules: [
                    temp(.aboveWindow(carpOptHighF, softEdge: 6, unit: "°F"),
                         carpSpawn, sweeSource + " — past the optimum band"),
                    warming(carpSpawn, sweeSource),
                ],
                description: "A bout ends and fish disperse off the margin.",
                caveat: "postSpawn here means 'between bouts or after the last one'. "
                      + "Which of those it is cannot be known without a bout count, and "
                      + "no Guntersville count exists."),
            StateTransition(
                speciesId: "common_carp", from: .postSpawn, to: .preSpawn,
                drivers: [.waterTempF, .waterTempTrend, .dayOfYear],
                requiredRelationshipIds: [carpSpawn],
                rules: [
                    warming(carpSpawn, sweeSource + " — a RENEWED rise, not the calendar"),
                    temp(.notAbove(carpFloorF, unit: "°F"), carpSpawn, sweeSource),
                ],
                description: "Re-entry: restaging for a subsequent spawning bout after "
                           + "a renewed warming.",
                caveat: "Whether carp restage between bouts or simply resume spawning is "
                      + "not established. Both edges exist so neither is assumed.",
                isReentry: true),
            StateTransition(
                speciesId: "common_carp", from: .postSpawn, to: .spawn,
                drivers: [.waterTempF, .waterTempTrend],
                requiredRelationshipIds: [carpSpawn],
                rules: [
                    temp(.notBelow(carpFloorF, unit: "°F"), carpSpawn, sweeSource),
                    temp(.notAbove(carpCeilingF, unit: "°F"), carpSpawn, sweeSource),
                    temp(.window(low: carpOptLowF, high: carpOptHighF,
                                 softEdge: 6, unit: "°F"), carpSpawn, sweeSource),
                    warming(carpSpawn, sweeSource + " — a renewed rise"),
                ],
                description: "Re-entry: a subsequent bout begins without distinct "
                           + "restaging.",
                caveat: "A state re-entered on the calendar alone is not a biological "
                      + "state, so this requires the temperature to be rising again.",
                isReentry: true),
            StateTransition(
                speciesId: "common_carp", from: .postSpawn, to: .summerFeeding,
                drivers: [.waterTempF, .dayOfYear, .photoperiodHours],
                requiredRelationshipIds: [carpSpawn, carpThermal],
                rules: [
                    temp(.notBelow(carpCeilingF, unit: "°F"), carpSpawn,
                         "Swee & McCrimmon (1966): spawning ceased at 28°C (82°F), so "
                       + "above it the season is over"),
                ],
                description: "The spawning season closes and benthic foraging becomes "
                           + "the primary activity.",
                caveat: "Before Phase 5.1 this depended on turbidity tolerance, which is "
                      + "about which water a carp will occupy, not what month it is."),
            StateTransition(
                speciesId: "common_carp", from: .summerFeeding, to: .fallTransition,
                drivers: [.waterTempF, .waterTempTrend, .photoperiodHours],
                requiredRelationshipIds: [carpThermal],
                rules: [
                    cooling(carpThermal, "activity follows the annual thermal cycle"),
                    unknownBoundary(carpThermal,
                                    "checked in Phase 5.2; no seasonal boundary found "
                                  + "for this species and the buffalo result was NOT "
                                  + "carried across"),
                ],
                description: "Cooling water.", caveat: nil),
            StateTransition(
                speciesId: "common_carp", from: .fallTransition, to: .winter,
                drivers: [.waterTempF],
                requiredRelationshipIds: [carpThermal],
                rules: [
                    cooling(carpThermal, "activity follows the annual thermal cycle"),
                    unknownBoundary(carpThermal, "no winter boundary established"),
                ],
                description: "Winter holding.", caveat: nil),
        ],
        recurrentStates: [
            RecurrentState(
                state: .preSpawn,
                reentryDrivers: [.waterTempF, .waterTempTrend],
                observedBoutsPerSeason: nil,
                note: "Restaging between bouts is plausible but unestablished. The "
                    + "re-entry edge exists so the model does not assume it away."),
            RecurrentState(
                state: .spawn,
                reentryDrivers: [.waterTempF, .waterTempTrend],
                observedBoutsPerSeason: nil,
                note: "Swee & McCrimmon watched spawning run 18 May–26 June in 1964 and "
                    + "16 May–1 August in 1965 — a protracted, multi-bout season "
                    + "observed rather than asserted. They did not count the bouts, and "
                    + "nobody has counted them here, so the range stays nil rather than "
                    + "a guessed two-to-three."),
        ],
        evidenceVersion: "2026-09-19.4")

    // MARK: Spotted gar

    /// The research question, answered — and the answer was inside a paper
    /// already in the knowledge base. Snedden et al. report that increasing
    /// photoperiod AND water temperature at 15°C initiated spring spawning in
    /// Louisiana.
    ///
    /// The window is deliberately wide. Snedden's 15°C is where spawning
    /// STARTS; Cudmore-Vokey & Minns give 21–26°C for where it HAS BEEN
    /// RECORDED. Those measure different things and averaging them would
    /// produce a number neither source supports, so the window spans both and
    /// the transition also demands rising photoperiod — which is what actually
    /// separates spring from an autumn warm spell.
    static let spottedGar = SpeciesStateModel(
        speciesId: "spotted_gar",
        states: [.winter, .preSpawn, .spawn, .postSpawn, .summerFeeding, .fallTransition],
        transitions: [
            StateTransition(
                speciesId: "spotted_gar", from: .winter, to: .preSpawn,
                drivers: [.waterTempF, .waterTempTrend, .photoperiodHours,
                          .reservoirElevationFt, .reservoirElevationTrend],
                requiredRelationshipIds: [garMovement, garSpawn],
                rules: [
                    warming(garMovement, sneddenMovement),
                    rule(.reservoirElevationTrend, .rising, garMovement, sneddenMovement),
                    temp(.belowWindow(garSpawnLowF, softEdge: 3, unit: "°F"),
                         garSpawn, sneddenSpawn + " — movement precedes the window"),
                ],
                description: "Spring movement into flooded and backwater habitat as "
                           + "water temperature and stage rise together.",
                caveat: "Stage in the Atchafalaya is river flood stage opening a "
                      + "floodplain; the reservoir analogue is a managed TVA pool moving "
                      + "through a range an order of magnitude smaller. Treating them as "
                      + "equivalent is this model's largest single assumption."),
            StateTransition(
                speciesId: "spotted_gar", from: .preSpawn, to: .spawn,
                drivers: [.waterTempF, .dayOfYear, .photoperiodTrend],
                requiredRelationshipIds: [garSpawn],
                rules: [
                    temp(.window(low: garSpawnLowF, high: garSpawnHighF,
                                 softEdge: 3, unit: "°F"), garSpawn, sneddenSpawn),
                    rule(.photoperiodTrend, .rising, garSpawn,
                         "Snedden et al. (1999): INCREASING photoperiod and water "
                       + "temperature at 15°C together initiated spawning"),
                    warming(garSpawn, sneddenSpawn),
                ],
                description: "Spawning.",
                caveat: "A 20°F-wide window is not precision, and it is not pretending "
                      + "to be: its two ends come from two studies measuring initiation "
                      + "and occurrence respectively. Narrowing it would mean choosing "
                      + "between them without grounds."),
            StateTransition(
                speciesId: "spotted_gar", from: .spawn, to: .postSpawn,
                drivers: [.dayOfYear, .waterTempF],
                requiredRelationshipIds: [garSpawn],
                rules: [
                    temp(.aboveWindow(garSpawnHighF, softEdge: 3, unit: "°F"),
                         garSpawn, sneddenSpawn),
                    warming(garSpawn, sneddenSpawn),
                ],
                description: "Dispersal off the spawning habitat.", caveat: nil),
            StateTransition(
                speciesId: "spotted_gar", from: .postSpawn, to: .summerFeeding,
                drivers: [.waterTempF, .dayOfYear],
                requiredRelationshipIds: [garThermal, garSpawn],
                rules: [
                    temp(.aboveWindow(garSpawnHighF, softEdge: 3, unit: "°F"),
                         garSpawn, sneddenSpawn),
                    unknownBoundary(garThermal,
                                    "Snedden establishes a SPRING movement and nothing "
                                  + "about summer; one season's evidence must not be "
                                  + "spread across the year"),
                ],
                description: "Settled summer activity.",
                caveat: "Before Phase 5.1 this depended on dissolved oxygen, which is "
                      + "not measured anywhere on this lake AND is not a state driver."),
            StateTransition(
                speciesId: "spotted_gar", from: .summerFeeding, to: .fallTransition,
                drivers: [.waterTempF, .waterTempTrend, .photoperiodHours],
                requiredRelationshipIds: [garThermal],
                rules: [
                    cooling(garThermal, "activity follows the annual thermal cycle"),
                    unknownBoundary(garThermal, "no autumn boundary established"),
                ],
                description: "Cooling water.", caveat: nil),
            StateTransition(
                speciesId: "spotted_gar", from: .fallTransition, to: .winter,
                drivers: [.waterTempF],
                requiredRelationshipIds: [garThermal],
                rules: [
                    cooling(garThermal, "activity follows the annual thermal cycle"),
                    unknownBoundary(garThermal, "no winter boundary established"),
                ],
                description: "Winter holding.", caveat: nil),
        ],
        evidenceVersion: "2026-09-19.4")

    // MARK: Longnose gar

    /// The species that proves the point of this whole file.
    ///
    /// Netsch & Witt recorded Missouri spawning at 17.8–21.1°C (64–70°F). In
    /// Florida, spawning begins in DECEMBER — in a first-magnitude spring run
    /// whose temperature barely changes all year. Elsewhere it can run to
    /// August. A single cutoff would be wrong by months somewhere in the
    /// species' range, so the window carries a 5°F soft edge — the widest here
    /// — and the transition leans on rising photoperiod, which is the one cue
    /// that works in water that does not warm.
    static let longnoseGar = SpeciesStateModel(
        speciesId: "longnose_gar",
        states: [.winter, .preSpawn, .spawn, .postSpawn, .summerFeeding, .fallTransition],
        transitions: [
            StateTransition(
                speciesId: "longnose_gar", from: .winter, to: .preSpawn,
                drivers: [.waterTempF, .waterTempTrend, .photoperiodHours,
                          .photoperiodTrend],
                requiredRelationshipIds: [lgSpawn],
                rules: [
                    warming(lgSpawn, hawthorneSource),
                    rule(.photoperiodTrend, .rising, lgSpawn, hawthorneSource),
                    temp(.belowWindow(lgLowF, softEdge: 5, unit: "°F"),
                         lgSpawn, netschSource),
                ],
                description: "Approach to the spawning window as water warms.",
                caveat: nil),
            StateTransition(
                speciesId: "longnose_gar", from: .preSpawn, to: .spawn,
                drivers: [.waterTempF, .waterTempTrend, .photoperiodTrend],
                requiredRelationshipIds: [lgSpawn],
                rules: [
                    temp(.window(low: lgLowF, high: lgHighF, softEdge: 5, unit: "°F"),
                         lgSpawn, netschSource),
                    rule(.photoperiodTrend, .rising, lgSpawn, hawthorneSource),
                    warming(lgSpawn, hawthorneSource),
                ],
                description: "Conspicuous shallow spawning over vegetation or coarse "
                           + "substrate, commonly cited around the high 60s °F.",
                caveat: "The widest soft edge in the knowledge base, and it is earned: "
                      + "the same species spawns in December in Florida and in May in "
                      + "Missouri. Guntersville sits between them and has no local "
                      + "observation at all. Note also that no substrate rule appears "
                      + "here — the literature records spawning over hydrilla, stumps, "
                      + "gravel, riffles, sand, boulders, bass nests and bare shoreline."),
            StateTransition(
                speciesId: "longnose_gar", from: .spawn, to: .postSpawn,
                drivers: [.dayOfYear, .waterTempF],
                requiredRelationshipIds: [lgSpawn],
                rules: [
                    temp(.aboveWindow(lgHighF, softEdge: 5, unit: "°F"),
                         lgSpawn, netschSource),
                    warming(lgSpawn, hawthorneSource),
                ],
                description: "Dispersal off the spawning shallows.", caveat: nil),
            StateTransition(
                speciesId: "longnose_gar", from: .postSpawn, to: .summerFeeding,
                drivers: [.waterTempF, .dayOfYear],
                requiredRelationshipIds: [lgThermal, lgSpawn],
                rules: [
                    temp(.aboveWindow(lgHighF, softEdge: 5, unit: "°F"),
                         lgSpawn, netschSource),
                    unknownBoundary(lgThermal,
                                    "a population that spawns in December in "
                                  + "near-constant spring water has an annual cycle "
                                  + "temperature alone plainly does not run"),
                ],
                description: "Settled summer activity.",
                caveat: "Before Phase 5.1 this depended on habitat openness — where this "
                      + "species sits relative to spotted gar, a Phase 6 question."),
            StateTransition(
                speciesId: "longnose_gar", from: .summerFeeding, to: .fallTransition,
                drivers: [.waterTempF, .waterTempTrend, .photoperiodHours],
                requiredRelationshipIds: [lgThermal],
                rules: [
                    cooling(lgThermal, "activity follows the annual thermal cycle"),
                    unknownBoundary(lgThermal, "no autumn boundary established"),
                ],
                description: "Cooling water.", caveat: nil),
            StateTransition(
                speciesId: "longnose_gar", from: .fallTransition, to: .winter,
                drivers: [.waterTempF],
                requiredRelationshipIds: [lgThermal],
                rules: [
                    cooling(lgThermal, "activity follows the annual thermal cycle"),
                    unknownBoundary(lgThermal, "no winter boundary established"),
                ],
                description: "Winter holding.", caveat: nil),
        ],
        evidenceVersion: "2026-09-19.4")
}
