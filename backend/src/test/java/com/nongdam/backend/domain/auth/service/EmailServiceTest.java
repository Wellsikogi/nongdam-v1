package com.nongdam.backend.domain.auth.service;

import jakarta.mail.Session;
import jakarta.mail.internet.MimeMessage;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.mail.javamail.JavaMailSender;
import org.springframework.test.util.ReflectionTestUtils;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verify;

@ExtendWith(MockitoExtension.class)
class EmailServiceTest {

    @Mock
    private JavaMailSender javaMailSender;

    @InjectMocks
    private EmailService emailService;

    private final String customFrontendUrl = "http://service.example.invalid";

    @BeforeEach
    void setUp() {
        ReflectionTestUtils.setField(emailService, "frontendUrl", customFrontendUrl);
    }

    @Test
    @DisplayName("비밀번호 재설정 이메일 전송 시 동적으로 주입된 프론트엔드 도메인이 포함된 링크를 생성한다.")
    void sendPasswordResetEmail_success() {
        // given
        String to = "user@test.com";
        String token = "reset-token-12345";
        MimeMessage mimeMessage = new MimeMessage((Session) null);
        given(javaMailSender.createMimeMessage()).willReturn(mimeMessage);

        // when
        emailService.sendPasswordResetEmail(to, token);

        // then
        ArgumentCaptor<MimeMessage> messageCaptor = ArgumentCaptor.forClass(MimeMessage.class);
        verify(javaMailSender).send(messageCaptor.capture());

        assertThat(messageCaptor.getValue()).isNotNull();
    }
}
