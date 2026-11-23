package com.nongdam.backend.global.exception;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.ResponseStatus;

@ResponseStatus(HttpStatus.NOT_FOUND)
public class PredictionNotFoundException extends RuntimeException {

    public PredictionNotFoundException(Long productId) {
        super("예측 결과를 찾을 수 없습니다. productId=" + productId);
    }
}

