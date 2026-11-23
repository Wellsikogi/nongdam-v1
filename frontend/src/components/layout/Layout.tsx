import { Outlet } from 'react-router-dom';
import Header from './Header';
import Footer from './Footer';

export default function Layout() {
  return (
    <div className="flex min-h-full flex-col">
      <Header />
      {/* Header 가 fixed 로 떠 있으므로 그 높이만큼 상단 여백을 확보한다 */}
      <main className="flex-1 pt-[104px] pb-16">
        <div className="mx-auto max-w-[1120px] px-6">
          <Outlet />
        </div>
      </main>
      <Footer />
    </div>
  );
}
