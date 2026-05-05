import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { usePrefeitura } from "../auth/PrefeituraContext";
import { DEMO_ATIVO } from "../api/mock";

interface ItemNav {
  para: string;
  rotulo: string;
  icone: string;
}

const itens: ItemNav[] = [
  { para: "/dashboard", rotulo: "Dashboard", icone: "📊" },
  { para: "/servidores", rotulo: "Servidores", icone: "👥" },
  { para: "/execucoes/nova", rotulo: "Nova Execução", icone: "▶" },
  { para: "/configuracoes", rotulo: "Configurações", icone: "⚙" },
];

export function Layout() {
  const { usuario, sair } = useAuth();
  const { prefeituras, selecionada, selecionar } = usePrefeitura();
  const ehEscritorio = usuario && !usuario.prefeitura_id;

  return (
    <div className="flex h-screen bg-slate-50">
      <aside className="flex w-64 flex-col border-r border-slate-200 bg-white">
        <div className="border-b px-5 py-4">
          <div className="text-lg font-semibold text-brand-700">Conferência eSocial</div>
          <div className="text-xs text-slate-500">vs Ficha Financeira</div>
        </div>

        {ehEscritorio && prefeituras.length > 0 && (
          <div className="border-b px-3 py-3">
            <label className="mb-1 block text-xs font-medium text-slate-500">
              Prefeitura
            </label>
            <select
              value={selecionada?.id ?? ""}
              onChange={(e) => selecionar(e.target.value)}
              className="w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-800 focus:border-brand-500 focus:outline-none"
            >
              {prefeituras.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.nome}
                </option>
              ))}
            </select>
          </div>
        )}

        <nav className="flex-1 space-y-1 px-3 py-4">
          {itens.map((i) => (
            <NavLink
              key={i.para}
              to={i.para}
              className={({ isActive }) =>
                `flex items-center gap-2 rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                  isActive
                    ? "bg-brand-50 text-brand-700"
                    : "text-slate-700 hover:bg-slate-100"
                }`
              }
            >
              <span className="w-5 text-center">{i.icone}</span>
              {i.rotulo}
            </NavLink>
          ))}
          {usuario?.superadmin && (
            <NavLink
              to="/admin"
              className={({ isActive }) =>
                `flex items-center gap-2 rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                  isActive
                    ? "bg-brand-50 text-brand-700"
                    : "text-slate-700 hover:bg-slate-100"
                }`
              }
            >
              <span className="w-5 text-center">🔑</span>
              Admin
            </NavLink>
          )}
        </nav>

        <div className="border-t p-4">
          <div className="mb-2 text-sm font-medium text-slate-800">{usuario?.nome}</div>
          <div className="mb-3 text-xs text-slate-500">{usuario?.email}</div>
          <button onClick={sair} className="text-sm text-red-600 hover:underline">
            Sair
          </button>
        </div>
      </aside>

      <main className="flex-1 overflow-y-auto">
        {DEMO_ATIVO && (
          <div className="sticky top-0 z-10 border-b border-amber-300 bg-amber-100 px-6 py-2 text-center text-sm font-medium text-amber-900">
            MODO DEMO — dados fictícios, backend desligado. Use qualquer e-mail e senha para entrar.
          </div>
        )}
        <div className="p-8">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
