//
//  Gunzip.swift
//  Sector: Fish Intelligence, server side
//
//  Reads one gzip member (RFC 1952) in plain Swift. The iPhone uses Apple's
//  Compression framework, which Linux does not have. The CRC and length in the
//  trailer are both checked, so a damaged lake file throws instead of loading
//  as an empty or partial lake.
//

import Foundation

enum Gunzip {

    enum Failure: Error, Equatable { case notGzip, truncated, corrupt, badChecksum }

    static func inflate(_ data: Data) throws -> Data {
        let b = [UInt8](data)
        guard b.count > 18, b[0] == 0x1f, b[1] == 0x8b, b[2] == 8 else { throw Failure.notGzip }
        let flags = b[3]
        var at = 10
        if flags & 0x04 != 0 {
            guard at + 2 <= b.count else { throw Failure.truncated }
            at += 2 + Int(b[at]) + Int(b[at + 1]) << 8
        }
        for bit in [UInt8(0x08), 0x10] where flags & bit != 0 {
            while at < b.count, b[at] != 0 { at += 1 }
            at += 1
        }
        if flags & 0x02 != 0 { at += 2 }
        guard at < b.count - 8 else { throw Failure.truncated }

        func le32(_ i: Int) -> UInt32 {
            UInt32(b[i]) | UInt32(b[i + 1]) << 8 | UInt32(b[i + 2]) << 16 | UInt32(b[i + 3]) << 24
        }
        var reader = Bits(bytes: b, at: at, end: b.count - 8)
        // DEFLATE cannot expand past about 1032:1, so a larger claim is damage.
        let claimed = Int(le32(b.count - 4))
        guard claimed <= (b.count - at) * 1032 else { throw Failure.corrupt }
        var out: [UInt8] = []
        out.reserveCapacity(claimed)
        try inflateBlocks(&reader, into: &out, limit: claimed)
        guard out.count == claimed else { throw Failure.corrupt }
        guard crc32(out) == le32(b.count - 8) else { throw Failure.badChecksum }
        return Data(out)
    }

    // MARK: DEFLATE (RFC 1951)

    private struct Bits {
        let bytes: [UInt8]
        var at: Int
        let end: Int
        var hold: UInt32 = 0
        var held = 0

        mutating func take(_ n: Int) throws -> Int {
            while held < n {
                guard at < end else { throw Failure.truncated }
                hold |= UInt32(bytes[at]) << UInt32(held)
                at += 1; held += 8
            }
            let v = Int(hold & ((1 << UInt32(n)) - 1))
            hold >>= UInt32(n); held -= n
            return v
        }

        mutating func alignToByte() { hold = 0; held = 0 }
    }

    /// Canonical Huffman codes as counts per length plus symbols in code order.
    private struct Huffman {
        var counts = [Int](repeating: 0, count: 16)
        var symbols: [Int]

        init(_ lengths: [Int]) {
            for l in lengths { counts[l] += 1 }
            counts[0] = 0
            var next = [Int](repeating: 0, count: 16)
            for i in 1..<15 { next[i + 1] = next[i] + counts[i] }
            symbols = [Int](repeating: 0, count: lengths.count)
            for (s, l) in lengths.enumerated() where l != 0 { symbols[next[l]] = s; next[l] += 1 }
        }

        func next(_ r: inout Bits) throws -> Int {
            var code = 0, first = 0, index = 0
            for len in 1...15 {
                code |= try r.take(1)
                let n = counts[len]
                if code - n < first { return symbols[index + code - first] }
                index += n; first = (first + n) << 1; code <<= 1
            }
            throw Failure.corrupt
        }
    }

    private static let lengthBase = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31,
                                     35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258]
    private static let lengthExtra = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2,
                                      3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0]
    private static let distBase = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385,
                                   513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577]
    private static let distExtra = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7,
                                    8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13]
    private static let codeOrder = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15]

    private static func inflateBlocks(_ r: inout Bits, into out: inout [UInt8], limit: Int) throws {
        var last = false
        while !last {
            last = try r.take(1) == 1
            switch try r.take(2) {
            case 0:
                r.alignToByte()
                let n = try r.take(16), check = try r.take(16)
                guard n == ~check & 0xffff, out.count + n <= limit else { throw Failure.corrupt }
                guard r.at + n <= r.end else { throw Failure.truncated }
                out.append(contentsOf: r.bytes[r.at ..< r.at + n])
                r.at += n
            case 1:
                let lit = [Int](repeating: 8, count: 144) + [Int](repeating: 9, count: 112)
                    + [Int](repeating: 7, count: 24) + [Int](repeating: 8, count: 8)
                try codes(&r, Huffman(lit), Huffman([Int](repeating: 5, count: 30)), into: &out, limit: limit)
            case 2:
                let nLit = try r.take(5) + 257, nDist = try r.take(5) + 1, nCode = try r.take(4) + 4
                guard nLit <= 286, nDist <= 30 else { throw Failure.corrupt }
                var cl = [Int](repeating: 0, count: 19)
                for i in 0..<nCode { cl[codeOrder[i]] = try r.take(3) }
                let clCode = Huffman(cl)
                var lengths: [Int] = []
                while lengths.count < nLit + nDist {
                    let s = try clCode.next(&r)
                    switch s {
                    case 0...15: lengths.append(s)
                    case 16:
                        guard let p = lengths.last else { throw Failure.corrupt }
                        lengths += [Int](repeating: p, count: 3 + (try r.take(2)))
                    case 17: lengths += [Int](repeating: 0, count: 3 + (try r.take(3)))
                    default: lengths += [Int](repeating: 0, count: 11 + (try r.take(7)))
                    }
                }
                guard lengths.count == nLit + nDist else { throw Failure.corrupt }
                try codes(&r, Huffman(Array(lengths[..<nLit])), Huffman(Array(lengths[nLit...])),
                          into: &out, limit: limit)
            default: throw Failure.corrupt
            }
        }
    }

    private static func codes(_ r: inout Bits, _ lit: Huffman, _ dist: Huffman,
                              into out: inout [UInt8], limit: Int) throws {
        while true {
            let s = try lit.next(&r)
            if s == 256 { return }
            if s < 256 {
                guard out.count < limit else { throw Failure.corrupt }
                out.append(UInt8(s)); continue
            }
            guard s - 257 < lengthBase.count else { throw Failure.corrupt }
            let len = lengthBase[s - 257] + (try r.take(lengthExtra[s - 257]))
            let d = try dist.next(&r)
            guard d < distBase.count else { throw Failure.corrupt }
            let back = distBase[d] + (try r.take(distExtra[d]))
            guard back <= out.count, out.count + len <= limit else { throw Failure.corrupt }
            let from = out.count - back
            for i in 0..<len { out.append(out[from + i]) }
        }
    }

    private static let crcTable: [UInt32] = (0..<256).map { i in
        (0..<8).reduce(UInt32(i)) { c, _ in c & 1 == 1 ? 0xEDB8_8320 ^ (c >> 1) : c >> 1 }
    }

    private static func crc32(_ bytes: [UInt8]) -> UInt32 {
        ~bytes.reduce(~UInt32(0)) { crcTable[Int(($0 ^ UInt32($1)) & 0xff)] ^ ($0 >> 8) }
    }
}
