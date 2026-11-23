package com.nongdam.backend.global.exception;

public class DuplicateReportException extends RuntimeException {
    public DuplicateReportException() {
        super("같은 대상을 이미 신고했습니다.");
    }
}
