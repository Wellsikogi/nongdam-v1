import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
} from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Image, X } from '@phosphor-icons/react';
import { createFreeBoardPost, fetchFreeBoardPostDetail, updateFreeBoardPost } from '../../api/freeBoard';
import { useAuth } from '../../context/AuthContext';
import { scrollToId } from '../../lib/lenisInstance';
import {
  ATTACHMENT_ACCEPT,
  ATTACHMENT_EXTENSION_LABEL,
  MAX_ATTACHMENT_COUNT,
  MAX_ATTACHMENT_MB,
  validateAttachments,
} from '../../lib/attachment';
import Button from '../../components/ui/Button';
import Field, { FieldError, TextareaField } from '../../components/ui/Field';
import CharacterCounter from '../../components/common/CharacterCounter';
import { PageHead, Placeholder } from '../../components/ui/Section';
import {
  POST_CONTENT_MAX_LENGTH,
  POST_CONTENT_MIN_LENGTH,
  POST_TITLE_MAX_LENGTH,
  POST_TITLE_MIN_LENGTH,
} from '../../lib/board';

/** 고른 파일 한 장 — 미리보기 URL 을 파일과 짝지어 들고 있는다 */
interface Attachment {
  file: File;
  /** URL.createObjectURL 로 만든 미리보기 주소. 목록에서 빼거나 페이지를 떠날 때 해제한다 */
  url: string;
}

/**
 * 자유게시판 글쓰기 — 제목 · 내용 · 첨부 · 등록.
 * postId 파라미터가 있으면 수정 모드로 동작한다(같은 페이지 재사용).
 *
 * 첨부는 파일 선택 · 정책 검사 · 미리보기 · 게시글 등록까지 multipart 로 처리한다.
 */
export default function FreeBoardWritePage() {
  const { postId } = useParams<{ postId: string }>();
  const isEdit = Boolean(postId);
  const navigate = useNavigate();
  const { user } = useAuth();

  const [title, setTitle] = useState('');
  const [content, setContent] = useState('');
  const [authorNickname, setAuthorNickname] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(isEdit);
  const [loadError, setLoadError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  /** 정책에 걸려 빠진 파일 안내 — 한 줄에 한 파일 */
  const [attachmentErrors, setAttachmentErrors] = useState<string[]>([]);

  /* 페이지를 떠날 때 남은 미리보기 URL 을 해제한다. attachments 를 의존성에 넣으면
     목록이 바뀔 때마다 아직 쓰는 중인 URL 까지 해제되므로, 최신 목록을 ref 에
     따로 담아두고 언마운트에서 한 번만 정리한다. */
  const liveUrls = useRef<string[]>([]);
  useEffect(() => {
    liveUrls.current = attachments.map((a) => a.url);
  }, [attachments]);
  useEffect(() => () => liveUrls.current.forEach((url) => URL.revokeObjectURL(url)), []);

  const handleFilesPicked = (e: ChangeEvent<HTMLInputElement>) => {
    const picked = Array.from(e.target.files ?? []);
    e.target.value = ''; // 같은 파일을 다시 골라도 change 가 뜨도록 비워둔다
    if (picked.length === 0) return;

    const { accepted, rejections } = validateAttachments(
      attachments.map((a) => a.file),
      picked,
    );
    if (accepted.length > 0) {
      setAttachments((prev) => [
        ...prev,
        ...accepted.map((file) => ({ file, url: URL.createObjectURL(file) })),
      ]);
    }
    setAttachmentErrors(rejections);
  };

  const removeAttachment = (url: string) => {
    URL.revokeObjectURL(url);
    setAttachments((prev) => prev.filter((a) => a.url !== url));
    setAttachmentErrors([]);
  };

  useEffect(() => {
    if (!isEdit || !postId) return;
    fetchFreeBoardPostDetail(postId)
      .then((post) => {
        setTitle(post.title);
        setContent(post.content);
        setAuthorNickname(post.authorNickname);
      })
      .catch((err: unknown) =>
        setLoadError(err instanceof Error ? err.message : '게시글을 불러오지 못했습니다.'),
      )
      .finally(() => setLoading(false));
  }, [isEdit, postId]);

  const validate = () => {
    const next: Record<string, string> = {};
    const titleLength = title.trim().length;
    const contentLength = content.trim().length;
    if (titleLength < POST_TITLE_MIN_LENGTH || titleLength > POST_TITLE_MAX_LENGTH) {
      next.title = `제목은 ${POST_TITLE_MIN_LENGTH}자 이상 ${POST_TITLE_MAX_LENGTH}자 이하로 입력해주세요.`;
    }
    if (contentLength < POST_CONTENT_MIN_LENGTH || contentLength > POST_CONTENT_MAX_LENGTH) {
      next.content = `내용은 ${POST_CONTENT_MIN_LENGTH}자 이상 ${POST_CONTENT_MAX_LENGTH}자 이하로 입력해주세요.`;
    }
    setErrors(next);

    // 제목이 불충족이면 제목으로, 아니면(제목은 충족·내용만 불충족) 내용으로 스크롤한다.
    if (next.title) {
      scrollToId('free-title');
    } else if (next.content) {
      scrollToId('free-content');
    }

    return Object.keys(next).length === 0;
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!validate() || submitting) return;

    setSubmitting(true);
    try {
      if (isEdit && postId) {
         await updateFreeBoardPost(postId, {
           title: title.trim(),
           content: content.trim(),
           attachments: attachments.map((attachment) => attachment.file),
         });
        navigate(`/community/free/${postId}`);
      } else {
        const post = await createFreeBoardPost({
          title: title.trim(),
          content: content.trim(),
          authorNickname: user?.nickname ?? '익명',
          attachments: attachments.map((attachment) => attachment.file),
        });
        navigate(`/community/free/${post.id}`);
      }
    } catch (err) {
      setErrors({ form: err instanceof Error ? err.message : '등록에 실패했습니다.' });
    } finally {
      setSubmitting(false);
    }
  };

  if (isEdit && loading) return null;

  if (isEdit && loadError) {
    return (
      <Placeholder title={loadError}>
        <Link to="/community/free" className="font-semibold text-brand">
          자유게시판 목록으로 돌아가기 →
        </Link>
      </Placeholder>
    );
  }

  if (isEdit && user?.nickname !== authorNickname) {
    return (
      <Placeholder title="수정 권한이 없습니다.">
        작성자 본인 또는 관리자만 게시글을 수정할 수 있어요.
      </Placeholder>
    );
  }

  return (
    <div className="mx-auto max-w-[640px]">
      <PageHead
        title={isEdit ? '게시글 수정' : '게시글 작성'}
        desc={
          isEdit
            ? '내용을 수정하면 작성일이 지금 시각으로 갱신되고 목록 맨 위로 올라갑니다.'
            : '장보기 팁, 보관법, 요리 이야기를 자유롭게 남겨주세요.'
        }
      />

      <form onSubmit={handleSubmit} className="mt-8 flex flex-col gap-1.5" noValidate>
        <Field
          id="free-title"
          label="제목"
          type="text"
          maxLength={POST_TITLE_MAX_LENGTH}
          value={title}
          error={errors.title}
          counter={
            <CharacterCounter
              length={title.length}
              min={POST_TITLE_MIN_LENGTH}
              max={POST_TITLE_MAX_LENGTH}
            />
          }
          onChange={(e) => setTitle(e.target.value)}
        />

        <TextareaField
          id="free-content"
          label="내용"
          rows={10}
          maxLength={POST_CONTENT_MAX_LENGTH}
          value={content}
          error={errors.content}
          counter={
            <CharacterCounter
              length={content.length}
              min={POST_CONTENT_MIN_LENGTH}
              max={POST_CONTENT_MAX_LENGTH}
            />
          }
          onChange={(e) => setContent(e.target.value)}
        />

        <div className="mb-4 flex flex-col gap-1.5">
          <label className="text-[13.5px] font-semibold text-ink-2">첨부</label>
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept={ATTACHMENT_ACCEPT}
            className="hidden"
            onChange={handleFilesPicked}
          />
          {/* 박스 전체가 파일 선택 버튼이다 — div + onClick 이 아니라 button 으로 둬서
              키보드(Tab → Enter)로도 열 수 있게 한다 */}
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="flex w-full cursor-pointer flex-col items-center justify-center gap-2 rounded-[10px] border-[1.5px] border-dashed border-line-strong bg-surface px-6 py-10 text-center transition hover:border-brand hover:bg-surface-2 focus:outline-none focus-visible:border-brand focus-visible:ring-3 focus-visible:ring-brand-soft"
          >
            <Image size={28} weight="light" className="text-ink-decor" />
            <p className="text-[13px] text-ink-3">파일을 첨부합니다</p>
            <p className="text-[12px] text-ink-decor">
              {ATTACHMENT_EXTENSION_LABEL} / 개당 {MAX_ATTACHMENT_MB}MB 이하 / 최대{' '}
              {MAX_ATTACHMENT_COUNT}개
            </p>
          </button>

          {attachments.length > 0 && (
            <>
              <p className="mt-1 text-[12.5px] text-ink-3">
                {attachments.length} / {MAX_ATTACHMENT_COUNT}개 첨부됨
              </p>
              <ul className="mt-1 grid grid-cols-5 gap-2">
                {attachments.map((a) => (
                  <li key={a.url} className="relative">
                    <img
                      src={a.url}
                      alt={a.file.name}
                      className="aspect-square w-full rounded-lg border border-line object-cover"
                    />
                    <button
                      type="button"
                      onClick={() => removeAttachment(a.url)}
                      aria-label={`${a.file.name} 첨부 취소`}
                      className="absolute -right-1.5 -top-1.5 grid size-5 cursor-pointer place-items-center rounded-full bg-ink text-surface shadow-sm"
                    >
                      <X size={11} weight="bold" />
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}

          {attachmentErrors.map((message) => (
            <FieldError key={message} className="mt-1">
              {message}
            </FieldError>
          ))}
        </div>

        {errors.form && <FieldError className="mb-2">{errors.form}</FieldError>}

        <Button type="submit" block disabled={submitting} className="mt-4">
          {submitting ? '등록 중...' : isEdit ? '수정 완료' : '게시글 등록'}
        </Button>
      </form>

      <p className="mt-6 text-center text-sm text-ink-2">
        <Link
          to="/community/free"
          className="font-semibold text-brand underline underline-offset-[3px]"
        >
          ← 자유게시판으로 돌아가기
        </Link>
      </p>
    </div>
  );
}
