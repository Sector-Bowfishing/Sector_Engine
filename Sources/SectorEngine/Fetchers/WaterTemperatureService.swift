//
//  WaterTemperatureService.swift
//  Sector — modeled lake surface water temperature
//
//  WHY THIS EXISTS. There is no free national real-time lake surface-temperature
//  API. USGS parameter 00010 is published by exactly 103 lake/reservoir sites in
//  the entire United States — Alabama and Tennessee have none, so a live query
//  for Lake Guntersville returns zero — and NOAA's buoy/satellite products cover
//  the Great Lakes and the coast only. So for nearly every water people bowfish,
//  the number the app shows is MODELED. That makes the model worth doing
//  properly.
//
//  THE MODEL. A lake does not chase air temperature; it relaxes toward its own
//  EQUILIBRIUM temperature, and it does so slowly because it has thermal mass.
//  Both halves matter, and the old version had both wrong.
//
//      T_eq[t] = Tair[t] + c0 + a·SW[t] − b·wind[t]·(1 − RH[t]/100)
//      Tw[t]   = max(32, Tw[t−1] + k·(T_eq[t] − Tw[t−1]))
//
//  Every term is physical, not a curve fit:
//    · c0 + a·SW  absorbed shortwave. A sunlit lake sits ABOVE the daily-mean
//                 air temperature; this is why the old air-only model ran cold,
//                 and why it ran coldest in summer when the sun is strongest.
//    · b·wind·(1−RH)  evaporative (latent) heat loss. Wind over dry air cools a
//                 lake hard; wind over saturated air barely cools it at all,
//                 which is why the humidity term is not optional.
//    · max(32, …) the phase change. Liquid water does not go below freezing.
//                 The old model happily predicted a 12 °F lake in North Dakota.
//    · k          thermal mass. τ = 1/k ≈ 11 days.
//
//  CALIBRATION. Fit globally against every USGS lake gauge with a usable record
//  — 17 lakes, 8,110 lake-days, Vermont to Texas to Oregon, 32 °F to 94 °F.
//  Scored by LEAVE-ONE-LAKE-OUT: the parameters are refit with a lake removed
//  and then tested on it, because Guntersville has no gauge and the numbers have
//  to work on a water the fit never saw.
//
//      held-out RMSE        6.00 °F  →  3.40 °F
//      held-out bias       −3.67 °F  →  −0.06 °F
//      days off by >5 °F        44%  →  14%
//
//  It is better on 15 of the 17 and slightly worse on two Pacific Northwest
//  lakes (Osoyoos −1.2 °F, Detroit −0.2 °F). One global parameter set, no
//  per-lake asset — a per-lake tune would score better on gauged lakes and be
//  worth nothing on the ungauged ones that are the whole point.
//
//  WHY 45 PAST DAYS. With τ ≈ 11 days the lag needs roughly 4τ to forget its
//  seed. Measured spin-up error against a fully converged run: 15 days → 1.32 °F,
//  30 → 0.29 °F, 45 → 0.05 °F. The previous 15-day window was contributing more
//  than a degree of error on its own. Any window ≥ 45 agrees to within 0.05 °F,
//  which is what lets this service and the iOS copy use different windows and
//  still produce the same number.
//
//  The gage override (when one is genuinely nearby) is handled upstream in
//  WaterLevelService; this is the always-available fallback layer.
//

import Foundation
#if canImport(CoreLocation)
import CoreLocation
#endif

/// One day of the modeled series: modeled water temp and the daily-mean air
/// temp that drove it. Air is carried so the chart can show water's lag.
package struct WaterTempDay: Hashable {
    let date: Date
    package let waterF: Double
    let airF: Double
    /// The provider's lake-local calendar date ("yyyy-MM-dd") for this day.
    package var localDate: String? = nil
}

/// Result of the model: the current estimate plus the daily series for the chart.
package struct WaterTempModel: Equatable {
    /// Modeled surface temp for today, °F.
    package let currentF: Double
    /// Past ~45 days → next ~4 days, oldest → newest. Everything scored reads this.
    package let series: [WaterTempDay]
    /// Past ~92 days → next ~4 days, oldest → newest, for the chart only (the
    /// `/conditions` `waterTempModel.series`). One longer run of the same
    /// physics; its last `splicedDays` are copied from `series`, so the
    /// chart ends on `currentF`. nil when only the scored window was fetched.
    var historySeries: [WaterTempDay]? = nil
    /// The lake-local date `currentF` is for, and the lake's zone (IANA) — nil when unknown.
    package var currentLocalDate: String? = nil
    package var timeZoneIdentifier: String? = nil
    /// The provider id of the model's weather when it is not Open-Meteo; nil = Open-Meteo.
    package var weatherSourceId: String? = nil

    package static func == (l: WaterTempModel, r: WaterTempModel) -> Bool {
        l.currentF == r.currentF && l.series == r.series && l.historySeries == r.historySeries
            && l.currentLocalDate == r.currentLocalDate && l.timeZoneIdentifier == r.timeZoneIdentifier
            && l.weatherSourceId == r.weatherSourceId
    }
}

package enum WaterTemperatureService {

    // MARK: Calibration constants (see header for how these were fit)

    /// Thermal-lag constant, per day. τ = 1/k ≈ 11 days.
    static let k = 0.09
    /// Equilibrium offset, °F — the part of solar gain that isn't in `solarGainF`.
    static let equilibriumOffsetF = 5.0
    /// Absorbed shortwave, °F per MJ/m²/day.
    static let solarGainF = 0.11
    /// Evaporative cooling, °F per km/h of wind at zero humidity.
    static let evaporativeF = 1.0
    /// Offset used when the energy-balance inputs are unavailable and only air
    /// temperature is in hand. Fit the same way: RMSE 3.70 °F vs 3.25 °F for the
    /// full model — worse, but still far better than the 6.00 °F air-only-with-
    /// no-offset model this replaces.
    static let airOnlyOffsetF = 4.0
    /// Liquid water does not go below this.
    static let freezingF = 32.0

    /// Days of trailing air-temp mean used to seed the model.
    private static let seedDays = 7
    /// Past days the SCORED model integrates. ≥45 keeps spin-up error ≤0.05 °F — see header.
    static let pastDays = 45
    /// Forecast days fetched (today plus three).
    static let forecastDays = 4
    /// Past days fetched for the chart's history only. 92 is the most the
    /// Open-Meteo forecast API serves. Never read by a score.
    static let historyPastDays = 92
    /// Last days of the chart history taken from the scored run (see `model(decoding:now:)`).
    static let splicedDays = 14

    /// The lake's equilibrium temperature for one day. Falls back to an
    /// air-plus-offset estimate when the energy terms are missing, rather than
    /// silently dropping them and reintroducing the cold bias.
    static func equilibriumF(airF: Double,
                             solarMJ: Double?,
                             windKph: Double?,
                             humidityPct: Double?) -> Double {
        guard let solarMJ, let windKph, let humidityPct else {
            return airF + airOnlyOffsetF
        }
        // Dryness drives evaporation: saturated air carries almost no latent
        // heat away no matter how hard it blows.
        let dryness = max(0, min(1, 1 - humidityPct / 100))
        return airF + equilibriumOffsetF
            + solarGainF * solarMJ
            - evaporativeF * windKph * dryness
    }

    /// Roll the first-order lag across a day series. Exposed so tests can drive
    /// the physics without a network round trip.
    static func integrate(_ days: [(date: Date, airF: Double, equilibriumF: Double)])
        -> [WaterTempDay] {
        guard !days.isEmpty else { return [] }
        let seed = days.prefix(seedDays).map(\.airF).reduce(0, +)
            / Double(min(seedDays, days.count))
        var tw = max(freezingF, seed)
        var series: [WaterTempDay] = []
        series.reserveCapacity(days.count)
        for day in days {
            tw = max(freezingF, tw + k * (day.equilibriumF - tw))
            series.append(WaterTempDay(date: day.date, waterF: tw, airF: day.airF))
        }
        return series
    }

    /// Modeled water temperature at `coordinate`, or nil if the daily air-temp
    /// history can't be fetched.
    ///
    /// One request carries `historyPastDays` of history for the chart. The
    /// scored value and the series every score reads are still built from the
    /// last `pastDays` + `forecastDays` days of that response only, exactly as
    /// before, so a longer chart cannot move the number or the score.
    package static func model(near coordinate: CLLocationCoordinate2D) async -> WaterTempModel? {
        let latitude = String(format: "%.4f", coordinate.latitude), longitude = String(format: "%.4f", coordinate.longitude)
        // Off unless WATER_TEMP_NOAA_WEATHER_FILE is set (NOAAWaterWeather).
        if let noaa = NOAAWaterWeather.configured?.daily(latitude: latitude, longitude: longitude, now: Date()),
           var m = model(from: noaa, now: Date()) {
            m.weatherSourceId = NOAAWaterWeather.sourceId
            return m
        }
        if let data = try? await WeatherService.fetchForecastData(
                queryItems: queryItems(latitude: latitude, longitude: longitude, pastDays: historyPastDays)),
           let m = model(decoding: data, now: Date()) {
            return m
        }
        // The longer request failed: fall back to the scored window alone, so a
        // problem with the chart history never costs the water temp itself.
        guard let data = try? await WeatherService.fetchForecastData(
                queryItems: queryItems(latitude: latitude, longitude: longitude, pastDays: pastDays)) else { return nil }
        return model(decoding: data, now: Date())
    }

    static func queryItems(near coordinate: CLLocationCoordinate2D, pastDays: Int) -> [URLQueryItem] {
        queryItems(latitude: String(format: "%.4f", coordinate.latitude),
                   longitude: String(format: "%.4f", coordinate.longitude), pastDays: pastDays)
    }

    static func queryItems(latitude: String, longitude: String, pastDays: Int) -> [URLQueryItem] {
        [
            URLQueryItem(name: "latitude", value: latitude),
            URLQueryItem(name: "longitude", value: longitude),
            URLQueryItem(name: "daily", value: "temperature_2m_mean,shortwave_radiation_sum,"
                         + "wind_speed_10m_mean,relative_humidity_2m_mean"),
            URLQueryItem(name: "past_days", value: String(pastDays)),
            URLQueryItem(name: "forecast_days", value: String(forecastDays)),
            URLQueryItem(name: "temperature_unit", value: "fahrenheit"),
            URLQueryItem(name: "timezone", value: "auto"),
        ]
    }

    /// Decode an Open-Meteo daily response of any length and build the model.
    static func model(decoding data: Data, now: Date) -> WaterTempModel? {
        guard let decoded = try? JSONDecoder().decode(DailyMeanResponse.self, from: data) else { return nil }
        return model(from: decoded, now: now)
    }

    /// The model on one lake's daily weather, whoever supplied it. The scored
    /// part (`currentF`, `series`) reads only the last `pastDays` + `forecastDays`
    /// days; `historySeries` reads all of it when there are more. NOAA's window
    /// is exactly that long, so it never gets a `historySeries`.
    static func model(from decoded: DailyMeanResponse, now: Date) -> WaterTempModel? {
        guard let means = decoded.daily.temperature_2m_mean else { return nil }

        let solar = decoded.daily.shortwave_radiation_sum
        let wind = decoded.daily.wind_speed_10m_mean
        let humidity = decoded.daily.relative_humidity_2m_mean
        let time = decoded.daily.time

        func days(_ range: Range<Int>) -> [(date: Date, airF: Double, equilibriumF: Double)] {
            range.compactMap { i in
                guard i < means.count, let airF = means[i],
                      let date = parseDay(time[i]) else { return nil }
                return (date, airF, equilibriumF(airF: airF,
                                                 solarMJ: solar?[safe: i] ?? nil,
                                                 windKph: wind?[safe: i] ?? nil,
                                                 humidityPct: humidity?[safe: i] ?? nil))
            }
        }
        // Physics unchanged; each modeled day keeps the provider's lake-local date.
        func localDates(_ range: Range<Int>) -> [String] {
            range.compactMap { i in
                guard i < means.count, means[i] != nil, parseDay(time[i]) != nil else { return nil }
                return time[i]
            }
        }
        func run(_ range: Range<Int>) -> [WaterTempDay] {
            var series = integrate(days(range))
            let dates = localDates(range)
            for i in series.indices where i < dates.count { series[i].localDate = dates[i] }
            return series
        }

        let all = time.indices
        let scored = max(0, time.count - (pastDays + forecastDays))..<time.count
        guard days(scored).count >= seedDays else { return nil }
        let series = run(scored)

        let zone = LakeLocalDate.timeZone(identifier: decoded.timezone, utcOffsetSeconds: decoded.utc_offset_seconds)
        guard let current = currentDay(in: series, now: now, lakeTimeZone: zone) else { return nil }
        var m = WaterTempModel(currentF: current.waterF, series: series)
        m.currentLocalDate = zone == nil ? nil : current.localDate
        m.timeZoneIdentifier = zone?.identifier
        if all.count > scored.count {
            // The chart's last `splicedDays` are the scored run's own days, so
            // the chart's today point is `currentF`. The scored run has
            // converged by then, so the join moves the line by a hair.
            var history = run(all)
            let scoredByDate = Dictionary(series.suffix(splicedDays).compactMap { d in d.localDate.map { ($0, d) } },
                                          uniquingKeysWith: { a, _ in a })
            for i in history.indices {
                if let key = history[i].localDate, let d = scoredByDate[key] { history[i] = d }
            }
            m.historySeries = history
        }
        return m
    }

    /// "Now" = the modeled value for the LAKE-LOCAL today: the last day whose
    /// lake-local date is not after today in the lake's zone. Never the server's
    /// calendar (Cloud Run is UTC; in a US evening that is already tomorrow).
    /// A day without a provider date is keyed by its parsed date. With no known
    /// zone the selection uses UTC and the caller reports the date as unknown.
    static func currentDay(in series: [WaterTempDay], now: Date, lakeTimeZone: TimeZone?) -> WaterTempDay? {
        let today = LakeLocalDate.string(for: now, in: lakeTimeZone ?? TimeZone(identifier: "UTC")!)
        return series.last(where: { ($0.localDate ?? dayFmt.string(from: $0.date)) <= today })
            ?? series.last
    }

    private static let dayFmt: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        f.timeZone = .current
        return f
    }()
    static func parseDay(_ s: String) -> Date? { dayFmt.date(from: s) }

    struct DailyMeanResponse: Decodable {
        let timezone: String?
        let utc_offset_seconds: Int?
        let daily: Daily
        struct Daily: Decodable {
            let time: [String]
            let temperature_2m_mean: [Double?]?
            let shortwave_radiation_sum: [Double?]?
            let wind_speed_10m_mean: [Double?]?
            let relative_humidity_2m_mean: [Double?]?
        }
    }
}

private extension Array {
    /// A short array from the provider must not take the whole model down with
    /// an index crash — a missing day degrades to the air-only equilibrium.
    subscript(safe index: Int) -> Element? {
        indices.contains(index) ? self[index] : nil
    }
}
