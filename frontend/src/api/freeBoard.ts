import type {
  FreeBoardComment,
  FreeBoardPost,
  FreeBoardPostPage,
  FreeBoardSearchField,
} from '../types';
import {
  DEFAULT_SEARCH_FIELD,
  NOTICE_POST_COUNT,
  POPULAR_POST_COUNT,
  POSTS_PER_PAGE,
} from '../lib/freeBoard';
import { request } from './client';

interface FreeBoardPostResponse {
  id: string;
  title: string;
  content: string;
  authorId?: string;
  authorNickname: string;
  likeCount: number;
  viewCount?: number;
  commentCount?: number;
  notice?: boolean;
  createdAt: string;
  updatedAt?: string;
  liked?: boolean;
  imageUrls?: string[];
  blinded?: boolean;
}

interface FreeBoardPostPageResponse {
  items: FreeBoardPostResponse[];
  page: number;
  size: number;
  totalElements: number;
  totalPages: number;
}

interface FreeBoardCommentResponse {
  id: string;
  postId: string;
  authorId?: string;
  authorNickname: string;
  content: string;
  createdAt: string;
  updatedAt?: string;
  postAuthor?: boolean;
  blinded?: boolean;
}

const toPost = (post: FreeBoardPostResponse): FreeBoardPost => ({
  ...post,
  viewCount: post.viewCount ?? 0,
  commentCount: post.commentCount ?? 0,
  notice: post.notice ?? false,
  liked: post.liked ?? false,
  imageUrls: post.imageUrls ?? [],
  // 서버가 아직 blinded 를 내려주지 않는 동안에는 '가려지지 않음'으로 본다
  blinded: post.blinded ?? false,
});
const toComment = (comment: FreeBoardCommentResponse): FreeBoardComment => ({
  ...comment,
  blinded: comment.blinded ?? false,
});

export interface FreeBoardPostListParams {
  /** 1부터 시작 */
  page: number;
  size?: number;
  field?: FreeBoardSearchField;
  /** 검색어 — 비어 있으면 필터 없이 전체 목록 */
  q?: string;
}

/**
 * 전체 글 목록(최신순). 검색과 페이징을 서버가 함께 처리하므로 화면에서 다시 거르지 않는다.
 */
export async function fetchFreeBoardPosts({
  page,
  size = POSTS_PER_PAGE,
  field = DEFAULT_SEARCH_FIELD,
  q = '',
}: FreeBoardPostListParams): Promise<FreeBoardPostPage> {
  const params = new URLSearchParams({
    sort: 'latest',
    page: String(page),
    size: String(size),
  });
  if (q) {
    params.set('q', q);
    params.set('field', field);
  }
  const result = await request<FreeBoardPostPageResponse>(`/v1/free-posts?${params}`);
  return { ...result, items: result.items.map(toPost) };
}

/** 공지 = 관리자가 쓴 글. 최신순으로 몇 건만 받아 게시판 맨 위에 고정한다 */
export async function fetchNoticeFreeBoardPosts(): Promise<FreeBoardPost[]> {
  const result = await request<FreeBoardPostPageResponse>(
    `/v1/free-posts?sort=notice&limit=${NOTICE_POST_COUNT}`,
  );
  return result.items.map(toPost);
}

export async function fetchPopularFreeBoardPosts(): Promise<FreeBoardPost[]> {
  const result = await request<FreeBoardPostPageResponse>(
    `/v1/free-posts?sort=popular&limit=${POPULAR_POST_COUNT}`,
  );
  return result.items.map(toPost);
}

export async function fetchFreeBoardPostDetail(id: string): Promise<FreeBoardPost> {
  const post = await request<FreeBoardPostResponse>(`/v1/free-posts/${id}`);
  return toPost(post);
}

export interface CreateFreeBoardPostInput {
  title: string;
  content: string;
  authorNickname: string;
  imageUrls?: string[];
  attachments?: File[];
}

function multipartBody(title: string, content: string, attachments: File[]): FormData {
  const formData = new FormData();
  formData.append(
    'post',
    new Blob([JSON.stringify({ title, content })], { type: 'application/json' }),
  );
  attachments.forEach((file) => formData.append('images', file));
  return formData;
}

export async function createFreeBoardPost(
  input: CreateFreeBoardPostInput,
): Promise<FreeBoardPost> {
  const body = input.attachments?.length
    ? multipartBody(input.title, input.content, input.attachments)
    : JSON.stringify({ title: input.title, content: input.content });
  const post = await request<FreeBoardPostResponse>('/v1/free-posts', {
    method: 'POST',
    body,
  });
  return toPost(post);
}

export interface UpdateFreeBoardPostInput {
  title: string;
  content: string;
  imageUrls?: string[];
  attachments?: File[];
}

export async function updateFreeBoardPost(
  id: string,
  input: UpdateFreeBoardPostInput,
): Promise<FreeBoardPost> {
  const body = input.attachments?.length
    ? multipartBody(input.title, input.content, input.attachments)
    : JSON.stringify({ title: input.title, content: input.content });
  const post = await request<FreeBoardPostResponse>(`/v1/free-posts/${id}`, {
    method: 'PATCH',
    body,
  });
  return toPost(post);
}

export async function deleteFreeBoardPost(id: string): Promise<void> {
  await request<void>(`/v1/free-posts/${id}`, { method: 'DELETE' });
}

export async function likeFreeBoardPost(id: string): Promise<FreeBoardPost> {
  const post = await request<FreeBoardPostResponse>(`/v1/free-posts/${id}/like`, {
    method: 'POST',
  });
  return toPost(post);
}

export async function unlikeFreeBoardPost(id: string): Promise<FreeBoardPost> {
  const post = await request<FreeBoardPostResponse>(`/v1/free-posts/${id}/like`, {
    method: 'DELETE',
  });
  return toPost(post);
}

export async function fetchFreeBoardComments(postId: string): Promise<FreeBoardComment[]> {
  const comments = await request<FreeBoardCommentResponse[]>(
    `/v1/free-posts/${postId}/comments`,
  );
  return comments.map(toComment);
}

export interface CreateFreeBoardCommentInput {
  postId: string;
  authorNickname: string;
  content: string;
}

export async function createFreeBoardComment(
  input: CreateFreeBoardCommentInput,
): Promise<FreeBoardComment> {
  const comment = await request<FreeBoardCommentResponse>(
    `/v1/free-posts/${input.postId}/comments`,
    {
      method: 'POST',
      body: JSON.stringify({ content: input.content }),
    },
  );
  return toComment(comment);
}

export async function updateFreeBoardComment(
  id: string,
  content: string,
): Promise<FreeBoardComment> {
  const comment = await request<FreeBoardCommentResponse>(`/v1/free-comments/${id}`, {
    method: 'PATCH',
    body: JSON.stringify({ content }),
  });
  return toComment(comment);
}

export async function deleteFreeBoardComment(id: string): Promise<void> {
  await request<void>(`/v1/free-comments/${id}`, { method: 'DELETE' });
}
