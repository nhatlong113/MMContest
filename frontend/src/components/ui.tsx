import { AlertTriangle, CheckCircle2, ChevronDown, Clock3, Info, Loader2, XCircle } from 'lucide-react';
import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { useId } from 'react';
import { Link } from 'react-router-dom';
import { CONFLICT_REASON_VI, describeError, isApiError } from '../api/errors';
import { formatDate, formatMoney } from '../lib/format';

export function cx(...parts: (string | number | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(' ');
}

// ------------------------------------------------------------------------------------------------ Button
type Variant = 'primary' | 'secondary' | 'ghost' | 'ghostDanger' | 'danger' | 'ok' | 'inverse';

const VARIANTS: Record<Variant, string> = {
  primary: 'bg-brand-600 text-white hover:bg-brand-700 disabled:bg-brand-300',
  secondary: 'bg-white text-ink border border-ink-line hover:bg-ink-surface disabled:text-ink-mute',
  ghost: 'text-brand-700 hover:bg-brand-50 disabled:text-ink-mute',
  ghostDanger: 'text-red-700 hover:bg-red-50 disabled:text-ink-mute',
  danger: 'bg-white text-red-700 border border-red-200 hover:bg-red-50 disabled:text-red-300',
  ok: 'bg-ok-600 text-white hover:bg-ok-700 disabled:bg-ok-200',
  /** On a dark brand surface. */
  inverse: 'bg-white text-brand-700 shadow-sm hover:bg-brand-50 disabled:text-brand-300 focus-visible:outline-white',
};

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: 'sm' | 'md';
  loading?: boolean;
  icon?: ReactNode;
}

export function buttonClasses(variant: Variant = 'primary', size: 'sm' | 'md' = 'md', className?: string): string {
  return cx(
    'inline-flex items-center justify-center gap-1.5 rounded-xl font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600 disabled:cursor-not-allowed',
    size === 'sm' ? 'min-h-[36px] px-3 text-sm' : 'min-h-[44px] px-4 text-[15px]',
    VARIANTS[variant],
    className,
  );
}

export function Button({ variant = 'primary', size = 'md', loading, icon, className, children, disabled, ...rest }: ButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={buttonClasses(variant, size, className)}
    >
      {loading ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  );
}

/** Router link styled as a button (no nested interactive elements). */
export function LinkButton({
  to,
  variant = 'secondary',
  size = 'sm',
  icon,
  children,
  className,
}: {
  to: string;
  variant?: Variant;
  size?: 'sm' | 'md';
  icon?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <Link to={to} className={buttonClasses(variant, size, className)}>
      {icon}
      {children}
    </Link>
  );
}

// ------------------------------------------------------------------------------------------------ Card / Section
export function Card({
  title,
  subtitle,
  actions,
  children,
  className,
  as: Tag = 'section',
  tone = 'default',
}: {
  title?: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  children?: ReactNode;
  className?: string;
  as?: 'section' | 'div' | 'article';
  tone?: 'default' | 'brand' | 'muted';
}) {
  const headingId = useId();
  return (
    <Tag
      aria-labelledby={title ? headingId : undefined}
      className={cx(
        'rounded-2xl border p-4 shadow-sm',
        tone === 'brand' ? 'border-brand-200 bg-brand-50' : tone === 'muted' ? 'border-ink-line bg-ink-surface' : 'border-ink-line bg-white',
        className,
      )}
    >
      {(title || actions) && (
        <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            {title && (
              <h2 id={headingId} className="text-base font-semibold text-ink">
                {title}
              </h2>
            )}
            {subtitle && <p className="mt-0.5 text-sm text-ink-mute">{subtitle}</p>}
          </div>
          {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
        </div>
      )}
      {children}
    </Tag>
  );
}

export function PageTitle({ title, description, children }: { title: string; description?: ReactNode; children?: ReactNode }) {
  return (
    <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
      <div className="min-w-0">
        <h1 className="text-xl font-bold text-ink">{title}</h1>
        {description && <p className="mt-0.5 text-sm text-ink-mute">{description}</p>}
      </div>
      {children}
    </div>
  );
}

/** Collapsible block for secondary detail ("Chi tiết", "Vì sao?"): closed by default, native <details>. */
export function Details({
  summary,
  children,
  defaultOpen,
  className,
}: {
  summary: ReactNode;
  children: ReactNode;
  defaultOpen?: boolean;
  className?: string;
}) {
  return (
    <details className={cx('group rounded-xl border border-ink-line bg-white', className)} open={defaultOpen}>
      <summary className="flex min-h-[40px] cursor-pointer list-none items-center justify-between gap-2 rounded-xl px-3 py-2 text-sm font-medium text-ink hover:bg-ink-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-600 [&::-webkit-details-marker]:hidden">
        <span className="min-w-0">{summary}</span>
        <ChevronDown className="h-4 w-4 shrink-0 text-ink-mute transition-transform group-open:rotate-180" aria-hidden />
      </summary>
      <div className="border-t border-ink-line px-3 py-3">{children}</div>
    </details>
  );
}

/** One-line "not now" hint for a feature that opens in another phase (e.g. "Mở lúc 16:00"). */
export function PhaseHint({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <p role="note" className={cx('flex items-center gap-2 rounded-xl bg-ink-surface px-3 py-2 text-sm text-ink-mute', className)}>
      <Clock3 className="h-4 w-4 shrink-0" aria-hidden />
      <span className="min-w-0">{children}</span>
    </p>
  );
}

/** Segmented single choice (radio group semantics). */
export function Segmented<T extends string | number>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
}) {
  const name = useId();
  return (
    <fieldset className="min-w-0">
      <legend className="mb-1 text-xs font-medium text-ink-mute">{label}</legend>
      <div className="inline-flex rounded-xl border border-ink-line bg-ink-surface p-0.5">
        {options.map((o) => {
          const checked = o.value === value;
          return (
            <label
              key={String(o.value)}
              className={cx(
                'flex min-h-[36px] cursor-pointer items-center rounded-[10px] px-3 text-sm font-medium has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-brand-600',
                checked ? 'bg-white text-brand-700 shadow-sm' : 'text-ink-mute hover:text-ink',
              )}
            >
              <input type="radio" name={name} className="sr-only" checked={checked} onChange={() => onChange(o.value)} />
              {o.label}
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

// ------------------------------------------------------------------------------------------------ Badges & labels
type Tone = 'neutral' | 'brand' | 'ok' | 'warn' | 'danger' | 'info';
const TONES: Record<Tone, string> = {
  neutral: 'bg-ink-surface text-ink-mute border-ink-line',
  brand: 'bg-brand-50 text-brand-700 border-brand-200',
  ok: 'bg-ok-50 text-ok-700 border-ok-200',
  warn: 'bg-warn-50 text-warn-700 border-warn-200',
  danger: 'bg-red-50 text-red-700 border-red-200',
  info: 'bg-blue-50 text-blue-700 border-blue-200',
};

export function Badge({ tone = 'neutral', children, className }: { tone?: Tone; children: ReactNode; className?: string }) {
  return (
    <span className={cx('inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-medium', TONES[tone], className)}>
      {children}
    </span>
  );
}

/** "mô phỏng" tag for every simulated KPI (Q4). */
export function SimTag({ text = 'mô phỏng' }: { text?: string }) {
  return (
    <span className="ml-1 inline-flex items-center rounded border border-dashed border-ink-mute/40 px-1 text-[10px] font-medium uppercase tracking-wide text-ink-mute">
      {text}
    </span>
  );
}

export function FallbackTag({ show }: { show: boolean }) {
  if (!show) return null;
  return (
    <Badge tone="warn" className="ml-1">
      chế độ dự phòng
    </Badge>
  );
}

export function Money({ vnd, className, strike }: { vnd: number | null | undefined; className?: string; strike?: boolean }) {
  if (vnd === null || vnd === undefined) return <span className={className}>—</span>;
  return <span className={cx('tabular-nums', strike && 'text-ink-mute line-through', className)}>{formatMoney(vnd)}</span>;
}

// ------------------------------------------------------------------------------------------------ Alerts / states
const ALERT: Record<'info' | 'warn' | 'error' | 'success', { cls: string; Icon: typeof Info }> = {
  info: { cls: 'border-blue-200 bg-blue-50 text-blue-900', Icon: Info },
  warn: { cls: 'border-warn-200 bg-warn-50 text-warn-700', Icon: AlertTriangle },
  error: { cls: 'border-red-200 bg-red-50 text-red-800', Icon: XCircle },
  success: { cls: 'border-ok-200 bg-ok-50 text-ok-700', Icon: CheckCircle2 },
};

export function Alert({
  tone = 'info',
  title,
  children,
  className,
  action,
}: {
  tone?: keyof typeof ALERT;
  title?: ReactNode;
  children?: ReactNode;
  className?: string;
  action?: ReactNode;
}) {
  const { cls, Icon } = ALERT[tone];
  return (
    <div role={tone === 'error' ? 'alert' : 'status'} className={cx('flex gap-2 rounded-xl border p-3 text-sm', cls, className)}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <div className="min-w-0 flex-1">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className={cx(title ? 'mt-0.5' : undefined)}>{children}</div>}
        {action && <div className="mt-2">{action}</div>}
      </div>
    </div>
  );
}

/** Error box: Vietnamese message + every violation / conflict the server listed. */
export function ErrorBox({ error, title, onRetry }: { error: unknown; title?: string; onRetry?: () => void }) {
  if (!error) return null;
  const violations = isApiError(error) ? (error.details?.violations ?? []) : [];
  const conflicts = isApiError(error) ? (error.details?.conflicts ?? []) : [];
  return (
    <Alert
      tone="error"
      title={title}
      action={
        onRetry ? (
          <Button size="sm" variant="secondary" onClick={onRetry}>
            Thử lại
          </Button>
        ) : undefined
      }
    >
      <p>{describeError(error)}</p>
      {violations.length > 0 && (
        <ul className="mt-1 list-disc pl-5">
          {violations.map((v, i) => (
            <li key={`${v.code}-${i}`}>{v.message}</li>
          ))}
        </ul>
      )}
      {conflicts.length > 0 && (
        <ul className="mt-1 list-disc pl-5">
          {conflicts.map((c) => (
            <li key={c.date}>
              {formatDate(c.date)}: {CONFLICT_REASON_VI[c.reason] ?? c.reason}
            </li>
          ))}
        </ul>
      )}
    </Alert>
  );
}

export function Spinner({ label = 'Đang tải…' }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-2 py-6 text-sm text-ink-mute">
      <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
      {label}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="rounded-xl border border-dashed border-ink-line bg-ink-surface p-4 text-center text-sm text-ink-mute">{children}</p>;
}

// ------------------------------------------------------------------------------------------------ Form controls
export function Field({
  label,
  hint,
  error,
  children,
  htmlFor,
}: {
  label: ReactNode;
  hint?: ReactNode;
  error?: ReactNode;
  children: ReactNode;
  htmlFor: string;
}) {
  return (
    <div className="space-y-1">
      <label htmlFor={htmlFor} className="block text-sm font-medium text-ink">
        {label}
      </label>
      {children}
      {hint && !error && <p className="text-xs text-ink-mute">{hint}</p>}
      {error && <p className="text-xs text-red-700">{error}</p>}
    </div>
  );
}

export const inputCls =
  'block w-full rounded-xl border border-ink-line bg-white px-3 py-2 text-[15px] text-ink placeholder:text-ink-mute/70 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-200 disabled:bg-ink-surface disabled:text-ink-mute';

/** Integer input bounded to [min, max]; empty string while typing is allowed (value = null). */
export function IntInput({
  id,
  value,
  onChange,
  min,
  max,
  disabled,
  ariaLabel,
  className,
  invalid,
}: {
  id?: string;
  value: number | null;
  onChange: (v: number | null) => void;
  min?: number;
  max?: number;
  disabled?: boolean;
  ariaLabel?: string;
  className?: string;
  invalid?: boolean;
}) {
  return (
    <input
      id={id}
      type="number"
      inputMode="numeric"
      step={1}
      min={min}
      max={max}
      disabled={disabled}
      aria-label={ariaLabel}
      aria-invalid={invalid || undefined}
      value={value ?? ''}
      onChange={(e) => {
        const raw = e.target.value;
        if (raw === '') return onChange(null);
        const n = Math.trunc(Number(raw));
        onChange(Number.isFinite(n) ? n : null);
      }}
      className={cx(inputCls.replace('w-full', ''), 'tabular-nums', invalid && 'border-red-400 focus:border-red-500 focus:ring-red-100', className ?? 'w-full')}
    />
  );
}

export function Checkbox({
  id,
  checked,
  onChange,
  label,
  disabled,
}: {
  id: string;
  checked: boolean;
  onChange: (v: boolean) => void;
  label: ReactNode;
  disabled?: boolean;
}) {
  return (
    <label htmlFor={id} className={cx('flex items-start gap-2 text-sm', disabled ? 'text-ink-mute' : 'text-ink')}>
      <input
        id={id}
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-0.5 h-5 w-5 shrink-0 rounded border-ink-line accent-brand-600 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-600"
      />
      <span>{label}</span>
    </label>
  );
}

/** Two-column key/value list (mobile-friendly alternative to a wide table). */
export function KV({ items }: { items: { k: ReactNode; v: ReactNode }[] }) {
  return (
    <dl className="grid grid-cols-[auto,1fr] gap-x-3 gap-y-1 text-sm">
      {items.map((it, i) => (
        <div key={i} className="contents">
          <dt className="text-ink-mute">{it.k}</dt>
          <dd className="text-right font-medium tabular-nums text-ink">{it.v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Template sentences from the server, shown exactly as returned (BR-21), folded under "Vì sao?". */
export function Explanations({ items, title = 'Vì sao?' }: { items: string[] | undefined; title?: string }) {
  if (!items || items.length === 0) return null;
  return (
    <Details summary={title} className="mt-3">
      <ul className="list-disc space-y-0.5 pl-5 text-sm text-ink-mute">
        {items.map((s, i) => (
          <li key={i}>{s}</li>
        ))}
      </ul>
    </Details>
  );
}

export function Stat({ label, value, sub, tone = 'default' }: { label: ReactNode; value: ReactNode; sub?: ReactNode; tone?: 'default' | 'ok' | 'warn' | 'brand' }) {
  return (
    <div
      className={cx(
        'rounded-xl border p-3',
        tone === 'ok' ? 'border-ok-200 bg-ok-50' : tone === 'warn' ? 'border-warn-200 bg-warn-50' : tone === 'brand' ? 'border-brand-200 bg-brand-50' : 'border-ink-line bg-white',
      )}
    >
      <p className="text-xs text-ink-mute">{label}</p>
      <p className="mt-0.5 text-base font-semibold tabular-nums text-ink sm:text-lg">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-ink-mute">{sub}</p>}
    </div>
  );
}
