package com.nongdam.backend.domain.suggestion.dto;
import com.nongdam.backend.domain.suggestion.entity.SuggestionStatus; import jakarta.validation.constraints.NotNull; import lombok.*;
@Getter @NoArgsConstructor public class SuggestionStatusRequest{@NotNull private SuggestionStatus status;}
