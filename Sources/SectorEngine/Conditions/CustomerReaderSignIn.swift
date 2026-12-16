//
//  CustomerReaderSignIn.swift
//  SectorEngine
//
//  Option C for the Engine's read of the CUSTOMER lane (Sector_Ops #51, read grant options 7727756324; owner approval
//  7750480813). The Engine signs in to Firebase Auth as ONE fixed identity carrying ONE custom claim, and the sector-brain
//  security rules let that identity read `customer/` and nothing else. The Engine holds no Realtime Database IAM role.
//
//  SECURITY LIMIT, OPEN (owner decision, Sector_Ops #74 review): the rules bound the READER IDENTITY, not the Engine. The
//  signing grant in step 2 lets the runtime account mint a token for ANY uid in sector-9393c, including a master user, so
//  a compromised Engine could reach the app databases. Also, the reader itself is an ordinary signed-in user in both app
//  databases. Do not make the grant on the strength of this file; see the safer variant (no signing right) in that review.
//
//  Sign-in, run only when `SECTOR_BRAIN_OUTPUT_READER=rtdb-claim` (off by default; see BrainOutputReaderConfig):
//    1. The runtime account's own email and an OAuth token, from the GCP metadata server.
//    2. IAM Credentials `signJwt` on the account ITSELF: a Firebase custom token for uid `sector-engine-customer-reader`
//       with `claims: {sectorCustomerReader: true}`. This needs `roles/iam.serviceAccountTokenCreator` granted to the
//       account on itself only (the owner's step; without it this step fails and every read stays UNKNOWN).
//    3. Identity Toolkit `accounts:signInWithCustomToken` with the Web API key: a Firebase ID token (1 h).
//    4. The ID token must carry the claim and the uid, or it is refused and nothing is read.
//  The ID token is cached until 5 min before it expires. A failed sign-in is not retried for 30 s, so an outage or a
//  missing grant cannot turn every tile request into a sign-in. Concurrent callers share one sign-in in flight.
//
//  Side effect when it first runs (the owner's step, not this PR's): Firebase Auth creates a user record for the uid
//  `sector-engine-customer-reader` in project sector-9393c. It has no password, no email and no provider.
//

import Foundation

public enum CustomerReaderIdentity {
    /// The one Firebase Auth uid the Engine signs in as.
    public static let uid = "sector-engine-customer-reader"
    /// The one custom claim the sector-brain rules check on `customer/`.
    public static let claim = "sectorCustomerReader"
    /// The audience of a Firebase custom token (fixed by Firebase).
    static let customTokenAudience = "https://identitytoolkit.googleapis.com/google.identity.identitytoolkit.v1.IdentityToolkit"
    /// A custom token is valid for at most one hour.
    static let customTokenLifetime: TimeInterval = 3600
}

/// Signs in as `CustomerReaderIdentity.uid` and hands out its Firebase ID token. One per API key for the process.
actor CustomerReaderSignIn {
    typealias Get = @Sendable (URL, [String: String]) async -> (status: Int, body: Data)?
    typealias Post = @Sendable (URL, [String: String], Data) async -> (status: Int, body: Data)?

    static let metadataBase = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default"
    static let iamCredentialsBase = "https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts"
    static let signInURL = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithCustomToken"
    static let metadataTimeout: TimeInterval = 1
    static let callTimeout: TimeInterval = 3
    /// Refresh this long before the ID token expires.
    static let refreshMargin: TimeInterval = 300
    /// After a failed sign-in, wait this long before the next one.
    static let failureBackoff: TimeInterval = 30

    let apiKey: String
    let get: Get
    let post: Post
    let now: @Sendable () -> Date

    /// `refreshAt` is when a new sign-in starts; `expires` is when the token stops being valid.
    private var cached: (token: String, refreshAt: Date, expires: Date)?
    private var failedAt: Date?
    private var inFlight: Task<String?, Never>?

    init(apiKey: String, get: Get? = nil, post: Post? = nil, now: @escaping @Sendable () -> Date = { Date() }) {
        self.apiKey = apiKey
        self.get = get ?? { url, headers in
            guard let r = try? await HTTP.get(url, headers: headers, timeout: CustomerReaderSignIn.metadataTimeout) else { return nil }
            return (r.status, r.body)
        }
        self.post = post ?? { url, headers, body in
            guard let r = try? await HTTP.post(url, headers: headers, body: body, timeout: CustomerReaderSignIn.callTimeout) else {
                return nil
            }
            return (r.status, r.body)
        }
        self.now = now
    }

    private static let registry = Registry()

    /// The process-wide sign-in for `apiKey`, so every reader shares one cached ID token.
    static func shared(apiKey: String) -> CustomerReaderSignIn { registry.get(apiKey) }

    private final class Registry: @unchecked Sendable {
        private let lock = NSLock()
        private var byKey: [String: CustomerReaderSignIn] = [:]
        func get(_ key: String) -> CustomerReaderSignIn {
            lock.lock(); defer { lock.unlock() }
            if let s = byKey[key] { return s }
            let s = CustomerReaderSignIn(apiKey: key)
            byKey[key] = s
            return s
        }
    }

    /// A Firebase ID token carrying the claim, or nil (no read is made).
    func token() async -> String? {
        if let c = cached, c.refreshAt > now() { return c.token }
        if let f = failedAt, now().timeIntervalSince(f) < Self.failureBackoff { return stillValid() }
        if let t = inFlight { return await t.value }
        // Unstructured: a caller whose deadline cancels it does not cancel the sign-in the next caller will use.
        let t = Task { await self.signIn() }
        inFlight = t
        let token = await t.value
        inFlight = nil
        return token
    }

    private func signIn() async -> String? {
        guard let result = await Self.signIn(apiKey: apiKey, get: get, post: post, now: now()) else {
            failedAt = now()
            let kept = stillValid()
            print(kept == nil
                  ? "[brain-reader] customer-reader sign-in failed; reads stay UNKNOWN for \(Int(Self.failureBackoff)) s"
                  : "[brain-reader] customer-reader refresh failed; the current token is kept until it expires")
            return kept
        }
        failedAt = nil
        cached = (result.token, result.expires.addingTimeInterval(-Self.refreshMargin), result.expires)
        return result.token
    }

    /// A failed refresh keeps a token that has not expired yet.
    private func stillValid() -> String? {
        guard let c = cached, c.expires > now() else { return nil }
        return c.token
    }

    /// Steps 1-4 above. Never logs a token.
    static func signIn(apiKey: String, get: Get, post: Post, now: Date) async -> (token: String, expires: Date)? {
        let flavor = ["Metadata-Flavor": "Google"]
        guard let emailURL = URL(string: "\(metadataBase)/email"),
              let tokenURL = URL(string: "\(metadataBase)/token?scopes=https://www.googleapis.com/auth/cloud-platform"),
              let e = await get(emailURL, flavor), e.status == 200,
              let email = String(data: e.body, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !email.isEmpty, email.contains("@"),
              let o = await get(tokenURL, flavor), o.status == 200,
              let oauth = (try? JSONSerialization.jsonObject(with: o.body)) as? [String: Any],
              let access = oauth["access_token"] as? String
        else { return nil }

        // 2. A custom token signed by the account itself.
        guard let claims = customTokenPayload(email: email, now: now),
              let signURL = URL(string: "\(iamCredentialsBase)/\(email):signJwt"),
              let signBody = try? JSONSerialization.data(withJSONObject: ["payload": claims]),
              let s = await post(signURL, ["Authorization": "Bearer \(access)", "Content-Type": "application/json"], signBody),
              s.status == 200,
              let signed = ((try? JSONSerialization.jsonObject(with: s.body)) as? [String: Any])?["signedJwt"] as? String
        else { return nil }

        // 3. Exchange it for a Firebase ID token.
        var c = URLComponents(string: signInURL)
        c?.queryItems = [URLQueryItem(name: "key", value: apiKey)]
        guard let exURL = c?.url,
              let exBody = try? JSONSerialization.data(withJSONObject: ["token": signed, "returnSecureToken": true] as [String: Any]),
              let x = await post(exURL, ["Content-Type": "application/json"], exBody), x.status == 200,
              let ex = (try? JSONSerialization.jsonObject(with: x.body)) as? [String: Any],
              let idToken = ex["idToken"] as? String
        else { return nil }

        // 4. Only a token for our uid with our claim is used.
        guard carriesClaim(idToken) else { return nil }
        let lifetime = (ex["expiresIn"] as? String).flatMap(Double.init) ?? (ex["expiresIn"] as? Double) ?? 3600
        return (idToken, now.addingTimeInterval(min(lifetime, CustomerReaderIdentity.customTokenLifetime)))
    }

    /// The custom token's claims, as the JSON string `signJwt` signs.
    static func customTokenPayload(email: String, now: Date) -> String? {
        let iat = Int(now.timeIntervalSince1970)
        let payload: [String: Any] = [
            "iss": email, "sub": email, "aud": CustomerReaderIdentity.customTokenAudience,
            "iat": iat, "exp": iat + Int(CustomerReaderIdentity.customTokenLifetime),
            "uid": CustomerReaderIdentity.uid,
            "claims": [CustomerReaderIdentity.claim: true],
        ]
        guard let d = try? JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys]) else { return nil }
        return String(data: d, encoding: .utf8)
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
