package com.nongdam.backend.domain.community.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import lombok.Getter;
import lombok.NoArgsConstructor;

@Getter @NoArgsConstructor
public class FreeBoardCommentRequest {
    @NotBlank(message = "댓글 내용을 입력해주세요.")
    @Size(min = 5, max = 300, message = "댓글은 5자 이상 300자 이하로 입력해주세요.")
    private String content;
}
