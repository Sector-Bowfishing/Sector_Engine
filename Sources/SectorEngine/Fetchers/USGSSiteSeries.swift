//
//  USGSSiteSeries.swift
//  Sector — named USGS gauges, or gauges of one site type, from either USGS service
//
//  `WaterLevelService` reads a plain box from the Water Data API already. Two kinds of read still use only the legacy
//  WaterServices endpoint: a named gauge (a lake's own temperature sensor, Clarity's arm gauge) and a box filtered by site
//  type (the lake temperature gauge close by, `LK`). USGS slows that service past their time limits on 2027-01-11 and shuts
//  it down on 2027-02-22. This file puts the same reads on the Water Data API behind a switch that defaults to legacy.
//
//  Switch: `ENGINE_USGS_SITE_API` = `legacy` (default, also for an unset, empty or unknown value) | `v1` | `shadow`.
//    • legacy: the WaterServices request, exactly as before.
//    • v1:     the Water Data API, then legacy when that fails.
//    • shadow: the LEGACY answer is returned without waiting; the v1 answer is read afterwards, compared and logged
//              (`[usgs-site-shadow] ...`, one line per gauge and parameter). It is never used.
//
//  An answer with no readings is an answer, not a failure: v1 returns it and does not ask legacy.
//

import Foundation

enum USGSSiteAPIMode: String, CaseIterable, Sendable {
    case legacy, v1, shadow

    static let environmentKey = "ENGINE_USGS_SITE_API"

    static func fromEnvironment(_ env: [String: String] = ProcessInfo.processInfo.environment) -> USGSSiteAPIMode {
        let raw = (env[environmentKey] ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return USGSSiteAPIMode(rawValue: raw) ?? .legacy
    }
}

enum USGSSiteSeries {
    /// GET a URL within a timeout; throws unless it answered 2xx. Injected in tests.
    typealias Fetch = @Sendable (URL, TimeInterval) async throws -> Data

    /// What `WaterLevelService` asks for. With `sites`, the box is not used (as in the legacy request).
    struct Query: Sendable {
        var west = 0.0, south = 0.0, east = 0.0, north = 0.0
        var sites: [String]?
        var siteType: String?
        var parameterCodes: String
        var lookback: String
    }

    struct Answer {
        let series: [USGSSeries]
        /// false when the gauge names did not load: don't cache it.
        let complete: Bool
        /// For the `[usgs]` log line.
        let api: String
    }

    struct Location: Sendable { let name: String?; let type: String? }

    /// Names, site types and sensor details don't change from hour to hour, so a warm process needs one request per read.
    actor Cache {
        static let shared = Cache()
        private var locations: [String: Location] = [:]
        private var details: [String: USGSWaterData.SeriesMeta] = [:]
        func location(_ site: String) -> Location? { locations[site] }
        func detail(_ series: String) -> USGSWaterData.SeriesMeta? { details[series] }
        func add(locations new: [String: Location]) { locations.merge(new) { _, b in b } }
        func add(details new: [String: USGSWaterData.SeriesMeta]) { details.merge(new) { _, b in b } }
    }

    static let mode = USGSSiteAPIMode.fromEnvironment()
    /// One v1 read: the readings, then names and sensor details together. Two hops of `usgsHopTimeout`.
    static let v1Budget: TimeInterval = 2 * WaterLevelService.usgsHopTimeout
    static let v1Fetch: Fetch = { url, timeout in try await USGSWaterData.get(url, timeout: timeout) }

    /// `legacy` is told whether it runs after a failed v1 read, so that it can keep to the time its caller has left.
    static func read(_ q: Query, mode: USGSSiteAPIMode = USGSSiteSeries.mode,
                     legacy: (_ afterV1: Bool) async throws -> [USGSSeries],
                     v1: @escaping Fetch = USGSSiteSeries.v1Fetch, cache: Cache = .shared,
                     log: @escaping @Sendable (String) -> Void = { print($0) }) async throws -> Answer {
        switch mode {
        case .legacy:
            return Answer(series: try await legacy(false), complete: true, api: "legacy")
        case .v1:
            do {
                let a = try await readV1(q, fetch: v1, cache: cache)
                return Answer(series: a.series, complete: a.complete, api: "v1")
            } catch {
                // A read cancelled because its caller no longer needs it is not a USGS failure: no legacy hop for it.
                if Task.isCancelled { throw CancellationError() }
                log("[usgs-site] \(label(q)) v1=rejected reason=\(reason(error))")
                return Answer(series: try await legacy(true), complete: true, api: "legacy-after-v1")
            }
        case .shadow:
            let served: Result<[USGSSeries], Error>
            do { served = .success(try await legacy(false)) } catch { served = .failure(error) }
            if !Task.isCancelled {
                let old = try? served.get()
                Task.detached(priority: .background) {
                    do {
                        let new = try await readV1(q, fetch: v1, cache: cache).series
                        shadowLines(q, legacy: old, v1: new).forEach(log)
                    } catch {
                        shadowLines(q, legacy: old, v1: nil).forEach { log($0 + " v1Error=\(reason(error))") }
                    }
                }
            }
            return Answer(series: try served.get(), complete: true, api: "legacy")
        }
    }

    /// A short label, never an error's own text (it can echo a URL).
    private static func reason(_ error: Error) -> String {
        switch error {
        case WaterLevelError.requestFailed: return "request-failed"
        case WaterLevelError.decodingFailed: return "answer-refused"
        case WaterLevelError.invalidURL: return "invalid-url"
        default: return HTTP.errorLabel(error)
        }
    }

    private static func label(_ q: Query) -> String {
        "param=\(q.parameterCodes) sites=\(q.sites?.joined(separator: ",") ?? "-") type=\(q.siteType ?? "-")"
    }

    // MARK: Water Data API

    static func v1URL(_ q: Query) -> URL? {
        guard let sites = q.sites else {
            return USGSWaterData.continuousURL(west: q.west, south: q.south, east: q.east, north: q.north,
                                               parameterCodes: q.parameterCodes, lookback: q.lookback)
        }
        var c = URLComponents(string: "\(USGSWaterData.base)/continuous/items")
        c?.queryItems = [
            URLQueryItem(name: "f", value: "json"),
            URLQueryItem(name: "monitoring_location_id", value: sites.map { "USGS-" + $0 }.joined(separator: ",")),
            URLQueryItem(name: "parameter_code", value: q.parameterCodes),
            URLQueryItem(name: "time", value: q.lookback),
            URLQueryItem(name: "limit", value: String(USGSWaterData.pageLimit)),
            URLQueryItem(name: "properties",
                         value: "time_series_id,monitoring_location_id,parameter_code,time,value,unit_of_measure"),
        ]
        return c?.url
    }

    /// The unit each parameter must arrive in. A temperature in another unit would be served as °C.
    private static let expectedUnit = ["00010": "degC", "00060": "ft^3/s"]

    /// One sensor per gauge and parameter, never a merge (`USGSWaterData.assemble`'s pick, Primary first). It throws rather
    /// than guess: on an answer cut short, about another gauge or in another unit; when a gauge's site type is needed and did
    /// not load; and when a sensor's details are needed and did not load. Water temperature ALWAYS needs them, even from a
    /// single sensor, because they are what says the sensor sits deep or on the bottom (legacy reads `methodDescription`).
    /// Details that load but name no depth count as a surface sensor, as in legacy.
    static func readV1(_ q: Query, fetch: @escaping Fetch, cache: Cache) async throws -> (series: [USGSSeries], complete: Bool) {
        let started = Date()
        // Inside the caller's own deadline too (FetchDeadline), when it has one.
        func hop() throws -> TimeInterval {
            let left = Swift.min(WaterLevelService.usgsHopTimeout, v1Budget - Date().timeIntervalSince(started))
            guard !Task.isCancelled, left >= FetchDeadline.minHop,
                  let t = FetchDeadline.hopTimeout(cap: left) else { throw WaterLevelError.requestFailed }
            return t
        }

        guard let first = v1URL(q) else { throw WaterLevelError.invalidURL }
        var next: URL? = first
        var observations: [USGSWaterData.Observation] = []
        var pages = 0
        while let url = next {
            // The key travels with the request, so a page link to another host is refused.
            guard pages < USGSWaterData.maxPages, url.scheme == "https", url.host == first.host else {
                throw WaterLevelError.requestFailed
            }
            let body = try await fetch(url, try hop())
            let page = try USGSWaterData.decodePage(body)
            guard isWhole(page.observations.count, page.next, of: body) else { throw WaterLevelError.decodingFailed }
            observations += page.observations
            next = page.next
            pages += 1
        }
        let asked = Set(q.parameterCodes.split(separator: ",").map(String.init))
        guard observations.allSatisfy({ o in
            asked.contains(o.parameterCode) && (q.sites?.contains(o.siteCode) ?? true)
                && (expectedUnit[o.parameterCode] ?? o.unit) == o.unit
        }) else { throw WaterLevelError.decodingFailed }

        let grouped = USGSWaterData.group(observations)
        guard !grouped.isEmpty else { return ([], true) }

        var locations: [String: Location] = [:], details: [String: USGSWaterData.SeriesMeta] = [:]
        for s in Set(grouped.map(\.siteCode)) { locations[s] = await cache.location(s) }
        let several = Set(USGSWaterData.duplicatedSeriesIds(grouped))
        let needed = Set(grouped.filter { $0.parameterCode == "00010" || several.contains($0.seriesId) }.map(\.seriesId))
        for s in needed { details[s] = await cache.detail(s) }

        let missingSites = Set(grouped.map(\.siteCode)).subtracting(locations.keys).sorted().map { "USGS-" + $0 }
        let missingDetails = needed.subtracting(details.keys).sorted()
        if !missingSites.isEmpty || !missingDetails.isEmpty {
            let timeout = try hop()
            // Failed lookups are left out of the answer; the checks below decide whether that matters.
            let parts = await withTaskGroup(of: ([String: Location], [String: USGSWaterData.SeriesMeta]).self) { group in
                for ids in chunks(missingSites) {
                    group.addTask {
                        guard let url = USGSWaterData.idQueryURL("monitoring-locations", ids: ids,
                                                                 properties: "monitoring_location_name,site_type_code"),
                              let d = try? await fetch(url, timeout) else { return ([:], [:]) }
                        return (decodeLocations(d), [:])
                    }
                }
                for ids in chunks(missingDetails) {
                    group.addTask {
                        guard let url = USGSWaterData.idQueryURL("time-series-metadata", ids: ids,
                                                                 properties: "primary,sublocation_identifier,begin,web_description"),
                              let d = try? await fetch(url, timeout),
                              // An answer without the field at all can't say a sensor is deep: treated as not loaded.
                              String(decoding: d, as: UTF8.self).contains("\"web_description\"") else { return ([:], [:]) }
                        return ([:], USGSWaterData.decodeMetadata(d))
                    }
                }
                var l: [String: Location] = [:], m: [String: USGSWaterData.SeriesMeta] = [:]
                for await p in group {
                    l.merge(p.0) { a, _ in a }
                    m.merge(p.1) { a, _ in a }
                }
                return (l, m)
            }
            // A gauge that came without its name or type is asked for again next time.
            await cache.add(locations: parts.0.filter { $0.value.name != nil && $0.value.type != nil })
            await cache.add(details: parts.1)
            locations.merge(parts.0) { a, _ in a }
            details.merge(parts.1) { a, _ in a }
        }
        guard needed.allSatisfy({ details[$0] != nil }) else { throw WaterLevelError.decodingFailed }

        var kept = grouped
        if let type = q.siteType {
            guard kept.allSatisfy({ locations[$0.siteCode]?.type != nil }) else { throw WaterLevelError.decodingFailed }
            kept = kept.filter { locations[$0.siteCode]?.type == type }
        }
        // `assemble` drops a sensor whose sublocation is deep; the description can say so too.
        kept = kept.filter { $0.parameterCode != "00010" || WaterLevelService.isSurfaceSeries(details[$0.seriesId]?.web_description) }
        let names = locations.compactMapValues(\.name)
        return (USGSWaterData.assemble(kept, names: names, metadata: details), kept.allSatisfy { names[$0.siteCode] != nil })
    }

    private static func chunks(_ ids: [String]) -> [[String]] {
        stride(from: 0, to: ids.count, by: USGSWaterData.idChunk).map { Array(ids[$0..<Swift.min($0 + USGSWaterData.idChunk, ids.count)]) }
    }

    private struct PageShape: Decodable {
        struct Feature: Decodable {
            struct Properties: Decodable { let value: String? }
            let properties: Properties
        }
        struct Link: Decodable { let rel: String? }
        let features: [Feature]
        let links: [Link]?
    }

    /// `decodePage` leaves out rows and links it can't read. Values arrived but none was readable, or there is a next page
    /// whose link wasn't: the format changed, which must not pass for "no readings".
    private static func isWhole(_ decoded: Int, _ next: URL?, of body: Data) -> Bool {
        guard let shape = try? JSONDecoder().decode(PageShape.self, from: body) else { return false }
        let arrived = shape.features.contains { f in f.properties.value.map { Double($0) != USGSWaterData.noDataValue } ?? false }
        let more = shape.links?.contains { $0.rel == "next" } ?? false
        return (decoded > 0 || !arrived) && (next != nil || !more)
    }

    private struct Locations: Decodable {
        struct Feature: Decodable {
            struct Properties: Decodable { let monitoring_location_name: String?; let site_type_code: String? }
            let id: String?
            let properties: Properties
        }
        let features: [Feature]
    }

    static func decodeLocations(_ data: Data) -> [String: Location] {
        guard let fc = try? JSONDecoder().decode(Locations.self, from: data) else { return [:] }
        var out: [String: Location] = [:]
        for f in fc.features {
            guard let id = f.id else { continue }
            out[USGSWaterData.stripAgency(id)] = Location(name: f.properties.monitoring_location_name, type: f.properties.site_type_code)
        }
        return out
    }

    // MARK: Shadow comparison

    /// The migration plan's rule (§5, 2026-11-22), fixed before any run. For each gauge and parameter: the latest times are equal
    /// or v1 is newer by at most 2 h; v1 agrees at legacy's latest time; at least 99 % of the common times agree. Two values agree
    /// within 0.05 °C, the larger of 1 cfs and 0.5 %, or 0.01 in any other unit. A failed legacy read is not counted against v1.
    /// The rule looks at common times only, so `missingInV1` counts the legacy times v1 lacks.
    static func shadowLines(_ q: Query, legacy: [USGSSeries]?, v1: [USGSSeries]?) -> [String] {
        func line(_ site: String, _ param: String, _ verdict: String, _ reason: String, _ l: USGSSeries?, _ o: USGSSeries?,
                  missing: Int = 0, maxDelta: Double? = nil, tsDelta: Double? = nil) -> String {
            func n(_ x: Double?, _ format: String) -> String { x.map { String(format: format, $0) } ?? "-" }
            return "[usgs-site-shadow] site=\(site) param=\(param) type=\(q.siteType ?? "-") verdict=\(verdict) reason=\(reason) "
                + "legacyN=\(l?.points.count ?? 0) v1N=\(o?.points.count ?? 0) missingInV1=\(missing) "
                + "maxAbsDelta=\(n(maxDelta, "%.3f")) tsDeltaS=\(n(tsDelta, "%.0f"))"
        }
        let asked = q.sites?.joined(separator: ",") ?? "-"
        guard let legacy else { return [line(asked, q.parameterCodes, "legacy-unavailable", "-", nil, nil)] }
        guard let v1 else { return [line(asked, q.parameterCodes, "disagree", "v1-failed", nil, nil)] }

        func key(_ s: USGSSeries) -> String { s.siteCode + "|" + s.parameterCode }
        let old = Dictionary(legacy.map { (key($0), $0) }) { a, _ in a }
        let new = Dictionary(v1.map { (key($0), $0) }) { a, _ in a }
        let keys = Set(old.keys).union(new.keys).sorted()
        if keys.isEmpty { return [line(asked, q.parameterCodes, "agree", "both-empty", nil, nil)] }
        return keys.map { k in
            let l = old[k], o = new[k]
            let site = (l ?? o)?.siteCode ?? "-", param = (l ?? o)?.parameterCode ?? "-"
            guard let l, let lastOld = l.points.last else { return line(site, param, "disagree", "legacy-empty", l, o) }
            guard let o, let lastNew = o.points.last else {
                return line(site, param, "disagree", "v1-empty", l, o, missing: l.points.count)
            }
            func ok(_ a: Double, _ b: Double) -> Bool {
                switch param {
                case "00010": return abs(a - b) <= 0.05 + 1e-9
                case "00060": return abs(a - b) <= Swift.max(1, 0.005 * abs(a))
                default:      return abs(a - b) <= 0.01 + 1e-9
                }
            }
            let byTime = Dictionary(o.points.map { ($0.at, $0.value) }) { _, b in b }
            let common = l.points.compactMap { p in byTime[p.at].map { (p.value, $0) } }
            let agreeing = common.filter { ok($0.0, $0.1) }.count
            let ts = lastNew.at.timeIntervalSince(lastOld.at)
            let why: String?
            if ts < 0 {
                why = "v1-older"
            } else if ts > 2 * 3600 {
                why = "v1-newer-than-2h"
            } else if l.unit != o.unit {
                why = "unit"
            } else if let atLatest = byTime[lastOld.at] {
                if !ok(lastOld.value, atLatest) {
                    why = "latest-value"
                } else {
                    why = Double(agreeing) < 0.99 * Double(common.count) ? "common-values" : nil
                }
            } else {
                why = "latest-time-missing"
            }
            return line(site, param, why == nil ? "agree" : "disagree", why ?? "-", l, o, missing: l.points.count - common.count,
                        maxDelta: common.map { abs($0.0 - $0.1) }.max(), tsDelta: ts)
        }
    }
}
