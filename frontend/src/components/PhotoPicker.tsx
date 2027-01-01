import { ImageOff } from 'lucide-react';
import { useState } from 'react';
import { useTexts } from '@/i18n';
import type { PhotoOption } from '@/services/api';

const MIN_SIDE = 200; // más pequeña suele ser un ícono

/** Foto elegida: la primera que cargue bien, salvo que la persona escoja otra o ninguna. */
export function usePhotoChoice(options: PhotoOption[]) {
  const [picked, setPicked] = useState<string | null | undefined>(undefined);
  const [broken, setBroken] = useState<ReadonlySet<string>>(new Set());
  const shown = options.filter((o) => !broken.has(o.token));
  const chosen =
    picked === null ? null : (shown.find((o) => o.token === picked) ?? shown[0] ?? null);
  const drop = (token: string) => setBroken((old) => new Set(old).add(token));
  return { shown, chosen, pick: setPicked, drop };
}

export default function PhotoPicker({
  choice: { shown, chosen, pick, drop },
}: {
  choice: ReturnType<typeof usePhotoChoice>;
}) {
  const t = useTexts();
  if (shown.length === 0) return <p className="muted">{t.noPhotosFound}</p>;
  return (
    <fieldset className="photo-picker">
      <legend>{t.choosePhoto}</legend>
      {shown.map((option) => (
        <label key={option.token}>
          <input
            type="radio"
            name="photo"
            checked={chosen?.token === option.token}
            onChange={() => pick(option.token)}
          />
          <img
            src={option.url}
            alt=""
            referrerPolicy="no-referrer"
            onError={() => drop(option.token)}
            onLoad={({ currentTarget: img }) => {
              if (Math.min(img.naturalWidth, img.naturalHeight) < MIN_SIDE) drop(option.token);
            }}
          />
          <span>
            {option.source.credit}
            {option.source.license && `, ${option.source.license}`}
          </span>
        </label>
      ))}
      <label>
        <input type="radio" name="photo" checked={chosen === null} onChange={() => pick(null)} />
        <span className="no-photo" aria-hidden>
          <ImageOff />
        </span>
        <span>{t.withoutPhoto}</span>
      </label>
      <p className="hint">{t.photoCreditNote}</p>
    </fieldset>
  );
}
