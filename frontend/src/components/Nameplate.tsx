import { Wrench } from 'lucide-react';
import type { ReactNode } from 'react';
import { useTexts } from '@/i18n';
import type { MachineInfo } from '@/services/api';

/** La máquina como la placa de datos que lleva atornillada. */
export default function Nameplate({
  machine,
  photo,
  onPhoto,
  heading: Heading = 'h2',
  full = false,
  children,
}: {
  machine: MachineInfo;
  photo: string | null;
  onPhoto?: () => void;
  heading?: 'h1' | 'h2';
  full?: boolean;
  children?: ReactNode;
}) {
  const t = useTexts();
  const rows: [string, string | null][] = [
    [t.model, machine.model],
    [t.series, machine.series],
    [t.type, machine.machine_type],
    [t.category, full ? machine.category : null],
    [t.department, machine.department],
  ];
  return (
    <div className="plate">
      <p className="plate-maker">
        <span>{machine.manufacturer ?? '\u00a0'}</span>
        {machine.is_template && <span className="plate-tag">{t.example}</span>}
      </p>
      {photo && onPhoto ? (
        <button type="button" className="plate-photo" aria-label={t.photos} onClick={onPhoto}>
          <img src={photo} alt="" />
        </button>
      ) : (
        <div className="plate-photo">
          {photo ? <img src={photo} alt="" loading="lazy" /> : <Wrench aria-hidden />}
        </div>
      )}
      <Heading className="plate-name">{machine.name}</Heading>
      <dl className="plate-data">
        {rows
          .filter(([, value]) => value)
          .map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
      </dl>
      {children}
    </div>
  );
}
