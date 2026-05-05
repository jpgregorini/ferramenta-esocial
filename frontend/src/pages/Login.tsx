import { FormEvent, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { ApiError } from "../api/client";
import { Spinner } from "../components/Spinner";

export function Login() {
  const { entrar, usuario, carregando } = useAuth();
  const navegar = useNavigate();
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [mostrar, setMostrar] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  if (carregando) return null;
  if (usuario) return <Navigate to="/dashboard" replace />;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setErro(null);
    setEnviando(true);
    try {
      await entrar(email.trim(), senha);
      navegar("/dashboard", { replace: true });
    } catch (exc) {
      const msg = exc instanceof ApiError ? exc.detail : "Falha ao entrar";
      setErro(msg);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-100 px-4">
      <div className="w-full max-w-sm">
        <div className="mb-8 text-center">
          <h1 className="text-2xl font-bold text-brand-700">Conferência eSocial</h1>
          <p className="mt-1 text-sm text-slate-500">vs Ficha Financeira</p>
        </div>
        <form onSubmit={onSubmit} className="card p-6 space-y-4">
          <div>
            <label className="label">E-mail</label>
            <input
              type="email"
              required
              className="input"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoFocus
              autoComplete="username"
            />
          </div>
          <div>
            <label className="label">Senha</label>
            <div className="relative">
              <input
                type={mostrar ? "text" : "password"}
                required
                className="input pr-16"
                value={senha}
                onChange={(e) => setSenha(e.target.value)}
                autoComplete="current-password"
              />
              <button
                type="button"
                onClick={() => setMostrar((v) => !v)}
                className="absolute inset-y-0 right-0 px-3 text-xs text-brand-600 hover:underline"
              >
                {mostrar ? "ocultar" : "mostrar"}
              </button>
            </div>
          </div>
          {erro && (
            <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
              {erro}
            </div>
          )}
          <button type="submit" className="btn-primary w-full" disabled={enviando}>
            {enviando && <Spinner />} Entrar
          </button>
        </form>
      </div>
    </div>
  );
}
