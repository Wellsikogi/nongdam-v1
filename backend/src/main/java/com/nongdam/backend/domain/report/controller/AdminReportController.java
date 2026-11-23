package com.nongdam.backend.domain.report.controller;

import com.nongdam.backend.domain.report.dto.AdminReportPageResponse;
import com.nongdam.backend.domain.report.dto.SanctionRequest;
import com.nongdam.backend.domain.report.dto.SanctionResponse;
import com.nongdam.backend.domain.report.entity.ReportStatus;
import com.nongdam.backend.domain.report.service.ReportService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/admin/reports")
@RequiredArgsConstructor
public class AdminReportController {

    private final ReportService reportService;

    @GetMapping
    public ResponseEntity<AdminReportPageResponse> list(
            @RequestParam(required = false) ReportStatus status,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size) {
        return ResponseEntity.ok(reportService.list(status, page, size));
    }

    @PostMapping("/{reportId}/blind")
    public ResponseEntity<Void> blind(@PathVariable Long reportId) {
        reportService.blind(reportId);
        return ResponseEntity.noContent().build();
    }

    @PostMapping("/{reportId}/restore")
    public ResponseEntity<Void> restore(@PathVariable Long reportId) {
        reportService.restore(reportId);
        return ResponseEntity.noContent().build();
    }

    @PostMapping("/{reportId}/sanction")
    public ResponseEntity<SanctionResponse> sanction(
            @PathVariable Long reportId,
            @Valid @RequestBody SanctionRequest request) {
        return ResponseEntity.ok(reportService.sanction(reportId, request));
    }
}
