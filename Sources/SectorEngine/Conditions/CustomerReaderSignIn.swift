//
//  CustomerReaderSignIn.swift
//  SectorEngine
//
//  Option C for the Engine's read of the CUSTOMER lane (Sector_Ops #51: owner approval 7750480813, sign-in design 7762183471).
//  The Engine acts as ONE fixed Firebase Auth identity carrying ONE custom claim, and the sector-brain security rules let that
//  identity read `customer/` and nothing else. The Engine holds no Realtime Database IAM role and NO signing right: its only
//  credential is that identity's refresh token, so it cannot sign in as any other user.
//
//  Limit: the reader is also an ordinary signed-in user in both app databases, with the access any self-registered user has.
//
//  Sign-in, run only when `SECTOR_BRAIN_OUTPUT_READER=rtdb-claim` (off by default; see BrainOutputReaderConfig):
//    1. One POST to Secure Token `v1/token` (`grant_type=refresh_token`) with the Web API key: a Firebase ID token (1 h).
//    2. The ID token must carry the claim and the uid, or it is refused and nothing is read.
//  The owner creates the identity, its claim and the refresh token once, and stores the refresh token in Secret Manager. This
//  code never creates a user, never signs a token and never writes the secret. Firebase keeps a refresh token valid until it
//  is revoked or the user is disabled or deleted. Then every refresh fails, but the ID token already held keeps working until it
//  expires (up to 1 h); only after that do reads go UNKNOWN.
//
//  The ID token is renewed from 5 min before it expires, in the background: callers keep the held token and do not wait. Only a
//  caller with no valid token waits, for at most the one call's `callTimeout`. A failed refresh is not retried for 30 s, so an
//  outage or a revoked token cannot turn every tile request into a sign-in. Concurrent callers share one refresh in flight.
//  Cloud Run can freeze a background refresh between requests. If it fails on waking, after the held token expired, that failure
//  starts no back-off: a request that had joined it gets no token, and the first request after the failure signs in at once.
//

import Foundation

public enum CustomerReaderIdentity {
    /// The one Firebase Auth uid the Engine signs in as.
    public static let uid = "sector-engine-customer-reader"
    /// The one custom claim the sector-brain rules check on `customer/`.
    public static let claim = "sectorCustomerReader"
}

/// Holds the Firebase ID token of `CustomerReaderIdentity.uid`. One per API key and refresh token for the process.
actor CustomerReaderSignIn {
    typealias Post = @Sendable (URL, [String: String], Data) async -> (status: Int, body: Data)?

    static let tokenURL = "https://securetoken.googleapis.com/v1/token"
    /// The whole sign-in is one call, so this is also the longest a caller waits for a token.
    static let callTimeout: TimeInterval = 2
    /// Refresh this long before the ID token expires.
    static let refreshMargin: TimeInterval = 300
    /// After a failed refresh, wait this long before the next one.
    static let failureBackoff: TimeInterval = 30
    /// A Firebase ID token is valid for at most one hour.
    static let maxLifetime: TimeInterval = 3600

    let apiKey: String
    private let refreshToken: String
    let post: Post
    let now: @Sendable () -> Date

    /// `refreshAt` is when a refresh starts; `expires` is when the token stops being valid.
    private var cached: (token: String, refreshAt: Date, expires: Date)?
    private var failedAt: Date?
    private var inFlight: Task<String?, Never>?
    /// Callers waiting for a refresh now. For tests.
    private(set) var waiting = 0

    init(apiKey: String, refreshToken: String, post: Post? = nil, now: @escaping @Sendable () -> Date = { Date() }) {
        self.apiKey = apiKey
        self.refreshToken = refreshToken
        self.post = post ?? { url, headers, body in
            guard let r = try? await HTTP.post(url, headers: headers, body: body, timeout: CustomerReaderSignIn.callTimeout) else {
                return nil
            }
            return (r.status, r.body)
        }
        self.now = now
    }

    private static let registry = Registry()

    /// The process-wide sign-in for these credentials, so every reader shares one cached ID token.
    static func shared(apiKey: String, refreshToken: String) -> CustomerReaderSignIn {
        registry.get(apiKey: apiKey, refreshToken: refreshToken)
    }

    private final class Registry: @unchecked Sendable {
        private let lock = NSLock()
        private var byCredentials: [[String]: CustomerReaderSignIn] = [:]
        func get(apiKey: String, refreshToken: String) -> CustomerReaderSignIn {
            lock.lock(); defer { lock.unlock() }
            let key = [apiKey, refreshToken]
            if let s = byCredentials[key] { return s }
            let s = CustomerReaderSignIn(apiKey: apiKey, refreshToken: refreshToken)
            byCredentials[key] = s
            return s
        }
    }

    /// A Firebase ID token carrying the claim, or nil (no read is made).
    func token() async -> String? {
        if let c = cached, c.refreshAt > now() { return c.token }
        let held = stillValid()
        if let f = failedAt, now().timeIntervalSince(f) < Self.failureBackoff { return held }
        let task: Task<String?, Never>
        if let running = inFlight { task = running } else { task = startRefresh(background: held != nil) }
        if let held { return held }
        waiting += 1
        defer { waiting -= 1 }
        return await task.value
    }

    /// Waits for a refresh that is running, if any. For tests.
    func settle() async { _ = await inFlight?.value }

    /// Unstructured: a caller whose deadline cancels it does not cancel the refresh the next caller will use.
    /// `background`: it started while a valid token was held, so no caller was waiting for it.
    private func startRefresh(background: Bool) -> Task<String?, Never> {
        let t = Task { await self.refresh(background: background) }
        inFlight = t
        return t
    }

    private func refresh(background: Bool) async -> String? {
        let result = await Self.exchange(apiKey: apiKey, refreshToken: refreshToken, post: post, now: now())
        inFlight = nil
        guard let result else {
            let kept = stillValid()
            if background && kept == nil {
                print("[brain-reader] customer-reader refresh failed after the token expired; the next request signs in")
                return nil
            }
            failedAt = now()
            print(kept == nil
                  ? "[brain-reader] customer-reader sign-in failed; reads stay UNKNOWN for \(Int(Self.failureBackoff)) s"
                  : "[brain-reader] customer-reader refresh failed; the current token is kept until it expires")
            return kept
        }
        failedAt = nil
        cached = (result.token, result.expires.addingTimeInterval(-Self.refreshMargin), result.expires)
        return result.token
    }

    /// A token that has not expired yet.
    private func stillValid() -> String? {
        guard let c = cached, c.expires > now() else { return nil }
        return c.token
    }

    /// Steps 1-2 above. Never logs a token or an answer's body.
    static func exchange(apiKey: String, refreshToken: String, post: Post, now: Date) async -> (token: String, expires: Date)? {
        var c = URLComponents(string: tokenURL)
        c?.queryItems = [URLQueryItem(name: "key", value: apiKey)]
        guard let url = c?.url, let body = form(refreshToken: refreshToken),
              let r = await post(url, ["Content-Type": "application/x-www-form-urlencoded"], body), r.status == 200,
              let answer = (try? JSONSerialization.jsonObject(with: r.body)) as? [String: Any],
              let idToken = answer["id_token"] as? String,
              carriesClaim(idToken)
        else { return nil }
        let lifetime = (answer["expires_in"] as? String).flatMap(Double.init) ?? (answer["expires_in"] as? Double) ?? maxLifetime
        return (idToken, now.addingTimeInterval(min(lifetime, maxLifetime)))
    }

    /// The form body, with everything outside the URL-unreserved set escaped.
    static func form(refreshToken: String) -> Data? {
        let unreserved = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
        guard let t = refreshToken.addingPercentEncoding(withAllowedCharacters: unreserved) else { return nil }
        return Data("grant_type=refresh_token&refresh_token=\(t)".utf8)
    }

    /// True only when the ID token's payload names our uid and carries `sectorCustomerReader: true`. The token came from
    /// Google over TLS; this is a guard against signing in as the wrong identity, not a signature check.
    static func carriesClaim(_ idToken: String) -> Bool {
        let parts = idToken.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 3 else { return false }
        var b64 = parts[1].replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
        while b64.count % 4 != 0 { b64 += "=" }
        guard let data = Data(base64Encoded: b64),
              let p = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
        else { return false }
        return (p[CustomerReaderIdentity.claim] as? Bool) == true
            && ((p["user_id"] as? String) ?? (p["sub"] as? String)) == CustomerReaderIdentity.uid
    }
}
