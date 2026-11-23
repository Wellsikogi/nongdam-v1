/**
 * 계정 입력 규칙 — 가입·프로필·비밀번호 재설정 화면이 같은 값을 쓴다.
 * 백엔드의 SignupRequest / MemberProfileUpdateRequest / PasswordPolicy 와 같은 숫자여야 한다.
 */
export const EMAIL_MAX_LENGTH = 100;

export const NICKNAME_MIN_LENGTH = 2;
export const NICKNAME_MAX_LENGTH = 20;
export const NICKNAME_RULE_MESSAGE = `닉네임은 ${NICKNAME_MIN_LENGTH}~${NICKNAME_MAX_LENGTH}자여야 합니다.`;
export const NICKNAME_NO_SPACE_MESSAGE = '닉네임에는 공백을 포함할 수 없습니다.';
/** 입력창 placeholder — 규칙을 먼저 알려주면 제출하고 나서야 거절당하는 일이 줄어든다. */
export const NICKNAME_PLACEHOLDER = `공백 없이 ${NICKNAME_MIN_LENGTH}~${NICKNAME_MAX_LENGTH}자`;

/**
 * 폭 없는 문자(U+200B~U+200D 폭 없는 공백·접합자, U+FEFF BOM).
 * 화면에 아무것도 그리지 않아서 "공백을 빼주세요"라고 안내해도 사용자가 찾을 수 없다.
 * 붙여넣기로 섞여 들어오는 것이 대부분이라 거절하지 않고 조용히 지운다.
 */
const INVISIBLE_PATTERN = /[​-‍﻿]/g;
/**
 * 공백류. JS 의 \s 는 일반 공백뿐 아니라 NBSP(U+00A0)·전각 공백(U+3000)·탭·줄바꿈까지
 * 포함하므로, 화면에서 빈칸으로 보이는 문자는 이 하나로 다 걸린다.
 */
const WHITESPACE_PATTERN = /\s/;

/**
 * 서버로 보낼 형태로 다듬는다 — 보이지 않는 문자만 걷어낸다.
 * 공백은 일부러 남긴다. 여기서 지워버리면 "딸     기"가 조용히 "딸기"로 바뀌어,
 * 사용자가 자기가 정한 것과 다른 닉네임을 받게 된다. 공백은 validateNickname 이 막는다.
 */
export function normalizeNickname(raw: string): string {
  return raw.replace(INVISIBLE_PATTERN, '');
}

/**
 * 닉네임 규칙 검사 — 맞으면 null, 아니면 화면에 그대로 띄울 안내 문구.
 *
 * 공백은 앞뒤·가운데를 가리지 않고 전부 막는다. QA 에서 "딸               기"처럼
 * 공백을 잔뜩 넣은 닉네임이 화면에 따라 "딸 기"로 줄어 보여, 목록·댓글마다 다른
 * 이름처럼 읽히는 문제가 나왔다.
 */
export function validateNickname(raw: string): string | null {
  const value = normalizeNickname(raw);
  if (!value) return '닉네임을 입력해주세요.';
  if (WHITESPACE_PATTERN.test(value)) return NICKNAME_NO_SPACE_MESSAGE;
  if (value.length < NICKNAME_MIN_LENGTH || value.length > NICKNAME_MAX_LENGTH) {
    return NICKNAME_RULE_MESSAGE;
  }
  return null;
}

export const PASSWORD_MIN_LENGTH = 8;
/** BCrypt 가 해싱에 쓰는 최대 길이(72바이트). 글자를 ASCII 로 한정해 글자 수가 곧 바이트 수다. */
export const PASSWORD_MAX_LENGTH = 72;
/** 영문·숫자·특수문자를 각각 하나 이상 포함한 8~72자, 공백 없는 인쇄 가능 ASCII — 백엔드 PasswordPolicy.REGEX 와 같다 */
const PASSWORD_PATTERN = /^(?=.*[A-Za-z])(?=.*\d)(?=.*[^A-Za-z\d])[\x21-\x7E]{8,72}$/;
export const PASSWORD_RULE_MESSAGE = `비밀번호는 영문, 숫자, 특수문자를 모두 포함한 ${PASSWORD_MIN_LENGTH}~${PASSWORD_MAX_LENGTH}자여야 합니다.`;

export function isValidPassword(value: string): boolean {
  return PASSWORD_PATTERN.test(value);
}
