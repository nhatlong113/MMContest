/** Optional Web Speech API dictation (feature-detected, never required: typing is the primary input). */

interface SpeechAlternative {
  transcript: string;
}
interface SpeechResultLike {
  readonly isFinal: boolean;
  readonly length: number;
  [index: number]: SpeechAlternative;
}
interface SpeechEventLike {
  readonly resultIndex: number;
  readonly results: { readonly length: number; [index: number]: SpeechResultLike };
}
export interface RecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  maxAlternatives: number;
  onresult: ((e: SpeechEventLike) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
type RecognitionCtor = new () => RecognitionLike;

function ctor(): RecognitionCtor | null {
  if (typeof window === 'undefined') return null;
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export function speechSupported(): boolean {
  return ctor() !== null;
}

/** Start Vietnamese dictation; `onText` receives the final transcript. Returns the recognizer to stop it. */
export function startDictation(handlers: {
  onText: (text: string) => void;
  onError: (message: string) => void;
  onEnd: () => void;
}): RecognitionLike | null {
  const C = ctor();
  if (!C) return null;
  const rec = new C();
  rec.lang = 'vi-VN';
  rec.interimResults = false;
  rec.continuous = false;
  rec.maxAlternatives = 1;
  rec.onresult = (e) => {
    let text = '';
    for (let i = e.resultIndex; i < e.results.length; i += 1) {
      const r = e.results[i];
      if (r?.isFinal && r[0]) text += r[0].transcript;
    }
    if (text.trim()) handlers.onText(text.trim());
  };
  rec.onerror = (e) => {
    handlers.onError(
      e.error === 'not-allowed' || e.error === 'service-not-allowed'
        ? 'Trình duyệt chưa cho phép dùng micro. Bạn có thể gõ câu nói thay thế.'
        : 'Không nhận được giọng nói. Bạn có thể gõ câu nói thay thế.',
    );
  };
  rec.onend = handlers.onEnd;
  try {
    rec.start();
  } catch {
    handlers.onError('Không bật được micro. Bạn có thể gõ câu nói thay thế.');
    return null;
  }
  return rec;
}
