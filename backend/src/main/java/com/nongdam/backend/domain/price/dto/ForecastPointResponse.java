package com.nongdam.backend.domain.price.dto;

import lombok.Builder;
import lombok.Getter;

import java.math.BigDecimal;
import java.time.LocalDate;

@Getter
@Builder
public class ForecastPointResponse {

    private LocalDate date;
    private BigDecimal price;
    private boolean isForecast;

    public static ForecastPointResponse actual(LocalDate date, BigDecimal price) {
        return ForecastPointResponse.builder()
                .date(date)
                .price(price)
                .isForecast(false)
                .build();
    }

    public static ForecastPointResponse prediction(LocalDate date, BigDecimal price) {
        return ForecastPointResponse.builder()
                .date(date)
                .price(price)
                .isForecast(true)
                .build();
    }
}

