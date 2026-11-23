import type { MouseEvent } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { scrollToId } from '../../lib/lenisInstance';
import type { ToastPayload } from '../../context/ToastContext';

/**
 * 하단 중앙 안내 토스트. actionTo 가 "/#id" 형태(같은 페이지 안 앵커)면 이미 그
 * 페이지라 스크롤만 하고, 아니면 그 경로로 이동한 뒤(해당 페이지가 자체적으로
 * 해시를 보고 스크롤한다 — 홈의 #favorites 처럼) 앵커를 반영한다.
 *
 * 액션은 없어도 된다 — 내 정보 변경처럼 이미 결과가 보이는 화면이면 오른쪽
 * 링크를 비우고 문구만 띄운다.
 */
export default function ToastViewport({
  toast,
  onDismiss,
}: {
  toast: ToastPayload | null;
  onDismiss: () => void;
}) {
  const navigate = useNavigate();
  const location = useLocation();

  if (!toast) return null;

  const { actionTo, actionLabel } = toast;
  const isHashLink = actionTo?.startsWith('/#') ?? false;
  const hashId = isHashLink && actionTo ? actionTo.slice(2) : '';

  const handleAction = (e: MouseEvent) => {
    if (!actionTo) return;
    e.preventDefault();
    onDismiss();
    if (isHashLink && location.pathname === '/') {
      scrollToId(hashId);
    } else {
      navigate(actionTo);
    }
  };

  return (
    <div role="status" className="fixed inset-x-0 bottom-6 z-50 flex justify-center px-4">
      <div
        className="flex w-full max-w-[560px] items-center justify-between gap-4 rounded-2xl px-5 py-3.5 shadow-lift"
        style={{ backgroundColor: '#F5EFE3' }}
      >
        <div className="flex min-w-0 items-center gap-2.5">
          {toast.icon}
          <span className="truncate text-[13.5px] font-semibold text-ink">{toast.message}</span>
        </div>
        {actionTo && actionLabel && (
          <Link
            to={actionTo}
            onClick={handleAction}
            className="shrink-0 text-[13.5px] font-bold text-brand hover:text-brand-hover"
          >
            {actionLabel}
          </Link>
        )}
      </div>
    </div>
  );
}
