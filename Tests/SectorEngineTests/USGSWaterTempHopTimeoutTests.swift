import XCTest
@testable import SectorEngine

/// Sector_Ops #51 (2026-12-09): only the legacy water-temperature read gets the longer hop cap.
final class USGSWaterTempHopTimeoutTests: XCTestCase {
    func testWaterTemperatureReadGetsTheMeasuredCap() {
        XCTAssertEqual(WaterLevelService.legacyHopTimeout(parameterCodes: "00010"), 7.0)
    }

    func testEveryOtherReadKeepsTheShortCap() {
        for codes in ["00065,62614", "00060", "63680", "00065", "00010,00060"] {
            XCTAssertEqual(WaterLevelService.legacyHopTimeout(parameterCodes: codes), WaterLevelService.usgsHopTimeout, codes)
        }
        XCTAssertEqual(WaterLevelService.usgsHopTimeout, 2.5)
    }

    func testTheCapStaysInsideTheSnapshotWaterTempDeadline() {
        // ConditionsSnapshot bounds the waterTemp input at 9 s; one hop must fit inside it.
        XCTAssertLessThan(WaterLevelService.usgsWaterTempHopTimeout, 9.0)
        XCTAssertGreaterThan(WaterLevelService.usgsWaterTempHopTimeout, 5.44)  // measured p95
    }
}
