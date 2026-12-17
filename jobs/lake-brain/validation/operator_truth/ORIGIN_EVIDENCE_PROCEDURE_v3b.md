# Lake operator-truth v3b: origin-evidence search procedure

The fixed search required by section 5 of `PREREGISTRATION_v3b.DRAFT.md`. It is committed before census run 2 starts, so nobody has seen run 2's
output. **This file is locked** (`ORIGIN_EVIDENCE_PROCEDURE_v3b.sha256`). It may change only before run 2's output is first opened, or under the one redo
that section 5 allows. It decides who owns a gauge. It never uses a level, and it changes no binding, list, score or published value.

Written 2026-12-17 from committed files, one web search that showed that USACE publishes its water control manuals, and the HADS file's access notes
in Sector_Engine #328. No manual, gauge page or level was opened.

## 1. What is searched

Two work lists, built by script from run 2's rows and the committed bindings, then committed before the first search:

- **List O (who owns it):** every `USACE_UNLABELLED` CWMS or a2w series that would pass rules 1 and 3 to 7 of section 4 if its owner, and the owner of the
  series it is compared with, were known. It covers candidates and value series. A value series is listed when its lake has at least one such candidate.
  Rule 6's unknown-fallback test is treated as passed here, because list R settles it. A series is listed once, whatever the number of lakes.
- **List R (what it relays):** every bound fallback with no known location (`nwps`, `tva`, `hads`) on an evaluable lake.

Each list is in ascending text order of `provider`, `station`, `series`. A cwms and an a2w entry for the same office and series id are one entry.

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
3. Nothing opened for this series names anyone else as owner, operator or maintainer of a pool gauge on this lake. This includes USGS running a gauge
   the Corps pays for.
4. The series' own version label does not name another owner (a power company, a water district, TVA).

Paying for a gauge, publishing its data, using it, or owning the dam is not enough. Anything else is `NOT_FOUND`, with one reason:
`NOTHING_OPENED`, `NO_OWNER_NAMED`, `OTHER_OWNER_NAMED`, `CONFLICT` (condition 3 fails although condition 1 holds), `LABEL_NAMES_OTHER`.

The document's date is recorded with every `FOUND`. An old document still counts; the report gives the number of `FOUND` entries older than 10 years.

## 4. Source and rule for list R

One source: the NWS HADS platform definitions, `https://hads.ncep.noaa.gov/compressed_defs/all_dcp_defs.txt`, fetched once for the whole list. It holds platform
records, not levels. NWPS and `tva.com` are never read. If this file cannot be read, or its fields cannot be told apart from the format HADS publishes, every entry is `NOT_FOUND`.

An entry is `FOUND` only when the file has **exactly one** platform under the fallback's NWS location id and that record gives its coordinates, its
owner and the fallback's physical element (the first two letters of its series, e.g. `HP`). `relays` is then the platform's id, owner, name and
coordinates. Every `tva` entry is `NOT_FOUND`, because no readable source exists.

`FOUND` does not clear a candidate by itself. Rule 4.6 still compares the named platform with the candidate, and bars the candidate as the same gauge
when it is within 300 m, or when the platform's name or record gives the candidate's USGS site or CWMS location.

## 5. Access

GET only, with no login. robots.txt is read per host and followed as the census follows it (RFC 9309; 401, 403, 429, 5xx or no answer means do not read). One request
per second per host, at most 2 retries. Refusals are logged as `ROBOTS`, failures as `UNREACHABLE`, unreadable files as `UNREADABLE`.

## 6. Log, check and redo

- **Log,** one line per address, in order: list, entry, step, query, address, UTC time, sha256 of what was read, document date, outcome, and
  `levelShown` (yes if a level for that lake was on the page; the level itself is never written down).
- **Outputs:** `origin-evidence.v3b.json` (`provider`, `series`, `origin`, `evidence`), `fallback-relays.v3b.json` (`provider`, `series`, `relays`,
  `evidence`) and the log. `evidence` holds the address, the date read, the document date and the quoted line. Every entry of both work lists appears in the log with its final result.
- **Stop:** the pass ends when both lists have been gone through once. It may be paused and resumed at the next entry; nothing already done is repeated.
  Nobody counts the qualifying lakes before it ends.
- **Check and redo:** as in section 5 of the draft. An independent reviewer checks every `FOUND` and repeats 20 `NOT_FOUND` series with this same
  procedure, and one redo is allowed. For this check, the series string is `provider|station|series`.

## 7. Limits

- Search results change from day to day, so a repeat may open other pages. The 20-series repeat is what measures this.
- A manual can be out of date about who runs a gauge.
- HADS shows which platform transmits under an NWS id. It does not prove that every NWPS value for that id came through it.
- Some USACE sites may refuse automated reading. Their gauges then stay `NOT_FOUND`, which can only lower the number of qualifying lakes.
