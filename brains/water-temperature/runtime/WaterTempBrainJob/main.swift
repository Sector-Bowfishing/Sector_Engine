//
//  WaterTempBrainJob — one fleet run of the Water Temperature Brain
//
//  usage: WaterTempBrainJob [--dry-run DIR] [--rtdb URL] [--lake ID] [--limit N] [--concurrency N]
//    --dry-run DIR  write every Brain RTDB path as a JSON file under DIR (no database)
//    --rtdb URL     write the Brain RTDB (default $SECTOR_BRAIN_RTDB_URL)
//    --read-rtdb URL  with --dry-run: read the live Brain RTDB (GET only) for the previous state; writes still go to DIR
//    --lake ID      one canonical lake id, e.g. "Guntersville|AL" (repeatable); per-lake nodes only
//    --limit N      the first N directory lakes; per-lake nodes only
//    --artifact-mode  with --dry-run (CENTRAL artifact entry, Sector_Ops #52 G3-2): emit no health/* path; health is Orchestrator-derived
//    --force        recompute every lake in scope (default: only the lakes WaterTempRefreshPlanner finds due: 6 h old, or the
//                   Weather Brain's change signal for the lake changed while CHANGE or WATCH)
//
//  Runs the production water-temperature path (sensor → nearby USGS gauge →
//  surface-energy-balance-v2 → WaterTemperatureResolver) for each lake and
//  publishes it. Exits non-zero if the run failed or any write failed.
//

import Foundation
import SectorEngine
import WaterTemperatureBrain

let argv = CommandLine.arguments
func flag(_ name: String) -> String? { argv.firstIndex(of: name).flatMap { $0 + 1 < argv.count ? argv[$0 + 1] : nil } }
func flags(_ name: String) -> [String] { argv.indices.filter { argv[$0] == name && $0 + 1 < argv.count }.map { argv[$0 + 1] } }
let env = ProcessInfo.processInfo.environment

var options = WaterTemperatureBrainRunOptions()
let lakeArgs = flags("--lake")
if !lakeArgs.isEmpty { options.lakeIds = lakeArgs }
options.limit = flag("--limit").flatMap(Int.init)
options.concurrency = flag("--concurrency").flatMap(Int.init) ?? 6
options.processingVersion = env["SECTOR_ENGINE_REVISION"] ?? env["K_REVISION"] ?? env["SECTOR_ENGINE_COMMIT"]

options.artifactMode = argv.contains("--artifact-mode")
options.force = argv.contains("--force")

if (argv.contains("--read-rtdb") || argv.contains("--dry-run") || options.artifactMode) && flag("--dry-run") == nil {
    // a read-only or dry-run flag must never fall through to the live writer ($SECTOR_BRAIN_RTDB_URL is set in the image)
    FileHandle.standardError.write(Data("WaterTempBrainJob: --read-rtdb and --artifact-mode need --dry-run DIR, and --dry-run needs a DIR; nothing was run\n".utf8))
    exit(2)
}

let store: BrainStore
var rest: RTDBRestStore? = nil
if let dir = flag("--dry-run") {
    if let live = flag("--read-rtdb") {           // GET only: the previous state, so a dry run seals the same artifact a live run would (Sector_Ops #50 WT-P2)
        rest = try RTDBRestStore(databaseURL: live, brainId: WaterTemperatureBrain.brainId)
        store = ReadThroughDryRunStore(reader: rest!, writer: LocalDirectoryStore(directory: dir, brainId: WaterTemperatureBrain.brainId))
        print("▶ dry run → \(dir) (reads \(live), GET only)")
    } else {
        store = LocalDirectoryStore(directory: dir, brainId: WaterTemperatureBrain.brainId)
        print("▶ dry run → \(dir)")
    }
} else if let url = flag("--rtdb") ?? env["SECTOR_BRAIN_RTDB_URL"] {
    rest = try RTDBRestStore(databaseURL: url, brainId: WaterTemperatureBrain.brainId)
    store = rest!
    print("▶ Brain RTDB → \(url)")
} else {
    FileHandle.standardError.write(Data("WaterTempBrainJob: give --dry-run DIR or --rtdb URL (or SECTOR_BRAIN_RTDB_URL)\n".utf8))
    exit(2)
}

let r = await WaterTemperatureBrainRunner.run(store: store, options: options)
print("✓ \(r.lakes) lakes in \(r.durationMs) ms · health \(r.health) · kinds \(r.kindCounts.sorted { $0.key < $1.key })"
      + " · readiness \(r.readinessCounts.sorted { $0.key < $1.key }) · model failures \(r.modelFailures) · stale \(r.staleLakes)")
print("  refresh: \(r.computedLakes) of \(r.lakes) lakes recomputed")
for p in r.plans { print("  \(p.action.rawValue) \(p.lakeId): \(p.reasons.joined(separator: "; "))" + (p.weatherIgnored.map { " [weather ignored: \($0)]" } ?? "")) }
if let e = r.writeError { print("✗ \(e)") }
await rest?.shutdown()
exit(r.ok ? 0 : 1)
