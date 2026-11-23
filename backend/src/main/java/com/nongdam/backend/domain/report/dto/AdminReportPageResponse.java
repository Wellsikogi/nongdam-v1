package com.nongdam.backend.domain.report.dto;

import lombok.Builder;
import lombok.Getter;

import java.util.List;

@Getter
@Builder
public class AdminReportPageResponse {
    private List<AdminReportResponse> items;
    private int page;
    private int size;
    private long totalElements;
    private int totalPages;
}
