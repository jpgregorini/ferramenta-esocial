import { createContext, useContext, useEffect, useState, ReactNode } from "react";
import { apiGet, apiPost, getToken, setToken, setPrefeituraId } from "../api/client";
import type { Usuario } from "../api/tipos";
import { PrefeituraProvider } from "./PrefeituraContext";

interface AuthState {
  usuario: Usuario | null;
  carregando: boolean;
  entrar: (email: string, senha: string) => Promise<void>;
  sair: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [usuario, setUsuario] = useState<Usuario | null>(null);
  const [carregando, setCarregando] = useState<boolean>(Boolean(getToken()));

  useEffect(() => {
    const token = getToken();
    if (!token) {
      setCarregando(false);
      return;
    }
    apiGet<Usuario>("/api/auth/me")
      .then(setUsuario)
      .catch(() => {
        setToken(null);
        setUsuario(null);
      })
      .finally(() => setCarregando(false));
  }, []);

  async function entrar(email: string, senha: string): Promise<void> {
    const resp = await apiPost<{ access_token: string; token_type: string }>(
      "/api/auth/login",
      { email, senha },
    );
    setToken(resp.access_token);
    const me = await apiGet<Usuario>("/api/auth/me");
    setUsuario(me);
  }

  function sair(): void {
    setPrefeituraId(null);
    setToken(null);
    setUsuario(null);
    window.location.href = "/login";
  }

  return (
    <AuthContext.Provider value={{ usuario, carregando, entrar, sair }}>
      <PrefeituraProvider usuario={usuario}>
        {children}
      </PrefeituraProvider>
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth precisa estar dentro de AuthProvider");
  return ctx;
}
