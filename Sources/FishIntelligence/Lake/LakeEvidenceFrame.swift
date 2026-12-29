//
//  LakeEvidenceFrame.swift
//  Sector — Fish Intelligence, Phase 12
//
//  The deepest Guntersville assumption in the codebase, made explicit.
//
//  `Transferability` was DEFINED RELATIVE TO GUNTERSVILLE: `.direct` means
//  "same system, or a Tennessee River reservoir", `.low` means "different
//  system type AND different climate". Every one of the evidence entries in
//  `SpeciesKnowledgeBase` was rated in that frame, and `Evidence` used to carry
//  a property literally called `supportsInferenceInRatingFrame`.
//
//  That is fine for one lake and silently wrong for two. A Wisconsin bigmouth
//  buffalo study rated `.low` for Guntersville is rated `.low` for a Wisconsin
//  reservoir too, when it should be `.direct` there — and, far more dangerous
//  in the other direction, a study rated `.direct` because it was done on the
//  Tennessee River would keep that rating on a Texas impoundment where it means
//  nothing.
//
//  SO A RATING CARRIES ITS FRAME, AND DISTANCE ONLY EVER DOWNGRADES.
//
//  `Evidence.transferability` is read as "transferability to the frame it was
//  rated in". Asking about a different lake applies a CEILING set by how far
//  that lake sits from the rating frame. Sector never claims a finding travels
//  better than somebody assessed it, and it does not silently claim it travels
//  as well to somewhere else. Upgrading would require re-rating by a person,
//  which is a research task and not an arithmetic one.
//
//  For Wheeler — the Phase 12 dry-run lake — the frame distance from
//  Guntersville is `sameRiverSystem`, so nothing is downgraded and the existing
//  evidence applies unchanged. That is the correct answer and it is worth
//  noticing that the machinery produces it without anybody special-casing it.
//

import Foundation

/// Where a lake sits, for the purpose of judging whether a finding travels to
/// it. Public geography, not user data.
struct LakeEvidenceFrame: Codable, Equatable {

    let lakeId: String
    /// "Tennessee River", "Coosa River", "Cumberland River". `nil` for a water
    /// with no named mainstem — which is itself a fact worth recording.
    let riverSystem: String?
    let systemType: SystemType
    /// Coarse climate band. Deliberately coarse: a finer one would imply a
    /// precision nobody has assessed.
    let climateRegion: String
    let latitude: Double

    /// How far another frame is from this one.
    func distance(to other: LakeEvidenceFrame) -> FrameDistance {
        if lakeId == other.lakeId { return .sameLake }
        if let a = riverSystem, let b = other.riverSystem, a == b { return .sameRiverSystem }
        if systemType == other.systemType && climateRegion == other.climateRegion {
            return .sameRegionAndType
        }
        if systemType == other.systemType { return .sameType }
        return .different
    }

    /// The frame the shipped evidence corpus was rated in. Named rather than
    /// implied, which is the entire point of this file.
    static let guntersville = LakeEvidenceFrame(
        lakeId: "Guntersville|AL", riverSystem: "Tennessee River",
        systemType: .tennesseeRiverReservoir, climateRegion: "southeastUS",
        latitude: 34.42)
}

enum FrameDistance: String, Codable, CaseIterable, Equatable {
    case sameLake
    case sameRiverSystem
    case sameRegionAndType
    case sameType
    case different

    /// The best transferability a finding may claim at this distance.
    ///
    /// A ceiling, never a floor. A `.low` study stays `.low` everywhere; a
    /// `.direct` one becomes `.moderate` on a different kind of water in a
    /// different climate, because "direct" was a statement about the rating
    /// frame and nobody has assessed it anywhere else.
    var transferabilityCeiling: Transferability {
        switch self {
        case .sameLake:          return .direct
        case .sameRiverSystem:   return .direct
        case .sameRegionAndType: return .high
        case .sameType:          return .moderate
        case .different:         return .low
        }
    }

    var note: String {
        switch self {
        case .sameLake:          return "the water the evidence was rated for"
        case .sameRiverSystem:   return "the same river system as the rating frame"
        case .sameRegionAndType: return "the same climate and system type as the rating frame"
        case .sameType:          return "the same system type, a different climate"
        case .different:         return "a different system type and climate from the rating frame"
        }
    }
}

// MARK: - Evidence, generalised

extension Evidence {

    /// Transferability to a specific lake, given the frame the rating was made
    /// in. Never better than the stored rating; capped by frame distance.
    func effectiveTransferability(at target: LakeEvidenceFrame,
                                  ratedIn frame: LakeEvidenceFrame = .guntersville)
    -> Transferability {
        let ceiling = frame.distance(to: target).transferabilityCeiling
        return transferability.rank <= ceiling.rank ? transferability : ceiling
    }

    /// Whether this finding may be used to infer anything about `target`.
    ///
    /// The same strictness the single-lake version had — verified, at least
    /// moderate strength, at least moderate transferability — applied to the
    /// EFFECTIVE transferability rather than the frame-bound one.
    func supportsInference(at target: LakeEvidenceFrame,
                           ratedIn frame: LakeEvidenceFrame = .guntersville) -> Bool {
        verification == .verified
            && strength.rank >= EvidenceStrength.moderate.rank
            && effectiveTransferability(at: target, ratedIn: frame).rank
                >= Transferability.moderate.rank
    }
}

extension BiologicalRelationship {

    /// Strongest evidence that both stands up and travels to `target`.
    func usableEvidence(at target: LakeEvidenceFrame,
                        ratedIn frame: LakeEvidenceFrame = .guntersville) -> [Evidence] {
        evidence
            .filter { $0.supportsInference(at: target, ratedIn: frame) }
            .sorted { $0.strength.rank > $1.strength.rank }
    }

    /// Whether this relationship can carry a recommendation on `target` at all.
    func isSupported(at target: LakeEvidenceFrame,
                     ratedIn frame: LakeEvidenceFrame = .guntersville) -> Bool {
        direction.isDirectional && !usableEvidence(at: target, ratedIn: frame).isEmpty
    }
}
