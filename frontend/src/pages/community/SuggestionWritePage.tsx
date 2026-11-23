import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import type { SuggestionCategory } from '../../types';
import { createSuggestion } from '../../api/suggestions';
import { SUGGESTION_CATEGORY_META } from '../../lib/suggestion';
import { useAuth } from '../../context/AuthContext';
import Button from '../../components/ui/Button';
import Field, { FieldError, SelectField, TextareaField } from '../../components/ui/Field';
import CharacterCounter from '../../components/common/CharacterCounter';
import { PageHead } from '../../components/ui/Section';
import {
  POST_CONTENT_MAX_LENGTH,
  POST_CONTENT_MIN_LENGTH,
  POST_TITLE_MAX_LENGTH,
  POST_TITLE_MIN_LENGTH,
} from '../../lib/board';

const CATEGORY_OPTIONS: { value: SuggestionCategory; label: string }[] = (
  Object.entries(SUGGESTION_CATEGORY_META) as [SuggestionCategory, { label: string }][]
).map(([value, meta]) => ({ value, label: meta.label }));

/**
 * 건의게시판 글쓰기 — MVP 스펙(제목 · 카테고리 · 내용)만 구현한다.
 * TODO(예정): 첨부파일 · 비밀글 여부는 BE 연동 후 구현 (docs/community/SUGGESTION_BOARD_BE_SPEC.md 참고)
 */
export default function SuggestionWritePage() {
  const navigate = useNavigate();
  const { user } = useAuth();

  const [title, setTitle] = useState('');
  const [category, setCategory] = useState<SuggestionCategory | ''>('');
  const [content, setContent] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);

  const validate = () => {
    const next: Record<string, string> = {};
    const titleLength = title.trim().length;
    const contentLength = content.trim().length;
    if (titleLength < POST_TITLE_MIN_LENGTH || titleLength > POST_TITLE_MAX_LENGTH) {
      next.title = `제목은 ${POST_TITLE_MIN_LENGTH}자 이상 ${POST_TITLE_MAX_LENGTH}자 이하로 입력해주세요.`;
    }
    if (!category) next.category = '카테고리를 선택해주세요.';
    if (contentLength < POST_CONTENT_MIN_LENGTH || contentLength > POST_CONTENT_MAX_LENGTH) {
      next.content = `내용은 ${POST_CONTENT_MIN_LENGTH}자 이상 ${POST_CONTENT_MAX_LENGTH}자 이하로 입력해주세요.`;
    }
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!validate() || loading || !category) return;

    setLoading(true);
    try {
      const post = await createSuggestion({
        title: title.trim(),
        content: content.trim(),
        category,
        authorNickname: user?.nickname ?? '익명',
      });
      navigate(`/community/suggestions/${post.id}`);
    } catch (err) {
      setErrors({ form: err instanceof Error ? err.message : '등록에 실패했습니다.' });
    } finally {
      setLoading(false);
    }
  };

  return (
    <>
      <div className="mx-auto max-w-[640px]">
        <PageHead title="건의 작성" desc="서비스 개선 아이디어와 불편한 점을 자유롭게 남겨주세요." />

        <form onSubmit={handleSubmit} className="mt-8 flex flex-col gap-1.5" noValidate>
          <Field
            id="suggestion-title"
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

          <SelectField
            id="suggestion-category"
            label="카테고리"
            value={category}
            error={errors.category}
            helper={category ? SUGGESTION_CATEGORY_META[category].description : undefined}
            onChange={(e) => setCategory(e.target.value as SuggestionCategory)}
          >
            <option value="" disabled>
              카테고리를 선택하세요
            </option>
            {CATEGORY_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </SelectField>

          <TextareaField
            id="suggestion-content"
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

          {errors.form && <FieldError className="mb-2">{errors.form}</FieldError>}

          <Button type="submit" block disabled={loading} className="mt-4">
            {loading ? '등록 중...' : '건의 등록'}
          </Button>
        </form>

        <p className="mt-6 text-center text-sm text-ink-2">
          <Link
            to="/community/suggestions"
            className="font-semibold text-brand underline underline-offset-[3px]"
          >
            ← 건의게시판으로 돌아가기
          </Link>
        </p>
      </div>
    </>
  );
}
