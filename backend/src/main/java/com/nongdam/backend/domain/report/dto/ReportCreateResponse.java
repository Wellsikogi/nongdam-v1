package com.nongdam.backend.domain.report.dto;

import lombok.Builder;
import lombok.Getter;

@Getter
@Builder
public class ReportCreateResponse {
    private Long reportId;
    private String status;
    private boolean targetBlinded;
    private String message;
}
