//
//  USGSDischarge.swift
//  Sector — one creek gauge's discharge (00060), from either USGS service
//
//  Water Clarity (ClarityStateLoader) and river flow (TributaryFlowService) read a named gauge from the legacy WaterServices
//  endpoint. USGS slows that service past the 8 s HTTP cap on 2027-01-11 and shuts it down on 2027-02-22. This file puts the
//  same read on the Water Data API (USGSWaterData, ogcapi/v1) behind a switch that defaults to legacy.
//
//  Switch: `ENGINE_USGS_FLOW_API` = `legacy` (default, also for an unset, empty or unknown value) | `v1` | `shadow`.
//    • legacy: the WaterServices request, byte-identical to what it always was.
//    • v1:     the Water Data API, then legacy when that fails. Both together stay inside legacy's own 8 s.
//    • shadow: the LEGACY answer is returned without waiting; the v1 answer is read afterwards, compared and logged
//              (`[usgs-flow-shadow] ...`, one line per read). It is never used.
//
//  An answer with no readings ("the gauge is quiet") is an answer, not a failure: v1 returns it and does not ask legacy.
//

import Foundation

enum USGSFlowAPIMode: String, CaseIterable, Sendable {
    case legacy, v1, shadow

    static let environmentKey = "ENGINE_USGS_FLOW_API"

    static func fromEnvironment(_ env: [String: String] = ProcessInfo.processInfo.environment) -> USGSFlowAPIMode {
        let raw = (env[environmentKey] ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return USGSFlowAPIMode(rawValue: raw) ?? .legacy
    }
}

enum USGSDischarge {
    typealias Point = (Date, Double)
    /// GET a URL within a timeout; throws unless it answered 2xx. Injected in tests.
    typealias Fetch = @Sendable (URL, TimeInterval) async throws -> Data

    enum Window: Sendable {
        case last13Hours
        case between(Date, Date)

        fileprivate static func iso(_ d: Date) -> String {
            let f = ISO8601DateFormatter(); f.formatOptions = [.withInternetDateTime]
            return f.string(from: d)
        }
        var legacyQuery: String {
            switch self {
            case .last13Hours: return "period=PT13H"
            case let .between(a, b): return "startDT=\(Self.iso(a))&endDT=\(Self.iso(b))"
            }
        }
        var v1Time: String {
            switch self {
            case .last13Hours: return "PT13H"
            case let .between(a, b): return "\(Self.iso(a))/\(Self.iso(b))"
            }
        }
        var label: String {
            switch self {
            case .last13Hours: return "last13h"
            case .between: return "pass"
            }
        }
    }

    static let mode = USGSFlowAPIMode.fromEnvironment()
    /// The whole read, both services together, never takes longer than the legacy read alone could.
    static let totalBudget: TimeInterval = HTTP.maxTimeout
    /// Less than this left after v1 failed: don't start a legacy request that can't finish.
    static let minimumFallback: TimeInterval = 1

    static let legacyFetch: Fetch = { url, timeout in
        let r = try await HTTP.get(url, timeout: timeout)
        if r.status == 404 { return Data() }      // how WaterServices says "no data": parses to no readings
        guard r.isSuccess else { throw WaterLevelError.requestFailed }
        return r.body
    }
    static let v1Fetch: Fetch = { url, timeout in try await USGSWaterData.get(url, timeout: timeout) }

    /// The gauge's discharge in the window, oldest first; empty when it has none or could not be read.
    static func points(site: String, window: Window, mode: USGSFlowAPIMode = USGSDischarge.mode,
                       legacy: @escaping Fetch = USGSDischarge.legacyFetch,
                       v1: @escaping Fetch = USGSDischarge.v1Fetch,
                       log: @escaping @Sendable (String) -> Void = { print($0) }) async -> [Point] {
        switch mode {
        case .legacy:
            return await readLegacy(site: site, window: window, timeout: totalBudget, fetch: legacy) ?? []
        case .v1:
            let started = Date()
            do {
                return try await readV1(site: site, window: window, fetch: v1)
            } catch {
                log("[usgs-flow] site=\(site) window=\(window.label) v1=rejected reason=\(reason(error))")
                let left = totalBudget - Date().timeIntervalSince(started)
                guard !Task.isCancelled, left >= minimumFallback else { return [] }
                return await readLegacy(site: site, window: window, timeout: left, fetch: legacy) ?? []
            }
        case .shadow:
            let served = await readLegacy(site: site, window: window, timeout: totalBudget, fetch: legacy)
            if !Task.isCancelled {
                Task.detached(priority: .background) {
                    do {
                        let other = try await readV1(site: site, window: window, fetch: v1)
                        log(shadowLine(site: site, window: window, legacy: served, v1: other))
                    } catch {
                        log(shadowLine(site: site, window: window, legacy: served, v1: nil) + " v1Error=\(reason(error))")
                    }
                }
            }
            return served ?? []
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

    // MARK: Legacy

    static func legacyURL(site: String, window: Window) -> URL? {
        URL(string: "https://waterservices.usgs.gov/nwis/iv/?format=json&sites=\(site)&parameterCd=00060&\(window.legacyQuery)")
    }

    /// nil when the service did not answer.
    private static func readLegacy(site: String, window: Window, timeout: TimeInterval, fetch: Fetch) async -> [Point]? {
        guard let url = legacyURL(site: site, window: window), let body = try? await fetch(url, timeout) else { return nil }
        return TributaryFlowService.parseUSGS(body)
    }

    // MARK: Water Data API

    static func v1URL(site: String, window: Window) -> URL? {
        var c = URLComponents(string: "\(USGSWaterData.base)/continuous/items")
        c?.queryItems = [
            URLQueryItem(name: "f", value: "json"),
            URLQueryItem(name: "monitoring_location_id", value: "USGS-\(site)"),
            URLQueryItem(name: "parameter_code", value: "00060"),
            URLQueryItem(name: "time", value: window.v1Time),
            URLQueryItem(name: "limit", value: String(USGSWaterData.pageLimit)),
            URLQueryItem(name: "properties",
                         value: "time_series_id,monitoring_location_id,parameter_code,time,value,unit_of_measure"),
        ]
        return c?.url
    }

    /// One sensor's readings for THIS window, never a merge of several. Clarity joins two windows, and each makes its own pick, so a
    /// sensor silent in one of them can still put two sensors in the joined record (legacy has the same gap). With more than one at the gauge, the pick is `USGSWaterData.assemble`'s
    /// (Primary first), and a pick that can't be made because the sensor details did not load is a failure. So is an answer cut
    /// short, about another gauge, or in another unit. Negative discharge is dropped, as `parseUSGS` does.
    static func readV1(site: String, window: Window, fetch: Fetch) async throws -> [Point] {
        let deadline = Date().addingTimeInterval(totalBudget)
        func hop() throws -> TimeInterval {
            let left = min(WaterLevelService.usgsHopTimeout, deadline.timeIntervalSinceNow)
            guard left > 0 else { throw WaterLevelError.requestFailed }
            return left
        }
        var next = v1URL(site: site, window: window)
        var observations: [USGSWaterData.Observation] = []
        var pages = 0
        while let url = next {
            // The key travels with the request, so a page LINK to another host is refused (redirects are HTTP.get's business).
            guard pages < USGSWaterData.maxPages, url.scheme == "https", url.host == "api.waterdata.usgs.gov" else {
                throw WaterLevelError.requestFailed
            }
            let page = try USGSWaterData.decodePage(try await fetch(url, try hop()))
            observations += page.observations
            next = page.next
            pages += 1
        }
        guard observations.allSatisfy({ $0.siteCode == site && $0.parameterCode == "00060" && $0.unit == "ft^3/s" }) else {
            throw WaterLevelError.decodingFailed
        }
        let grouped = USGSWaterData.group(observations)
        var metadata: [String: USGSWaterData.SeriesMeta] = [:]
        let several = USGSWaterData.duplicatedSeriesIds(grouped)
        if !several.isEmpty {
            guard let url = USGSWaterData.idQueryURL("time-series-metadata", ids: several,
                                                     properties: "primary,sublocation_identifier,begin") else {
                throw WaterLevelError.invalidURL
            }
            metadata = USGSWaterData.decodeMetadata(try await fetch(url, try hop()))
            guard several.allSatisfy({ metadata[$0] != nil }) else { throw WaterLevelError.decodingFailed }
        }
        let series = USGSWaterData.assemble(grouped, names: [:], metadata: metadata).first
        return (series?.points ?? []).filter { $0.value >= 0 }.map { ($0.at, $0.value) }
    }

    // MARK: Shadow comparison

    /// The migration plan's rule for live discharge (§5, 2026-11-22), fixed before any run: the latest times are equal or v1 is
    /// newer by at most 2 h; v1 agrees at legacy's latest time; at least 99 % of the common times agree. Two values agree within
    /// the larger of 1 cfs and 0.5 %. A legacy read that failed is not counted against v1. The rule looks at common times only, so
    /// `missingInV1` counts the legacy times v1 lacks: read it beside the verdict before switching to `v1`.
    static func shadowLine(site: String, window: Window, legacy: [Point]?, v1: [Point]?) -> String {
        var verdict = "agree", reason = "-"
        var maxDelta: Double?, tsDelta: Double?
        let missing = Set((legacy ?? []).map(\.0)).subtracting((v1 ?? []).map(\.0)).count
        func differs(_ why: String) { verdict = "disagree"; reason = why }

        if legacy == nil {
            verdict = "legacy-unavailable"
        } else if v1 == nil {
            differs("v1-failed")
        } else if let l = legacy?.last, let o = v1?.last, let legacy, let v1 {
            let other = Dictionary(v1.map { ($0.0, $0.1) }) { _, b in b }
            func ok(_ a: Double, _ b: Double) -> Bool { abs(a - b) <= max(1, 0.005 * abs(a)) }
            let common = legacy.compactMap { p in other[p.0].map { (p.1, $0) } }
            let agreeing = common.filter { ok($0.0, $0.1) }.count
            let ts = o.0.timeIntervalSince(l.0)
            tsDelta = ts
            maxDelta = common.map { abs($0.0 - $0.1) }.max()
            if ts < 0 {
                differs("v1-older")
            } else if ts > 2 * 3600 {
                differs("v1-newer-than-2h")
            } else if let atLatest = other[l.0] {
                if !ok(l.1, atLatest) {
                    differs("latest-value")
                } else if Double(agreeing) < 0.99 * Double(common.count) {
                    differs("common-values")
                }
            } else {
                differs("latest-time-missing")
            }
        } else if legacy?.isEmpty != v1?.isEmpty {
            differs(v1?.isEmpty == true ? "v1-empty" : "legacy-empty")
        }
        func n(_ x: Double?, _ format: String) -> String { x.map { String(format: format, $0) } ?? "-" }
        return "[usgs-flow-shadow] site=\(site) param=00060 window=\(window.label) verdict=\(verdict) reason=\(reason) "
            + "legacyN=\(legacy?.count ?? 0) v1N=\(v1?.count ?? 0) missingInV1=\(missing) maxAbsDelta=\(n(maxDelta, "%.3f")) tsDeltaS=\(n(tsDelta, "%.0f"))"
    }
}
