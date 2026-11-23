package com.nongdam.backend.domain.notification.repository;

import com.nongdam.backend.domain.notification.entity.MemberNotificationSetting;
import com.nongdam.backend.domain.notification.entity.NotificationKind;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface MemberNotificationSettingRepository
        extends JpaRepository<MemberNotificationSetting, Long> {

    /** 저장된 행만 돌려줍니다 — 없는 종류는 호출한 쪽에서 기본값(켜짐)으로 채웁니다. */
    List<MemberNotificationSetting> findAllByMemberId(Long memberId);

    Optional<MemberNotificationSetting> findByMemberIdAndKind(Long memberId, NotificationKind kind);
}
