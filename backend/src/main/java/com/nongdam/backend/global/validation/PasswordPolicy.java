package com.nongdam.backend.global.validation;

/**
 * 비밀번호 규칙 — 가입·변경·재설정 세 경로가 같은 규칙을 쓴다.
 *
 * 영문·숫자·특수문자를 각각 하나 이상 포함한 8~72자. 글자는 공백을 뺀 인쇄 가능 ASCII 로
 * 한정한다(한글·이모지 불가). 그래서 글자 수가 곧 바이트 수이고, 상한 72 는 BCrypt 가 해싱에
 * 쓰는 최대 길이(72바이트)와 같다. 예전에는 DTO 가 100자까지 받아서 73바이트부터 인코더가
 * "password cannot be more than 72 bytes" 를 던졌고 그 영어 문구가 그대로 화면에 나갔다.
 *
 * 프론트 lib/account.ts 의 PASSWORD_PATTERN 과 같은 정규식이어야 한다.
 */
public final class PasswordPolicy {

    public static final int MIN_LENGTH = 8;
    public static final int MAX_LENGTH = 72;

    public static final String REGEX =
            "^(?=.*[A-Za-z])(?=.*\\d)(?=.*[^A-Za-z\\d])[\\x21-\\x7E]{" + MIN_LENGTH + "," + MAX_LENGTH + "}$";

    public static final String MESSAGE =
            "비밀번호는 영문, 숫자, 특수문자를 모두 포함한 " + MIN_LENGTH + "~" + MAX_LENGTH + "자여야 합니다.";

    private PasswordPolicy() {
    }
}
