import { FormEvent, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { ApiError, apiPost } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { usePrefeitura } from "../auth/PrefeituraContext";
import { DEMO_ATIVO } from "../api/mock";
import type { Prefeitura } from "../api/tipos";
import { Modal } from "./Modal";
import { Spinner } from "./Spinner";
import { useToast } from "./Toast";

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

function aplicarMascaraCnpj(valor: string): string {
  const d = valor.replace(/\D/g, "").slice(0, 14);
  if (d.length <= 2) return d;
  if (d.length <= 5) return `${d.slice(0, 2)}.${d.slice(2)}`;
  if (d.length <= 8) return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5)}`;
  if (d.length <= 12) return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8)}`;
  return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8, 12)}-${d.slice(12)}`;
}

export function Layout() {
  const { usuario, sair } = useAuth();
  const { prefeituras, selecionada, selecionar, recarregar } = usePrefeitura();
  const ehEscritorio = usuario && !usuario.prefeitura_id;
  const [modalNovaPrefeitura, setModalNovaPrefeitura] = useState(false);

  return (
    <div className="flex h-screen bg-slate-50">
      <aside className="flex w-64 flex-col border-r border-slate-200 bg-white">
        <div className="border-b px-5 py-4">
          <div className="text-lg font-semibold text-brand-700">Conferência eSocial</div>
          <div className="text-xs text-slate-500">vs Ficha Financeira</div>
        </div>

        {ehEscritorio && (
          <div className="border-b px-3 py-3 space-y-2">
            <label className="block text-xs font-medium text-slate-500">
              Prefeitura
            </label>
            {prefeituras.length > 0 ? (
              <>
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
                <button
                  type="button"
                  onClick={() => setModalNovaPrefeitura(true)}
                  className="text-xs font-medium text-brand-700 hover:underline"
                >
                  + Cadastrar nova prefeitura
                </button>
              </>
            ) : (
              <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900 space-y-2">
                <p>
                  Nenhuma prefeitura cadastrada. Cadastre uma para configurar
                  certificado, HAR e importar servidores.
                </p>
                <button
                  type="button"
                  onClick={() => setModalNovaPrefeitura(true)}
                  className="w-full rounded-md bg-amber-600 px-2 py-1.5 text-xs font-semibold text-white hover:bg-amber-700"
                >
                  Cadastrar prefeitura
                </button>
              </div>
            )}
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

      {modalNovaPrefeitura && (
        <ModalNovaPrefeitura
          onFechar={() => setModalNovaPrefeitura(false)}
          onCriada={async (criada) => {
            setModalNovaPrefeitura(false);
            await recarregar();
            selecionar(criada.id);
          }}
        />
      )}
    </div>
  );
}

function ModalNovaPrefeitura({
  onFechar,
  onCriada,
}: {
  onFechar: () => void;
  onCriada: (p: Prefeitura) => void;
}) {
  const [nome, setNome] = useState("");
  const [cnpj, setCnpj] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const { toast } = useToast();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setErro(null);
    const cnpjLimpo = cnpj.replace(/\D/g, "");
    if (!nome.trim()) {
      setErro("Nome obrigatório");
      return;
    }
    if (cnpjLimpo.length !== 14) {
      setErro("CNPJ deve ter 14 dígitos");
      return;
    }
    setEnviando(true);
    try {
      const criada = await apiPost<Prefeitura>("/api/prefeituras", {
        nome: nome.trim(),
        cnpj: cnpjLimpo,
      });
      toast("sucesso", "Prefeitura cadastrada");
      onCriada(criada);
    } catch (exc) {
      setErro(exc instanceof ApiError ? exc.detail : "Falha ao cadastrar");
    } finally {
      setEnviando(false);
    }
  }

  return (
    <Modal aberto titulo="Cadastrar nova prefeitura" onFechar={onFechar}>
      <form onSubmit={submit} className="space-y-4">
        <div>
          <label className="label">Nome</label>
          <input
            className="input"
            value={nome}
            onChange={(e) => setNome(e.target.value)}
            placeholder="Prefeitura Municipal de ..."
            required
          />
        </div>
        <div>
          <label className="label">CNPJ</label>
          <input
            className="input"
            value={cnpj}
            onChange={(e) => setCnpj(aplicarMascaraCnpj(e.target.value))}
            placeholder="00.000.000/0000-00"
            inputMode="numeric"
            required
          />
        </div>
        {erro && (
          <div className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
            {erro}
          </div>
        )}
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" className="btn-secondary" onClick={onFechar}>
            Cancelar
          </button>
          <button type="submit" className="btn-primary" disabled={enviando}>
            {enviando && <Spinner />} Cadastrar
          </button>
        </div>
      </form>
    </Modal>
  );
}
