package com.nongdam.backend.domain.auth.service;

import com.nongdam.backend.domain.member.entity.EmailVerification;
import com.nongdam.backend.domain.member.repository.EmailVerificationRepository;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.web.server.ResponseStatusException;

import java.time.LocalDateTime;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

@ExtendWith(MockitoExtension.class)
class EmailVerificationServiceTest {

    @Mock EmailVerificationRepository verificationRepository;
    @Mock MemberRepository memberRepository;
    @Mock EmailService emailService;
    @InjectMocks EmailVerificationService service;

    @Test
    void sendsCodeAndStoresOnlyItsHash() {
        given(memberRepository.existsByEmailAndIsDeletedFalse("user@test.com")).willReturn(false);
        given(verificationRepository.findByEmail("user@test.com")).willReturn(Optional.empty());

        service.send(" demo@example.invalid ");

        ArgumentCaptor<EmailVerification> captor = ArgumentCaptor.forClass(EmailVerification.class);
        verify(verificationRepository).save(captor.capture());
        verify(emailService).sendEmailVerificationCode(eq("user@test.com"), anyString());
        assertThat(captor.getValue().getCodeHash()).hasSize(64);
        assertThat(captor.getValue().getCodeHash()).isNotEqualTo("123456");
    }

    @Test
    void blocksResendDuringTenSecondCooldown() {
        EmailVerification verification = EmailVerification.builder()
                .email("user@test.com")
                .codeHash(EmailVerificationService.hash("123456"))
                .expiresAt(LocalDateTime.now().plusMinutes(10))
                .lastSentAt(LocalDateTime.now())
                .build();
        given(memberRepository.existsByEmailAndIsDeletedFalse("user@test.com")).willReturn(false);
        given(verificationRepository.findByEmail("user@test.com")).willReturn(Optional.of(verification));

        assertThatThrownBy(() -> service.send("user@test.com"))
                .isInstanceOf(ResponseStatusException.class)
                .hasMessageContaining("다시 요청할 수 있습니다");
        verify(emailService, never()).sendEmailVerificationCode(anyString(), anyString());
    }

    @Test
    void invalidCodeDoesNotSendAnyFailureEmail() {
        EmailVerification verification = EmailVerification.builder()
                .email("user@test.com")
                .codeHash(EmailVerificationService.hash("123456"))
                .expiresAt(LocalDateTime.now().plusMinutes(10))
                .lastSentAt(LocalDateTime.now())
                .build();
        given(verificationRepository.findByEmail("user@test.com")).willReturn(Optional.of(verification));

        assertThatThrownBy(() -> service.confirm("user@test.com", "000000"))
                .isInstanceOf(ResponseStatusException.class)
                .hasMessageContaining("올바르지 않거나 만료되었습니다");
        verify(emailService, never()).sendEmailVerificationCode(anyString(), anyString());
    }

    @Test
    void consumedCodeCannotBeUsedAgain() {
        EmailVerification verification = EmailVerification.builder()
                .email("user@test.com")
                .codeHash(EmailVerificationService.hash("123456"))
                .expiresAt(LocalDateTime.now().plusMinutes(10))
                .lastSentAt(LocalDateTime.now())
                .build();
        given(verificationRepository.findByEmail("user@test.com")).willReturn(Optional.of(verification));

        var response = service.confirm("user@test.com", "123456");
        service.consumeForSignup("user@test.com", response.getVerificationToken());

        assertThatThrownBy(() -> service.consumeForSignup("user@test.com", response.getVerificationToken()))
                .isInstanceOf(ResponseStatusException.class)
                .hasMessageContaining("올바르지 않거나 만료되었습니다");
    }
}
