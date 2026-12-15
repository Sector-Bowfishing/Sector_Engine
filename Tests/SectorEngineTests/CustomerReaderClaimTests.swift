//
//  CustomerReaderClaimTests.swift
//  SectorEngineTests
//
//  Option C reader (Sector_Ops #51, owner approval 7750480813): sign in with the custom claim, read only `customer/`,
//  off unless switched on. No network: every call goes to an injected fake.
//

import XCTest
import Foundation
@testable import SectorEngine

final class CustomerReaderClaimTests: XCTestCase {

    // MARK: - Helpers

    private static let now = Date(timeIntervalSince1970: 1_800_000_000)

    /// A JWT-shaped string whose payload is `payload` (unsigned; the reader checks content, not signature).
    static func jwt(_ payload: [String: Any]) -> String {
        let d = try! JSONSerialization.data(withJSONObject: payload)
        let b = d.base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
        return "eyJhbGciOiJSUzI1NiJ9.\(b).sig"
    }

    static let goodIDToken = jwt(["user_id": CustomerReaderIdentity.uid, "sub": CustomerReaderIdentity.uid,
                                  CustomerReaderIdentity.claim: true])

    final class Calls: @unchecked Sendable {
        private let lock = NSLock()
        private var items: [String] = []
        private(set) var bodies: [Data] = []
        func add(_ s: String, _ body: Data? = nil) { lock.lock(); items.append(s); if let b = body { bodies.append(b) }; lock.unlock() }
        var all: [String] { lock.lock(); defer { lock.unlock() }; return items }
    }

    /// A fake Google: metadata, signJwt and signInWithCustomToken. `idToken` is what sign-in returns.
    static func fakes(_ calls: Calls, idToken: String = goodIDToken, signStatus: Int = 200, exchangeStatus: Int = 200,
                      broken: Broken? = nil)
        -> (CustomerReaderSignIn.Get, CustomerReaderSignIn.Post) {
        let get: CustomerReaderSignIn.Get = { url, headers in
            calls.add("GET \(url.host ?? "")\(url.path)")
            XCTAssertEqual(headers["Metadata-Flavor"], "Google")
            if url.path.hasSuffix("/email") { return (200, Data("sector-engine-runtime@sector-9393c.iam.gserviceaccount.com\n".utf8)) }
            return (200, Data(#"{"access_token":"oauth","expires_in":3599}"#.utf8))
        }
        let post: CustomerReaderSignIn.Post = { url, headers, body in
            calls.add("POST \(url.host ?? "")\(url.path)", body)
            if url.host == "iamcredentials.googleapis.com" {
                XCTAssertEqual(headers["Authorization"], "Bearer oauth")
                return (broken?.on == true ? 503 : signStatus, Data(#"{"keyId":"k","signedJwt":"custom.token.sig"}"#.utf8))
            }
            XCTAssertNil(headers["Authorization"], "the exchange sends no Google credential")
            let ex = try! JSONSerialization.data(withJSONObject: ["idToken": idToken, "expiresIn": "3600", "refreshToken": "r"])
            return (exchangeStatus, ex)
        }
        return (get, post)
    }

    /// Turns signJwt into a 503 while `on`.
    final class Broken: @unchecked Sendable {
        private let lock = NSLock()
        private var v = false
        var on: Bool {
            get { lock.lock(); defer { lock.unlock() }; return v }
            set { lock.lock(); v = newValue; lock.unlock() }
        }
    }

    // MARK: - Setting off does nothing

    func testSettingOffMeansNoReaderAndNoSignIn() {
        XCTAssertNil(BrainOutputReaderConfig.reader(from: [:]))
        XCTAssertNil(BrainOutputReaderConfig.reader(from: [BrainOutputReaderConfig.webAPIKeyEnvKey: "key"]),
                     "the API key alone switches nothing on")
        XCTAssertNil(BrainOutputReaderConfig.reader(from: [BrainOutputReaderConfig.envKey: "claim"]))
        XCTAssertNil(BrainOutputReaderConfig.reader(from: [BrainOutputReaderConfig.envKey: "rtdb-claim"]),
                     "claim mode without the API key has no reader")
        XCTAssertNil(BrainOutputReaderConfig.reader(from: [BrainOutputReaderConfig.envKey: "rtdb-claim",
                                                           BrainOutputReaderConfig.webAPIKeyEnvKey: "  "]))
        XCTAssertNil(ConditionsTileProviders.live.reader, "the test process sets no reader")
    }

    func testClaimModeBuildsAnIDTokenReader() {
        let r = BrainOutputReaderConfig.reader(from: [BrainOutputReaderConfig.envKey: "rtdb-claim",
                                                      BrainOutputReaderConfig.webAPIKeyEnvKey: "key"], timeoutSeconds: 5)
        let reader = r as? RTDBCustomerCopyReader
        XCTAssertEqual(reader?.auth, .firebaseIDToken)
        XCTAssertEqual(reader?.timeoutSeconds, 5)
        XCTAssertEqual((BrainOutputReaderConfig.reader(from: [BrainOutputReaderConfig.envKey: "rtdb"]) as? RTDBCustomerCopyReader)?.auth,
                       .oauthBearer, "the old value keeps its old behaviour")
        XCTAssertTrue(CustomerReaderSignIn.shared(apiKey: "key") === CustomerReaderSignIn.shared(apiKey: "key"),
                      "one sign-in (one cached token) per process")
    }

    // MARK: - Wrong path refused

    func testWrongPathsAreRefusedBeforeAnySignInOrRead() async {
        let calls = Calls()
        let reader = RTDBCustomerCopyReader(auth: .firebaseIDToken, fetch: { url, _ in
            calls.add("READ \(url.path)"); return (200, Data("{}".utf8))
        }, token: { calls.add("SIGN-IN"); return Self.goodIDToken })
        for bad in ["brains/lake-brain/status", "lakes/x/states", "access/opsUsers", "customer/", "customer/../brains",
                    "customer/a.json?x=1", "customer//x", "customer/a?auth=other", "users/abc", ""] {
            do { _ = try await reader.get(bad); XCTFail("must refuse \(bad)") } catch {}
        }
        XCTAssertEqual(calls.all, [], "a refused path makes no sign-in and no request")
        let otherDB = RTDBCustomerCopyReader(databaseURL: "https://sector-9393c-default-rtdb.firebaseio.com", auth: .firebaseIDToken,
                                             fetch: { _, _ in XCTFail("no read of another database"); return nil },
                                             token: { XCTFail("no sign-in for another database"); return "t" })
        do { _ = try await otherDB.get("customer/lakes/x/level"); XCTFail("only the sector-brain database") } catch {}
    }

    func testCustomerPathIsReadWithTheIDTokenAsAuthNeverAsAHeader() async throws {
        let calls = Calls()
        let reader = RTDBCustomerCopyReader(auth: .firebaseIDToken, fetch: { url, headers in
            calls.add(url.absoluteString)
            XCTAssertNil(headers["Authorization"], "a Firebase ID token is not an OAuth bearer")
            return (200, Data(#"{"schema":"x"}"#.utf8))
        }, token: { "id.tok-en_1" })
        let data = try await reader.get("customer/lakes/guntersville_al/level")
        XCTAssertEqual(data.map { String(decoding: $0, as: UTF8.self) }, #"{"schema":"x"}"#)
        XCTAssertEqual(calls.all, ["https://sector-brain.firebaseio.com/customer/lakes/guntersville_al/level.json?auth=id.tok-en_1"])
        // The call log prints host and path only, never the query that carries the token.
        let line = HTTP.logLine(url: URL(string: calls.all[0])!, outcome: "200", bytes: 1, started: Self.now, now: Self.now)
        XCTAssertFalse(line.contains("id.tok-en_1"))
    }

    func testRulesRefusalIsAnErrorSoTheTileStaysUnknown() async {
        let reader = RTDBCustomerCopyReader(auth: .firebaseIDToken, fetch: { _, _ in (401, Data(#"{"error":"Permission denied"}"#.utf8)) },
                                            token: { "t" })
        do { _ = try await reader.get("customer/lakes/x/level"); XCTFail("a rules refusal must throw") } catch let e as BrainStoreError {
            XCTAssertEqual(e.status, 401)
        } catch { XCTFail("\(error)") }
    }

    // MARK: - Claim missing refused

    func testATokenWithoutTheClaimIsRefusedAndNothingIsRead() async {
        for bad in [Self.jwt(["user_id": CustomerReaderIdentity.uid]),                                         // no claim
                    Self.jwt(["user_id": CustomerReaderIdentity.uid, CustomerReaderIdentity.claim: false]),   // claim false
                    Self.jwt(["user_id": CustomerReaderIdentity.uid, CustomerReaderIdentity.claim: "true"]),  // not a boolean
                    Self.jwt(["user_id": "someone-else", CustomerReaderIdentity.claim: true]),                // wrong identity
                    Self.jwt(["user_id": CustomerReaderIdentity.uid, "sectorOpsReader": true]),                // another claim
                    "not-a-jwt", "a.b", "a.!!!.c"] {
            XCTAssertFalse(CustomerReaderSignIn.carriesClaim(bad), bad)
            let calls = Calls()
            let (get, post) = Self.fakes(calls, idToken: bad)
            let signIn = CustomerReaderSignIn(apiKey: "key", get: get, post: post, now: { Self.now })
            let token = await signIn.token()
            XCTAssertNil(token, "a token without the claim is never handed out")
            let reader = RTDBCustomerCopyReader(auth: .firebaseIDToken, fetch: { _, _ in XCTFail("no read without the claim"); return nil },
                                                token: { await signIn.token() })
            do { _ = try await reader.get("customer/lakes/x/level"); XCTFail("must throw") } catch {}
        }
        XCTAssertTrue(CustomerReaderSignIn.carriesClaim(Self.goodIDToken))
    }

    func testTheCustomTokenAsksForExactlyOneUidAndOneClaim() throws {
        let s = try XCTUnwrap(CustomerReaderSignIn.customTokenPayload(email: "sa@p.iam.gserviceaccount.com", now: Self.now))
        let p = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(s.utf8)) as? [String: Any])
        XCTAssertEqual(p["uid"] as? String, "sector-engine-customer-reader")
        let claims = try XCTUnwrap(p["claims"] as? [String: Any])
        XCTAssertEqual(Array(claims.keys), ["sectorCustomerReader"])
        XCTAssertEqual(claims["sectorCustomerReader"] as? Bool, true)
        XCTAssertEqual(p["iss"] as? String, "sa@p.iam.gserviceaccount.com")
        XCTAssertEqual(p["sub"] as? String, "sa@p.iam.gserviceaccount.com")
        XCTAssertEqual(p["aud"] as? String, CustomerReaderIdentity.customTokenAudience)
        XCTAssertEqual((p["exp"] as? Int).map { $0 - (p["iat"] as? Int ?? 0) }, 3600)
    }

    // MARK: - Sign-in flow

    func testSignInSignsAsItselfThenExchangesAndCaches() async throws {
        let calls = Calls()
        let (get, post) = Self.fakes(calls)
        let clock = Clock(Self.now)
        let signIn = CustomerReaderSignIn(apiKey: "web-key", get: get, post: post, now: { clock.now })
        let t1 = await signIn.token()
        XCTAssertEqual(t1, Self.goodIDToken)
        XCTAssertEqual(calls.all, [
            "GET metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/email",
            "GET metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
            "POST iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/sector-engine-runtime@sector-9393c.iam.gserviceaccount.com:signJwt",
            "POST identitytoolkit.googleapis.com/v1/accounts:signInWithCustomToken",
        ], "it signs only as its own account")
        let sign = try XCTUnwrap(JSONSerialization.jsonObject(with: calls.bodies[0]) as? [String: String])
        XCTAssertTrue(sign["payload"]?.contains(#""uid":"sector-engine-customer-reader""#) == true)
        let exchange = try XCTUnwrap(JSONSerialization.jsonObject(with: calls.bodies[1]) as? [String: Any])
        XCTAssertEqual(exchange["token"] as? String, "custom.token.sig")

        clock.now = Self.now.addingTimeInterval(3000)
        let t2 = await signIn.token()
        XCTAssertEqual(t2, t1)
        XCTAssertEqual(calls.all.count, 4, "cached until 5 min before expiry")
        clock.now = Self.now.addingTimeInterval(3301)
        _ = await signIn.token()
        XCTAssertEqual(calls.all.count, 8, "refreshed inside the last 5 min")
    }

    func testAFailedSignInBacksOffAndReadsStayUnknown() async {
        let calls = Calls()
        let (get, post) = Self.fakes(calls, signStatus: 403)   // e.g. the self-only token-creator grant not made yet
        let clock = Clock(Self.now)
        let signIn = CustomerReaderSignIn(apiKey: "key", get: get, post: post, now: { clock.now })
        let first = await signIn.token()
        XCTAssertNil(first)
        XCTAssertEqual(calls.all.count, 3, "stops at signJwt; no exchange")
        clock.now = Self.now.addingTimeInterval(10)
        let second = await signIn.token()
        XCTAssertNil(second)
        XCTAssertEqual(calls.all.count, 3, "no new sign-in inside the 30 s back-off")
        clock.now = Self.now.addingTimeInterval(31)
        _ = await signIn.token()
        XCTAssertEqual(calls.all.count, 6, "tries again after it")
    }

    func testAFailedRefreshKeepsTheTokenUntilItExpires() async {
        let calls = Calls()
        let broken = Broken()
        let (get, post) = Self.fakes(calls, broken: broken)
        let clock = Clock(Self.now)
        let signIn = CustomerReaderSignIn(apiKey: "key", get: get, post: post, now: { clock.now })
        let first = await signIn.token()
        XCTAssertEqual(first, Self.goodIDToken)
        broken.on = true
        clock.now = Self.now.addingTimeInterval(3301)       // inside the refresh margin, still valid
        let kept = await signIn.token()
        XCTAssertEqual(kept, Self.goodIDToken, "a failed refresh keeps the still-valid token")
        XCTAssertEqual(calls.all.count, 7, "the refresh was tried and stopped at signJwt")
        clock.now = Self.now.addingTimeInterval(3310)       // inside the back-off
        let backedOff = await signIn.token()
        XCTAssertEqual(backedOff, Self.goodIDToken)
        XCTAssertEqual(calls.all.count, 7, "no new sign-in inside the back-off")
        clock.now = Self.now.addingTimeInterval(3601)       // expired, refresh still failing
        let expired = await signIn.token()
        XCTAssertNil(expired, "an expired token is never used")
        broken.on = false
        clock.now = Self.now.addingTimeInterval(3640)       // after the back-off, sign-in works again
        let renewed = await signIn.token()
        XCTAssertEqual(renewed, Self.goodIDToken)
    }

    func testAFailedTokenExchangeGivesNoToken() async {
        let calls = Calls()
        let (get, post) = Self.fakes(calls, exchangeStatus: 400)
        let signIn = CustomerReaderSignIn(apiKey: "key", get: get, post: post, now: { Self.now })
        let token = await signIn.token()
        XCTAssertNil(token)
        XCTAssertEqual(calls.all.count, 4, "it reached the exchange, which failed")
    }

    func testConcurrentCallersShareOneSignIn() async {
        let calls = Calls()
        let (get, post) = Self.fakes(calls)
        let signIn = CustomerReaderSignIn(apiKey: "key", get: get, post: post, now: { Self.now })
        let tokens = await withTaskGroup(of: String?.self) { g -> [String?] in
            for _ in 0..<20 { g.addTask { await signIn.token() } }
            var out: [String?] = []
            for await t in g { out.append(t) }
            return out
        }
        XCTAssertEqual(Set(tokens.compactMap { $0 }), [Self.goodIDToken])
        XCTAssertEqual(calls.all.filter { $0.contains("signJwt") }.count, 1)
    }

    final class Clock: @unchecked Sendable {
        private let lock = NSLock()
        private var t: Date
        init(_ t: Date) { self.t = t }
        var now: Date {
            get { lock.lock(); defer { lock.unlock() }; return t }
            set { lock.lock(); t = newValue; lock.unlock() }
        }
    }
}
