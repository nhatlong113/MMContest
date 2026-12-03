import { LinkButton } from '../components/ui';

export function NotFound() {
  return (
    <div className="mx-auto max-w-md px-4 py-16 text-center">
      <h1 className="text-xl font-bold">Không tìm thấy trang</h1>
      <p className="mt-2 text-sm text-ink-mute">Đường dẫn này không có trong bản demo.</p>
      <div className="mt-4 flex justify-center">
        <LinkButton to="/" variant="primary" size="md">
          Về trang chủ
        </LinkButton>
      </div>
    </div>
  );
}
