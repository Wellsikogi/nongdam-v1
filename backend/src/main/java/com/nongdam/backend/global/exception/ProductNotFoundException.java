package com.nongdam.backend.global.exception;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.ResponseStatus;

@ResponseStatus(HttpStatus.NOT_FOUND)
public class ProductNotFoundException extends RuntimeException {

    public ProductNotFoundException(Long productId) {
        super("품목을 찾을 수 없습니다. productId=" + productId);
    }

    public ProductNotFoundException(String productCode) {
        super("품목을 찾을 수 없습니다. productCode=" + productCode);
    }
}
