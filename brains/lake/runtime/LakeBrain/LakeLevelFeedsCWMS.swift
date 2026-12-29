//
//  LakeLevelFeedsCWMS.swift
//  Sector — bounded, classified retries for USACE CWMS Data API requests made by the Lake Brain
//
//  Why (2026-10-20 investigation): the daily 12:00Z Lake Brain run lost the Hartwell CWMS pool series on 4 of 6 mornings
//  (Oct 14, 15, 16, 19; `sourceError:cwms:SAS:Hartwell.Elev-Pool…` in the prediction ledger), fell back to USGS 02187010 and
//  reported WARNING. The same request takes ~0.47 s off-peak. Before this file every CWMS request was ONE attempt through the
//  engine-wide `HTTP.get` (8 s cap, tuned for the /conditions render path), and every failure collapsed into "unreachable".
//
//  What this changes (CWMS only; TVA / USGS / TWDB / fleet clients untouched):
//   • transient failures (timeout, connection error, HTTP 408 / 429 / 500 / 502 / 503 / 504) are retried, at most
//     `maxAttempts` (3) per request, with exponential backoff and jitter (2 s, then 4 s, each × 0.5–1.0) and `Retry-After`
//     honoured up to 30 s. A `Retry-After` beyond the cap is not waited for and is not hammered: the request gives up.
//   • permanent failures (any other HTTP status, e.g. 400 / 404) are NOT retried.
//   • each attempt has its own 20 s timeout on the Lake Brain feed client (batch job, 15 min task budget), not the 8 s
//     render-path cap. Worst case per request: 3 × 20 s + ~6 s of backoff.
//   • those worst cases no longer add up over a run (2026-12-29: CWMS stopped answering, and a run that makes about 190 to 320 CWMS
//     requests was killed at its 60 minute limit with nothing published): `CWMSBreaker`, shared by every CWMS request of the run.
//   • the failure reason is kept ("timed out after 3 attempts", "HTTP 503 after 3 attempts", "HTTP 404 (permanent)").
//  What it does NOT change: the USGS fallback, the stale rule, the flags, the WARNING rule, scheduling, or idempotency
//  (requests are read-only GETs; a retry never writes anything).
//

import Foundation
import AsyncHTTPClient
import NIOCore

struct CWMSResponse: Sendable {
    var status: Int
    var body: Data
    /// `Retry-After` in seconds, when the server sent one.
    var retryAfter: TimeInterval?
}

enum CWMSTransportFailure: Error, Equatable, Sendable {
    case timeout
    case connection(String)
}

/// Everything a CWMS request needs from the world; tests inject fakes.
struct CWMSTransport: Sendable {
    var fetch: @Sendable (_ url: String, _ accept: String, _ timeout: TimeInterval) async -> Result<CWMSResponse, CWMSTransportFailure>
    var sleep: @Sendable (_ seconds: TimeInterval) async -> Void
    /// Uniform in [0, 1); scales each backoff into 50–100 % of its nominal value.
    var jitter: @Sendable () -> Double
    /// Progress lines ("CWMS retry …") for the job log.
    var log: @Sendable (_ line: String) -> Void
    /// A clock that only moves forward, in seconds: what a failed attempt cost.
    var now: @Sendable () -> TimeInterval = { ProcessInfo.processInfo.systemUptime }

    /// DRY-RUN REHEARSAL ONLY (cutover gate G6, Sector_Ops #48 B4b): every CWMS request fails as a connection error, at once and
    /// without waiting, so a rehearsal can prove Lake degrades honestly when CWMS is down. LakeBrainJob accepts it only with --dry-run.
    static func unreachable(log: @escaping @Sendable (_ line: String) -> Void = { print($0) }) -> CWMSTransport {
        CWMSTransport(fetch: { _, _, _ in .failure(.connection("fault injection: CWMS unreachable (dry-run rehearsal)")) },
                      sleep: { _ in }, jitter: { 0 }, log: log)
    }

    static func live() -> CWMSTransport {
        CWMSTransport(
            fetch: { url, accept, timeout in
                var request = HTTPClientRequest(url: url)
                request.method = .GET
                request.headers.add(name: "User-Agent", value: LakeFeedHTTP.userAgent)
                request.headers.add(name: "Accept", value: accept)
                request.headers.add(name: "Accept-Encoding", value: "gzip, deflate")
                do {
                    let response = try await LakeFeedHTTP.client.execute(request, timeout: .milliseconds(Int64(timeout * 1000)))
                    let buffer = try await response.body.collect(upTo: 64 * 1024 * 1024)
                    let ra = response.headers.first(name: "Retry-After").flatMap { Double($0.trimmingCharacters(in: .whitespaces)) }
                    return .success(CWMSResponse(status: Int(response.status.code), body: Data(buffer.readableBytesView), retryAfter: ra))
                } catch let e as HTTPClientError where e == .deadlineExceeded || e == .readTimeout || e == .connectTimeout {
                    return .failure(.timeout)
                } catch {
                    return .failure(.connection(String(describing: error).prefix(120).description))
                }
            },
            sleep: { s in try? await Task.sleep(nanoseconds: UInt64(max(0, s) * 1_000_000_000)) },
            jitter: { Double.random(in: 0..<1) },
            log: { LakeFeedHTTP.logLine($0) })
    }
}

struct CWMSRetryPolicy: Sendable, Equatable {
    var maxAttempts = 3
    var attemptTimeout: TimeInterval = 20
    var baseDelay: TimeInterval = 2
    var maxDelay: TimeInterval = 10
    var maxRetryAfter: TimeInterval = 30

    static let transientStatus: Set<Int> = [408, 429, 500, 502, 503, 504]

    /// Wait before retry number `retry` (1-based): exponential, capped, jittered into 50–100 %; a server `Retry-After` wins when longer.
    func delay(beforeRetry retry: Int, retryAfter: TimeInterval?, jitter: Double) -> TimeInterval {
        let nominal = min(maxDelay, baseDelay * pow(2, Double(max(0, retry - 1))))
        let jittered = nominal * (0.5 + 0.5 * min(max(jitter, 0), 1))
        guard let ra = retryAfter, ra > 0 else { return jittered }
        return max(jittered, ra)
    }
}

enum CWMSFetch: Equatable, Sendable {
    case ok(Data, attempts: Int)
    /// Not worth repeating (e.g. 400 / 404): one attempt, no retry.
    case permanent(String)
    /// Transient every time, or the server asked us to wait longer than the cap.
    case exhausted(String, attempts: Int)

    var failure: String? {
        switch self {
        case .ok: return nil
        case .permanent(let m), .exhausted(let m, _): return m
        }
    }
}

/// One per run, shared by every CWMS request (live level, guide, daily history, backfill): keeps a CWMS outage from using up the run.
/// While CWMS answers, nothing changes: the same requests, retries and timeouts. Two rules, for two kinds of outage:
///
///  1. CWMS does not answer: `streakAttempts` failed attempts in a row, over at least `streakLocations` CWMS locations. Later requests fail
///     at once, except that every `probeEvery`th is sent as a probe: one attempt with its usual timeout, so that a CWMS that comes back
///     slowly is noticed too. Any answer ends it. The location rule is what keeps one lake with
///     dead series from stopping CWMS for the others: no binding uses more than 3 locations (LakeCWMSBreakerTests checks that).
///  2. CWMS answers only some requests (for example one of its addresses is down), so the streak keeps ending: once failures have cost
///     `failedSeconds`, over at least `streakLocations` locations, each request gets one attempt of `shortTimeout` instead of three of
///     20 s. That count starts again when a probe is answered and after `answersToClear` answers in a row, so neither a past outage nor
///     one silent lake shortens the requests of a CWMS that works. Once failures have cost `runSeconds` in the run it no longer restarts.
///
/// An answer is any response that is not in `CWMSRetryPolicy.transientStatus`, so a 404 is an answer and never counts as a failure.
/// A request that is not sent ends as `.exhausted`, exactly like one that timed out three times: same fallback, flags and WARNING.
actor CWMSBreaker {
    struct Limits: Sendable, Equatable {
        /// Four requests that each used up their three attempts.
        var streakAttempts = 12
        var streakLocations = 4
        /// About five exhausted requests. A usual run takes 5 to 11 minutes and is killed at 60.
        var failedSeconds: TimeInterval = 300
        /// Three such outages in one run.
        var runSeconds: TimeInterval = 900
        /// When half of the attempts fail, this many answers in a row are a one in a million chance.
        var answersToClear = 20
        /// CWMS answers in about 0.5 s when healthy.
        var shortTimeout: TimeInterval = 5
        /// A probe can cost 20 s. Every 20th keeps a run without any CWMS answer near 16 minutes; every 10th would make it about 22.
        var probeEvery = 20
    }

    enum Pass: Equatable, Sendable {
        case normal
        /// One attempt with at most this timeout.
        case short(TimeInterval)
        /// One attempt with the request's own timeout.
        case probe
        case skip
    }

    struct Stats: Equatable, Sendable {
        var requests = 0
        var answered = 0
        var failedAttempts = 0
        /// Failed attempts and the waits after them, summed over the lakes (three run side by side, so the run loses at most this much).
        var failedSeconds: TimeInterval = 0
        var skipped = 0
        var probes = 0
        var stops = 0
        var recoveries = 0
    }

    let limits: Limits
    private(set) var stats = Stats()
    private(set) var stopped = false
    private var streak = 0
    private var locations: Set<String> = []
    private var sinceProbe = 0
    /// Failures since the count last started again: what they cost, and where.
    private var recentSeconds: TimeInterval = 0
    private var recentLocations: Set<String> = []
    private var answersInRow = 0
    private let log: @Sendable (String) -> Void

    init(limits: Limits = Limits(), log: @escaping @Sendable (String) -> Void) { self.limits = limits; self.log = log }

    private var overBudget: Bool { recentSeconds >= limits.failedSeconds && recentLocations.count >= limits.streakLocations }

    /// How the next request may be sent.
    func admit() -> Pass {
        stats.requests += 1
        guard stopped else { return overBudget ? .short(limits.shortTimeout) : .normal }
        sinceProbe += 1
        guard sinceProbe >= limits.probeEvery else { stats.skipped += 1; return .skip }
        sinceProbe = 0
        stats.probes += 1
        return .probe
    }

    func answered() {
        stats.answered += 1
        streak = 0; locations = []
        answersInRow += 1
        if stopped {
            stopped = false
            stats.recoveries += 1
            log("\(summary); CWMS answers again")
        } else if answersInRow < limits.answersToClear { return }
        guard stats.failedSeconds < limits.runSeconds else { return }
        if overBudget { log("\(summary); CWMS requests get their usual attempts again") }
        recentSeconds = 0; recentLocations = []
    }

    /// A failed attempt that took `seconds`. Returns whether the same request may still be retried.
    func failed(location: String, seconds: TimeInterval) -> Bool {
        stats.failedAttempts += 1
        answersInRow = 0
        charge(seconds, at: location)
        if !stopped {
            streak += 1; locations.insert(location)
            if streak >= limits.streakAttempts, locations.count >= limits.streakLocations {
                stopped = true; sinceProbe = 0
                stats.stops += 1
                log("\(summary); CWMS does not answer, only every \(limits.probeEvery)th request is sent until it does")
            }
        }
        return !stopped && !overBudget
    }

    /// Time that a failure at `location` cost: the failed attempt, or the wait before its retry.
    func charge(_ seconds: TimeInterval, at location: String) {
        let was = overBudget
        stats.failedSeconds += max(0, seconds)
        recentSeconds += max(0, seconds)
        recentLocations.insert(location)
        if !was, overBudget { log("\(summary); each CWMS request now gets one attempt of \(Int(limits.shortTimeout)) s") }
    }

    /// The counts on one line for the job log.
    var summary: String {
        "CWMS: \(stats.requests) requests, \(stats.answered) answered, \(stats.failedAttempts) failed attempts (\(Int(stats.failedSeconds)) s), "
            + "\(stats.skipped) not sent, \(stats.probes) probes, stopped \(stats.stops) x, recovered \(stats.recoveries) x"
    }
}

enum CWMSRequest {
    /// GET with bounded, classified retries. `label` names the series in messages ("SAS Hartwell.Elev-Pool…"); `location` is the CWMS
    /// location it belongs to ("SAS Hartwell"), for the run's `breaker`.
    static func get(_ url: String, accept: String, label: String, transport: CWMSTransport, policy: CWMSRetryPolicy,
                    breaker: CWMSBreaker? = nil, location: String = "") async -> CWMSFetch {
        var policy = policy
        switch await breaker?.admit() ?? .normal {
        case .normal: break
        case .probe: policy.maxAttempts = 1
        case .short(let timeout): policy.maxAttempts = 1; policy.attemptTimeout = min(policy.attemptTimeout, timeout)
        case .skip: return .exhausted("CWMS \(label): skipped, CWMS is not answering this run", attempts: 0)
        }
        var last = "unreachable"
        var made = 0
        for attempt in 1...max(1, policy.maxAttempts) {
            made = attempt
            var retryAfter: TimeInterval? = nil
            let started = transport.now()
            switch await transport.fetch(url, accept, policy.attemptTimeout) {
            case .success(let r) where (200..<300).contains(r.status):
                await breaker?.answered()
                if attempt > 1 { transport.log("CWMS \(label): ok on attempt \(attempt)/\(policy.maxAttempts)") }
                return .ok(r.body, attempts: attempt)
            case .success(let r) where CWMSRetryPolicy.transientStatus.contains(r.status):
                last = "HTTP \(r.status)"
                retryAfter = r.retryAfter
                if let ra = r.retryAfter, ra > policy.maxRetryAfter {
                    _ = await breaker?.failed(location: location, seconds: transport.now() - started)
                    return .exhausted("CWMS \(label): HTTP \(r.status) with Retry-After \(Int(ra)) s (over the \(Int(policy.maxRetryAfter)) s cap; not retried sooner)", attempts: attempt)
                }
            case .success(let r):
                await breaker?.answered()
                return .permanent("CWMS \(label): HTTP \(r.status) (permanent; not retried)")
            case .failure(.timeout):
                last = "timed out (\(Int(policy.attemptTimeout)) s)"
            case .failure(.connection(let why)):
                last = "connection error (\(why))"
            }
            let mayRetry = await breaker?.failed(location: location, seconds: transport.now() - started) ?? true
            guard mayRetry, attempt < policy.maxAttempts else { break }
            let wait = policy.delay(beforeRetry: attempt, retryAfter: retryAfter, jitter: transport.jitter())
            transport.log("CWMS \(label): attempt \(attempt)/\(policy.maxAttempts) \(last); retrying in \(String(format: "%.1f", wait)) s")
            await breaker?.charge(wait, at: location)
            await transport.sleep(wait)
        }
        return .exhausted("CWMS \(label): \(last) after \(made) attempts", attempts: made)
    }
}
