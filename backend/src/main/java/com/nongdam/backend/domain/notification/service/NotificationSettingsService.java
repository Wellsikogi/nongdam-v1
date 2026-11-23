package com.nongdam.backend.domain.notification.service;

import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.notification.entity.MemberNotificationSetting;
import com.nongdam.backend.domain.notification.entity.NotificationKind;
import com.nongdam.backend.domain.notification.repository.MemberNotificationSettingRepository;
import com.nongdam.backend.global.exception.MemberNotFoundException;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.EnumSet;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

/**
 * 알림 수신 설정.
 *
 * 저장 규칙은 "행이 없으면 켜짐"입니다. 그래서 회원가입 시 7종을 미리 넣지
 * 않고, 사용자가 끌 때 비로소 행이 생깁니다. 알림 종류가 나중에 늘어나도
 * 기존 회원이 새 종류를 켜진 상태로 받게 됩니다.
 *
 * 응답은 프론트 {@code NotificationSettings}({@code Record<NotificationKind, boolean>})
 * 그대로 7종을 모두 채운 맵입니다 — 화면이 항목을 열거해 그리므로 빠진 키가
 * 있으면 안 됩니다.
 */
@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class NotificationSettingsService {

    private final MemberNotificationSettingRepository settingRepository;
    private final MemberRepository memberRepository;

    /** 7종을 모두 담은 맵 — 저장된 행이 없는 종류는 true 로 채웁니다. */
    public Map<String, Boolean> get(Long memberId) {
        Set<NotificationKind> enabled = enabledKinds(memberId);
        Map<String, Boolean> result = new LinkedHashMap<>();
        for (NotificationKind kind : NotificationKind.values()) {
            result.put(kind.code(), enabled.contains(kind));
        }
        return result;
    }

    /**
     * 지금 켜져 있는 종류. 알림 목록·개수·읽음·삭제가 전부 이 집합을 필터로 씁니다.
     *
     * <p>꺼둔 알림을 "안 만들지(A) / 안 보여줄지(B)"는 아직 팀 결정 대기 중이며,
     * 현재 구현은 <b>B(조회 시점 필터)</b> 입니다 — 프론트의 현재 동작이자
     * 화면 안내 문구("다시 켜면 지난 알림도 함께 보여요")와 같은 방식입니다.
     * A 로 바꾸려면 이 메서드를 {@code NotificationService.notify()} 에서
     * 한 번 더 호출해 적재 자체를 막으면 되고, 조회 쪽은 그대로 두면 됩니다.
     */
    public Set<NotificationKind> enabledKinds(Long memberId) {
        Set<NotificationKind> enabled = EnumSet.allOf(NotificationKind.class);
        settingRepository.findAllByMemberId(memberId).stream()
                .filter(setting -> !setting.isEnabled())
                .forEach(setting -> enabled.remove(setting.getKind()));
        return enabled;
    }

    /**
     * 일부 종류만 바꿉니다. 요청에 없는 종류는 건드리지 않습니다.
     *
     * @param patch 케밥케이스 키 → on/off. 예: {@code {"price-up": false}}
     */
    @Transactional
    public Map<String, Boolean> update(Long memberId, Map<String, Boolean> patch) {
        if (patch == null || patch.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "변경할 알림 설정이 없습니다.");
        }

        Member member = memberRepository.findByIdAndIsDeletedFalse(memberId)
                .orElseThrow(() -> new MemberNotFoundException(memberId));

        patch.forEach((rawKind, value) -> {
            if (value == null) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                        "알림 설정 값은 true 또는 false 여야 합니다: " + rawKind);
            }
            NotificationKind kind = parse(rawKind);
            settingRepository.findByMemberIdAndKind(memberId, kind)
                    .ifPresentOrElse(
                            setting -> setting.changeEnabled(value),
                            () -> settingRepository.save(MemberNotificationSetting.builder()
                                    .member(member)
                                    .kind(kind)
                                    .enabled(value)
                                    .build()));
        });

        return get(memberId);
    }

    private NotificationKind parse(String rawKind) {
        try {
            return NotificationKind.from(rawKind);
        } catch (IllegalArgumentException e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, e.getMessage(), e);
        }
    }
}
