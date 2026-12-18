# Lake operator-truth v3b: origin-evidence search procedure

The fixed search required by section 5 of `PREREGISTRATION_v3b.DRAFT.md`. It is committed before census run 2 starts, so nobody has seen run 2's
output. **This file is locked** (`ORIGIN_EVIDENCE_PROCEDURE_v3b.sha256`). It may change only before run 2's output is first opened, or under the one redo
that section 5 allows. It decides who owns a gauge. It never uses a level, and it changes no binding, list, score or published value.

Written 2026-12-17 from committed files, one web search that showed that USACE publishes its water control manuals, and the HADS file's access notes
in Sector_Engine #328. No manual, gauge page or level was opened.

## 1. What is searched

Two work lists, built by script from run 2's rows, the committed bindings and the bound gauges' coordinates and datum (the metadata lookup in section 9,
step 3 of the draft), then committed before the first search:

- **List O (who owns it):** every `USACE_UNLABELLED` CWMS or a2w series that would pass rules 1 and 3 to 7 of section 4 if its owner, and the owner of the
  series it is compared with, were known. It covers candidates and value series. A value series is listed when its lake has at least one candidate **of any provider** (USGS included) that would pass on
  the same terms.
  Rule 6's unknown-fallback test is treated as passed here, because list R settles it. A series is listed once, whatever the number of lakes.
- **List R (what it relays):** every bound fallback with no known location (`nwps`, `tva`, `hads`) on an evaluable lake.

Each list is in ascending text order of `provider`, `station`, `series`. A cwms and an a2w entry for the same office and series id are one
entry, written `cwms`, `<office>`, `<series>`.

## 2. Sources for list O

Every step is done for every series, in this order, even after a result is found. Only hosts under `usace.army.mil` count, because the only owner this
list can prove is USACE.

| Step | What | Limit |
|---|---|---|
| O1 | The CWMS Data API record of the series' location (name, descriptions, notes). One metadata request; never a time-series request | 1 record |
| O2 | Web search: `"<lake>" <state> water control manual` | first 3 results |
| O3 | Web search: `"<lake>" <state> Corps of Engineers pool gage owned operated maintained` | first 3 results |

- `<lake>` is the lake's name in `lakes-directory.json` without a bracketed part; `<state>` is the state's full name. For a series on several lakes, use
  the first lake id in ascending order.
- The search is the session's web search tool in its standard mode, restricted to `usace.army.mil`. The result addresses are logged in the order given.
- A result that cannot be opened still uses up its place. A document already opened for another series is reused and counts the same.
- **In a long document** read the chapter on data collection (in a water control manual, "Data Collection and Communication Networks") with the tables
  and plates it cites, and every place where a text search finds `gage`, `gauge`, `data collection platform`, `DCP`, `owned by`, `operated by` or
  `maintained by`. Use OCR if there is no text layer.
- No link inside a page is followed, no other query is tried, and nobody is asked.

## 3. When list O is `FOUND`

All must hold:

1. A quoted line, or a table row with its column headings, says that USACE, the Corps or a named Corps district or project office **owns, operates or
   maintains** the gauge.
2. The quote, or the table or heading it sits under, shows that the gauge measures **this lake's pool** (pool, headwater, forebay, reservoir or lake level, at
   this dam).
3. The document ties that gauge to **this series' own CWMS location**: it gives the same CWMS location id, NWS id, GOES platform id or USGS number as the
   O1 record, or coordinates within 300 m of it. A sentence about "the pool gauge" without such a tie is not enough, even if only one gauge is known.
4. Nothing opened for this series names anyone else as owner, operator or maintainer of a pool gauge on this lake. This includes USGS running a gauge
   the Corps pays for.
5. The series' own version label does not name another owner (a power company, a water district, TVA).

Paying for a gauge, publishing its data, using it, or owning the dam is not enough. Anything else is `NOT_FOUND`, with the first reason
that applies: `LABEL_NAMES_OTHER` (condition 5), `NOTHING_OPENED`, `CONFLICT` (condition 4 fails and 1 holds), `OTHER_OWNER_NAMED` (4 fails, 1 does not hold),
`NO_OWNER_NAMED` (1), `NOT_THIS_POOL` (2), `GAUGE_NOT_IDENTIFIED` (3). A reason never stops the remaining steps.

The document's date is recorded with every `FOUND`. An old document still counts; the report gives the number of `FOUND` entries older than 10 years.

## 4. Source and rule for list R

One source: the NWS HADS platform definitions, `https://hads.ncep.noaa.gov/compressed_defs/all_dcp_defs.txt`, fetched once for the whole list. It holds platform
records, not levels. NWPS and `tva.com` are never read. The census lists HADS as a source it does not query and never counts as truth. That stands: here HADS
only identifies a platform, outside the census, and is never truth.

The parser is written from the format HADS publishes, with each field's position and the owner-code table (that of `LAF-2026-12-16.2` in Sector_Engine #328)
fixed in code, and is reviewed and committed before the file is fetched. If the file cannot be read or does not fit that format, every entry is `NOT_FOUND`.

An entry is `FOUND` only when the fallback's series ends in `RG` (sent by GOES satellite, which is what HADS lists; other codes may come from somewhere
else) and the file has **exactly one** platform under the fallback's NWS location id and that record gives its coordinates, its
owner and the fallback's physical element (the first two letters of its series, e.g. `HP`). `relays` is then the platform's id, owner, name and
coordinates. Every `tva` entry is `NOT_FOUND`, because no readable source exists.

`FOUND` does not clear a candidate by itself. Rule 4.6 of the draft still compares the named platform with the candidate, with a wider distance when both
belong to the same agency or the platform's owner code is not in the table, and bars it at any distance when the record names the candidate.

## 5. Access

GET only, with no login. robots.txt is read per host and followed as the census follows it (RFC 9309; 401, 403, 429, 5xx, a redirect or no answer means do not read). Page redirects are not followed. One request
per second per host, at most 2 retries. Refusals are logged as `ROBOTS`, failures as `UNREACHABLE`, unreadable files as `UNREADABLE`. `usace.army.mil` and
`hads.ncep.noaa.gov` publish US Government work; a page whose own notice forbids automated use is not read and is logged `TERMS`.

## 6. Log, check and redo

- **Log,** one line per address, in order: list, entry, step, query, address, UTC time, sha256 of what was read, document date, outcome, and
  `levelShown` (yes if a level for that lake was on the page; the level itself is never written down).
- **Outputs:** `origin-evidence.v3b.json` (`provider`, `station`, `series`, `origin`, `evidence`), `fallback-relays.v3b.json` (`provider`, `station`, `series`, `relays`,
  `evidence`) and the log. `evidence` holds the address, the date read, the document date and the quoted line. Every entry of both work lists appears in the log with its final result.
- **Stop:** the pass ends when both lists have been gone through once. It may be paused and resumed at the next entry; nothing already done is repeated.
  Nobody counts the qualifying lakes before it ends.
- **Check and redo:** as in section 5 of the draft. An independent reviewer checks every `FOUND` and repeats 20 `NOT_FOUND` series with this same
  procedure, and one redo is allowed. The 20 come from **list O only**, and the series string is `cwms|<office>|<series>`. List R is checked in full by
  re-running the parser on the saved file, matched by its sha256; any difference counts as a failed repeat. The reviewer also reads the raw
  line by eye for every list R `FOUND`, and for the 20 list R `NOT_FOUND` entries that come first by the same hash of `provider|station|series`; a wrong
  result there is a failed repeat too. Where a list has fewer than 20 `NOT_FOUND`, all of them are repeated.

## 7. Limits

- Search results change from day to day, so a repeat may open other pages. The 20-series repeat is what measures this.
- A manual can be out of date about who runs a gauge.
- Condition 4 of section 3 blocks a Corps gauge whenever a document names another agency's pool gauge on the same lake, even a legitimate second gauge.
  That is kept on purpose: it can only lower the number of qualifying lakes.
- HADS shows which platform transmits under an NWS id. It does not prove that every NWPS value for that id came through it. The
  `RG` condition and the wider same-agency distance lower this risk but do not remove it.
- Some USACE sites may refuse automated reading. Manuals
  often name a gauge without an id. Both leave gauges `NOT_FOUND`, which can only lower the number of qualifying lakes.
