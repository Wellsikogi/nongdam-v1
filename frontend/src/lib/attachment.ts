/**
 * 자유게시판 첨부 이미지 정책 — 확장자 화이트리스트 · 개당 용량 · 장수.
 *
 * 보안(실행 파일·스크립트 차단)과 저장공간 관리를 위한 제약이다.
 * 여기 검사는 사용자에게 바로 알려주기 위한 1차 방어선일 뿐이고,
 * 브라우저 밖에서 요청을 만들면 그대로 우회되므로 서버가 같은 값으로
 * 확장자 · MIME · 파일 시그니처(magic number)를 다시 검사해야 한다.
 */

/** 허용 확장자 — 화이트리스트. 목록에 없으면 전부 거부한다. */
export const ALLOWED_ATTACHMENT_EXTENSIONS = ['jpg', 'jpeg', 'png'] as const;

/**
 * input[accept] 에 넣을 MIME 목록.
 * 파일 탐색기의 기본 필터를 좁혀주는 역할만 하고(사용자가 "모든 파일"로 바꿀 수 있다)
 * 실제 차단은 validateAttachments 가 확장자로 한다.
 */
export const ATTACHMENT_ACCEPT = 'image/jpeg,image/png';

/** 파일 하나당 상한 */
export const MAX_ATTACHMENT_MB = 5;
export const MAX_ATTACHMENT_BYTES = MAX_ATTACHMENT_MB * 1024 * 1024;

/** 게시글 하나당 첨부 가능 개수 */
export const MAX_ATTACHMENT_COUNT = 3;

/** 안내 문구에 쓰는 확장자 표기 — "JPG · JPEG · PNG" */
export const ATTACHMENT_EXTENSION_LABEL = ALLOWED_ATTACHMENT_EXTENSIONS.map((ext) =>
  ext.toUpperCase(),
).join(' · ');

function extensionOf(name: string): string {
  const dot = name.lastIndexOf('.');
  return dot < 0 ? '' : name.slice(dot + 1).toLowerCase();
}

export interface AttachmentCheck {
  /** 정책을 통과해 실제로 담을 파일 */
  accepted: File[];
  /** 거부된 파일마다 한 줄 — 왜 빠졌는지 사용자에게 알려준다 */
  rejections: string[];
}

/**
 * 이미 담아둔 파일(current)에 새로 고른 파일(picked)을 더할 때 정책을 적용한다.
 * 확장자 · 용량에서 걸린 파일은 그것만 빼고, 개수 상한을 넘기면 넘치는 만큼만 자른다
 * — 한 장이 잘못됐다고 나머지 선택을 통째로 버리면 다시 고르는 게 번거롭다.
 */
export function validateAttachments(current: File[], picked: File[]): AttachmentCheck {
  const accepted: File[] = [];
  const rejections: string[] = [];
  let room = MAX_ATTACHMENT_COUNT - current.length;

  for (const file of picked) {
    if (!(ALLOWED_ATTACHMENT_EXTENSIONS as readonly string[]).includes(extensionOf(file.name))) {
      rejections.push(`${file.name} — ${ATTACHMENT_EXTENSION_LABEL} 형식만 첨부할 수 있습니다.`);
      continue;
    }
    if (file.size > MAX_ATTACHMENT_BYTES) {
      rejections.push(`${file.name} — 파일 하나당 ${MAX_ATTACHMENT_MB}MB 까지만 첨부할 수 있습니다.`);
      continue;
    }
    if (room <= 0) {
      rejections.push(`${file.name} — 한 게시글에 최대 ${MAX_ATTACHMENT_COUNT}개까지 첨부할 수 있습니다.`);
      continue;
    }
    accepted.push(file);
    room -= 1;
  }

  return { accepted, rejections };
}
