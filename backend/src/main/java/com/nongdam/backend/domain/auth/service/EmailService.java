package com.nongdam.backend.domain.auth.service;

import jakarta.mail.MessagingException;
import jakarta.mail.internet.MimeMessage;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.mail.javamail.JavaMailSender;
import org.springframework.mail.javamail.MimeMessageHelper;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;

@Slf4j
@Service
@RequiredArgsConstructor
public class EmailService {

    private final JavaMailSender javaMailSender;

    @Value("${app.frontend-url:http://localhost:5173}")
    private String frontendUrl;

    private String fromEmail = "PORTFOLIO_REDACTED_MAIL_USERNAME";

    @Async
    public void sendPasswordResetEmail(String to, String token) {
        String resetUrl = frontendUrl + "/password-reset?token=" + token;
        
        String subject = "[NONGDAM] 비밀번호 재설정 링크 안내";
        String content = "<h1>비밀번호 재설정</h1>"
                + "<p>아래 링크를 클릭하여 비밀번호를 재설정해 주세요.</p>"
                + "<a href=\"" + resetUrl + "\">비밀번호 재설정하기</a>"
                + "<p>이 링크는 30분 동안만 유효합니다.</p>"
                + "<p>본인이 요청하지 않았다면 이 이메일을 무시해 주세요.</p>";

        try {
            MimeMessage message = javaMailSender.createMimeMessage();
            MimeMessageHelper helper = new MimeMessageHelper(message, true, "UTF-8");
            
            helper.setFrom(fromEmail);
            helper.setTo(to);
            helper.setSubject(subject);
            helper.setText(content, true); // true indicates HTML
            
            javaMailSender.send(message);
            log.info("비밀번호 재설정 이메일 전송 완료: {}", to);
        } catch (MessagingException e) {
            log.error("비밀번호 재설정 이메일 전송 실패: {}", to, e);
            throw new RuntimeException("이메일 전송에 실패했습니다.");
        }
    }

    public void sendEmailVerificationCode(String to, String code) {
        String subject = "[NONGDAM] 이메일 인증번호 안내";
        String content = "<h1>이메일 인증</h1>"
                + "<p>회원가입을 계속하려면 아래 인증번호를 입력해 주세요.</p>"
                + "<p style=\"font-size:24px;font-weight:bold;letter-spacing:6px;\">"
                + code + "</p>"
                + "<p>인증번호는 발송 후 10분 동안만 유효합니다.</p>"
                + "<p>본인이 요청하지 않았다면 이 이메일을 무시해 주세요.</p>";

        try {
            MimeMessage message = javaMailSender.createMimeMessage();
            MimeMessageHelper helper = new MimeMessageHelper(message, true, "UTF-8");
            helper.setFrom(fromEmail);
            helper.setTo(to);
            helper.setSubject(subject);
            helper.setText(content, true);
            javaMailSender.send(message);
            log.info("회원가입 이메일 인증번호 전송 완료: {}", to);
        } catch (MessagingException e) {
            log.error("회원가입 이메일 인증번호 전송 실패: {}", to, e);
            throw new RuntimeException("이메일 전송에 실패했습니다.");
        }
    }
}
