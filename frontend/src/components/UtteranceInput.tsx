import { Mic, MicOff, Send } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import type { RecognitionLike } from '../lib/speech';
import { speechSupported, startDictation } from '../lib/speech';
import { Button, cx, inputCls } from './ui';

const MAX_LEN = 500;

/**
 * "Câu nói" input: voice is simulated by typing. When the browser has the Web Speech API a microphone
 * button is offered as an optional shortcut (feature-detected, never required).
 */
export function UtteranceInput({
  label,
  placeholder,
  examples = [],
  submitLabel = 'Gửi',
  submitVariant = 'primary',
  loading,
  disabled,
  disabledReason,
  onSubmit,
  initialText = '',
}: {
  label: string;
  placeholder: string;
  examples?: string[];
  submitLabel?: string;
  submitVariant?: 'primary' | 'secondary';
  loading?: boolean;
  disabled?: boolean;
  disabledReason?: string;
  onSubmit: (text: string) => void;
  initialText?: string;
}) {
  const id = useId();
  const hintId = useId();
  const [text, setText] = useState(initialText);
  const [listening, setListening] = useState(false);
  const [micError, setMicError] = useState<string | null>(null);
  const [canSpeak] = useState(() => speechSupported());
  const recRef = useRef<RecognitionLike | null>(null);

  useEffect(() => () => recRef.current?.abort(), []);

  const trimmed = text.trim();
  const submit = () => {
    if (!trimmed || disabled || loading) return;
    onSubmit(trimmed.slice(0, MAX_LEN));
  };

  const toggleMic = () => {
    setMicError(null);
    if (listening) {
      recRef.current?.stop();
      return;
    }
    const rec = startDictation({
      onText: (t) => setText((prev) => (prev.trim() ? `${prev.trim()} ${t}` : t).slice(0, MAX_LEN)),
      onError: (m) => setMicError(m),
      onEnd: () => {
        setListening(false);
        recRef.current = null;
      },
    });
    if (rec) {
      recRef.current = rec;
      setListening(true);
    }
  };

  return (
    <form
      className="space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <label htmlFor={id} className="block text-sm font-medium text-ink">
        {label}
      </label>
      <div className="relative">
        <textarea
          id={id}
          rows={2}
          maxLength={MAX_LEN}
          value={text}
          disabled={disabled}
          placeholder={placeholder}
          aria-describedby={hintId}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
          }}
          className={cx(inputCls, 'resize-y pr-12')}
        />
        {canSpeak && (
          <button
            type="button"
            onClick={toggleMic}
            disabled={disabled}
            aria-pressed={listening}
            aria-label={listening ? 'Dừng nghe' : 'Nói bằng micro (tùy chọn)'}
            title={listening ? 'Dừng nghe' : 'Nói bằng micro (tùy chọn)'}
            className={cx(
              'absolute right-2 top-2 rounded-lg p-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-600',
              listening ? 'bg-brand-600 text-white' : 'text-ink-mute hover:bg-ink-surface',
            )}
          >
            {listening ? <MicOff className="h-4 w-4" aria-hidden /> : <Mic className="h-4 w-4" aria-hidden />}
          </button>
        )}
      </div>
      <p id={hintId} className="text-xs text-ink-mute">
        {disabled && disabledReason ? disabledReason : `Gõ như khi nói${canSpeak ? ' hoặc bấm micro' : ''} (mô phỏng giọng nói).`}
      </p>
      {micError && (
        <p className="text-xs text-warn-700" role="status">
          {micError}
        </p>
      )}
      {examples.length > 0 && (
        <div className="flex flex-wrap gap-1.5" aria-label="Câu mẫu">
          {examples.map((ex) => (
            <button
              key={ex}
              type="button"
              disabled={disabled}
              onClick={() => setText(ex)}
              className="rounded-full border border-brand-200 bg-brand-50 px-2.5 py-1 text-left text-xs text-brand-700 hover:bg-brand-100 disabled:opacity-50"
            >
              {ex}
            </button>
          ))}
        </div>
      )}
      <div className="flex justify-end">
        <Button type="submit" variant={submitVariant} loading={loading} disabled={disabled || !trimmed} icon={<Send className="h-4 w-4" aria-hidden />}>
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}
