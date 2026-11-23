package com.nongdam.backend.domain.price.entity;

import java.util.Locale;

/**
 * 서비스 DB에 적재하는 가격의 기준 단위입니다.
 * 원천·전처리 데이터의 다양한 표기 변형은 입력 시 허용하지만,
 * 서비스 저장값은 1kg으로 통일합니다.
 */
public enum PriceUnit {
    ONE_KILOGRAM("1kg");

    private final String value;

    PriceUnit(String value) {
        this.value = value;
    }

    public String value() {
        return value;
    }

    public static String normalize(String rawUnit) {
        if (rawUnit == null) {
            throw new IllegalArgumentException("가격 단위는 1kg만 허용됩니다.");
        }

        String normalized = rawUnit.trim()
                .toLowerCase(Locale.ROOT)
                .replaceAll("\\s+", "");
        if (!ONE_KILOGRAM.value.equals(normalized)) {
            throw new IllegalArgumentException("가격 단위는 1kg만 허용됩니다.");
        }
        return ONE_KILOGRAM.value;
    }
}
