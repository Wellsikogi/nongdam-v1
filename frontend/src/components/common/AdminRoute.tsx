import type { ReactNode } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { Placeholder } from '../ui/Section';

/**
 * 관리자 전용 라우트 가드.
 *
 * 비로그인은 로그인 화면으로 보내고(돌아올 경로를 state 에 실어둔다),
 * 로그인했지만 권한이 없으면 **이동시키지 않고 안내만** 한다 —
 * 없는 페이지로 튕기면 "왜 안 되는지"를 알 수 없다.
 *
 * 화면을 가리는 것과 별개로 서버도 `/api/v1/admin/**` 을 ROLE_ADMIN 으로 막고 있다.
 * 이 가드는 어디까지나 잘못 들어온 사용자에게 설명해 주기 위한 것이다.
 */
export default function AdminRoute({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const location = useLocation();

  if (!user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  if (user.role !== 'ADMIN') {
    return (
      <Placeholder title="관리자만 볼 수 있는 화면입니다">
        <p className="mt-1">
          이 페이지는 관리자 계정에서만 열 수 있어요. 관리자 권한은 운영진이 계정에 직접 부여합니다.
        </p>
        <Link to="/" className="mt-2 inline-block font-semibold text-brand">
          홈으로 돌아가기 →
        </Link>
      </Placeholder>
    );
  }

  return <>{children}</>;
}
