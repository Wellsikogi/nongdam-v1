package com.nongdam.backend.domain.auth.dto;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Getter;

@Getter
@AllArgsConstructor
@Builder
public class PasswordResetResponse {

    private String resetToken;
    private String message;
}
