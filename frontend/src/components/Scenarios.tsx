import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Box, Dna, FlaskConical, LoaderCircle } from 'lucide-react';
import { useNavigate } from 'react-router';
import { errorText, useLanguage } from '@/i18n';
import { api, type Org, type Scenario } from '@/services/api';

const ALL = [
  { key: 'lab', Icon: FlaskConical },
  { key: 'print-farm', Icon: Box },
  { key: 'biopharma', Icon: Dna },
] as const satisfies { key: Scenario; Icon: typeof Dna }[];

/** Los lugares de ejemplo. El que ya existe se abre; el que no, se crea y se abre. */
export default function Scenarios({ orgs, current }: { orgs: Org[]; current?: Org }) {
  const { t, language } = useLanguage();
  const client = useQueryClient();
  const navigate = useNavigate();
  const create = useMutation({
    mutationFn: (scenario: Scenario) => api.createDemo(scenario, language),
    onSuccess: async (org) => {
      await client.invalidateQueries({ queryKey: ['orgs'] });
      navigate(`/inicio?de=${org.id}`);
      client.invalidateQueries();
    },
  });
  const open = (scenario: Scenario) => {
    const org = orgs.find((o) => o.scenario === scenario);
    if (org) navigate(`/inicio?de=${org.id}`);
    else create.mutate(scenario);
  };
  return (
    <>
      <ul className="scenarios">
        {ALL.map(({ key, Icon }) => {
          const busy = create.isPending && create.variables === key;
          return (
            <li key={key}>
              <button
                type="button"
                disabled={create.isPending}
                aria-pressed={current?.scenario === key}
                onClick={() => open(key)}
              >
                {busy ? <LoaderCircle className="spin" aria-hidden /> : <Icon aria-hidden />}
                <span>
                  <strong>{t.scenarios[key].name}</strong>
                  <span className="muted">{busy ? t.creatingDemo : t.scenarios[key].machines}</span>
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      {create.isError && (
        <p className="error" role="alert">
          {errorText(t, create.error)}
        </p>
      )}
    </>
  );
}
