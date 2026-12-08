//
//  LakeLevelFeedsECCC.swift
//  Sector — Lake Brain: read-only client for Environment and Climate Change Canada (Water Survey of Canada) real-time
//  hydrometric water levels, MSC Datamart CSV files (dd.weather.gc.ca)
//
//  INERT. No provider case, no runner path and no binding uses this client: the provider enum and the history-source enum live in
//  packaged knowledge files (knowledge-release.json), and changing them needs a new Lake knowledge release. The case and the two
//  dispatch lines are added with the first approved ECCC binding (LAKE_BRAIN_PROVIDERS.md section 9). The method shapes match
//  `LakeLevelFeeds.recent` (FeedResult) and `LakeLevelFeeds.daily` ([DailyLevel]?) so that wiring is one line each.
//
//  Endpoint: `https://dd.weather.gc.ca/today/hydrometric/csv/{PROV}/{hourly|daily}/{PROV}_{ID}_{hourly|daily}_hydrometric.csv`
//    hourly = the last 2 complete days + today (raw byte capture 2026-12-08 07:02Z, Sector_Ops #51: 594 rows, 12-06 00:00 to 12-08
//    01:25, every stamp -05:00 and correct as an instant); daily = the last 30 complete days + today (ECCC's description; not byte-
//    captured). Both hold 5-minute rows. The hourly test fixture is a shorter web-fetch transcription (11-28 and 11-29 only).
//  Answer (header, then one row per reading):
//    ID,Date,Water Level / Niveau d'eau (m),Grade,Symbol / Symbole,QA/QC,Discharge / Débit (cms),Grade,Symbol / Symbole,QA/QC
//    05PD029,2026-11-29T20:25:00-05:00,322.775,,,1,,,,
//
//  Licence: ECCC Data Servers End-use Licence (copy, publish, distribute, commercial use allowed; credit
//  "Data Source: Environment and Climate Change Canada"). dd.weather.gc.ca serves no robots.txt (404). The OGC API
//  (api.weather.gc.ca) is NOT used: its robots.txt disallows `/collections/*/items`.
//
//  Traps handled (checked against the live Datamart on 2026-11-29, 05PD029 Lake of the Woods at Cyclone Island):
//    • Water level is in METRES: converted to feet (LakeFeedHTTP.feetPerMetre). A header whose level column is not "(m)" fails the
//      whole answer (no silent unit change).
//    • Stamps carry their own offset and are documented as the station's Local STANDARD Time (no daylight saving): parsed as
//      ISO 8601 with the offset as written, never as wall-clock time.
//    • The first line starts with a UTF-8 byte-order mark before `ID`.
//    • Discharge shares the file; only the water-level column is read. A row with an empty level (a discharge-only station or a
//      gap) is skipped.
//    • QA/QC 1 preliminary, 2 reviewed, 3 checked, 4 approved; an empty or unknown code drops the row. Grade and Symbol are
//      documented as "future use" and are not interpreted.
//    • The datum is not stated in the feed (Water Survey of Canada reports geodetic gauges on CGVD28 or a local datum): a binding
//      records it, and `offsetFt` / `datumOffsetFt` when it differs from the lake's pool reference.
//    • A file can hold another station's rows only if the path is wrong; rows of another ID are ignored and an answer with none
//      of the bound station's rows is a failure.
//
//  No rate limit is published. One request per call, at most one per `gapSeconds`; the files change at most hourly.
//

import Foundation

/// ECCC MSC Datamart hydrometric CSV client. `fetch` is the transport (tests inject recorded answers); `gate` spaces requests.
struct LakeECCCHydrometricClient: Sendable {
    static let base = "https://dd.weather.gc.ca/today/hydrometric/csv"
    static let provinces: Set<String> = ["AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT"]
    /// The only series read: water level. Discharge is refused (it is a flow, not a lake level).
    static let levelSeries = "level"

    enum Frequency: String { case hourly, daily }

    var fetch: @Sendable (_ url: String) async -> LakeFeedHTTP.Response?
    var gate: HADSGate
    var gapSeconds: TimeInterval = 1

    static func live() -> LakeECCCHydrometricClient {
        LakeECCCHydrometricClient(fetch: { url in await LakeFeedHTTP.get(url, accept: "text/csv", timeout: 60) }, gate: HADSGate())
    }

    // MARK: station ids

    /// Water Survey of Canada station number: 2 digits, 2 letters, 3 digits (`05PD029`).
    static func isStationNumber(_ s: String) -> Bool {
        let c = Array(s)
        guard c.count == 7 else { return false }
        return c[0...1].allSatisfy { $0.isASCII && $0.isNumber } && c[2...3].allSatisfy { $0.isASCII && $0.isUppercase }
            && c[4...6].allSatisfy { $0.isASCII && $0.isNumber }
    }

    /// A binding's `station` for ECCC: `PROV:ID` (`ON:05PD029`); the province picks the Datamart folder. nil if malformed.
    static func station(_ s: String) -> (prov: String, id: String)? {
        let p = s.split(separator: ":", omittingEmptySubsequences: false).map { $0.trimmingCharacters(in: .whitespaces).uppercased() }
        guard p.count == 2, provinces.contains(p[0]), isStationNumber(p[1]) else { return nil }
        return (p[0], p[1])
    }

    static func url(prov: String, id: String, _ f: Frequency) -> String {
        "\(base)/\(prov)/\(f.rawValue)/\(prov)_\(id)_\(f.rawValue)_hydrometric.csv"
    }

    static func sourceId(_ station: String) -> String { "eccc:\(station.uppercased()):\(levelSeries)" }

    // MARK: parse

    struct Row: Equatable, Sendable {
        var at: Date
        var metres: Double
        var qaqc: Int
    }

    enum Parsed: Equatable {
        case rows([Row])
        case failed(String)
    }

    /// One CSV line split on commas. The Datamart files quote nothing in the data rows; a quoted field is unquoted defensively.
    static func fields(_ line: Substring) -> [String] {
        line.split(separator: ",", omittingEmptySubsequences: false).map {
            $0.trimmingCharacters(in: .whitespaces).trimmingCharacters(in: CharacterSet(charactersIn: "\""))
        }
    }

    static func parse(_ data: Data, station id: String) -> Parsed {
        guard var text = String(data: data, encoding: .utf8) else { return .failed("ECCC \(id): not UTF-8 text") }
        if text.hasPrefix("\u{FEFF}") { text.removeFirst() }
        let lines = text.split(whereSeparator: { $0 == "\n" || $0 == "\r\n" || $0 == "\r" })
        guard let headerLine = lines.first else { return .failed("ECCC \(id): empty answer") }
        let header = fields(headerLine)
        guard header.count >= 6, header[0].trimmingCharacters(in: .whitespaces).uppercased() == "ID", header[1] == "Date" else {
            return .failed("ECCC \(id): not a hydrometric CSV (header \(headerLine.prefix(60)))")
        }
        guard header[2].hasPrefix("Water Level"), header[2].hasSuffix("(m)") else {
            return .failed("ECCC \(id): level column is \(header[2]), not water level in metres")
        }
        var out: [Row] = []
        var sawStation = false
        for line in lines.dropFirst() {
            let f = fields(line)
            guard f.count >= 6, f[0].uppercased() == id.uppercased() else { continue }
            sawStation = true
            guard !f[2].isEmpty, let m = Double(f[2]), m.isFinite else { continue }
            guard let q = Int(f[5]), (1...4).contains(q) else { continue }
            guard let at = LakeFeedHTTP.isoDate(f[1]) else { continue }
            out.append(Row(at: at, metres: m, qaqc: q))
        }
        if !sawStation && lines.count > 1 { return .failed("ECCC \(id): answer holds no row for this station") }
        return .rows(out)
    }

    static func observations(_ rows: [Row]) -> [LevelObservation] {
        LakeLevelSeries.merge(rows.map { LevelObservation(at: $0.at, ft: $0.metres * LakeFeedHTTP.feetPerMetre) })
    }

    private func get(_ url: String) async -> LakeFeedHTTP.Response? {
        await gate.wait(minGap: gapSeconds)
        return await fetch(url)
    }

    // MARK: live

    /// The last `hours` of 5-minute water level, in feet on the station's datum. `series` must be nil or `level`.
    /// Up to 48 h comes from the `hourly` file (2 complete days + today, so 48 h is always inside it); longer windows read the `daily` file (30 days).
    func recent(station: String, series: String?, hours: Int, now: Date) async -> FeedResult {
        guard let (prov, id) = Self.station(station) else { return .failed("ECCC binding needs PROV:STATION (e.g. ON:05PD029), got \(station)") }
        guard series == nil || series == Self.levelSeries else {
            return .failed("ECCC \(id): series \(series ?? "") is not water level (discharge is a flow, not a lake level)")
        }
        let h = max(1, hours)
        let url = Self.url(prov: prov, id: id, h <= 48 ? .hourly : .daily)
        guard let r = await get(url) else { return .failed("ECCC \(id) unreachable") }
        guard r.isSuccess else { return .failed("ECCC \(id): HTTP \(r.status)") }
        switch Self.parse(r.body, station: id) {
        case .failed(let e): return .failed(e)
        case .rows(let rows):
            let since = now.addingTimeInterval(-Double(h) * 3600)
            let obs = Self.observations(rows.filter { $0.at >= since && $0.at <= now.addingTimeInterval(3600) })
            return obs.isEmpty ? .failed("ECCC \(id): no readings in the last \(h) h") : FeedResult(observations: obs, error: nil)
        }
    }

    // MARK: history

    /// Daily levels for the days the `daily` file holds (about 30), as the median of each lake-local day, plus `offsetFt`.
    /// The Datamart keeps no longer record; the long record (HYDAT) is a separate bulk archive and is not read here.
    func daily(station: String, offsetFt: Double, since: String?, now: Date, timeZone: TimeZone) async -> [DailyLevel]? {
        guard let (prov, id) = Self.station(station) else { return nil }
        guard let r = await get(Self.url(prov: prov, id: id, .daily)), r.isSuccess else { return nil }
        guard case .rows(let rows) = Self.parse(r.body, station: id) else { return nil }
        let days = LakeFleetClients.dailyMedians(Self.observations(rows), timeZone: timeZone, offsetFt: offsetFt, src: Self.sourceId(station))
        return LakeDailyHistory.dedupe(days).filter { since == nil || $0.date >= since! }
    }
}
