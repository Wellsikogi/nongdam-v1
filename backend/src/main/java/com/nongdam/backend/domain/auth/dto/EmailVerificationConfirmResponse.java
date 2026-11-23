package com.nongdam.backend.domain.auth.dto;

import lombok.AllArgsConstructor;
import lombok.Getter;

@Getter
@AllArgsConstructor
public class EmailVerificationConfirmResponse {

    private String message;
    private String verificationToken;
}
