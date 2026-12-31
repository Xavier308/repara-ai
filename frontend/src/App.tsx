import { lazy, Suspense } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router';
import Layout from '@/components/Layout';
import { Loading } from '@/components/Status';
import { useTexts } from '@/i18n';
import Account from '@/pages/Account';
import Home from '@/pages/Home';
import IssueForm from '@/pages/IssueForm';
import MachineDetail from '@/pages/MachineDetail';
import { EditMachine, NewMachine } from '@/pages/MachineForm';
import Machines from '@/pages/Machines';
import QuizPage from '@/pages/QuizPage';
import RepairForm from '@/pages/RepairForm';
import Search from '@/pages/Search';
import Team from '@/pages/Team';
import TeamActivity from '@/pages/TeamActivity';
import Teams from '@/pages/Teams';
import Training from '@/pages/Training';
import TrainingEdit from '@/pages/TrainingEdit';
import Welcome from '@/pages/Welcome';
import { useSession } from '@/session';

const Labels = lazy(() => import('@/pages/Labels')); // trae el generador de QR

function NotFound() {
  return <p className="notice">{useTexts().notFound}</p>;
}

export default function App() {
  const { signedIn, home } = useSession();
  return (
    <BrowserRouter>
      {signedIn ? (
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<Navigate to={home} replace />} />
            <Route path="inicio" element={<Home />} />
            <Route path="maquinas" element={<Machines key="mine" tab="mine" />} />
            <Route path="ejemplos" element={<Machines key="templates" tab="templates" />} />
            <Route path="maquinas/nueva" element={<NewMachine />} />
            <Route path="maquinas/:id" element={<MachineDetail />} />
            <Route path="maquinas/:id/editar" element={<EditMachine />} />
            <Route path="maquinas/:id/fallas/nueva" element={<IssueForm />} />
            <Route path="maquinas/:id/fallas/:issueId/editar" element={<IssueForm />} />
            <Route path="maquinas/:id/reparaciones/nueva" element={<RepairForm />} />
            <Route path="maquinas/:id/reparaciones/:repairId/editar" element={<RepairForm />} />
            <Route path="maquinas/:id/repaso" element={<QuizPage />} />
            <Route path="maquinas/:id/entrenamiento" element={<Training />} />
            <Route path="maquinas/:id/entrenamiento/editar" element={<TrainingEdit />} />
            <Route path="equipos" element={<Teams />} />
            <Route path="equipos/:orgId" element={<Machines key="team" tab="team" />} />
            <Route path="equipos/:orgId/miembros" element={<Team />} />
            <Route path="equipos/:orgId/actividad" element={<TeamActivity />} />
            <Route
              path="etiquetas"
              element={
                <Suspense fallback={<Loading />}>
                  <Labels />
                </Suspense>
              }
            />
            <Route path="buscar" element={<Search />} />
            <Route path="cuenta" element={<Account />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      ) : (
        <Welcome />
      )}
    </BrowserRouter>
  );
}
