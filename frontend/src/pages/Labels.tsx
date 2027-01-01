import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Printer } from 'lucide-react';
import qrcode from 'qrcode-generator';
import { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { Failed, Loading } from '@/components/Status';
import { useTexts } from '@/i18n';
import { api, type MachineInfo, otherModel } from '@/services/api';

const SIZES = ['small', 'medium', 'large'] as const;

/** Todas las máquinas de una lista, página por página. */
async function all(orgId?: number): Promise<MachineInfo[]> {
  const found: MachineInfo[] = [];
  for (let page = 1; ; page++) {
    const { items, total } = await api.machines(orgId ? 'team' : 'mine', '', page, orgId, 100);
    found.push(...items);
    if (items.length === 0 || found.length >= total) return found;
  }
}

/** Etiquetas para imprimir y pegar: `?maquina=` una sola, `?equipo=` las de un equipo. */
export default function Labels() {
  const t = useTexts();
  const [params] = useSearchParams();
  const machineId = Number(params.get('maquina')) || undefined;
  const orgId = Number(params.get('equipo')) || undefined;
  const [size, setSize] = useState<(typeof SIZES)[number]>('medium');
  const [skipped, setSkipped] = useState<ReadonlySet<number>>(new Set());
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ['labels', machineId, orgId],
    queryFn: async () => 
      machineId
        ? [
            await client.fetchQuery({
              queryKey: ['machine', machineId],
              queryFn: () => api.machine(machineId),
            }),
          ]
        : all(orgId),
  });
  if (query.isPending) return <Loading />;
  if (query.isError) return <Failed error={query.error} retry={query.refetch} />;

  const machines = query.data;
  const chosen = machines.filter((machine) => !skipped.has(machine.id));
  const back = machineId ? `/maquinas/${machineId}` : orgId ? `/equipos/${orgId}` : '/maquinas';
  const toggle = (id: number) => {
    const next = new Set(skipped);
    if (!next.delete(id)) next.add(id);
    setSkipped(next);
  };

  return (
    <div className="page labels-page">
      <div className="no-print">
        <Link to={back} className="team-link">
          <ArrowLeft aria-hidden /> {t.back}
        </Link>
        <h1>{machineId ? t.label : t.labels}</h1>
        <p className="muted">{t.labelsIntro}</p>
        <fieldset className="choice">
          <legend>{t.size}</legend>
          {SIZES.map((value) => (
            <label key={value}>
              <input
                type="radio"
                name="size"
                checked={size === value}
                onChange={() => setSize(value)}
              />
              {t.sizes[value]}
            </label>
          ))}
        </fieldset>
        {machines.length > 1 && (
          <fieldset className="pick">
            <legend>{t.whichMachines}</legend>
            {machines.map((machine) => (
              <label key={machine.id}>
                <input
                  type="checkbox"
                  checked={!skipped.has(machine.id)}
                  onChange={() => toggle(machine.id)}
                />
                {machine.name} <span className="muted">{otherModel(machine)}</span>
              </label>
            ))}
          </fieldset>
        )}
        <div className="actions">
          <button
            type="button"
            className="button primary"
            disabled={chosen.length === 0}
            onClick={() => window.print()}
          >
            <Printer aria-hidden /> {t.print(chosen.length)}
          </button>
        </div>
        <p className="hint">{t.labelTip}</p>
      </div>
      <ul className={`labels ${size}`}>
        {chosen.map((machine) => (
          <li key={machine.id}>
            <Label machine={machine} />
          </li>
        ))}
      </ul>
    </div>
  );
}

function Label({ machine }: { machine: MachineInfo }) {
  const t = useTexts();
  const url = `${window.location.origin}/maquinas/${machine.id}`;
  const maker = [machine.manufacturer, otherModel(machine)].filter(Boolean).join(', ');
  return (
    <article className="label-card">
      <Code value={url} title={t.qrOf(machine.name)} />
      <div>
        <h2>{machine.name}</h2>
        <p>{maker}</p>
        {machine.department && <p>{machine.department}</p>}
        <p className="label-scan">{t.scanMe}</p>
      </div>
    </article>
  );
}

/** QR en SVG. Nivel Q: se lee aunque se dañe o ensucie hasta una cuarta parte. */
function Code({ value, title }: { value: string; title: string }) {
  const { path, side } = useMemo(() => {
    const qr = qrcode(0, 'Q');
    qr.addData(value);
    qr.make();
    const count = qr.getModuleCount();
    let d = '';
    for (let y = 0; y < count; y++)
      for (let x = 0; x < count; x++)
        if (qr.isDark(y, x)) d += `M${x + 4} ${y + 4}h1v1h-1z`; // 4 de margen, como pide el estándar
    return { path: d, side: count + 8 };
  }, [value]);
  return (
    <svg viewBox={`0 0 ${side} ${side}`} role="img" aria-label={title} shapeRendering="crispEdges">
      <rect width={side} height={side} fill="#fff" />
      <path d={path} fill="#000" />
    </svg>
  );
}
