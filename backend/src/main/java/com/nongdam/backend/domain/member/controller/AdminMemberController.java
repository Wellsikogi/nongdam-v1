package com.nongdam.backend.domain.member.controller;

import com.nongdam.backend.domain.report.dto.MemberSanctionResponse;
import com.nongdam.backend.domain.report.dto.SanctionRequest;
import com.nongdam.backend.domain.report.service.ReportService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/admin/members")
@RequiredArgsConstructor
public class AdminMemberController {

    private final ReportService reportService;

    @PostMapping("/{memberId}/sanction")
    public ResponseEntity<MemberSanctionResponse> sanction(
            @PathVariable Long memberId,
            @Valid @RequestBody SanctionRequest request) {
        return ResponseEntity.ok(reportService.sanctionMember(memberId, request));
    }
}
