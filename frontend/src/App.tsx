import { Routes, Route } from 'react-router-dom';
import SmoothScroll from './components/SmoothScroll';
import ScrollRestoration from './components/ScrollRestoration';
import Layout from './components/layout/Layout';
import HomePage from './pages/home/HomePage';
import LoginPage from './pages/auth/LoginPage';
import SignupPage from './pages/auth/SignupPage';
import PasswordResetPage from './pages/auth/PasswordResetPage';
import OAuthCallbackPage from './pages/auth/OAuthCallbackPage';
import PricePage from './pages/price/PricePage';
import PriceDetailPage from './pages/price/PriceDetailPage';
import FreeBoardPage from './pages/community/FreeBoardPage';
import FreeBoardWritePage from './pages/community/FreeBoardWritePage';
import FreeBoardDetailPage from './pages/community/FreeBoardDetailPage';
import SuggestionBoardPage from './pages/community/SuggestionBoardPage';
import SuggestionWritePage from './pages/community/SuggestionWritePage';
import SuggestionDetailPage from './pages/community/SuggestionDetailPage';
import MyPage from './pages/mypage/MyPage';
import ReportAdminPage from './pages/admin/ReportAdminPage';
import AdminRoute from './components/common/AdminRoute';
import AboutPage from './pages/about/AboutPage';
import RecipePage from './pages/recipe/RecipePage';
import RecipeDetailPage from './pages/recipe/RecipeDetailPage';
import AllRecipesPage from './pages/recipe/AllRecipesPage';
import RecipeReviewPage from './pages/admin/RecipeReviewPage';
import StaplePricePage from './pages/admin/StaplePricePage';
import AdminHomePage from './pages/admin/AdminHomePage';
import NotFoundPage from './pages/NotFoundPage';

/**
 * 라우트 구조
 *  - /login, /signup, /password-reset : 헤더/푸터 없는 전체 화면
 *  - 그 외 : 공통 Layout(헤더 + 푸터) 아래에 렌더링
 *
 * SmoothScroll 은 라우트와 무관하게 window 스크롤 자체를 다루므로
 * 라우트 트리 밖, 최상단에 한 번만 마운트한다.
 */
export default function App() {
  return (
    <>
      <SmoothScroll />
      <ScrollRestoration />
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/signup" element={<SignupPage />} />
        <Route path="/password-reset" element={<PasswordResetPage />} />
        <Route path="/oauth/callback" element={<OAuthCallbackPage />} />

        <Route element={<Layout />}>
          <Route path="/" element={<HomePage />} />
          <Route path="/about" element={<AboutPage />} />
          <Route path="/prices" element={<PricePage />} />
          <Route path="/prices/:itemId" element={<PriceDetailPage />} />
          <Route path="/recipes" element={<RecipePage />} />
          {/* 임시 — 시드된 레시피 전체를 훑어보는 화면. 정식 화면이 생기면 뺀다. */}
          <Route path="/recipes/all" element={<AllRecipesPage />} />
          <Route path="/recipes/:recipeId" element={<RecipeDetailPage />} />
          {/* 관리자 화면은 전부 AdminRoute 로 감싼다 — 권한 검사는 서버(/api/v1/admin/** →
              ROLE_ADMIN)가 하고, 가드는 잘못 들어온 사용자에게 "왜 안 되는지"를 설명한다.
              진입은 헤더의 '관리자' 메뉴 → /admin 허브 → 각 도구 (docs/ADMIN_ACCOUNT_DESIGN.md). */}
          <Route
            path="/admin"
            element={
              <AdminRoute>
                <AdminHomePage />
              </AdminRoute>
            }
          />
          <Route
            path="/admin/recipes"
            element={
              <AdminRoute>
                <RecipeReviewPage />
              </AdminRoute>
            }
          />
          <Route
            path="/admin/staples"
            element={
              <AdminRoute>
                <StaplePricePage />
              </AdminRoute>
            }
          />
          <Route path="/community/free" element={<FreeBoardPage />} />
          <Route path="/community/free/write" element={<FreeBoardWritePage />} />
          <Route path="/community/free/:postId/edit" element={<FreeBoardWritePage />} />
          <Route path="/community/free/:postId" element={<FreeBoardDetailPage />} />
          <Route
            path="/community/suggestions"
            element={<SuggestionBoardPage />}
          />
          <Route
            path="/community/suggestions/write"
            element={<SuggestionWritePage />}
          />
          <Route
            path="/community/suggestions/:suggestionId"
            element={<SuggestionDetailPage />}
          />
          <Route path="/mypage" element={<MyPage />} />
          <Route
            path="/admin/reports"
            element={
              <AdminRoute>
                <ReportAdminPage />
              </AdminRoute>
            }
          />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </>
  );
}
