import { useEffect, useState } from 'react';
import { Gavel } from '@phosphor-icons/react';
import type { AdminReport, SanctionInput } from '../../types';
import { SANCTION_LIMITS, TARGET_TYPE_LABELS } from '../../lib/report';
import Button from '../ui/Button';
import { FieldError } from '../ui/Field';
import { cn } from '../../lib/cn';

interface SanctionModalProps {
  report: AdminReport;
  onClose: () => void;
  onSubmit: (input: SanctionInput) => Promise<void>;
}

/** 숫자 입력을 범위 안으로 가둔다 — 빈 문자열은 최솟값으로 본다 */
const clampDays = (raw: string, min: number, max: number): number => {
  const parsed = Number.parseInt(raw, 10);
  if (Number.isNaN(parsed)) return min;
  return Math.min(Math.max(parsed, min), max);
};

/**
 * 제재 모달 — 작성자 계정 정지 + (선택) 최근 콘텐츠 일괄 삭제.
 *
 * 콘텐츠 삭제는 범위가 넓어 실수하기 쉽다. 기본값을 "삭제 안 함(0일)"으로 두고,
 * 켰을 때만 기간과 대상(게시글/댓글)을 고르게 한다.
 * 입력 범위는 서버 검증과 같은 1~365 / 0~365 로 막는다.
 */
export default function SanctionModal({ report, onClose, onSubmit }: SanctionModalProps) {
  const [suspensionDays, setSuspensionDays] = useState(7);
  const [deleteContent, setDeleteContent] = useState(false);
  const [contentDeletionDays, setContentDeletionDays] = useState(7);
  const [deletePosts, setDeletePosts] = useState(true);
  const [deleteComments, setDeleteComments] = useState(false);
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  // 삭제 대상을 둘 다 끄면 기간만 남아 아무것도 지워지지 않는다 — 미리 막는다.
  const noDeletionTarget = deleteContent && !deletePosts && !deleteComments;

  const handleSubmit = async () => {
    if (submitting || noDeletionTarget) return;
    setSubmitting(true);
    setError('');
    try {
      await onSubmit({
        suspensionDays,
        contentDeletionDays: deleteContent ? contentDeletionDays : 0,
        deletePosts: deleteContent && deletePosts,
        deleteComments: deleteContent && deleteComments,
        ...(reason.trim() ? { reason: reason.trim() } : {}),
      });
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : '제재 처리에 실패했습니다.');
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="sanction-modal-title"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="max-h-[90vh] w-full max-w-md overflow-y-auto rounded-2xl bg-surface p-6 shadow-xl">
        <div className="flex items-center gap-2.5 text-up-ink">
          <Gavel size={26} weight="fill" />
          <h3 id="sanction-modal-title" className="text-[18px] font-bold">
            작성자 제재
          </h3>
        </div>

        <p className="mt-3 rounded-lg bg-surface-2 px-3 py-2 text-[13.5px] text-ink-2">
          신고 #{report.reportId} · {TARGET_TYPE_LABELS[report.targetType]} {report.targetId} 의 작성자
        </p>

        <div className="mt-4 flex flex-col gap-1.5">
          <label htmlFor="suspension-days" className="text-[13.5px] font-semibold text-ink-2">
            정지 기간 (일)
          </label>
          <input
            id="suspension-days"
            type="number"
            min={SANCTION_LIMITS.suspensionMin}
            max={SANCTION_LIMITS.suspensionMax}
            value={suspensionDays}
            onChange={(e) =>
              setSuspensionDays(
                clampDays(
                  e.target.value,
                  SANCTION_LIMITS.suspensionMin,
                  SANCTION_LIMITS.suspensionMax,
                ),
              )
            }
            className="w-full rounded-[10px] border border-line-strong bg-surface px-3.5 py-3 text-[15px] text-ink outline-none transition focus:border-brand focus:ring-3 focus:ring-brand-soft"
          />
          <p className="text-[12.5px] text-ink-3">
            {SANCTION_LIMITS.suspensionMin}~{SANCTION_LIMITS.suspensionMax}일. 정지된 계정은 로그인이 차단됩니다.
          </p>
        </div>

        <label className="mt-4 flex cursor-pointer items-start gap-3 rounded-[10px] border border-line-strong px-3.5 py-2.5 transition-colors hover:bg-surface-2">
          <input
            type="checkbox"
            checked={deleteContent}
            onChange={(e) => setDeleteContent(e.target.checked)}
            className="mt-1 accent-[var(--ui-brand)]"
          />
          <span>
            <b className="block text-[14px] font-semibold text-ink">최근 작성 콘텐츠도 함께 삭제</b>
            <span className="text-[12.5px] text-ink-3">
              신고된 글 하나가 아니라, 해당 기간에 쓴 글·댓글이 모두 삭제됩니다.
            </span>
          </span>
        </label>

        {deleteContent && (
          <div className="mt-3 rounded-[10px] border border-up/30 bg-up-soft p-3.5">
            <div className="flex flex-col gap-1.5">
              <label
                htmlFor="content-deletion-days"
                className="text-[13.5px] font-semibold text-ink-2"
              >
                삭제 기간 (일)
              </label>
              <input
                id="content-deletion-days"
                type="number"
                min={SANCTION_LIMITS.contentDeletionMin}
                max={SANCTION_LIMITS.contentDeletionMax}
                value={contentDeletionDays}
                onChange={(e) =>
                  setContentDeletionDays(
                    clampDays(
                      e.target.value,
                      SANCTION_LIMITS.contentDeletionMin,
                      SANCTION_LIMITS.contentDeletionMax,
                    ),
                  )
                }
                className="w-full rounded-[10px] border border-line-strong bg-surface px-3.5 py-2.5 text-[15px] text-ink outline-none transition focus:border-brand focus:ring-3 focus:ring-brand-soft"
              />
              <p className="text-[12.5px] text-ink-3">
                최근 {contentDeletionDays}일 이내에 작성한 콘텐츠가 대상입니다 (최대{' '}
                {SANCTION_LIMITS.contentDeletionMax}일).
              </p>
            </div>

            <div className="mt-2.5 flex gap-4">
              <label className="flex cursor-pointer items-center gap-2 text-[13.5px] text-ink-2">
                <input
                  type="checkbox"
                  checked={deletePosts}
                  onChange={(e) => setDeletePosts(e.target.checked)}
                  className="accent-[var(--ui-brand)]"
                />
                게시글
              </label>
              <label className="flex cursor-pointer items-center gap-2 text-[13.5px] text-ink-2">
                <input
                  type="checkbox"
                  checked={deleteComments}
                  onChange={(e) => setDeleteComments(e.target.checked)}
                  className="accent-[var(--ui-brand)]"
                />
                댓글
              </label>
            </div>

            {noDeletionTarget && (
              <FieldError className="mt-2">
                게시글 또는 댓글 중 하나 이상을 선택해주세요.
              </FieldError>
            )}

            <p className="mt-2.5 text-[12.5px] font-semibold text-up-ink">
              삭제된 콘텐츠는 복구할 수 없습니다.
            </p>
          </div>
        )}

        <div className="mt-4 flex flex-col gap-1.5">
          <label htmlFor="sanction-reason" className="text-[13.5px] font-semibold text-ink-2">
            제재 사유 <span className="font-normal text-ink-3">(선택)</span>
          </label>
          <textarea
            id="sanction-reason"
            rows={2}
            maxLength={SANCTION_LIMITS.reasonMaxLength}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="예: 반복적인 스팸 게시글 작성"
            className="w-full resize-none rounded-[10px] border border-line-strong bg-surface px-3.5 py-3 text-[14px] text-ink outline-none transition placeholder:text-ink-decor focus:border-brand focus:ring-3 focus:ring-brand-soft"
          />
        </div>

        {error && <FieldError className="mt-2">{error}</FieldError>}

        <div className="mt-5 flex justify-end gap-2.5">
          <Button variant="outline" disabled={submitting} onClick={onClose}>
            취소
          </Button>
          <Button
            disabled={submitting || noDeletionTarget}
            onClick={handleSubmit}
            className={cn('bg-up text-white hover:bg-up-ink')}
          >
            {submitting ? '처리 중...' : '제재 적용'}
          </Button>
        </div>
      </div>
    </div>
  );
}
