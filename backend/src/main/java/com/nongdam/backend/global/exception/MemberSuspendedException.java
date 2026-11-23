package com.nongdam.backend.global.exception;

import java.time.LocalDateTime;

public class MemberSuspendedException extends RuntimeException {
    private final LocalDateTime suspendedUntil;

    public MemberSuspendedException(LocalDateTime suspendedUntil) {
        super("제재된 계정입니다. 제재 종료 시각: " + suspendedUntil);
        this.suspendedUntil = suspendedUntil;
    }

    public LocalDateTime getSuspendedUntil() {
        return suspendedUntil;
    }
}
