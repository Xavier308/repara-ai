/** Grabar una pregunta y leer una respuesta en voz alta. */

const RATE = 16_000;
const MAX_MS = 60_000;
const SILENCE_MS = 2_000; // tras hablar, este silencio termina la grabación
const GIVE_UP_MS = 10_000; // nadie habló

export const canRecord = () =>
  typeof MediaRecorder !== 'undefined' && Boolean(navigator.mediaDevices?.getUserMedia);

export interface Recording {
  /** WAV listo para enviar, o null si no se oyó nada. */
  result: Promise<Blob | null>;
  stop: () => void;
  cancel: () => void;
}

/** Hay que llamarla desde un clic. `onLevel` recibe el volumen, de 0 a 1. */
export async function record(onLevel: (level: number) => void): Promise<Recording> {
  const context = new AudioContext(); // antes de esperar: iOS exige que nazca en el clic
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
  } catch (error) {
    void context.close();
    throw error;
  }
  void context.resume();
  const analyser = context.createAnalyser();
  analyser.fftSize = 1024;
  context.createMediaStreamSource(stream).connect(analyser);
  const samples = new Float32Array(analyser.fftSize);

  const recorder = new MediaRecorder(stream);
  const chunks: Blob[] = [];
  recorder.ondataavailable = (event) => chunks.push(event.data);

  const started = performance.now();
  let noise = 1; // ruido de fondo: en una planta es alto, así que se mide sobre la marcha
  let heard = false;
  let lastVoice = started;
  let cancelled = false;
  const stop = () => {
    if (recorder.state !== 'inactive') recorder.stop();
  };
  const timer = setInterval(() => {
    analyser.getFloatTimeDomainData(samples);
    const level = Math.sqrt(samples.reduce((sum, x) => sum + x * x, 0) / samples.length);
    noise = Math.min(level, noise * 1.02 + 0.00005);
    const now = performance.now();
    if (level > Math.max(0.012, noise * 2)) {
      heard = true;
      lastVoice = now;
    }
    onLevel(Math.min(1, level * 6));
    const quiet = now - lastVoice;
    if (now - started > MAX_MS || quiet > (heard ? SILENCE_MS : GIVE_UP_MS)) stop();
  }, 80);

  const result = new Promise<Blob | null>((resolve, reject) => {
    recorder.onstop = async () => {
      clearInterval(timer);
      for (const track of stream.getTracks()) track.stop(); // apaga la luz del micrófono
      try {
        const audio = new Blob(chunks, { type: recorder.mimeType });
        resolve(cancelled || !heard || !audio.size ? null : await toWav(audio, context));
      } catch (error) {
        reject(error);
      } finally {
        void context.close();
      }
    };
  });
  recorder.start();
  return {
    result,
    stop: () => {
      heard = true; // lo pidió el usuario: con mucho ruido no siempre se distingue la voz
      stop();
    },
    cancel: () => {
      cancelled = true;
      stop();
    },
  };
}

/** Cada navegador graba en un formato distinto; WAV mono de 16 kHz lo entienden todos. */
async function toWav(audio: Blob, context: AudioContext): Promise<Blob> {
  const decoded = await context.decodeAudioData(await audio.arrayBuffer());
  const offline = new OfflineAudioContext(1, Math.ceil(decoded.duration * RATE), RATE);
  const source = offline.createBufferSource();
  source.buffer = decoded;
  source.connect(offline.destination);
  source.start();
  const samples = (await offline.startRendering()).getChannelData(0);

  const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const write = (at: number, text: string) =>
    [...text].forEach((letter, i) => view.setUint8(at + i, letter.charCodeAt(0)));
  write(0, 'RIFF');
  view.setUint32(4, 36 + samples.length * 2, true);
  write(8, 'WAVEfmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, RATE, true);
  view.setUint32(28, RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  write(36, 'data');
  view.setUint32(40, samples.length * 2, true);
  samples.forEach((x, i) =>
    view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, x)) * 0x7fff, true),
  );
  return new Blob([view], { type: 'audio/wav' });
}

// --- Leer en voz alta ---

export const canSpeak = () => 'speechSynthesis' in window;

/** iOS solo deja hablar si la primera vez viene de un toque. */
export function unlockSpeech() {
  if (canSpeak()) speechSynthesis.speak(new SpeechSynthesisUtterance(''));
}

const HINTS: Record<string, RegExp> = {
  es: /\b(el|la|los|las|de|del|que|para|con|una|según|página)\b/gi,
  en: /\b(the|of|and|to|is|with|for|from|before|your)\b/gi,
};

/** La respuesta va en el idioma de la pregunta, que puede no ser el de la pantalla. */
function languageOf(text: string, fallback: string): string {
  const count = (lang: string) => text.match(HINTS[lang])?.length ?? 0;
  if (count('es') === count('en')) return fallback;
  return count('es') > count('en') ? 'es' : 'en';
}

function pickVoice(language: string): SpeechSynthesisVoice | undefined {
  const region = (voice: SpeechSynthesisVoice) => /-(US|MX|PR|419)$/i.test(voice.lang);
  const good = (voice: SpeechSynthesisVoice) =>
    /natural|neural|premium|enhanced|google|siri/i.test(voice.name);
  return speechSynthesis
    .getVoices()
    .filter((voice) => voice.lang.toLowerCase().startsWith(language))
    .sort((a, b) => Number(good(b)) - Number(good(a)) || Number(region(b)) - Number(region(a)))[0];
}

/** Trozos cortos: Chrome corta las frases largas a la mitad. */
function pieces(text: string): string[] {
  const sentences = text.match(/[^.!?;:]+[.!?;:]*(?:\s+|$)|\S+/g) ?? [];
  const result: string[] = [];
  for (const sentence of sentences) {
    const last = result.at(-1);
    if (last && last.length + sentence.length < 160) result[result.length - 1] = last + sentence;
    else result.push(sentence);
  }
  return result.map((piece) => piece.trim()).filter(Boolean);
}

/** Lee `text` y avisa al terminar. Devuelve cómo callarla. */
export function speak(text: string, whole: string, fallback: string, onEnd: () => void) {
  speechSynthesis.cancel();
  const language = languageOf(whole, fallback);
  const voice = pickVoice(language);
  let active = true;
  const queue = pieces(text).map((piece) => {
    const utterance = new SpeechSynthesisUtterance(piece);
    utterance.lang = voice?.lang ?? (language === 'es' ? 'es-US' : 'en-US');
    if (voice) utterance.voice = voice;
    return utterance;
  });
  const finish = () => {
    if (!active) return;
    active = false;
    onEnd();
  };
  if (queue.length === 0) finish();
  for (const utterance of queue) {
    utterance.onerror = finish;
    speechSynthesis.speak(utterance);
  }
  const last = queue.at(-1);
  if (last) last.onend = finish;
  return () => {
    active = false;
    speechSynthesis.cancel();
  };
}
