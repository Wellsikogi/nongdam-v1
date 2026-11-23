import { Link } from 'react-router-dom';
import { Placeholder } from '../components/ui/Section';

export default function NotFoundPage() {
  return (
    <div className="py-10">
      <Placeholder title="페이지를 찾을 수 없습니다. (404)">
        <Link to="/" className="font-semibold text-brand">
          메인으로 돌아가기 →
        </Link>
      </Placeholder>
    </div>
  );
}
