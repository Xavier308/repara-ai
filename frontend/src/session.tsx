import { useQuery, useQueryClient } from '@tanstack/react-query';
import { createContext, type ReactNode, useContext, useEffect, useState } from 'react';
import { api, hasToken, setSessionExpiredHandler, setToken, type User } from '@/services/api';

interface SessionValue {
  signedIn: boolean;
  user: User | undefined;
  /** Primera pantalla al entrar por la portada. */
  home: string;
  open: (session: { token: string; user: User }, home: string) => void;
  close: () => void;
}

const Context = createContext<SessionValue>(null!);

export function SessionProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const [signedIn, setSignedIn] = useState(hasToken);
  const [home, setHome] = useState('/maquinas');
  const me = useQuery({ queryKey: ['me'], queryFn: api.me, enabled: signedIn });

  const close = () => {
    setToken(null);
    setSignedIn(false);
    setHome('/maquinas');
    client.clear(); // que la próxima cuenta no vea datos de esta
  };
  useEffect(() => setSessionExpiredHandler(close));

  const open: SessionValue['open'] = (session, landing) => {
    client.clear();
    setToken(session.token);
    client.setQueryData(['me'], session.user);
    setHome(landing);
    setSignedIn(true);
  };
  return <Context value={{ signedIn, user: me.data, home, open, close }}>{children}</Context>;
}

export const useSession = () => useContext(Context);
