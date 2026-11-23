package com.nongdam.backend.domain.community.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import lombok.Getter;
import lombok.NoArgsConstructor;

@Getter @NoArgsConstructor
public class FreeBoardPostRequest {
    @NotBlank(message = "제목을 입력해주세요.")
    @Size(min = 10, max = 200, message = "제목은 10자 이상 200자 이하로 입력해주세요.")
    private String title;
    @NotBlank(message = "내용을 입력해주세요.")
    @Size(min = 10, max = 2000, message = "내용은 10자 이상 2000자 이하로 입력해주세요.")
    private String content;
}
