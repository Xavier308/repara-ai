import { useQuery } from '@tanstack/react-query';
import { CircleAlert, CircleCheck, LoaderCircle } from 'lucide-react';
import { api } from '@/services/api';

export default function App() {
  const health = useQuery({ queryKey: ['health'], queryFn: api.health });

  return (
    <main className="shell">
      <h1>Repara AI</h1>
      <p className="lead">Diagnóstico de máquinas con sus propios manuales.</p>
      <p className="status" role="status">
        {health.isPending && (
          <>
            <LoaderCircle className="spin" aria-hidden /> Conectando con la API
          </>
        )}
        {health.isError && (
          <>
            <CircleAlert className="bad" aria-hidden /> {health.error.message}
          </>
        )}
        {health.data && (
          <>
            <CircleCheck className="ok" aria-hidden /> API y base de datos conectadas, versión{' '}
            {health.data.version}
          </>
        )}
      </p>
    </main>
  );
}
