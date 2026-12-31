/** Grabar una pregunta y leer una respuesta en voz alta. */

const RATE = 16_000;
const MAX_MS = 60_000;
const SILENCE_MS = 2_000; // tras hablar, este silencio termina la grabación
const GIVE_UP_MS = 10_000; // nadie habló
const OPEN_MS = 3_000; // lo más que se espera a que el micrófono dé señal

export const canRecord = () =>
  typeof MediaRecorder !== 'undefined' && Boolean(navigator.mediaDevices?.getUserMedia);

export interface Recording {
  /** WAV listo para enviar, o null si no se oyó nada. */
  result: Promise<Blob | null>;
  stop: () => void;
  cancel: () => void;
}

/**
 * Hay que llamarla desde un clic. `onLevel` recibe el volumen, de 0 a 1.
 * Termina cuando el micrófono ya capta sonido: en un teléfono tarda un momento en abrirse, y
 * decir "te escucho" antes hace perder las primeras palabras.
 */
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

  recorder.start();
  const opened = performance.now();
  do {
    await new Promise((resolve) => setTimeout(resolve, 50));
    analyser.getFloatTimeDomainData(samples);
  } while (samples.every((x) => x === 0) && performance.now() - opened < OPEN_MS);

  const started = performance.now();
  const isVoice = voiceDetector();
  let heard = false;
  let lastVoice = started;
  let cancelled = false;
  const stop = () => {
    if (recorder.state !== 'inactive') recorder.stop();
  };
  const timer = setInterval(() => {
    analyser.getFloatTimeDomainData(samples);
    const level = Math.sqrt(samples.reduce((sum, x) => sum + x * x, 0) / samples.length);
    const now = performance.now();
    if (isVoice(level)) {
      heard = true;
      lastVoice = now;
    }
    onLevel(Math.min(1, Math.sqrt(level * 4))); // la raíz deja ver también la voz baja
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

/**
 * Dice si un volumen es voz o ruido de fondo. El teléfono sube el volumen solo cuando nadie habla,
 * así que el ruido se oye fuerte: por eso se compara también con lo alto que habló la persona.
 */
export function voiceDetector() {
  const recent: number[] = []; // unos 3 segundos
  let smooth = 0;
  let loudest = 0;
  return (level: number) => {
    smooth += (level - smooth) * 0.4; // un golpe suelto no cuenta como voz
    recent.push(smooth);
    if (recent.length > 40) recent.shift();
    const background = [...recent].sort((a, b) => a - b)[Math.floor(recent.length * 0.2)];
    loudest = Math.max(smooth, loudest * 0.998);
    return smooth > Math.max(0.012, Math.min(background * 1.8, loudest * 0.6), loudest * 0.3);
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

/** Uno solo para toda la app: iOS lo deja sonar más tarde si la primera vez fue en un toque. */
const player = new Audio();
const SILENCE = 'data:audio/wav;base64,UklGRiYAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQIAAAAAAA==';

export function unlockSpeech() {
  player.src = SILENCE;
  player.play().catch(() => {}); // si no lo deja, el usuario tendrá que tocar "Repetir"
}

/** Reproduce el audio y avisa al terminar, bien o mal. Devuelve cómo callarlo. */
export function play(audio: Blob, onEnd: (ok: boolean) => void) {
  const url = URL.createObjectURL(audio);
  let active = true;
  const finish = (ok: boolean) => {
    if (!active) return;
    active = false;
    player.onended = player.onerror = null;
    player.pause();
    URL.revokeObjectURL(url);
    onEnd(ok);
  };
  player.onended = () => finish(true);
  player.onerror = () => finish(false);
  player.src = url;
  player.play().catch(() => finish(false));
  return () => {
    onEnd = () => {};
    finish(true);
  };
}
