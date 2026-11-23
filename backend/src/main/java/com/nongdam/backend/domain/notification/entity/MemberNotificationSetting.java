package com.nongdam.backend.domain.notification.entity;

import com.nongdam.backend.domain.member.entity.Member;
import jakarta.persistence.*;
import lombok.*;
import org.hibernate.annotations.OnDelete;
import org.hibernate.annotations.OnDeleteAction;
import org.hibernate.annotations.UpdateTimestamp;

import java.time.LocalDateTime;

/**
 * 회원별 알림 수신 설정 한 줄.
 *
 * <b>행이 없으면 켜짐입니다.</b> 회원가입 때 7종을 미리 만들어 두지 않는 이유는,
 * 알림 종류가 나중에 늘어나도 기존 회원이 새 종류를 켜진 상태로 받게 하기
 * 위해서입니다. 끄는 순간 행이 생기고, 다시 켜면 enabled 만 true 로 돌아갑니다
 * (행을 지우지 않는 편이 "언제 바꿨는지"를 남기기에 낫습니다).
 */
@Entity
@Table(name = "member_notification_settings", uniqueConstraints = @UniqueConstraint(
        name = "uk_member_notification_settings_member_kind",
        columnNames = {"member_id", "kind"}))
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class MemberNotificationSetting {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "member_notification_setting_id")
    private Long id;

    /** V9 의 FK 와 같이 ON DELETE CASCADE — 이유는 {@link Notification#getMember()} 주석 참고 */
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "member_id", nullable = false)
    @OnDelete(action = OnDeleteAction.CASCADE)
    private Member member;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 30)
    private NotificationKind kind;

    @Column(nullable = false)
    @Builder.Default
    private boolean enabled = true;

    @UpdateTimestamp
    @Column(nullable = false)
    private LocalDateTime updatedAt;

    public void changeEnabled(boolean enabled) {
        this.enabled = enabled;
    }
}
