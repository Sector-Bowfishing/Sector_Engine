//
//  NOAAWaterWeather.swift
//  Sector — NOAA weather for the water-temperature model, from one prepared file (SWITCHED OFF)
//
//  brains/water-temperature/runtime/noaa_weather.py writes the file. It is read only when WATER_TEMP_NOAA_WEATHER_FILE names it; no
//  deployed service or job sets that today, so every lake uses Open-Meteo. A lake the file leaves out, or a file that is unreadable, of
//  another version or too old, also falls back to Open-Meteo.
//

import Foundation

struct NOAAWaterWeather {
    static let environmentKey = "WATER_TEMP_NOAA_WEATHER_FILE"
    static let schema = "sector-noaa-water-weather-v1"
    static let sourceId = "noaa-urma-nbm-gfs"
    /// The file is rewritten at least daily; the oldest allowed forecast issue still covers today and the three days after it.
    static let maxFileAge: TimeInterval = 24 * 3600
    static let maxIssueAge: TimeInterval = 36 * 3600

    /// nil = switched off. Read once per process: a job run uses one file throughout.
    static let configured: NOAAWaterWeather? = {
        guard let path = ProcessInfo.processInfo.environment[environmentKey], !path.isEmpty else { return nil }
        let file = (try? Data(contentsOf: URL(fileURLWithPath: path))).flatMap { NOAAWaterWeather(data: $0) }
        if file == nil {
            FileHandle.standardError.write(Data("\(environmentKey) is set but its file cannot be used; Open-Meteo is used\n".utf8))
        }
        return file
    }()

    private struct File: Decodable {
        let schema: String
        let sourceId: String
        let generatedAt: String
        let issue: String
        let lakes: [String: WaterTemperatureService.DailyMeanResponse]
    }

    private let generatedAt: Date
    private let issue: Date
    private let lakes: [String: WaterTemperatureService.DailyMeanResponse]

    init?(data: Data) {
        let iso = ISO8601DateFormatter()
        guard let f = try? JSONDecoder().decode(File.self, from: data), f.schema == Self.schema, f.sourceId == Self.sourceId,
              let made = iso.date(from: f.generatedAt), let issued = iso.date(from: f.issue) else { return nil }
        generatedAt = made
        issue = issued
        lakes = f.lakes
    }

    /// The lake's daily weather, or nil to use Open-Meteo. The key is the coordinate exactly as it is sent to Open-Meteo.
    func daily(latitude: String, longitude: String, now: Date) -> WaterTemperatureService.DailyMeanResponse? {
        let age = now.timeIntervalSince(generatedAt), issueAge = now.timeIntervalSince(issue)
        guard age >= -600, age <= Self.maxFileAge, issueAge >= 0, issueAge <= Self.maxIssueAge else { return nil }
        return lakes["\(latitude),\(longitude)"]
    }
}
