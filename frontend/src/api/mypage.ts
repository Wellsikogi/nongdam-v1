import type { FreeBoardPost, FreeBoardPostPage, MyComment, SuggestionPost } from '../types';
import { LIKED_POSTS_PER_PAGE, MY_POSTS_PER_PAGE } from '../lib/mypage';
import { unlikeFreeBoardPost } from './freeBoard';
import { request, delay } from './client';

/**
 * 마이페이지 API — 게시글·댓글·프로필 관련 데이터를 백엔드와 연동한다.
 */

/**
 * 내가 쓴 자유게시판 글 — 회원 ID 기준의 전용 API를 사용한다.
 */
export async function fetchMyFreeBoardPosts(
  nickname: string,
  page: number,
): Promise<FreeBoardPostPage> {
  if (!nickname) {
    return { items: [], page: 1, size: MY_POSTS_PER_PAGE, totalElements: 0, totalPages: 0 };
  }
  return request<FreeBoardPostPage>(
    `/v1/me/free-posts?page=${page}&size=${MY_POSTS_PER_PAGE}`,
  );
}

export async function fetchMySuggestions(nickname: string): Promise<SuggestionPost[]> {
  if (!nickname) return [];
  return request<SuggestionPost[]>('/v1/me/suggestions');
}

export async function fetchMyComments(): Promise<MyComment[]> {
  return request<MyComment[]>('/v1/me/comments');
}

interface FreeBoardPostPageResponse {
  items: FreeBoardPost[];
  page: number;
  size: number;
  totalElements: number;
  totalPages: number;
}

/** 좋아요한 자유게시판 글(글 작성일 최신순) — 로그인 사용자 전용 */
export async function fetchMyLikedFreeBoardPosts(page: number): Promise<FreeBoardPostPage> {
  const params = new URLSearchParams({
    page: String(page),
    size: String(LIKED_POSTS_PER_PAGE),
  });
  const result = await request<FreeBoardPostPageResponse>(`/v1/me/liked-free-posts?${params}`);
  // 이 목록은 정의상 전부 좋아요한 글이라 하트는 항상 채워진 상태다
  return { ...result, items: result.items.map((post) => ({ ...post, liked: true })) };
}

/** 좋아요 해제 — 전용 엔드포인트 없이 게시판의 좋아요 취소를 그대로 쓴다 */
export async function unlikeMyFreeBoardPost(postId: string): Promise<void> {
  await unlikeFreeBoardPost(postId);
}

/**
 * 닉네임 변경 — 본인 확인(비밀번호) 절차 없이 바로 바꾼다.
 * 소셜 계정은 우리 쪽에 비밀번호가 없어 검증 자체가 불가능했고, 자체 가입 계정도
 * 이미 로그인된 상태라 한 번 더 물어볼 이유가 없어 확인 단계를 없앴다.
 * 남은 제약은 닉네임 중복뿐이고, 그건 서버가 409 로 알려준다.
 */
export async function changeNickname(nickname: string): Promise<{ nickname: string }> {
  const result = await request<{ nickname: string }>('/v1/me', {
    method: 'PATCH',
    body: JSON.stringify({ nickname }),
  });
  return result;
}

/** 프로필 사진 업로드 (최대 5MB, JPG/PNG/JPEG) */
export async function uploadAvatar(file: File): Promise<{ avatarUrl?: string }> {
  const formData = new FormData();
  formData.append('file', file);
  return request<{ avatarUrl?: string }>('/v1/me/avatar', {
    method: 'POST',
    body: formData,
  });
}

/** 프로필 사진 삭제 (기본 이미지 복구) */
export async function deleteAvatar(): Promise<{ avatarUrl?: string }> {
  return request<{ avatarUrl?: string }>('/v1/me/avatar', {
    method: 'DELETE',
  });
}

/** 로그인 상태 비밀번호 변경 */
export async function changePassword(
  currentPassword: string,
  newPassword: string,
): Promise<void> {
  await request<void>('/v1/me/password', {
    method: 'PATCH',
    body: JSON.stringify({ currentPassword, newPassword }),
  });
}

/** 회원 탈퇴 (POST /v1/me/withdraw) */
export async function withdrawAccount(password?: string): Promise<void> {
  await request<void>('/v1/me/withdraw', {
    method: 'POST',
    body: JSON.stringify({ password }),
  });
}

/** 비밀번호 변경 메일 발송 요청 — 기존 호환용 */
export async function requestPasswordChangeEmail(email: string): Promise<{ message: string }> {
  await delay(300);
  return { message: `${email} 로 비밀번호 변경 메일을 보냈습니다. 메일의 링크에서 변경해주세요.` };
}
