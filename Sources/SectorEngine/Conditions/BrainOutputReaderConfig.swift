//
//  BrainOutputReaderConfig.swift
//  SectorEngine
//
//  Which `BrainOutputReader` `/conditions` reads the Publisher's CUSTOMER-lane copies through (Sector_Ops #53, spec §5).
//
//  Configured by the env `SECTOR_BRAIN_OUTPUT_READER`:
//    unset, or any other value   no reader. Every Brain copy is UNKNOWN (reason NO_READER), which means today's path for
//                                every Brain-backed tile, whatever its flag says. This is the default and what production runs.
//    `rtdb-claim`                Option C (Sector_Ops #51, owner approvals 7750480813 and 7762183471): the same GET-only reader, as
//                                the Firebase Auth identity `sector-engine-customer-reader` with the custom claim
//                                `sectorCustomerReader: true` (`CustomerReaderSignIn`). The sector-brain security rules decide
//                                what that identity reads (only `customer/`); the Engine needs NO Realtime Database IAM role.
//                                Also needs `SECTOR_FIREBASE_WEB_API_KEY` (public, not a secret) and
//                                `SECTOR_CUSTOMER_READER_REFRESH_TOKEN` (a SECRET: mounted from Secret Manager, never a plain
//                                setting); without both there is no reader. The Engine gets no signing right.
//                                Needs, all the owner's steps and none done here: the rules change, the reader identity with
//                                its claim and refresh token, read access to that one secret, and the settings.
//    `rtdb`                      Option A, NOT approved (kept only as the marked fallback): the reader authenticated as the
//                                service's own OAuth identity, which needs project-wide `roles/firebasedatabase.viewer` and
//                                then reads past the rules. Without that grant every read fails, which is again UNKNOWN.
//
//  The reader can read ONLY the customer lane: a path outside `customer/` is refused without a request.
//

import Foundation

public enum BrainOutputReaderConfig {
    public static let envKey = "SECTOR_BRAIN_OUTPUT_READER"
    public static let rtdbValue = "rtdb"
    /// Option C: sign in with the custom claim; the rules decide.
    public static let rtdbClaimValue = "rtdb-claim"
    /// The Firebase Web API key the token refresh needs (a public project identifier, not a secret).
    public static let webAPIKeyEnvKey = "SECTOR_FIREBASE_WEB_API_KEY"
    /// The reader identity's Firebase refresh token. A SECRET: never logged.
    public static let refreshTokenEnvKey = "SECTOR_CUSTOMER_READER_REFRESH_TOKEN"

    /// The configured reader, or nil (the default).
    /// `timeoutSeconds` bounds each read (default: one small copy). `GET /lakes/ready` reads the whole `customer/lakes`
    /// subtree and passes a longer bound.
    public static func reader(from env: [String: String] = ProcessInfo.processInfo.environment,
                              timeoutSeconds: Double = RTDBCustomerCopyReader.timeoutSeconds) -> BrainOutputReader? {
        switch env[envKey] {
        case rtdbValue:
            return RTDBCustomerCopyReader(timeoutSeconds: timeoutSeconds)
        case rtdbClaimValue:
            guard let key = nonBlank(env[webAPIKeyEnvKey]), let refresh = nonBlank(env[refreshTokenEnvKey]) else {
                print("[brain-reader] \(envKey)=\(rtdbClaimValue) needs \(webAPIKeyEnvKey) and \(refreshTokenEnvKey): no reader")
                return nil
            }
            let signIn = CustomerReaderSignIn.shared(apiKey: key, refreshToken: refresh)
            return RTDBCustomerCopyReader(timeoutSeconds: timeoutSeconds, auth: .firebaseIDToken, token: { await signIn.token() })
        default:
            return nil
        }
    }

    private static func nonBlank(_ value: String?) -> String? {
        guard let v = value?.trimmingCharacters(in: .whitespacesAndNewlines), !v.isEmpty else { return nil }
        return v
    }
}

/// Read-only REST reader for the Publisher's CUSTOMER-lane copies. `get` only; never writes.
public struct RTDBCustomerCopyReader: BrainOutputReader {
    /// GET returning (status, body), or nil on a transport error. Injectable for tests.
    public typealias Fetch = @Sendable (URL, [String: String]) async -> (status: Int, body: Data)?
    /// Returns an OAuth access token, or nil. Injectable for tests.
    public typealias Token = @Sendable () async -> String?

    /// Every path this reader may read starts with this.
    public static let lanePrefix = "customer/"
    /// Per read. The tile's own new-path deadline (3 s) bounds the whole step as well.
    public static let timeoutSeconds: Double = 2

    let databaseURL: String
    /// The bound the default fetch uses for each read.
    let timeoutSeconds: Double
    let fetch: Fetch
    let token: Token
    let auth: Auth

    /// How the token is sent. `.oauthBearer`: a Google OAuth token in `Authorization` (option A; IAM decides, past the rules).
    /// `.firebaseIDToken`: a Firebase ID token as `?auth=` (option C; the security rules decide).
    public enum Auth: Sendable { case oauthBearer, firebaseIDToken }

    public init(databaseURL: String = BrainPlatform.databaseURL,
                timeoutSeconds: Double = RTDBCustomerCopyReader.timeoutSeconds,
                auth: Auth = .oauthBearer,
                fetch: Fetch? = nil,
                token: Token? = nil) {
        self.databaseURL = databaseURL
        self.timeoutSeconds = timeoutSeconds
        self.auth = auth
        self.fetch = fetch ?? { url, headers in
            guard let r = try? await HTTP.get(url, headers: headers, timeout: timeoutSeconds) else {
                return nil
            }
            return (r.status, r.body)
        }
        self.token = token ?? { await RTDBReadToken.shared.token() }
    }

    /// The copy's JSON, or nil when absent (`null`). Throws on a refused path, no token, or any non-200 answer, which the
    /// readers treat as NO_PUBLICATION (UNKNOWN).
    public func get(_ path: String) async throws -> Data? {
        guard Self.allowed(path), BrainPlatform.acceptedDatabaseURL(databaseURL),
              URL(string: "\(databaseURL)/\(path).json") != nil else {
            throw BrainStoreError("refusing to read \(path): only \(Self.lanePrefix) paths in the sector-brain database")
        }
        guard let token = await token() else { throw BrainStoreError("no access token") }
        let request: (URL, [String: String])?
        switch auth {
        case .oauthBearer:
            request = URL(string: "\(databaseURL)/\(path).json").map { ($0, ["Authorization": "Bearer \(token)"]) }
        case .firebaseIDToken:
            // The HTTP call log never prints the query, so the ID token is not logged.
            var c = URLComponents(string: "\(databaseURL)/\(path).json")
            c?.queryItems = [URLQueryItem(name: "auth", value: token)]
            request = c?.url.map { ($0, [:]) }
        }
        guard let req = request else { throw BrainStoreError("bad read URL") }
        let (url, headers) = req
        guard let r = await fetch(url, headers) else { throw BrainStoreError("read failed") }
        guard r.status == 200 else { throw BrainStoreError("read refused", status: r.status) }
        if r.body.isEmpty || String(data: r.body, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines) == "null" {
            return nil
        }
        return r.body
    }

    /// Only plain `customer/...` paths: no query, no traversal, no RTDB key-illegal characters.
    static func allowed(_ path: String) -> Bool {
        guard path.hasPrefix(lanePrefix), path.count > lanePrefix.count else { return false }
        let illegal = CharacterSet(charactersIn: ".#$[]?&=%\\ ")
        guard path.rangeOfCharacter(from: illegal) == nil else { return false }
        return !path.split(separator: "/", omittingEmptySubsequences: false).contains { $0.isEmpty }
    }
}

/// The service identity's OAuth token with the Realtime Database scopes (the same scopes `RTDBRestStore` asks for; a
/// default-scope token is refused by RTDB), from the metadata server, cached until 120 s before it expires.
actor RTDBReadToken {
    static let shared = RTDBReadToken()
    static let scopes = "https://www.googleapis.com/auth/firebase.database,https://www.googleapis.com/auth/userinfo.email"
    /// Bounded well inside the tile's 3 s new-path deadline.
    static let timeoutSeconds: Double = 1

    private var cached: (token: String, until: Date)?

    func token() async -> String? {
        if let c = cached, c.until > Date() { return c.token }
        guard let url = URL(string: "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token?scopes=\(Self.scopes)"),
              let r = try? await HTTP.get(url, headers: ["Metadata-Flavor": "Google"], timeout: Self.timeoutSeconds), r.status == 200
        else { return nil }
        struct T: Decodable { let access_token: String; let expires_in: Double }
        guard let t = try? JSONDecoder().decode(T.self, from: r.body) else { return nil }
        cached = (t.access_token, Date().addingTimeInterval(t.expires_in - 120))
        return t.access_token
    }
}
