package com.nongdam.backend.domain.suggestion.dto;
import jakarta.validation.constraints.*; import lombok.*;
@Getter @NoArgsConstructor public class SuggestionCommentRequest{@NotBlank(message="댓글 내용을 입력해주세요.") @Size(min=5,max=300,message="댓글은 5자 이상 300자 이하로 입력해주세요.") private String content;}
