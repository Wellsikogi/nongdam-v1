import type {
  SuggestionCategory,
  SuggestionComment,
  SuggestionCommentAuthorType,
  SuggestionPost,
  SuggestionStatus,
} from '../types';
import { request } from './client';

interface SuggestionApiResponse {
  id: string;
  title: string;
  content: string;
  category: SuggestionCategory;
  authorNickname: string;
  status: SuggestionStatus;
  createdAt: string;
  hasAdminReply: boolean;
}

interface SuggestionCommentApiResponse {
  id: string;
  postId: string;
  authorId?: string;
  authorType: SuggestionCommentAuthorType;
  authorNickname: string;
  content: string;
  createdAt: string;
}

const categoryToApi = (category: SuggestionCategory): string => category.toUpperCase();

const statusToApi: Record<SuggestionStatus, string> = {
  '접수 전': 'BEFORE_RECEIPT',
  '접수 완료': 'RECEIVED',
  '검토 중': 'REVIEWING',
  '반영 중': 'IN_PROGRESS',
  '반영 완료': 'COMPLETED',
  반려: 'REJECTED',
};

const toSuggestion = (post: SuggestionApiResponse): SuggestionPost => ({ ...post });
const toComment = (comment: SuggestionCommentApiResponse): SuggestionComment => ({ ...comment });

export async function fetchSuggestions(): Promise<SuggestionPost[]> {
  const posts = await request<SuggestionApiResponse[]>('/v1/suggestions');
  return posts.map(toSuggestion);
}

export async function fetchSuggestionDetail(id: string): Promise<SuggestionPost> {
  return toSuggestion(await request<SuggestionApiResponse>(`/v1/suggestions/${id}`));
}

export interface CreateSuggestionInput {
  title: string;
  content: string;
  category: SuggestionCategory;
  /** 서버가 인증 토큰에서 작성자를 결정하므로 API 요청에는 포함하지 않는다. */
  authorNickname: string;
}

export async function createSuggestion(input: CreateSuggestionInput): Promise<SuggestionPost> {
  return toSuggestion(
    await request<SuggestionApiResponse>('/v1/suggestions', {
      method: 'POST',
      body: JSON.stringify({
        title: input.title,
        content: input.content,
        category: categoryToApi(input.category),
      }),
    }),
  );
}

export async function updateSuggestionStatus(
  postId: string,
  status: SuggestionStatus,
): Promise<SuggestionPost> {
  return toSuggestion(
    await request<SuggestionApiResponse>(`/v1/suggestions/${postId}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ status: statusToApi[status] }),
    }),
  );
}

export async function fetchSuggestionComments(postId: string): Promise<SuggestionComment[]> {
  const comments = await request<SuggestionCommentApiResponse[]>(
    `/v1/suggestions/${postId}/comments`,
  );
  return comments.map(toComment);
}

export interface CreateSuggestionCommentInput {
  postId: string;
  content: string;
}

export async function createSuggestionComment(
  input: CreateSuggestionCommentInput,
): Promise<SuggestionComment> {
  return toComment(
    await request<SuggestionCommentApiResponse>(`/v1/suggestions/${input.postId}/comments`, {
      method: 'POST',
      body: JSON.stringify({ content: input.content }),
    }),
  );
}

export async function updateSuggestionComment(
  commentId: string,
  content: string,
): Promise<SuggestionComment> {
  return toComment(
    await request<SuggestionCommentApiResponse>(`/v1/suggestions/comments/${commentId}`, {
      method: 'PATCH',
      body: JSON.stringify({ content }),
    }),
  );
}

export async function deleteSuggestionComment(commentId: string): Promise<void> {
  await request<void>(`/v1/suggestions/comments/${commentId}`, { method: 'DELETE' });
}

/**
 * 건의글 삭제 — DELETE /v1/suggestions/{id}. 서버가 작성자 본인 또는 관리자만 허용한다.
 * 댓글은 DB 제약(ON DELETE CASCADE)으로 함께 지워진다.
 */
export async function deleteSuggestion(suggestionId: string): Promise<void> {
  await request<void>(`/v1/suggestions/${suggestionId}`, { method: 'DELETE' });
}
