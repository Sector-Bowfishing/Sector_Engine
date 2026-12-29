//
//  LakeShoreline.swift
//  Sector: Fish Intelligence, server side
//
//  One lake's banks and creeks, read from the same gzipped files the iPhone
//  bundles (`<Lake>Segments`, `<Lake>Tributaries`). The caller supplies the
//  bytes, so where the files live (image, bucket) is decided elsewhere.
//

import Foundation

struct LakeShoreline {
    let lakeId: String
    let segments: [ShorelineSegment]
    let tributaries: [Tributary]

    enum Failure: Error, Equatable { case lakeMismatch(String, String), noSegments }

    private struct Stamp: Decodable { let lakeId: String }
    private struct SegmentFile: Decodable { let properties: Stamp; let segments: [ShorelineSegment] }
    private struct TributaryFile: Decodable { let properties: Stamp; let tributaries: [Tributary] }

    init(segmentsGzip: Data, tributariesGzip: Data) throws {
        let decoder = JSONDecoder()
        let s = try decoder.decode(SegmentFile.self, from: Gunzip.inflate(segmentsGzip))
        let t = try decoder.decode(TributaryFile.self, from: Gunzip.inflate(tributariesGzip))
        guard s.properties.lakeId == t.properties.lakeId else {
            throw Failure.lakeMismatch(s.properties.lakeId, t.properties.lakeId)
        }
        guard !s.segments.isEmpty else { throw Failure.noSegments }
        lakeId = s.properties.lakeId
        segments = s.segments
        tributaries = t.tributaries
    }
}
