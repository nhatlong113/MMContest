import { useMutation, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { api, qk } from '../../api/endpoints';
import type { MerchantItem } from '../../api/types';
import { useToast } from '../../components/Toast';
import { Badge, Button, Card, Checkbox, ErrorBox, Field, IntInput, PageTitle, PhaseNotice, Spinner } from '../../components/ui';
import { useClock } from '../../hooks/clock';
import { formatMoney } from '../../lib/format';

/** UC-M02: prices and pre-order capacity per item, editable only at P0. */
export function ItemSettingsPage() {
  const { clock } = useClock();
  const editable = clock.phase === 'P0';
  const items = useQuery({ queryKey: qk.items, queryFn: ({ signal }) => api.items(signal) });
  const settings = useQuery({ queryKey: qk.merchantSettings, queryFn: ({ signal }) => api.merchantSettings(signal) });
  const toast = useToast();
  const saveMerchant = useMutation({
    mutationFn: (v: boolean) => api.patchMerchantSettings({ auto_standalone_if_unconfirmed: v }),
    onSuccess: () => toast.show({ tone: 'success', title: 'Đã lưu cài đặt quán' }),
  });

  return (
    <div className="space-y-4">
      <PageTitle title="Cài đặt món & giá" description="Giá niêm yết p, giá đặt trước p_pre, giá sàn giờ vàng f, sức chứa đặt trước mỗi ngày." />
      {!editable && <PhaseNotice>Chỉ sửa được ở P0 (trước khi dự báo và nhu cầu nguyên liệu được tính lúc 19:00). Đang ở {clock.phase}: chỉ xem.</PhaseNotice>}
      {items.isPending && <Spinner />}
      {items.error && <ErrorBox error={items.error} onRetry={() => void items.refetch()} />}
      {items.data && (
        <>
          <p className="text-sm text-ink-mute">
            Sức nấu tối đa: <strong className="text-ink">{items.data.daily_cook_capacity} suất/ngày</strong>. Tổng sức chứa đặt trước:{' '}
            <strong className="text-ink">{items.data.items.reduce((s, i) => s + i.preorder_capacity, 0)} suất</strong>.
          </p>
          {items.data.items.map((it) => (
            <ItemForm key={`${it.item_id}:${it.list_price_vnd}:${it.preorder_price_vnd}:${it.floor_price_vnd}:${it.preorder_capacity}:${String(it.golden_hour_enabled)}`} item={it} editable={editable} />
          ))}
        </>
      )}
      <Card title="Cài đặt quán">
        {settings.isPending && <Spinner />}
        {settings.error && <ErrorBox error={settings.error} />}
        {settings.data && (
          <Checkbox
            id="auto-standalone"
            disabled={!editable || saveMerchant.isPending}
            checked={settings.data.auto_standalone_if_unconfirmed}
            onChange={(v) => saveMerchant.mutate(v)}
            label="Tự mua riêng theo đề xuất nếu đến 20:00 tôi chưa chọn (mặc định tắt: hệ thống không tự đặt hàng thay quán, chỉ gửi danh sách đi chợ)."
          />
        )}
        {saveMerchant.error && <div className="mt-2"><ErrorBox error={saveMerchant.error} /></div>}
      </Card>
    </div>
  );
}

function ItemForm({ item, editable }: { item: MerchantItem; editable: boolean }) {
  const toast = useToast();
  const [p, setP] = useState<number | null>(item.list_price_vnd);
  const [pPre, setPPre] = useState<number | null>(item.preorder_price_vnd);
  const [f, setF] = useState<number | null>(item.floor_price_vnd);
  const [cap, setCap] = useState<number | null>(item.preorder_capacity);
  const [gh, setGh] = useState(item.golden_hour_enabled);
  const save = useMutation({
    mutationFn: () =>
      api.patchItemSettings(item.item_id, {
        list_price_vnd: p ?? 0,
        preorder_price_vnd: pPre ?? 0,
        floor_price_vnd: f ?? 0,
        preorder_capacity: cap ?? 0,
        golden_hour_enabled: gh,
      }),
    onSuccess: () => toast.show({ tone: 'success', title: `Đã lưu cài đặt “${item.name}”` }),
  });

  // BR-01 / BR-07 hints for immediate feedback (the server re-checks everything).
  const errP = p === null || p <= 0 ? 'Giá niêm yết phải > 0' : null;
  const errPre = pPre === null || pPre <= 0 || (p !== null && pPre > p) ? 'Cần 0 < giá đặt trước ≤ giá niêm yết' : null;
  const errF = f === null || f <= 0 || (p !== null && f > p) ? 'Cần 0 < giá sàn ≤ giá niêm yết' : null;
  const errCap = cap === null || cap < item.preorders_received ? `Không nhỏ hơn số suất đã nhận (${item.preorders_received})` : null;
  const dirty =
    p !== item.list_price_vnd ||
    pPre !== item.preorder_price_vnd ||
    f !== item.floor_price_vnd ||
    cap !== item.preorder_capacity ||
    gh !== item.golden_hour_enabled;
  const id = item.item_id;

  return (
    <Card
      title={item.name}
      subtitle={item.description}
      actions={item.golden_hour_eligible ? <Badge tone="ok">đủ điều kiện giờ vàng</Badge> : <Badge>không mở giờ vàng</Badge>}
    >
      <div className="grid grid-cols-2 gap-3">
        <Field htmlFor={`${id}-p`} label="Giá niêm yết (đ)" error={editable ? errP : null} hint={p !== null ? formatMoney(p) : undefined}>
          <IntInput id={`${id}-p`} value={p} onChange={setP} min={1} disabled={!editable} invalid={editable && !!errP} />
        </Field>
        <Field htmlFor={`${id}-pre`} label="Giá đặt trước (đ)" error={editable ? errPre : null} hint={pPre !== null ? formatMoney(pPre) : undefined}>
          <IntInput id={`${id}-pre`} value={pPre} onChange={setPPre} min={1} disabled={!editable} invalid={editable && !!errPre} />
        </Field>
        <Field htmlFor={`${id}-f`} label="Giá sàn giờ vàng (đ)" error={editable ? errF : null} hint={f !== null ? formatMoney(f) : undefined}>
          <IntInput id={`${id}-f`} value={f} onChange={setF} min={1} disabled={!editable} invalid={editable && !!errF} />
        </Field>
        <Field htmlFor={`${id}-cap`} label="Sức chứa đặt trước/ngày" error={editable ? errCap : null} hint={`Đã nhận: ${item.preorders_received} suất`}>
          <IntInput id={`${id}-cap`} value={cap} onChange={setCap} min={item.preorders_received} disabled={!editable} invalid={editable && !!errCap} />
        </Field>
      </div>
      <div className="mt-3">
        <Checkbox id={`${id}-gh`} checked={gh} onChange={setGh} disabled={!editable} label="Cho phép mở giờ vàng cho món này" />
      </div>
      {save.error && <div className="mt-2"><ErrorBox error={save.error} /></div>}
      {editable && (
        <div className="mt-3 flex justify-end">
          <Button size="sm" loading={save.isPending} disabled={!dirty || !!(errP || errPre || errF || errCap)} onClick={() => save.mutate()}>
            Lưu
          </Button>
        </div>
      )}
      <p className="mt-2 text-xs text-ink-mute">Đổi giá không ảnh hưởng suất đã đặt (giữ giá lúc đặt). Thời hạn giữ món do hệ thống quy định theo loại món.</p>
    </Card>
  );
}
