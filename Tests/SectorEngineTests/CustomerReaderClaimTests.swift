//
//  CustomerReaderClaimTests.swift
//  SectorEngineTests
//
//  Option C reader (Sector_Ops #51, owner approvals 7750480813 and 7762183471): the reader identity's refresh token gives an ID
//  token with the custom claim; read only `customer/`; off unless switched on. No network: every call goes to an injected fake.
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

    static let refreshToken = "refresh-secret_1"

    /// A fake Secure Token endpoint. `idToken` is what a refresh returns; while `broken.on` it answers 503.
    static func fake(_ calls: Calls, idToken: String = goodIDToken, status: Int = 200, broken: Broken? = nil,
                     gate: Gate? = nil) -> CustomerReaderSignIn.Post {
        return { url, headers, body in
            calls.add("POST \(url.absoluteString)", body)
            XCTAssertEqual(headers, ["Content-Type": "application/x-www-form-urlencoded"], "no Google credential is sent")
            await gate?.wait()
            let answer = try! JSONSerialization.data(withJSONObject: [
                "id_token": idToken, "expires_in": "3600", "refresh_token": refreshToken, "user_id": CustomerReaderIdentity.uid,
            ])
            return (broken?.on == true ? 503 : status, answer)
        }
    }

    static func signIn(_ post: @escaping CustomerReaderSignIn.Post, clock: Clock = Clock(now)) -> CustomerReaderSignIn {
        CustomerReaderSignIn(apiKey: "web-key", refreshToken: refreshToken, post: post, now: { clock.now })
    }

    /// Makes the endpoint answer 503 while `on`.
    final class Broken: @unchecked Sendable {
        private let lock = NSLock()
        private var v = false
        var on: Bool {
            get { lock.lock(); defer { lock.unlock() }; return v }
            set { lock.lock(); v = newValue; lock.unlock() }
        }
    }

    /// Holds callers while closed.
    actor Gate {
        private var closed = false
        private var waiting: [CheckedContinuation<Void, Never>] = []
        func close() { closed = true }
        func open() { closed = false; waiting.forEach { $0.resume() }; waiting = [] }
        func wait() async { if closed { await withCheckedContinuation { waiting.append($0) } } }
    }

    // MARK: - Setting off does nothing

    func testSettingOffMeansNoReaderAndNoSignIn() {
        XCTAssertNil(BrainOutputReaderConfig.reader(from: [:]))
        let mode = BrainOutputReaderConfig.envKey, key = BrainOutputReaderConfig.webAPIKeyEnvKey
        let refresh = BrainOutputReaderConfig.refreshTokenEnvKey
        XCTAssertNil(BrainOutputReaderConfig.reader(from: [key: "key", refresh: "r"]), "the credentials alone switch nothing on")
        XCTAssertNil(BrainOutputReaderConfig.reader(from: [mode: "claim", key: "key", refresh: "r"]))
        XCTAssertNil(BrainOutputReaderConfig.reader(from: [mode: "rtdb-claim"]))
        XCTAssertNil(BrainOutputReaderConfig.reader(from: [mode: "rtdb-claim", key: "key"]), "no refresh token, no reader")
        XCTAssertNil(BrainOutputReaderConfig.reader(from: [mode: "rtdb-claim", refresh: "r"]), "no API key, no reader")
        XCTAssertNil(BrainOutputReaderConfig.reader(from: [mode: "rtdb-claim", key: "  ", refresh: "r"]))
        XCTAssertNil(BrainOutputReaderConfig.reader(from: [mode: "rtdb-claim", key: "key", refresh: " \n"]))
        XCTAssertNil(ConditionsTileProviders.live.reader, "the test process sets no reader")
    }

    func testClaimModeBuildsAnIDTokenReader() {
        let r = BrainOutputReaderConfig.reader(from: [BrainOutputReaderConfig.envKey: "rtdb-claim",
                                                      BrainOutputReaderConfig.webAPIKeyEnvKey: "key",
                                                      BrainOutputReaderConfig.refreshTokenEnvKey: "r"], timeoutSeconds: 5)
        let reader = r as? RTDBCustomerCopyReader
        XCTAssertEqual(reader?.auth, .firebaseIDToken)
        XCTAssertEqual(reader?.timeoutSeconds, 5)
        XCTAssertEqual((BrainOutputReaderConfig.reader(from: [BrainOutputReaderConfig.envKey: "rtdb"]) as? RTDBCustomerCopyReader)?.auth,
                       .oauthBearer, "the old value keeps its old behaviour")
        XCTAssertTrue(CustomerReaderSignIn.shared(apiKey: "key", refreshToken: "r") === CustomerReaderSignIn.shared(apiKey: "key", refreshToken: "r"),
                      "one sign-in (one cached token) per process")
        XCTAssertFalse(CustomerReaderSignIn.shared(apiKey: "key", refreshToken: "r") === CustomerReaderSignIn.shared(apiKey: "key", refreshToken: "r2"),
                       "another credential never shares a cached token")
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
            let signIn = Self.signIn(Self.fake(calls, idToken: bad))
            let token = await signIn.token()
            XCTAssertNil(token, "a token without the claim is never handed out")
            let reader = RTDBCustomerCopyReader(auth: .firebaseIDToken, fetch: { _, _ in XCTFail("no read without the claim"); return nil },
                                                token: { await signIn.token() })
            do { _ = try await reader.get("customer/lakes/x/level"); XCTFail("must throw") } catch {}
        }
        XCTAssertTrue(CustomerReaderSignIn.carriesClaim(Self.goodIDToken))
    }

    // MARK: - Sign-in flow

    func testSignInIsOneRefreshCallAndIsCached() async throws {
        let calls = Calls()
        let clock = Clock(Self.now)
        let signIn = Self.signIn(Self.fake(calls), clock: clock)
        let t1 = await signIn.token()
        XCTAssertEqual(t1, Self.goodIDToken)
        XCTAssertEqual(calls.all, ["POST https://securetoken.googleapis.com/v1/token?key=web-key"],
                       "one call: no metadata identity, no signing, no custom token")
        XCTAssertEqual(calls.bodies.map { String(decoding: $0, as: UTF8.self) },
                       ["grant_type=refresh_token&refresh_token=refresh-secret_1"])
        // The call log prints host and path only: never the body (the refresh token) or the query.
        let line = HTTP.logLine(url: URL(string: "https://securetoken.googleapis.com/v1/token?key=web-key")!, outcome: "200",
                                bytes: 1, started: Self.now, now: Self.now)
        XCTAssertFalse(line.contains("web-key"))

        clock.now = Self.now.addingTimeInterval(3299)
        let t2 = await signIn.token()
        XCTAssertEqual(t2, t1)
        XCTAssertEqual(calls.all.count, 1, "cached until 5 min before expiry")
    }

    func testTheRefreshTokenIsFormEscaped() {
        XCTAssertEqual(CustomerReaderSignIn.form(refreshToken: "a+b/c=d&e f").map { String(decoding: $0, as: UTF8.self) },
                       "grant_type=refresh_token&refresh_token=a%2Bb%2Fc%3Dd%26e%20f")
    }

    func testARefreshRunsInTheBackgroundWhileTheTokenIsStillValid() async {
        let calls = Calls(), gate = Gate()
        let clock = Clock(Self.now)
        let signIn = Self.signIn(Self.fake(calls, gate: gate), clock: clock)
        _ = await signIn.token()
        await gate.close()                                  // the next refresh hangs
        clock.now = Self.now.addingTimeInterval(3301)       // inside the refresh margin, still valid
        let a = await signIn.token()                        // returns although the refresh has not answered
        let b = await signIn.token()
        XCTAssertEqual(a, Self.goodIDToken)
        XCTAssertEqual(b, Self.goodIDToken)
        await gate.open()
        await signIn.settle()
        XCTAssertEqual(calls.all.count, 2, "both callers shared one refresh")
        clock.now = Self.now.addingTimeInterval(3700)       // past the first token's expiry
        let renewed = await signIn.token()
        XCTAssertEqual(renewed, Self.goodIDToken)
        XCTAssertEqual(calls.all.count, 2, "the renewed token is used")
    }

    func testAFailedSignInBacksOffAndReadsStayUnknown() async {
        let calls = Calls()
        let clock = Clock(Self.now)
        let signIn = Self.signIn(Self.fake(calls, status: 400), clock: clock)   // e.g. TOKEN_EXPIRED: revoked, or the user disabled
        let first = await signIn.token()
        XCTAssertNil(first)
        XCTAssertEqual(calls.all.count, 1)
        clock.now = Self.now.addingTimeInterval(10)
        let second = await signIn.token()
        XCTAssertNil(second)
        XCTAssertEqual(calls.all.count, 1, "no new sign-in inside the 30 s back-off")
        clock.now = Self.now.addingTimeInterval(31)
        _ = await signIn.token()
        XCTAssertEqual(calls.all.count, 2, "tries again after it")
    }

    func testAFailedRefreshKeepsTheTokenUntilItExpires() async {
        let calls = Calls()
        let broken = Broken()
        let clock = Clock(Self.now)
        let signIn = Self.signIn(Self.fake(calls, broken: broken), clock: clock)
        let first = await signIn.token()
        XCTAssertEqual(first, Self.goodIDToken)
        broken.on = true
        clock.now = Self.now.addingTimeInterval(3301)       // inside the refresh margin, still valid
        let kept = await signIn.token()
        XCTAssertEqual(kept, Self.goodIDToken, "a failed refresh keeps the still-valid token")
        await signIn.settle()
        XCTAssertEqual(calls.all.count, 2, "the refresh was tried")
        clock.now = Self.now.addingTimeInterval(3310)       // inside the back-off
        let backedOff = await signIn.token()
        XCTAssertEqual(backedOff, Self.goodIDToken)
        await signIn.settle()
        XCTAssertEqual(calls.all.count, 2, "no new refresh inside the back-off")
        clock.now = Self.now.addingTimeInterval(3601)       // expired, refresh still failing
        let expired = await signIn.token()
        XCTAssertNil(expired, "an expired token is never used")
        broken.on = false
        clock.now = Self.now.addingTimeInterval(3640)       // after the back-off, the refresh works again
        let renewed = await signIn.token()
        XCTAssertEqual(renewed, Self.goodIDToken)
    }

    func testConcurrentCallersShareOneSignIn() async {
        let calls = Calls(), gate = Gate()
        await gate.close()                                  // the sign-in hangs until all 20 callers wait for it
        let signIn = Self.signIn(Self.fake(calls, gate: gate))
        let tokens = await withTaskGroup(of: String?.self) { g -> [String?] in
            for _ in 0..<20 { g.addTask { await signIn.token() } }
            await Self.waitForCallers(20, of: signIn)
            await gate.open()
            var out: [String?] = []
            for await t in g { out.append(t) }
            return out
        }
        XCTAssertEqual(tokens.compactMap { $0 }.count, 20)
        XCTAssertEqual(calls.all.count, 1)
    }

    /// Waits (at most 10 s) until `n` callers are waiting for a refresh.
    static func waitForCallers(_ n: Int, of signIn: CustomerReaderSignIn) async {
        for _ in 0..<10_000 {
            if await signIn.waiting == n { return }
            try? await Task.sleep(nanoseconds: 1_000_000)
        }
        XCTFail("\(n) callers never waited at once")
    }

    func testACancelledCallerDoesNotCancelTheSignInOthersShare() async {
        let calls = Calls(), gate = Gate()
        await gate.close()
        let fake = Self.fake(calls, gate: gate)
        // Like URLSession: a call inside a cancelled task fails.
        let signIn = Self.signIn({ url, headers, body in
            let answer = await fake(url, headers, body)
            return Task.isCancelled ? nil : answer
        })
        let cancelled = Task { await signIn.token() }       // starts the sign-in
        await Self.waitForCallers(1, of: signIn)
        let other = Task { await signIn.token() }           // shares it
        await Self.waitForCallers(2, of: signIn)
        cancelled.cancel()
        await gate.open()
        let shared = await other.value
        XCTAssertEqual(shared, Self.goodIDToken)
        _ = await cancelled.value
        let next = await signIn.token()
        XCTAssertEqual(next, Self.goodIDToken)
        XCTAssertEqual(calls.all.count, 1, "the sign-in survived its first caller's cancellation, and is cached")
    }

    func testABackgroundRefreshThatFailsAfterExpiryStartsNoBackOff() async {
        let calls = Calls(), gate = Gate()
        let broken = Broken()
        let clock = Clock(Self.now)
        let signIn = Self.signIn(Self.fake(calls, broken: broken, gate: gate), clock: clock)
        _ = await signIn.token()
        await gate.close()                                  // the refresh is frozen between requests
        broken.on = true
        clock.now = Self.now.addingTimeInterval(3301)
        let held = await signIn.token()
        XCTAssertEqual(held, Self.goodIDToken)
        clock.now = Self.now.addingTimeInterval(3601)       // it wakes after the token expired, and fails
        await gate.open()
        await signIn.settle()
        XCTAssertEqual(calls.all.count, 2)
        let failed = await signIn.token()                   // a waiting sign-in is tried at once; it fails and backs off
        XCTAssertNil(failed)
        XCTAssertEqual(calls.all.count, 3, "the late background failure started no back-off")
        broken.on = false
        clock.now = Self.now.addingTimeInterval(3610)
        let backedOff = await signIn.token()
        XCTAssertNil(backedOff)
        XCTAssertEqual(calls.all.count, 3, "a failure a caller waited for still backs off for 30 s")
        clock.now = Self.now.addingTimeInterval(3632)
        let renewed = await signIn.token()
        XCTAssertEqual(renewed, Self.goodIDToken)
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
