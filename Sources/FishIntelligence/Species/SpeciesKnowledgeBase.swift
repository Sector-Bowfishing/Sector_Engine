//
//  SpeciesKnowledgeBase.swift
//  Sector — Fish Intelligence, Phase 4
//
//  The seeded species knowledge, and the join to where things actually live.
//
//  HOW TO READ THIS FILE. Every evidence entry is marked `needsVerification`.
//  That is not a formality — it means a person has not checked the claim against
//  the source, and until one has, nothing here is entitled to drive a
//  recommendation. `SpeciesKnowledge.actionable` returns empty for every species
//  today, and the Phase 4 handoff reports the count so the research pass gets a
//  target list rather than prose.
//
//  The references cited are the standard regional works — Etnier & Starnes for
//  Tennessee, Boschung & Mayden for Alabama, Becker for Wisconsin, Pflieger for
//  Missouri, Ross for Mississippi — plus specific papers where one is known.
//  They are real books and real papers. What has NOT been done is confirming
//  that each says precisely what the `finding` line claims, at the precision the
//  line claims it. That is the verification step.
//
//  Where the literature conflicts, the conflict is the entry. Common carp diel
//  behaviour is the clearest case and it is preserved rather than resolved.
//
//  IDS DO NOT MATCH THE REGULATIONS CATALOGUE, AND MUST NOT. `SpeciesCatalog` in
//  SwiftData/Models keys regulations by what the law regulates — it carries
//  "buffalo" as one entry and "longnose_spotted_gar" as another, because a
//  season or a limit applies to the group. Biology does not work that way:
//  smallmouth and bigmouth buffalo differ in feeding mode and habitat, and
//  spotted and longnose gar separate on vegetation and openness. Lumping them
//  here would erase exactly the distinction the plan insists on. So each species
//  keeps its own id and carries `regulationKey` to reach the legal entry.
//

import Foundation

enum SpeciesKnowledgeBase {

    // MARK: - Reference helpers

    private static func etnierStarnes(_ finding: String,
                                      strength: EvidenceStrength = .moderate) -> Evidence {
        Evidence(citation: "Etnier, D.A. & Starnes, W.C. (1993). The Fishes of Tennessee. "
                         + "University of Tennessee Press.",
                 studyGeography: "Tennessee, incl. the Tennessee River drainage",
                 systemType: .multiSystemReview, studyYear: 1993, strength: strength,
                 transferability: .high,
                 transferabilityNote: "Covers the Tennessee River drainage that Guntersville "
                                    + "sits on; a standing regional reference rather than a "
                                    + "reservoir-specific study.",
                 finding: finding, method: "Regional faunal synthesis",
                 verification: .needsVerification)
    }

    private static func boschungMayden(_ finding: String,
                                       strength: EvidenceStrength = .moderate) -> Evidence {
        Evidence(citation: "Boschung, H.T. & Mayden, R.L. (2004). Fishes of Alabama. "
                         + "Smithsonian Books.",
                 studyGeography: "Alabama", systemType: .multiSystemReview,
                 studyYear: 2004, strength: strength, transferability: .high,
                 transferabilityNote: "Statewide Alabama synthesis; Guntersville is an "
                                    + "Alabama reservoir, though the work is not "
                                    + "reservoir-specific.",
                 finding: finding, method: "Regional faunal synthesis",
                 verification: .needsVerification)
    }

    private static func becker(_ finding: String,
                               strength: EvidenceStrength = .moderate) -> Evidence {
        Evidence(citation: "Becker, G.C. (1983). Fishes of Wisconsin. "
                         + "University of Wisconsin Press.",
                 studyGeography: "Wisconsin", systemType: .naturalLake,
                 studyYear: 1983, strength: strength, transferability: .low,
                 transferabilityNote: "Northern natural lakes and rivers. The plan warns "
                                    + "specifically against assuming Wisconsin-style buffalo "
                                    + "dynamics transfer to Alabama, and climate, thermal "
                                    + "regime and system type all differ.",
                 finding: finding, method: "Regional faunal synthesis",
                 verification: .needsVerification)
    }

    private static func pflieger(_ finding: String) -> Evidence {
        Evidence(citation: "Pflieger, W.L. (1997). The Fishes of Missouri. "
                         + "Missouri Department of Conservation.",
                 studyGeography: "Missouri", systemType: .largeRiver,
                 studyYear: 1997, strength: .moderate, transferability: .moderate,
                 transferabilityNote: "Mid-continental large-river fauna; same species, "
                                    + "different system type and a cooler thermal regime.",
                 finding: finding, method: "Regional faunal synthesis",
                 verification: .needsVerification)
    }

    private static func ross(_ finding: String) -> Evidence {
        Evidence(citation: "Ross, S.T. (2001). Inland Fishes of Mississippi. "
                         + "University Press of Mississippi.",
                 studyGeography: "Mississippi", systemType: .multiSystemReview,
                 studyYear: 2001, strength: .moderate, transferability: .high,
                 transferabilityNote: "Adjacent southern state, comparable latitude and "
                                    + "thermal regime.",
                 finding: finding, method: "Regional faunal synthesis",
                 verification: .needsVerification)
    }

    /// FishBase's species summary. A secondary compilation, range-wide, so it
    /// is WEAK on this file's scale however standard it is — it states where a
    /// species lives, and nothing about a southern reservoir on a given night.
    /// Read against the live page on the date in the citation; the finding is
    /// a paraphrase, not the page's words. NOT `.verified`: in this base that
    /// status means the project owner signed the source off, and he has not.
    private static func fishBase(_ finding: String, species: String) -> Evidence {
        Evidence(citation: "Froese, R. & Pauly, D. (eds). FishBase, species summary: "
                         + "\(species). www.fishbase.se, checked 2026-09-25.",
                 studyGeography: "Range-wide", systemType: .multiSystemReview,
                 studyYear: nil, strength: .weak, transferability: .moderate,
                 transferabilityNote: "A range-wide summary rather than a southern-reservoir "
                                    + "study: the same species, described across every "
                                    + "system it lives in.",
                 finding: finding, method: "Global species database summary",
                 verification: .needsVerification)
    }

    /// A claim the plan asserts but for which no citation has been located.
    /// Recorded so it is researchable, never so it is usable.
    private static func uncited(_ finding: String, geography: String,
                                system: SystemType, note: String) -> Evidence {
        Evidence(citation: "CITATION NOT LOCATED — see Phase 4 handoff research questions",
                 studyGeography: geography, systemType: system, studyYear: nil,
                 strength: .anecdotal, transferability: .unknown,
                 transferabilityNote: note, finding: finding,
                 method: nil, verification: .needsVerification)
    }

    // MARK: - Species

    static let all: [SpeciesKnowledge] = [
        smallmouthBuffalo, grassCarp, commonCarp, spottedGar, longnoseGar,
        bigmouthBuffalo, blackBuffalo,
    ]

    static func species(_ id: String) -> SpeciesKnowledge? {
        all.first { $0.speciesId == id }
    }

    static var primary: [SpeciesKnowledge] { all.filter { $0.priority == .primary } }
    static var secondary: [SpeciesKnowledge] { all.filter { $0.priority == .secondary } }

    // MARK: Smallmouth buffalo

    static let smallmouthBuffalo = SpeciesKnowledge(
        speciesId: "smallmouth_buffalo",
        commonName: "Smallmouth Buffalo",
        scientificName: "Ictiobus bubalus",
        regulationKey: "buffalo",
        alsoCalled: ["razorback buffalo", "buffalo"],
        priority: .primary,
        lifeStages: [
            .init(id: "juvenile", label: "Juvenile", approxLengthInches: 2...12,
                  note: "Habitat use poorly described separately from adults in the "
                      + "regional literature."),
            .init(id: "adult", label: "Adult", approxLengthInches: 12...30,
                  note: "The size class most bowfishing encounters."),
            .init(id: "trophy", label: "Large adult / trophy", approxLengthInches: 30...40,
                  note: "Whether large adults use different habitat than other adults "
                      + "in a Tennessee River reservoir is not established."),
        ],
        relationships: [
            BiologicalRelationship(
                speciesId: "smallmouth_buffalo", driver: "waterTempF",
                response: "spawning activity", direction: .conditional,
                statement: "Spawning is associated with rising spring water temperature. "
                         + "In Wheeler Reservoir — the next impoundment down the same "
                         + "river — the peak was mid-April, around 59–62°F. That figure is "
                         + "where the run has been observed in this drainage, not a "
                         + "threshold that flips: the window is temperature-ASSOCIATED, "
                         + "and rate of rise appears to matter alongside absolute value.",
                conditions: ["rising rather than merely warm water",
                             "season — autumn water at the same temperature is not equivalent"],
                lifeStage: "adult",
                evidence: [
                    Evidence(citation: "Wrenn, W.B. (1968). Life history aspects of "
                                     + "smallmouth buffalo and freshwater drum in Wheeler "
                                     + "Reservoir, Alabama.",
                             studyGeography: "Wheeler Reservoir, Tennessee River, Alabama",
                             systemType: .tennesseeRiverReservoir, studyYear: 1968,
                             strength: .moderate, transferability: .direct,
                             transferabilityNote: "The next TVA reservoir downstream of "
                                                + "Guntersville on the same river, so the "
                                                + "thermal regime and impoundment type "
                                                + "match. The temperature figure is "
                                                + "agency-supported regional evidence for "
                                                + "this drainage, NOT a universal threshold "
                                                + "— treat it as where the run has been "
                                                + "observed here, not as a switch.",
                             finding: "Peak spawning in mid-April in Wheeler Reservoir, "
                                    + "with spawning associated with water temperatures "
                                    + "around 59–62°F.",
                             method: "Reservoir life-history study",
                             verification: .verified),
                    etnierStarnes("Spring spawning associated with warming water; "
                                + "aggregations move into shallow and tributary water."),
                    boschungMayden("Spring spawning in Alabama waters, with shallow "
                                 + "inshore and tributary use during the run."),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "smallmouth_buffalo", driver: "waterTempF",
                response: "seasonal activity level", direction: .conditional,
                statement: "Season, not temperature, sets this fish's capacity. Adams "
                         + "and Parsons measured field-acclimatized smallmouth buffalo "
                         + "through all four seasons and found autumn fish swimming at "
                         + "72% of the spring critical speed with 53% of the spring "
                         + "active metabolic rate — AT THE SAME TEMPERATURES. The "
                         + "project assumed on general principle that autumn water at a "
                         + "spring temperature is not a spring fish; for this species "
                         + "that is now a measured result, and the underlying driver is "
                         + "the reproductive cycle, specifically autumn gonadal "
                         + "recrudescence. WHERE the seasonal boundaries fall is still "
                         + "not established by anything.",
                conditions: ["season and reproductive stage, which a temperature reading "
                           + "cannot supply",
                             "direction of change, not value alone"],
                lifeStage: nil,
                evidence: [
                    Evidence(citation: "Adams, S.R. & Parsons, G.R. (1998). "
                                     + "Laboratory-based measurements of swimming "
                                     + "performance and related metabolic rates of "
                                     + "field-sampled smallmouth buffalo (Ictiobus "
                                     + "bubalus): a study of seasonal changes. "
                                     + "Physiological Zoology 71(4): 350–358.",
                             studyGeography: "Mississippi (University of Mississippi; "
                                           + "collection water not stated in the abstract)",
                             systemType: .laboratory, studyYear: 1998,
                             strength: .strong, transferability: .high,
                             transferabilityNote: "A physiological seasonal cycle "
                                                + "travels further than a habitat "
                                                + "association does, and the fish were "
                                                + "field-acclimatized in a southern "
                                                + "state rather than laboratory-reared. "
                                                + "Two limits: the measurements are "
                                                + "respirometry, not behaviour in a "
                                                + "reservoir, and the abstract does not "
                                                + "name the collection water, so "
                                                + "'southern' is as precise as this "
                                                + "entry can honestly be.",
                             finding: "Significant seasonal effects in critical swimming "
                                    + "speed, metabolic rate and swimming efficiency. "
                                    + "Compared with spring, autumn fish had a mean "
                                    + "critical swimming speed 72% of spring and an "
                                    + "active metabolic rate 53% of spring, even when "
                                    + "tested at similar temperatures. Underlying the "
                                    + "seasonal change was the reproductive cycle, "
                                    + "particularly autumn gonadal recrudescence. Spring "
                                    + "fish combined high critical swimming speed with "
                                    + "low net cost of transport, consistent with the "
                                    + "spring migration and spawning.",
                             method: "Respirometry and swim-tunnel trials on "
                                   + "field-acclimatized fish sampled each season",
                             verification: .verified),
                    etnierStarnes("Seasonal activity described as following the annual "
                                + "temperature cycle."),
                    boschungMayden("Seasonal movement and activity patterns described "
                                 + "for Alabama waters."),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "smallmouth_buffalo", driver: "spawningHabitat",
                response: "where spawning happens in a reservoir", direction: .conditional,
                statement: "The USFWS habitat model for this species says four things "
                         + "that matter to a per-segment ranking, and one that matters "
                         + "more than the rest. Spawning in reservoirs happens in "
                         + "EMBAYMENTS and along RECENTLY FLOODED SHORELINES, at depths "
                         + "of about 1.2–6.1 m (4–20 ft), in very low current. Eggs are "
                         + "scattered over ALL BOTTOM TYPES — the model says outright "
                         + "that they will spawn over any substrate — with a preference "
                         + "for vegetation and submerged objects WHEN AVAILABLE. And "
                         + "the one that sets the scope of any ranking at all: outside "
                         + "the spawning run this species has 'no heavy seasonal "
                         + "concentration or movement' and sits at relatively uniform "
                         + "densities at all depths along the bottom. There is little "
                         + "to rank for most of the year; the run is the exception.",
                conditions: ["the spawning state — these associations are stated for "
                           + "the run, not for the year",
                             "reservoir rather than river: the low-current and "
                           + "backwater figures are riverine and are extended here",
                             "NO SUBSTRATE CLASS IS PREFERRED; the preference the model "
                           + "records is for vegetation and submerged objects, which is "
                           + "a different variable"],
                lifeStage: "adult",
                evidence: [
                    Evidence(citation: "Edwards, E.A. & Twomey, K. (1982). Habitat "
                                     + "Suitability Index Models: Smallmouth Buffalo. "
                                     + "FWS/OBS-82/10.13. U.S. Fish and Wildlife "
                                     + "Service, Western Energy and Land Use Team, "
                                     + "Fort Collins, Colorado. Quoting Wrenn (1968), "
                                     + "Moody (1970), Jester (1971, 1973), Padilla "
                                     + "(1972), Walburg (1976), Kallemeyn & Novotny "
                                     + "(1977) and Dalquest & Peters (1966).",
                             studyGeography: "United States; the reservoir spawning "
                                           + "figures rest on Wrenn's Wheeler Reservoir "
                                           + "work on the Tennessee River",
                             systemType: .multiSystemReview, studyYear: 1982,
                             strength: .strong, transferability: .high,
                             transferabilityNote: "A federal habitat model written for "
                                                + "exactly this purpose — ranking "
                                                + "habitat — for exactly this species, "
                                                + "and its reservoir spawning statement "
                                                + "cites Wrenn 1968, which is the one "
                                                + "directly transferable source this "
                                                + "project has. Against that: it is a "
                                                + "1982 synthesis, several of its "
                                                + "figures are riverine and extended to "
                                                + "reservoirs by the authors, and its "
                                                + "own littoral-area variable is a "
                                                + "whole-reservoir ratio rather than "
                                                + "anything per-segment.",
                             finding: "In reservoirs, spawning occurs in embayments and "
                                    + "along recently flooded shorelines at depths of "
                                    + "approximately 1.2–6.1 m. In rivers it occurs in "
                                    + "areas with very little current (≤20 cm/sec) such "
                                    + "as backwaters, marshes and pools. Spawning is "
                                    + "initiated by rising water levels and increasing "
                                    + "temperatures. Eggs are scattered over all bottom "
                                    + "types — 'spawning will occur over virtually any "
                                    + "type of bottom' — with a preference for spawning "
                                    + "over vegetation and submerged objects when "
                                    + "available. The species is also found in upstream "
                                    + "headwaters of reservoirs, adjoining inflowing "
                                    + "streams, and areas with moderate current. "
                                    + "Lacustrine distributions are strongly associated "
                                    + "with the bottom at relatively uniform densities "
                                    + "at all depths, with no heavy seasonal "
                                    + "concentration or movement EXCEPT to spawning "
                                    + "areas in the spring.",
                             method: "Federal habitat suitability index synthesis",
                             verification: .verified),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "smallmouth_buffalo", driver: "feedingMode",
                response: "foraging habitat use", direction: .positive,
                statement: "Benthic forager, taking invertebrates from the bottom. "
                         + "A SPECIFIC SUBSTRATE PREFERENCE IS NOT ESTABLISHED: what the "
                         + "sources support is bottom-feeding orientation, and the "
                         + "firmer-substrate contrast with bigmouth buffalo is a "
                         + "qualitative congener comparison rather than a measured "
                         + "preference for a substrate class.",
                conditions: [], lifeStage: nil,
                evidence: [
                    etnierStarnes("Benthic invertebrate feeder."),
                    pflieger("Described as feeding on bottom organisms, with habitat "
                           + "separation from bigmouth buffalo."),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "smallmouth_buffalo", driver: "flowCfs",
                response: "habitat selection", direction: .conditional,
                statement: "More associated with flowing water than bigmouth buffalo, "
                         + "which is the usual basis for separating the two. What that "
                         + "means inside a regulated reservoir pool, where flow is a dam "
                         + "schedule rather than a river, is not established.",
                conditions: ["system type — river versus reservoir pool",
                             "proximity to the main channel"],
                lifeStage: nil,
                evidence: [
                    pflieger("Associated with current and main-channel habitat more than "
                           + "bigmouth buffalo."),
                    ross("Riverine association noted, with habitat separation from "
                       + "congeners."),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "smallmouth_buffalo", driver: "habitatType",
                response: "habitat use", direction: .positive,
                statement: "Adults use river pools, backwaters and main channels, and lakes "
                         + "and reservoirs. Stated with no season: it says a reservoir is "
                         + "buffalo water, not which bank holds them on a given night.",
                conditions: [], lifeStage: nil,
                evidence: [
                    fishBase("Adults occur in river pools, backwaters and main channels, "
                           + "and in lakes and reservoirs.", species: "Ictiobus bubalus"),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "smallmouth_buffalo", driver: "dielPeriod",
                response: "activity and depth", direction: .unknown,
                statement: "No diel pattern established for this species in a southern "
                         + "reservoir. Bowfishing happens at night, so this is a gap that "
                         + "matters more here than the literature reflects.",
                conditions: [], lifeStage: nil, evidence: [],
                conflictNote: nil),
        ],
        knownUnknowns: [
            "Relative abundance of smallmouth versus bigmouth and black buffalo in "
                + "Guntersville specifically, at a modern date.",
            "Whether large adults separate spatially from other adults.",
            "Any diel behaviour, which is the period bowfishing occurs in.",
            "Whether the spawning window is better predicted by temperature rise rate "
                + "than by absolute temperature.",
            "Whether this species selects a particular substrate class. Phase 6 "
                + "research CLOSED this one in the negative: the USFWS habitat model "
                + "states that spawning occurs over virtually any bottom type. What is "
                + "still open is the vegetation-and-submerged-objects preference it "
                + "does record, because Guntersville has neither layer.",
            "Where the 1.2–6.1 m spawning depth band actually sits on this lake. The "
                + "only depth layer is a single 2.74 m contour, which falls INSIDE the "
                + "band and therefore cannot separate a 3 m flat from a 15 m channel.",
            "Where the summer, autumn and winter boundaries sit in a Tennessee River "
                + "reservoir. Wrenn establishes the run and nothing else.",
        ],
        evidenceVersion: "2026-09-25.1")

    // MARK: Grass carp

    static let grassCarp = SpeciesKnowledge(
        speciesId: "grass_carp",
        commonName: "Grass Carp",
        scientificName: "Ctenopharyngodon idella",
        regulationKey: "grass_carp",
        alsoCalled: ["white amur"],
        priority: .primary,
        lifeStages: [
            .init(id: "immature", label: "Immature", approxLengthInches: 6...24,
                  note: "The plan records that Guntersville telemetry showed immature and "
                      + "mature fish moving very differently. That study has not been "
                      + "located, and the distinction is carried here unresolved."),
            .init(id: "mature", label: "Mature", approxLengthInches: 24...40,
                  note: "See above — habitat rules must not be shared with immature fish "
                      + "until the difference is characterised."),
            .init(id: "trophy", label: "Trophy", approxLengthInches: 40...60,
                  note: "Behaviour not separately described."),
        ],
        relationships: [
            BiologicalRelationship(
                speciesId: "grass_carp", driver: "vegetationDensity",
                response: "habitat use and foraging", direction: .positive,
                statement: "Feeds on submersed aquatic vegetation; introduced to North "
                         + "American waters specifically for vegetation control. "
                         + "Association with vegetated water is the least contested thing "
                         + "known about the species.",
                conditions: ["vegetation species composition — preference is not uniform "
                           + "across plant types"],
                lifeStage: nil,
                evidence: [
                    etnierStarnes("Introduced herbivore; feeds on aquatic macrophytes.",
                                  strength: .strong),
                    boschungMayden("Stocked in Alabama waters for aquatic vegetation "
                                 + "control.", strength: .strong),
                    fishBase("Found in lakes, ponds and river backwaters, favouring large, "
                           + "slow or still water with vegetation; tolerates roughly "
                           + "0–38 °C.", species: "Ctenopharyngodon idella"),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "grass_carp", driver: "lifeStage",
                response: "movement and home range", direction: .conditional,
                statement: "Movement differs by an order of magnitude between life "
                         + "stages in this reservoir. Immature fish were sedentary and "
                         + "stayed in vegetation — about 2.2 km of summer movement and a "
                         + "0.10 km² home range on average, with every relocated immature "
                         + "fish in vegetated habitat. Mature fish were highly mobile, "
                         + "averaging 32.7 km over four months and reaching 71.1 km, and "
                         + "ranged beyond the hydrilla colonies entirely. One habitat "
                         + "model cannot describe both.",
                conditions: ["life stage — the two behave as different animals",
                             "vegetation availability, for immature fish",
                             "season — the mature figure spans four months"],
                lifeStage: nil,
                evidence: [
                    Evidence(citation: "Bain, M.B., Webb, D.H., Tangedal, M.D. & "
                                     + "Mangum, L.N. (1990). Movements and habitat use by "
                                     + "grass carp in a large mainstem reservoir.",
                             studyGeography: "Lake Guntersville, Alabama",
                             systemType: .tennesseeRiverReservoir, studyYear: 1990,
                             strength: .strong, transferability: .direct,
                             transferabilityNote: "This reservoir. Nothing else in the "
                                                + "knowledge base is this directly "
                                                + "applicable. The caveat is temporal, not "
                                                + "spatial: the vegetation regime of 1990 "
                                                + "was hydrilla-dominated and Guntersville's "
                                                + "has changed substantially since, so the "
                                                + "BEHAVIOUR transfers but the hydrilla "
                                                + "distribution must not be read as a "
                                                + "current map.",
                             finding: "Telemetry of 25 immature and 10 mature grass carp. "
                                    + "Immature fish averaged 2.2 km of summer movement "
                                    + "with a 0.10 km² average home range, and every "
                                    + "relocated immature fish was in vegetated habitat. "
                                    + "Mature fish averaged 32.7 km over four months, "
                                    + "with a maximum of 71.1 km, and ranged beyond the "
                                    + "hydrilla colonies.",
                             method: "Radio/ultrasonic telemetry; 25 immature, 10 mature",
                             verification: .verified),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "grass_carp", driver: "flowCfs",
                response: "natural reproduction", direction: .conditional,
                statement: "Natural reproduction is generally described as requiring long "
                         + "turbulent river reaches for egg suspension, which reservoirs "
                         + "typically do not provide. Most stocked fish in managed waters "
                         + "are triploid and sterile. Whether any Guntersville population "
                         + "is self-sustaining is not established here.",
                conditions: ["river reach length and turbulence", "ploidy of stocked fish"],
                lifeStage: "mature",
                evidence: [
                    pflieger("Reproduction requires long river reaches; establishment in "
                           + "impounded water is limited."),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "grass_carp", driver: "tributaryFlowCfs",
                response: "upstream tributary migration", direction: .conditional,
                statement: "A portion of the population makes long upstream migrations "
                         + "into tributary and riverine arms on high and increasing "
                         + "discharge, concentrated in April and May at 15–28°C "
                         + "(59–82°F), over distances of 3–108 km. Crucially, sterile "
                         + "triploids did this as readily as fertile diploids — so the "
                         + "movement is not contingent on reproductive success, and a "
                         + "reservoir whose grass carp cannot breed can still have them "
                         + "leave the main lake in spring.",
                conditions: ["season — April and May",
                             "discharge must be high AND rising, not merely present",
                             "15–28°C (59–82°F)",
                             "applies to a minority of the population: 11 of 43 diploids "
                           + "and 9 of 43 triploids in the source study"],
                lifeStage: nil,
                evidence: [
                    Evidence(citation: "Hessler et al. (2023). Movement and upstream "
                                     + "migration of diploid and triploid grass carp in "
                                     + "Truman Reservoir, Missouri. — descriptive title; "
                                     + "journal and full author list not recorded.",
                             studyGeography: "Harry S. Truman Reservoir, Osage River, "
                                           + "Missouri",
                             systemType: .mainstemRiverineReservoir, studyYear: 2023,
                             strength: .strong, transferability: .moderate,
                             transferabilityNote: "A large mainstem impoundment with "
                                                + "long riverine arms, which is "
                                                + "structurally what Guntersville is — "
                                                + "and the tributary embayments here "
                                                + "(the Sequatchie River, Town Creek, "
                                                + "South Sauty Creek) are the obvious "
                                                + "analogue. NOT Paint Rock River, which "
                                                + "enters the Tennessee BELOW Guntersville "
                                                + "Dam in the Wheeler pool and is not a "
                                                + "tributary of this reservoir at all — "
                                                + "it is the gauge that Phase 4 had to "
                                                + "stop resolving Guntersville discharge "
                                                + "to. It sits about "
                                                + "four degrees of latitude north with a "
                                                + "colder thermal regime and a "
                                                + "flood-control rather than "
                                                + "run-of-river operating rule, so the "
                                                + "CALENDAR of the window may shift even "
                                                + "if the temperature band does not.",
                             finding: "Telemetry of 43 fertile diploid and 43 sterile "
                                    + "triploid grass carp. 11 diploids and 9 triploids "
                                    + "performed upstream migrations of 3–108 km, "
                                    + "primarily in April and May during high and "
                                    + "increasing discharge at 15–28°C. Sterile "
                                    + "triploids exhibited migration behaviour similar "
                                    + "to diploids.",
                             method: "Telemetry; 86 fish, both ploidies",
                             verification: .verified),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "grass_carp", driver: "waterTempF",
                response: "feeding rate", direction: .conditional,
                statement: "Plant consumption rises steeply with temperature and the "
                         + "numbers are real: steady feeding begins somewhere in 10–16°C "
                         + "(50–61°F), intensive feeding at 20°C (68°F) and above, with "
                         + "daily intake reported at 50% of body weight at 20°C and up "
                         + "to 120% at 22°C (72°F), falling away by about 35°C (95°F). "
                         + "Note what the sources do NOT agree on: three of them put the "
                         + "optimum at 20–28, 21–26 and 25–28°C. That is an observed "
                         + "window three ways, not a threshold, and 'begins at 10 to "
                         + "16°C' is itself a six-degree band. A sudden temperature DROP "
                         + "is separately reported to disrupt feeding, which is a trend "
                         + "effect no single value can express.",
                conditions: ["rate of change — a sudden drop disrupts feeding "
                           + "independently of the level reached",
                             "plant species available, which the sources vary on",
                             "no southern-reservoir measurement exists; these are pond "
                           + "culture and laboratory figures"],
                lifeStage: nil,
                evidence: [
                    Evidence(citation: "U.S. Fish and Wildlife Service (2024). Grass "
                                     + "Carp (Ctenopharyngodon idella) Ecological Risk "
                                     + "Screening Summary. Quoting Stroganov (1963), "
                                     + "Hickling (1966), Opuszyński (1972), Kokord'ák "
                                     + "(1978), Adámek & Sanh (1981) and Krupauer (1989).",
                             studyGeography: "Multi-source review; the feeding figures "
                                           + "are from European pond culture and "
                                           + "laboratory work",
                             systemType: .multiSystemReview, studyYear: 2024,
                             strength: .strong, transferability: .moderate,
                             transferabilityNote: "A federal risk screening that quotes "
                                                + "its primary sources verbatim, so the "
                                                + "numbers are traceable. They come from "
                                                + "South Bohemian ponds and laboratory "
                                                + "trials rather than a southern US "
                                                + "reservoir, and a pond does not "
                                                + "thermally stratify the way "
                                                + "Guntersville does — so the shape of "
                                                + "the response should transfer better "
                                                + "than the exact degrees.",
                             finding: "Steady plant consumption begins at 10 to 16°C and "
                                    + "intensive feeding occurs at 20°C or higher; daily "
                                    + "intake was 50% of body weight at 20°C and up to "
                                    + "120% at 22°C. Reported optima differ by source: "
                                    + "20–28°C, 21–26°C and 25–28°C. The upper limit of "
                                    + "plant consumption is about 35°C. A sudden "
                                    + "temperature drop may disrupt feeding.",
                             method: "Federal risk screening synthesis of primary sources",
                             verification: .verified),
                    etnierStarnes("Herbivory described as temperature-dependent."),
                ],
                conflictNote: nil),
        ],
        knownUnknowns: [
            "Whether the 1990 movement pattern still holds under the present vegetation "
                + "regime, which has changed substantially since the study.",
            "Whether the Guntersville population is stocked-triploid, naturally "
                + "reproducing, or both.",
            "Vegetation preference by plant species, which matters because hydrilla and "
                + "milfoil are not interchangeable.",
            "Temperature thresholds for feeding in a southern reservoir.",
            "Whether Guntersville grass carp make the spring tributary migration "
                + "Hessler recorded in Missouri, and if so in which arms and on what "
                + "calendar — the temperature band may transfer while the timing does "
                + "not.",
            "What fraction of a reservoir population migrates, and whether the "
                + "quarter-of-tracked-fish figure is a population rate or an artefact "
                + "of which fish were tagged.",
            "Whether migrants return to the main lake, which Hessler does not report.",
        ],
        evidenceVersion: "2026-09-25.1")

    // MARK: Common carp

    static let commonCarp = SpeciesKnowledge(
        speciesId: "common_carp",
        commonName: "Common Carp",
        scientificName: "Cyprinus carpio",
        regulationKey: "common_carp",
        alsoCalled: ["European carp", "mirror carp", "leather carp"],
        priority: .primary,
        lifeStages: [
            .init(id: "juvenile", label: "Juvenile", approxLengthInches: 2...10, note: ""),
            .init(id: "adult", label: "Adult", approxLengthInches: 10...30, note: ""),
        ],
        relationships: [
            BiologicalRelationship(
                speciesId: "common_carp", driver: "dielPeriod",
                response: "depth and habitat use", direction: .conflicting,
                statement: "Whether common carp move shallow at night is genuinely "
                         + "disputed. Reports differ by habitat, season, system and "
                         + "whether fish are spawning, and the disagreement is not "
                         + "resolvable from regional references.",
                conditions: ["season", "spawning state", "habitat type",
                             "water temperature", "turbidity"],
                lifeStage: nil,
                evidence: [
                    etnierStarnes("Described as using shallow vegetated margins, without "
                                + "a consistent diel qualifier."),
                    becker("Northern-water accounts of seasonal movement into shallows; "
                         + "diel pattern not consistently described."),
                    Evidence(citation: "Benito, J. et al. (2015). Common carp diel "
                                     + "activity and habitat use in the lower Ebro "
                                     + "River, Spain. — descriptive title; journal not "
                                     + "recorded.",
                             studyGeography: "Lower Ebro River, Spain",
                             systemType: .mainstemRiverineReservoir,
                             studyYear: 2015, strength: .moderate,
                             transferability: .moderate,
                             transferabilityNote: "A mainstem riverine reservoir, which "
                                                + "is structurally what Guntersville is, "
                                                + "and a long study — 19 months. Against "
                                                + "that: a Mediterranean thermal and "
                                                + "flow regime, an Iberian invasive "
                                                + "population, and a flashier hydrograph "
                                                + "than a TVA run-of-river pool.",
                             finding: "In the warm season, carp used deeper near-bottom "
                                    + "positions with REDUCED activity at night and "
                                    + "shallower positions during the day. Increased "
                                    + "flow was associated with shallower habitat use "
                                    + "and lower activity.",
                             method: "19-month telemetry",
                             verification: .needsVerification),
                    Evidence(citation: "Zhang, X. et al. (2020). Common carp "
                                     + "breeding-season habitat use in the Pearl River, "
                                     + "China. — descriptive title; journal not recorded.",
                             studyGeography: "Pearl River, China",
                             systemType: .largeRiver,
                             studyYear: 2020, strength: .moderate,
                             transferability: .moderate,
                             transferabilityNote: "Subtropical and at a comparable "
                                                + "thermal latitude, and the species is "
                                                + "native there rather than introduced. "
                                                + "But it is an unimpounded large river "
                                                + "rather than a reservoir pool, and the "
                                                + "sampling covers the breeding season "
                                                + "only.",
                             finding: "During the March–June breeding season, carp were "
                                    + "detected MORE at night and used shallow riparian "
                                    + "habitat more frequently at night. Temperature, "
                                    + "water level and discharge all influenced habitat "
                                    + "use.",
                             method: "Acoustic telemetry, March–June breeding season",
                             verification: .needsVerification),
                ],
                conflictNote: "Benito et al. (2015) and Zhang et al. (2020) point in "
                            + "opposite directions on the one question this product "
                            + "actually asks. Benito: warm season, DEEPER and LESS "
                            + "active at night, shallower by day. Zhang: breeding "
                            + "season, MORE detections at night and more shallow "
                            + "riparian use at night. Keep this conflicting — the "
                            + "instruction is explicit and a term of the form 'night = "
                            + "shallow carp' stays forbidden. Note what the two do "
                            + "agree on: discharge modulates habitat use in both, and "
                            + "they sampled different SEASONS in different system "
                            + "types. That is a lead — the disagreement may be "
                            + "spawning-state and system, not a genuine contradiction — "
                            + "and it is a research question, not a licence to pick the "
                            + "half that suits a night-fishing app. Any future diel term "
                            + "must be conditional on biological state, habitat, "
                            + "temperature and flow."),
            BiologicalRelationship(
                speciesId: "common_carp", driver: "waterTempF",
                response: "seasonal activity level", direction: .conditional,
                statement: "Activity follows the annual thermal cycle. CHECKED IN "
                         + "PHASE 5.2 AND STILL UNVERIFIED: no source was found that "
                         + "establishes a seasonal boundary for this species in a "
                         + "southern reservoir. Adams and Parsons measured exactly this "
                         + "for smallmouth buffalo and the result was NOT carried "
                         + "across — a physiological seasonal cycle measured in a "
                         + "catostomid is not evidence about a cyprinid, and borrowing "
                         + "it is the cross-species transfer this project exists to "
                         + "refuse.",
                conditions: ["direction of change, not value alone"],
                lifeStage: nil,
                evidence: [
                    etnierStarnes("Seasonal activity described as following the annual "
                                + "temperature cycle."),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "common_carp", driver: "waterTempF",
                response: "spawning activity", direction: .conditional,
                statement: "The one place in this knowledge base where a source states "
                         + "a bound AS a bound: Swee and McCrimmon report that spawning "
                         + "did not occur below 17°C (63°F), was optimal at 19–23°C "
                         + "(66–73°F), decreased above 26°C (79°F) and ceased at 28°C "
                         + "(82°F). That lower figure is a physiological claim, not a "
                         + "window the authors happened to sample. The season is long — "
                         + "18 May to 26 June in one year and 16 May to 1 August in the "
                         + "next — which is the episodic, multi-bout pattern stated as "
                         + "an observation rather than as folklore. Water LEVEL is named "
                         + "alongside temperature as a major factor.",
                conditions: ["rising temperature",
                             "water level, which both sources name explicitly",
                             "availability of shallow vegetated or flooded margin — a "
                           + "Phase 6 question, not a condition on identifying the season",
                             "CALENDAR DOES NOT TRANSFER: an Ontario May-to-August "
                           + "season says nothing about Alabama dates"],
                lifeStage: "adult",
                evidence: [
                    Evidence(citation: "Swee, U.B. & McCrimmon, H.R. (1966). "
                                     + "Reproductive biology of the carp, Cyprinus "
                                     + "carpio L., in Lake St. Lawrence, Ontario. "
                                     + "Transactions of the American Fisheries Society "
                                     + "95(4): 372–380.",
                             studyGeography: "Lake St. Lawrence, Ontario",
                             systemType: .largeRiver, studyYear: 1966,
                             strength: .strong, transferability: .moderate,
                             transferabilityNote: "Same species, and a temperature "
                                                + "response is more portable than a "
                                                + "habitat association — but this is a "
                                                + "St. Lawrence marsh at 45°N. The "
                                                + "TEMPERATURES may travel; the DATES "
                                                + "certainly do not, and a southern "
                                                + "reservoir reaches 17°C months earlier "
                                                + "and holds above 28°C for much of the "
                                                + "summer, which the Ontario data never "
                                                + "had to describe.",
                             finding: "Spawning did not occur below 17°C, reached "
                                    + "optimum activity at 19 to 23°C, decreased above "
                                    + "26°C and ceased at 28°C. Spawning ran 18 May to "
                                    + "26 June in 1964 and 16 May to 1 August in 1965. "
                                    + "Water temperature and water level were the major "
                                    + "environmental factors affecting spawning and egg "
                                    + "survival.",
                             method: "Two seasons of marsh spawning observations, 1964–65",
                             verification: .verified),
                    Evidence(citation: "New Jersey Division of Fish and Wildlife. Common "
                                     + "Carp habitat requirements sheet. Citing Swee & "
                                     + "McCrimmon (1966), Jester (1974) and Edwards & "
                                     + "Twomey (1982).",
                             studyGeography: "New Jersey (agency synthesis)",
                             systemType: .multiSystemReview, studyYear: nil,
                             strength: .moderate, transferability: .moderate,
                             transferabilityNote: "A state agency habitat sheet, useful "
                                                + "as corroboration of the primary "
                                                + "source rather than as evidence in its "
                                                + "own right. Its 18–23°C is narrower "
                                                + "than Swee & McCrimmon's own numbers, "
                                                + "which is worth noticing: agency "
                                                + "syntheses tighten ranges.",
                             finding: "Reproduction May–June at 18–23°C, in water under "
                                    + "1.8 m over aquatic or flooded terrestrial "
                                    + "vegetation in calm or slow water; fluctuating "
                                    + "water levels can impact reproductive success.",
                             method: "Agency habitat-requirements synthesis",
                             verification: .verified),
                    etnierStarnes("Spring spawning in shallow weedy or flooded margins."),
                    ross("Spring spawning described for southern waters, in shallow "
                       + "vegetated habitat."),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "common_carp", driver: "habitatType",
                response: "habitat use", direction: .positive,
                statement: "Favours large bodies of slow-flowing or standing water with soft "
                         + "bottom sediment, in well-vegetated lakes, feeding on bottom "
                         + "organisms and plants. Stated with no season. The species is "
                         + "hardy and tolerant of a wide range of conditions, so this is "
                         + "where it does best, not the only place it is found.",
                conditions: [], lifeStage: nil,
                evidence: [
                    fishBase("Warm, slow or still water — lowland rivers and large, "
                           + "well-vegetated lakes; tolerant of a wide range of conditions "
                           + "but most often in large slow or standing water over soft "
                           + "sediment.", species: "Cyprinus carpio"),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "common_carp", driver: "turbidityFNU",
                response: "habitat tolerance", direction: .positive,
                statement: "Highly tolerant of turbid water, and its own benthic foraging "
                         + "resuspends sediment. Tolerance is not the same as preference, "
                         + "and the distinction is not resolved in these sources.",
                conditions: ["tolerance established; preference not established"],
                lifeStage: nil,
                evidence: [
                    etnierStarnes("Tolerant of turbid and degraded conditions.",
                                  strength: .strong),
                    pflieger("Associated with turbid water; feeding disturbs bottom "
                           + "sediments."),
                ],
                conflictNote: nil),
        ],
        knownUnknowns: [
            "Which variables mediate the diel conflict — the single most useful thing "
                + "that could be learned about this species for a night-fishing product.",
            "Whether turbidity tolerance is also a preference.",
            "Southern-reservoir-specific spawning temperature, as opposed to the "
                + "range quoted across the species' whole range.",
            "Bout count, spacing and the thermal condition for a SECOND spawning "
                + "bout. The model can now represent re-entry; nothing establishes how "
                + "many times it should fire here.",
        ],
        evidenceVersion: "2026-09-25.1")

    // MARK: Spotted gar

    static let spottedGar = SpeciesKnowledge(
        speciesId: "spotted_gar",
        commonName: "Spotted Gar",
        scientificName: "Lepisosteus oculatus",
        regulationKey: "longnose_spotted_gar",
        alsoCalled: [],
        priority: .primary,
        lifeStages: [
            .init(id: "juvenile", label: "Juvenile", approxLengthInches: 3...14, note: ""),
            .init(id: "adult", label: "Adult", approxLengthInches: 14...36, note: ""),
        ],
        relationships: [
            BiologicalRelationship(
                speciesId: "spotted_gar", driver: "waterTempTrend",
                response: "spring seasonal movement", direction: .conditional,
                statement: "Moves into flooded and backwater habitat in spring as water "
                         + "temperature and stage RISE TOGETHER. The pairing is the "
                         + "finding: neither warm water at a low stage nor a high stage "
                         + "in cold water describes the same event, which is why this is "
                         + "recorded against trend rather than against a value.",
                conditions: ["rising temperature and rising stage together",
                             "existence of accessible flooded or backwater habitat, "
                           + "which is a Phase 6 question and not a condition on "
                           + "identifying the season"],
                lifeStage: nil,
                evidence: [
                    Evidence(citation: "Snedden, G.A., Kelso, W.E. & Rutherford, D.A. "
                                     + "(1999). Diel and seasonal patterns of spotted gar "
                                     + "movement and habitat use in the lower Atchafalaya "
                                     + "River Basin, Louisiana. Transactions of the "
                                     + "American Fisheries Society 128(1).",
                             studyGeography: "Lower Atchafalaya River Basin, Louisiana "
                                           + "(seasonal component)",
                             systemType: .floodplainRiverBackwater, studyYear: 1999,
                             strength: .strong, transferability: .moderate,
                             transferabilityNote: "Southern, comparable latitude, same "
                                                + "species, telemetry. The caveat is "
                                                + "what STAGE means: in the Atchafalaya "
                                                + "it is river flood stage opening a "
                                                + "floodplain, and in a TVA pool it is a "
                                                + "managed elevation that moves through "
                                                + "a much smaller range. Treating the "
                                                + "two as equivalent is an assumption "
                                                + "this entry does not make for you.",
                             finding: "A spring seasonal movement response associated "
                                    + "with rising water temperature and rising stage, "
                                    + "into flooded and backwater habitat.",
                             method: "Telemetry with diel and seasonal sampling",
                             verification: .verified),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "spotted_gar", driver: "waterTempF",
                response: "seasonal activity level", direction: .conditional,
                statement: "Activity follows the annual thermal cycle. CHECKED IN "
                         + "PHASE 5.2 AND STILL UNVERIFIED: Snedden establishes a SPRING "
                         + "movement and nothing about autumn or winter, and one "
                         + "season’s evidence must not be spread across the whole "
                         + "year. No source gives a seasonal boundary for this species.",
                conditions: ["direction of change, not value alone"],
                lifeStage: nil,
                evidence: [
                    etnierStarnes("Seasonal activity described as following the annual "
                                + "temperature cycle."),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "spotted_gar", driver: "waterTempF",
                response: "spawning activity", direction: .conditional,
                statement: "The research question, answered — and the answer was inside "
                         + "a paper already in this knowledge base. Snedden et al. "
                         + "report that increasing photoperiod AND water temperature at "
                         + "15°C (59°F) initiated spring spawning in Louisiana. Tyler "
                         + "and Granger put the most intense spawning in mid-May in "
                         + "Oklahoma, with a female trailed by three to five males "
                         + "through densely vegetated shallows. Cudmore-Vokey and Minns "
                         + "give the spawning temperature range as 21–26°C (70–79°F). "
                         + "Those last two are not the same number as 15°C and must not "
                         + "be averaged into one: 15°C is where spawning STARTS, 21–26°C "
                         + "is where it has been recorded happening. Initiation and "
                         + "occurrence are different measurements of different things.",
                conditions: ["photoperiod must be INCREASING — Snedden names it "
                           + "alongside temperature, not instead of it",
                             "the 15°C initiation figure and the 21–26°C occurrence "
                           + "range describe different parts of the same season",
                             "vegetated shallows for egg deposition — Phase 6"],
                lifeStage: "adult",
                evidence: [
                    Evidence(citation: "Snedden, G.A., Kelso, W.E. & Rutherford, D.A. "
                                     + "(1999), as reported in COSEWIC (2005/2015) "
                                     + "Assessment and Status Report on the Spotted Gar.",
                             studyGeography: "Louisiana",
                             systemType: .floodplainRiverBackwater, studyYear: 1999,
                             strength: .strong, transferability: .moderate,
                             transferabilityNote: "The same Louisiana telemetry work "
                                                + "already cited here for diel and "
                                                + "seasonal movement. Read through "
                                                + "COSEWIC rather than the paper itself, "
                                                + "which is why the figure is recorded "
                                                + "as COSEWIC attributes it.",
                             finding: "Increasing photoperiod and water temperatures at "
                                    + "15°C initiated spring spawning in Louisiana.",
                             method: "Field study, reported via a national status review",
                             verification: .verified),
                    Evidence(citation: "Tyler, J.D. & Granger, R.L. (1984), as reported "
                                     + "in COSEWIC (2005/2015) Assessment and Status "
                                     + "Report on the Spotted Gar.",
                             studyGeography: "Oklahoma", systemType: .unknown,
                             studyYear: 1984, strength: .moderate,
                             transferability: .moderate,
                             transferabilityNote: "Mid-continental and warm-temperate, "
                                                + "same species, direct spawning "
                                                + "observation. The water body type is "
                                                + "not recorded in the status report and "
                                                + "has not been filled in here.",
                             finding: "Most intense spawning in mid-May. One large "
                                    + "female, closely accompanied by three to five much "
                                    + "smaller males, swam slowly through densely "
                                    + "vegetated areas and deposited eggs while jerking "
                                    + "and thrashing in the shallows.",
                             method: "Direct spawning observation",
                             verification: .needsVerification),
                    Evidence(citation: "Cudmore-Vokey, B. & Minns, C.K. (2002), as "
                                     + "reported in COSEWIC (2005/2015) Assessment and "
                                     + "Status Report on the Spotted Gar.",
                             studyGeography: "Great Lakes basin synthesis",
                             systemType: .multiSystemReview, studyYear: 2002,
                             strength: .moderate, transferability: .low,
                             transferabilityNote: "A Great Lakes life-history synthesis "
                                                + "describing the northern edge of the "
                                                + "species' range, where spotted gar is "
                                                + "at risk. A northern-limit population "
                                                + "spawning range is the LEAST "
                                                + "transferable kind of figure to "
                                                + "Alabama, and it is kept because it "
                                                + "disagrees usefully with the 15°C "
                                                + "initiation figure.",
                             finding: "Spawning temperature reported to range from 21°C "
                                    + "to 26°C.",
                             method: "Life-history synthesis",
                             verification: .needsVerification),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "spotted_gar", driver: "vegetationDensity",
                response: "habitat use", direction: .positive,
                statement: "Associated with vegetated, low-current backwater and shallow "
                         + "margin habitat — more so than longnose gar, which is the usual "
                         + "basis for separating the two.",
                conditions: [], lifeStage: nil,
                evidence: [
                    etnierStarnes("Associated with quiet, vegetated water."),
                    ross("Backwater and vegetated habitat association described for "
                       + "southern waters."),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "spotted_gar", driver: "dissolvedOxygen",
                response: "habitat tolerance", direction: .negative,
                statement: "Facultative air breathing via a vascularised gas bladder lets "
                         + "gar occupy water with oxygen levels that exclude most fish. "
                         + "That makes low-oxygen vegetated backwater usable habitat "
                         + "rather than a barrier.",
                conditions: ["air-breathing dependence rises as temperature rises and "
                           + "oxygen falls"],
                lifeStage: nil,
                evidence: [
                    etnierStarnes("Air-breathing capability noted for Lepisosteus.",
                                  strength: .strong),
                    ross("Aerial respiration described, permitting use of hypoxic water."),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "spotted_gar", driver: "dielPeriod",
                response: "movement, shoreline use and feeding", direction: .positive,
                statement: "Spotted gar are more active at night, orient to the "
                         + "shoreline, prefer submerged branch habitat, and feed more "
                         + "heavily after dark. This is the clearest nocturnal signal in "
                         + "the knowledge base, and it is the period this product "
                         + "operates in.",
                conditions: [],
                lifeStage: nil,
                evidence: [
                    Evidence(citation: "Snedden, G.A., Kelso, W.E. & Rutherford, D.A. "
                                     + "(1999). Diel and seasonal patterns of spotted gar "
                                     + "movement and habitat use in the lower Atchafalaya "
                                     + "River Basin, Louisiana. Transactions of the "
                                     + "American Fisheries Society 128(1).",
                             studyGeography: "Lower Atchafalaya River Basin, Louisiana",
                             systemType: .floodplainRiverBackwater, studyYear: 1999,
                             strength: .strong, transferability: .moderate,
                             transferabilityNote: "Southern, comparable latitude and "
                                                + "thermal regime, and a telemetry study "
                                                + "of the same species — but a floodplain "
                                                + "river basin rather than a mainstem "
                                                + "reservoir. The diel signal is likely to "
                                                + "transfer; the specific habitat "
                                                + "structure (submerged branches, "
                                                + "backwater connectivity) may not map "
                                                + "onto a Tennessee River impoundment.",
                             finding: "Nocturnal movement, orientation toward the "
                                    + "shoreline, preference for submerged branch "
                                    + "habitat, and higher feeding activity at night.",
                             method: "Telemetry with diel and seasonal sampling",
                             verification: .verified),
                    etnierStarnes("Aerial respiration frequency described as rising with "
                                + "temperature and falling oxygen."),
                ],
                conflictNote: nil),
        ],
        knownUnknowns: [
            "Whether the Atchafalaya submerged-branch preference maps onto reservoir "
                + "habitat structure, which has different cover types.",
            "How spotted and longnose gar partition Guntersville specifically.",
            "Any spawning temperature or timing at all — the single blocker standing "
                + "between this species and a complete state model.",
            "Whether reservoir pool elevation is a usable analogue for the river flood "
                + "stage Snedden’s spring movement keys on. The ranges differ by an "
                + "order of magnitude.",
        ],
        evidenceVersion: "2026-09-19.3")

    // MARK: Longnose gar

    static let longnoseGar = SpeciesKnowledge(
        speciesId: "longnose_gar",
        commonName: "Longnose Gar",
        scientificName: "Lepisosteus osseus",
        regulationKey: "longnose_spotted_gar",
        alsoCalled: ["needlenose gar"],
        priority: .primary,
        lifeStages: [
            .init(id: "juvenile", label: "Juvenile", approxLengthInches: 4...18, note: ""),
            .init(id: "adult", label: "Adult", approxLengthInches: 18...60, note: ""),
        ],
        relationships: [
            BiologicalRelationship(
                speciesId: "longnose_gar", driver: "waterTempF",
                response: "seasonal activity level", direction: .conditional,
                statement: "Activity follows the annual thermal cycle. CHECKED IN "
                         + "PHASE 5.2 AND STILL UNVERIFIED. It is worth saying what the "
                         + "Florida record implies: a population that spawns in December "
                         + "in near-constant spring water has an annual cycle that "
                         + "temperature alone plainly does not run.",
                conditions: ["direction of change, not value alone"],
                lifeStage: nil,
                evidence: [
                    etnierStarnes("Seasonal activity described as following the annual "
                                + "temperature cycle."),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "longnose_gar", driver: "habitatOpenness",
                response: "habitat use", direction: .positive,
                statement: "Uses more open and main-channel-associated water than spotted "
                         + "gar, and tolerates a wider range of conditions. The separation "
                         + "is described qualitatively rather than quantitatively.",
                conditions: [], lifeStage: nil,
                evidence: [
                    etnierStarnes("Wider habitat breadth than congeners; found in open "
                                + "water as well as backwater."),
                    boschungMayden("Widely distributed in Alabama waters across habitat "
                                 + "types."),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "longnose_gar", driver: "waterTempF",
                response: "spawning activity", direction: .conditional,
                statement: "The clearest demonstration in this knowledge base that an "
                         + "observed temperature range is NOT a switch. Netsch and Witt "
                         + "recorded Missouri spawning at 17.8–21.1°C (64–70°F). In "
                         + "Florida, spawning BEGINS IN DECEMBER AND JANUARY and may run "
                         + "to April. Elsewhere breeding may occur as late as August. "
                         + "Any single cutoff would be wrong by months somewhere in the "
                         + "species' range, and Guntersville sits between the two. What "
                         + "the sources agree on is the SHAPE: spawning is cued by "
                         + "INCREASING photoperiod, water level and temperature "
                         + "together. They also agree there is no substrate rule — "
                         + "longnose gar have been recorded spawning over hydrilla, "
                         + "stumps, gravel, rock riffles, sand, boulders, bedrock, "
                         + "smallmouth bass nests and bare open shoreline.",
                conditions: ["all three cues rising together — photoperiod, stage and "
                           + "temperature",
                             "LATITUDE: the same species spawns in December in Florida "
                           + "and in May in Missouri",
                             "no substrate requirement is supported"],
                lifeStage: "adult",
                evidence: [
                    Evidence(citation: "Netsch, N.F. & Witt, A. (1962). Contributions to "
                                     + "the life history of the longnose gar, Lepisosteus "
                                     + "osseus, in Missouri. Transactions of the American "
                                     + "Fisheries Society. Read via Fishes of Texas "
                                     + "(fishesoftexas.org), which attributes the figure "
                                     + "to Dean (1895) and Netsch & Witt (1962).",
                             studyGeography: "Missouri", systemType: .largeRiver,
                             studyYear: 1962, strength: .moderate,
                             transferability: .moderate,
                             transferabilityNote: "Mid-continental, same species, a "
                                                + "foundational life-history study. Read "
                                                + "through a secondary compilation "
                                                + "rather than the paper, and from a "
                                                + "river rather than a reservoir, four "
                                                + "degrees of latitude north of "
                                                + "Guntersville.",
                             finding: "Spawning typically when water temperature is "
                                    + "between 17.8 and 21.1°C (64–70°F). Breeding may "
                                    + "occur as late as August depending on geographic "
                                    + "location (Carlander 1969, Wiley 1980).",
                             method: "Life-history study",
                             verification: .verified),
                    Evidence(citation: "Hawthorne, W.H., Sulak, K.J. & Walsh, S.J. "
                                     + "(2024). Spawning within Floating Vegetation: "
                                     + "Novel Underwater Observations of Lepisosteus "
                                     + "osseus (Longnose Gar). Southeastern Naturalist "
                                     + "23(4).",
                             studyGeography: "Ichetucknee River, north Florida",
                             systemType: .largeRiver, studyYear: 2024,
                             strength: .moderate, transferability: .moderate,
                             transferabilityNote: "Southern and same species, but a "
                                                + "first-magnitude spring run — clear, "
                                                + "thermally near-constant water. That "
                                                + "is exactly WHY it matters here: in "
                                                + "water that barely changes "
                                                + "temperature, spawning still has a "
                                                + "season, so temperature cannot be the "
                                                + "whole trigger.",
                             finding: "In Florida, spawning begins in December and "
                                    + "January and may extend to April. Spawning may be "
                                    + "cued by increasing photoperiods, water levels and "
                                    + "temperatures, and repeat spawning occurs at a "
                                    + "small number of selected sites. Spawning "
                                    + "substrates recorded across the literature include "
                                    + "hydrilla beds, stump fields, gravel, rock riffles, "
                                    + "sand beds, boulders and bedrock, smallmouth bass "
                                    + "nests, and barren rocky points and open "
                                    + "shorelines.",
                             method: "In situ underwater observation, 18–19 February 2023",
                             verification: .verified),
                    etnierStarnes("Spring spawning in shallow water over vegetation or "
                                + "gravel."),
                    ross("Spring spawning described for southern populations."),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "longnose_gar", driver: "dissolvedOxygen",
                response: "habitat tolerance", direction: .negative,
                statement: "Air-breathing as for spotted gar, permitting use of water "
                         + "other species leave.",
                conditions: [], lifeStage: nil,
                evidence: [
                    etnierStarnes("Aerial respiration noted for Lepisosteus.",
                                  strength: .strong),
                ],
                conflictNote: nil),
        ],
        knownUnknowns: [
            "Quantitative habitat separation from spotted gar in a Tennessee River "
                + "reservoir.",
            "Whether clarity affects habitat selection or only huntability.",
            "Any Tennessee River observation of the spawning window. Everything held "
                + "for this species is range-wide reference material.",
        ],
        evidenceVersion: "2026-09-19.3")

    // MARK: Bigmouth buffalo (secondary)

    static let bigmouthBuffalo = SpeciesKnowledge(
        speciesId: "bigmouth_buffalo",
        commonName: "Bigmouth Buffalo",
        scientificName: "Ictiobus cyprinellus",
        regulationKey: "buffalo",
        alsoCalled: ["gourdhead", "redmouth buffalo"],
        priority: .secondary,
        lifeStages: [
            .init(id: "adult", label: "Adult", approxLengthInches: 14...36, note: ""),
            .init(id: "old", label: "Old adult", approxLengthInches: 30...40,
                  note: "Documented extreme longevity means an 'adult' can span decades; "
                      + "whether behaviour changes across that span is unknown."),
        ],
        relationships: [
            BiologicalRelationship(
                speciesId: "bigmouth_buffalo", driver: "feedingMode",
                response: "habitat use", direction: .positive,
                statement: "Filter-feeds on zooplankton in the water column, unlike "
                         + "smallmouth buffalo's benthic foraging. This is the most "
                         + "consequential difference between the two for habitat, and the "
                         + "reason they should never share a habitat model.",
                conditions: [], lifeStage: nil,
                evidence: [
                    etnierStarnes("Planktivorous filter feeder, contrasted with "
                                + "smallmouth buffalo's benthic feeding.", strength: .strong),
                    becker("Filter feeding on zooplankton described in northern waters."),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "bigmouth_buffalo", driver: "flowCfs",
                response: "habitat selection", direction: .negative,
                statement: "More associated with still or slow water — lakes, backwaters, "
                         + "impoundments — than smallmouth buffalo.",
                conditions: [], lifeStage: nil,
                evidence: [
                    pflieger("Lentic and backwater association, contrasted with "
                           + "smallmouth buffalo."),
                    becker("Lake and slow-river association in Wisconsin waters."),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "bigmouth_buffalo", driver: "age",
                response: "population structure", direction: .positive,
                statement: "Documented to exceed 100 years, with populations in the "
                         + "studied northern waters dominated by old fish and showing "
                         + "long recruitment gaps. If that structure held here it would "
                         + "make the species unusually sensitive to harvest — but the "
                         + "finding is northern and its transfer is untested.",
                conditions: ["established for northern populations only"],
                lifeStage: nil,
                evidence: [
                    Evidence(citation: "Lackmann, A.R., Andrews, A.H., Butler, M.G., "
                                     + "Bielak-Lackmann, E.S. & Clark, M.E. (2019). "
                                     + "Bigmouth Buffalo Ictiobus cyprinellus sets "
                                     + "freshwater teleost record as improved age analysis "
                                     + "reveals centenarian longevity. "
                                     + "Communications Biology 2:197.",
                             studyGeography: "Minnesota / North Dakota",
                             systemType: .naturalLake, studyYear: 2019,
                             strength: .strong, transferability: .low,
                             transferabilityNote: "Northern natural lakes at the edge of "
                                                + "the range. Longevity and recruitment "
                                                + "structure in a southern reservoir are "
                                                + "not established and may differ "
                                                + "substantially.",
                             finding: "Bomb-radiocarbon ageing established individuals "
                                    + "over 100 years old, with strongly age-skewed "
                                    + "populations.",
                             method: "Bomb radiocarbon age validation, otolith analysis",
                             verification: .needsVerification),
                ],
                conflictNote: nil),
        ],
        knownUnknowns: [
            "Whether bigmouth buffalo occur in Guntersville at all in meaningful numbers.",
            "Whether the northern longevity and recruitment findings transfer to a "
                + "southern reservoir — a conservation question before a targeting one.",
        ],
        evidenceVersion: "2026-09-19.2")

    // MARK: Black buffalo (secondary)

    static let blackBuffalo = SpeciesKnowledge(
        speciesId: "black_buffalo",
        commonName: "Black Buffalo",
        scientificName: "Ictiobus niger",
        regulationKey: "buffalo",
        alsoCalled: ["current buffalo"],
        priority: .secondary,
        lifeStages: [
            .init(id: "adult", label: "Adult", approxLengthInches: 14...36, note: ""),
        ],
        relationships: [
            BiologicalRelationship(
                speciesId: "black_buffalo", driver: "flowCfs",
                response: "habitat selection", direction: .positive,
                statement: "Described as the most current-associated of the three buffalo "
                         + "species, using deeper and faster water. The species is also "
                         + "the least studied and is routinely misidentified as smallmouth "
                         + "buffalo, so accounts may be contaminated.",
                conditions: ["identification reliability"],
                lifeStage: nil,
                evidence: [
                    pflieger("Associated with deeper, faster water than congeners."),
                    etnierStarnes("Least common of the three buffalo species in Tennessee "
                                + "waters; identification difficulties noted.",
                                  strength: .weak),
                ],
                conflictNote: nil),
            BiologicalRelationship(
                speciesId: "black_buffalo", driver: "identification",
                response: "record reliability", direction: .conflicting,
                statement: "Field separation from smallmouth buffalo is unreliable, so "
                         + "both presence records and habitat accounts may be wrong in "
                         + "either direction. Any user-reported black buffalo should be "
                         + "treated as buffalo-of-uncertain-species.",
                conditions: [], lifeStage: nil,
                evidence: [
                    etnierStarnes("Identification difficulty between black and smallmouth "
                                + "buffalo noted.", strength: .weak),
                ],
                conflictNote: "Records cannot be trusted at species level without "
                            + "verification. This affects presence, abundance and habitat "
                            + "accounts simultaneously, and it means citizen-reported data "
                            + "for this species needs a confidence discount that the other "
                            + "buffalo do not."),
        ],
        knownUnknowns: [
            "Whether black buffalo occur in Guntersville at all.",
            "Whether any habitat account for this species is uncontaminated by "
                + "smallmouth buffalo misidentification.",
        ],
        evidenceVersion: "2026-09-19.2")
}
