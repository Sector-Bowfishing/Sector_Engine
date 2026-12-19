//
//  ConditionsSnapshot.swift
//  Sector
//
//  ONE fetch of the live inputs both conditions surfaces need.
//
//  The dashboard gauge (ShootingConditionsModel) and Tonight's window
//  (ConditionsForecastService) are independent singletons that each used to
//  pull the SAME five readings — Open-Meteo current conditions plus four USGS
//  gages — on every dashboard load. That cost twice the network for identical
//  data, and because the two races were independent, the window regularly
//  resolved before the score, announcing a prime time above a still-spinning
//  gauge.
//
//  This coalesces both callers onto a single in-flight fetch and caches the
//  result briefly, so they see the SAME snapshot and can't disagree.
//
//  Lives in SwiftData/Models/ so Xcode picks it up automatically — every other
//  folder needs a manual project.pbxproj entry.
//

import Foundation
#if canImport(CoreLocation)
import CoreLocation
#endif

/// The live inputs a conditions evaluation is built from.
struct ConditionsSnapshot {
    let weather: WeatherReading?
    let water: WaterLevelReading?
    let discharge: WaterLevelReading?
    let waterTemp: WaterLevelReading?
    /// Modeled surface temp (air-temp thermal lag) — the always-available layer
    /// used when no gage is close, which is almost everywhere.
    let waterTempModel: WaterTempModel?
    let turbidity: WaterLevelReading?
    /// TVA's schedule + release for the nearest dam, when this is a TVA
    /// tailwater. nil everywhere else, and the USGS trend carries the current.
    let generation: DamGeneration?
    /// Active NWS alerts for the point — shown as pills AND (for severe-wind
    /// Warnings) fed into the score via `alertWindFloorMph`, so the pill and the
    /// number can never disagree. Fetched here in the SHARED snapshot so every
    /// surface (gauge, 7-night, lake alerts, trips) scores the same night the same.
    let alerts: [WeatherAlert]
    /// MRMS radar-gauge rainfall (watershed 72 h + 14-day point series) for the
    /// clarity model — catches localized/upstream rain Open-Meteo's point model
    /// misses. nil when IEM is unreachable (clarity falls back to Open-Meteo).
    let mrms: MrmsPrecip?
    /// Clarity's own inflow gauge: this arm's USGS discharge site, or nil (see
    /// ClarityGauge). Not the nearest gauge — that is `discharge`.
    var clarityDischarge: WaterLevelReading? = nil
    let fetchedAt: Date

    /// With no weather AND no gage there's nothing real to score — callers use
    /// this to avoid showing a misleading moon-only result.
    var hasAnyLiveInput: Bool { weather != nil || water != nil }

    /// Highest wind floor (mph) implied by an active severe-wind Warning, or nil.
    /// A live warning outranks the smoothed forecast wind (a Severe Thunderstorm
    /// Warning = 58+ mph gusts NOW that Open-Meteo's hourly often misses).
    var alertWindFloorMph: Double? { alerts.compactMap(\.impliedWindFloorMph).max() }

    /// The most-urgent active safety WARNING (tornado / severe thunderstorm / flash
    /// flood / marine) covering the point, if any — feeds the storm safety gate so
    /// a warned night can never read Prime, even when the forecast model missed the
    /// storm entirely. `alerts` is sorted most-severe-first, so the first match is
    /// the one to surface as the binding "why".
    var severeWarningLabel: String? { alerts.first(where: { $0.impliesUnsafeToFish })?.event }

    /// The single water-temperature resolution (Stage 2E): the score and the
    /// response both take this one state, so "shown" always equals "scored".
    func resolvedWaterTemp(at date: Date) -> ResolvedWaterTemperatureState {
        WaterTemperatureResolver.resolve(measurement: waterTemp, model: waterTempModel, at: date)
    }

    /// The engine input for `date` at `coordinate` — the ONE snapshot → input
    /// mapping. The gauge, the score-only path and the 7-night forecast base all
    /// build here. They used to each spell out this argument list, and the
    /// forecast's copy dropped `severeWarningLabel`: during an active warning the
    /// gauge capped at 25 while tonight's night and the Tonight curve did not.
    func engineInput(coordinate: CLLocationCoordinate2D, date: Date) -> ConditionsInput {
        engineInput(coordinate: coordinate, date: date, resolvedWaterTemp: resolvedWaterTemp(at: date))
    }

    /// Same mapping with a caller-supplied resolution, for the /conditions route
    /// that also puts the resolved state in the response.
    func engineInput(coordinate: CLLocationCoordinate2D, date: Date,
                     resolvedWaterTemp: ResolvedWaterTemperatureState) -> ConditionsInput {
        ConditionsInputBuilder.build(
            coordinate: coordinate, date: date,
            weather: weather, water: water, discharge: discharge,
            waterTempC: waterTemp,
            // The modeled water temp, so a lake with no temp gage scores off the
            // model rather than falling through to raw AIR temp.
            modeledWaterTempF: waterTempModel?.currentF,
            turbidity: turbidity, generation: generation,
            alertWindFloorMph: alertWindFloorMph,
            severeWarningLabel: severeWarningLabel,
            rainWatershed72hIn: mrms?.watershed72hIn,
            clarityDischarge: clarityDischarge,
            resolvedWaterTemp: resolvedWaterTemp)
    }
}

/// Serialises and caches the shared fetch. An actor so concurrent callers
/// can't both start one.
actor ConditionsSnapshotProvider {
    static let shared = ConditionsSnapshotProvider()
    private init() {}

    /// How long a snapshot stays good. These inputs move on the order of an
    /// hour (USGS posts every 15–60 min); 5 minutes keeps a tab-switch or a
    /// second card free while never showing meaningfully stale weather.
    static let defaultMaxAge: TimeInterval = 5 * 60

    private var cache: [String: ConditionsSnapshot] = [:]
    /// In-flight fetches by location key — the coalescing that makes two
    /// simultaneous callers share one network round trip instead of racing.
    private var inFlight: [String: Task<ConditionsSnapshot, Never>] = [:]

    /// ~100 m of precision: enough that drifting around a ramp reuses the
    /// snapshot, not so coarse that picking another city does.
    private nonisolated func key(_ c: CLLocationCoordinate2D) -> String {
        String(format: "%.3f,%.3f", c.latitude, c.longitude)
    }

    /// The shared snapshot for `coordinate`.
    /// - Parameter force: pull-to-refresh — bypass the cache, but still join an
    ///   in-flight fetch rather than starting a third one.
    func snapshot(for coordinate: CLLocationCoordinate2D,
                  force: Bool = false,
                  maxAge: TimeInterval = defaultMaxAge) async -> ConditionsSnapshot {
        let k = key(coordinate)

        if let running = inFlight[k] { return await running.value }
        if !force, let hit = cache[k], Date().timeIntervalSince(hit.fetchedAt) < maxAge {
            return hit
        }

        let task = Self.sharedFetch { () async -> ConditionsSnapshot in
            // Every input is bounded independently (see Deadline.swift): a single
            // stalled upstream drops to nil — a dormant factor — instead of
            // holding the whole snapshot (and the HTTP response behind it) open
            // until Cloud Run's 60s guillotine. A partial score beats no score.
            // Budgets: the weather family is 9s (each host already fails fast at
            // 8s and the two race), generation is 12s because it federates across
            // operator feeds + a CWMS enrich hop.
            async let weather = withDeadline(9, "weather") {
                try? await WeatherService.shared.conditions(near: coordinate)
            }
            async let water = withDeadline(9, "water") {
                try? await WaterLevelService.shared.latestReading(near: coordinate)
            }
            async let discharge = withDeadline(9, "discharge") {
                try? await WaterLevelService.shared.nearestDischarge(near: coordinate)
            }
            async let temp = withDeadline(9, "waterTemp") { () -> WaterLevelReading? in
                // The lake's own sensor when the spot is on a lake that has one;
                // otherwise a USGS lake gauge close by; otherwise nil (the model).
                if let lake = LakeDirectory.nearest(to: coordinate, withinMiles: 10),
                   lake.tempSensor != nil,
                   let reading = await LakeTempSensorService.latest(for: lake) {
                    return reading
                }
                return try? await WaterLevelService.shared.nearestWaterTemp(near: coordinate)
            }
            async let tempModel = withDeadline(9, "waterTempModel") {
                await WaterTemperatureService.model(near: coordinate)
            }
            async let turbidity = withDeadline(9, "turbidity") {
                try? await WaterLevelService.shared.nearestTurbidity(near: coordinate)
            }
            async let generation = withDeadline(12, "generation") {
                await GenerationService.shared.generation(near: coordinate)
            }
            async let alerts = withDeadline(8, "alerts") { () -> [WeatherAlert]? in
                await WeatherAlertsService.shared.activeAlerts(near: coordinate)
            }
            async let mrms = withDeadline(8, "mrms") {
                await MrmsPrecipService.shared.recent(near: coordinate)
            }
            var snap = ConditionsSnapshot(weather: await weather,
                                      water: await water,
                                      discharge: await discharge,
                                      waterTemp: await temp,
                                      waterTempModel: await tempModel,
                                      turbidity: await turbidity,
                                      generation: await generation,
                                      alerts: await alerts ?? [],
                                      mrms: await mrms,
                                      fetchedAt: Date())
            // Clarity's own gauge (ClarityGauge), read after everything above:
            // only gauged arms pay for it (one USGS call; up to three with
            // `ENGINE_USGS_SITE_API=v1`, inside the same 3 s). Kept out of the
            // `async let` group — nesting it with the nearest-discharge lookup
            // in one child task aborted the Linux runtime ("freed pointer was
            // not the last allocation", revs 00041-00042).
            snap.clarityDischarge = await withDeadline(3, "clarityDischarge") {
                await ClarityGauge.reading(near: coordinate)
            }
            return snap
        }
        inFlight[k] = task
        let result = await task.value
        inFlight[k] = nil
        // Only cache something worth reusing — caching a total failure would
        // pin the dashboard to "no data" for the whole TTL.
        if result.hasAnyLiveInput { cache[k] = result }
        return result
    }

    /// Starts the one fetch that every caller for a location shares, and that is then cached for `maxAge`.
    ///
    /// Sector_Ops #51 (#293 review LOW, 2026-12-15): an unstructured `Task` inherits the task-locals of the caller that
    /// created it, including `FetchDeadline.current`. If the first caller ran under a short `withDeadline`, the shared
    /// fetch's own waterTemp budget would have been cut to that caller's deadline (a nested deadline never extends an outer
    /// one), so the shared result could carry a nil waterTemp and be cached for 5 minutes for everyone. The shared fetch
    /// therefore runs with no inherited deadline: each input gets exactly its own budget (9 s for waterTemp), whoever asked
    /// first. A short-budget caller is still bounded by its own `withDeadline`, which stops waiting; the fetch goes on for
    /// the others.
    static func sharedFetch<T: Sendable>(_ operation: @escaping @Sendable () async -> T) -> Task<T, Never> {
        Task {
            await FetchDeadline.$current.withValue(nil) {
                await operation()
            }
        }
    }
}
