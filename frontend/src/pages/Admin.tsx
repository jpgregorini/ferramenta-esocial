import { useEffect, useState } from "react";
import { apiGet, apiPost } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import type { Prefeitura, Tenant, Usuario } from "../api/tipos";
import { Modal } from "../components/Modal";
import { useNavigate } from "react-router-dom";

type Aba = "escritorios" | "prefeituras" | "usuarios";

export function Admin() {
  const { usuario } = useAuth();
  const navigate = useNavigate();
  const [aba, setAba] = useState<Aba>("escritorios");

  useEffect(() => {
    if (usuario && !usuario.superadmin) navigate("/dashboard");
  }, [usuario]);

  const rotuloAba = (a: Aba) =>
    a === "escritorios" ? "Escritórios" : a === "prefeituras" ? "Prefeituras" : "Usuários";

  return (
    <div>
      <h1 className="mb-6 text-2xl font-bold text-slate-900">Administração do Sistema</h1>

      <div className="mb-6 flex gap-2 border-b border-slate-200">
        {(["escritorios", "prefeituras", "usuarios"] as Aba[]).map((a) => (
          <button
            key={a}
            onClick={() => setAba(a)}
            className={`px-4 py-2 text-sm font-medium transition-colors ${
              aba === a
                ? "border-b-2 border-brand-600 text-brand-700"
                : "text-slate-500 hover:text-slate-800"
            }`}
          >
            {rotuloAba(a)}
          </button>
        ))}
      </div>

      {aba === "escritorios" && <AbaEscritorios />}
      {aba === "prefeituras" && <AbaPrefeituras />}
      {aba === "usuarios" && <AbaUsuarios />}
    </div>
  );
}

// ─── Escritórios ──────────────────────────────────────────────────────────

function AbaEscritorios() {
  const [lista, setLista] = useState<Tenant[]>([]);
  const [aberto, setAberto] = useState(false);
  const [nome, setNome] = useState("");
  const [cnpj, setCnpj] = useState("");
  const [salvando, setSalvando] = useState(false);
  const [erro, setErro] = useState("");

  useEffect(() => {
    apiGet<Tenant[]>("/api/admin/escritorios").then(setLista).catch(() => {});
  }, []);

  async function criar() {
    setSalvando(true);
    setErro("");
    try {
      const novo = await apiPost<Tenant>("/api/admin/escritorios", { nome, cnpj });
      setLista((l) => [...l, novo]);
      setAberto(false);
      setNome("");
      setCnpj("");
    } catch (e: unknown) {
      const err = e as { detail?: string };
      setErro(err.detail ?? "Erro ao criar escritório");
    } finally {
      setSalvando(false);
    }
  }

  return (
    <div>
      <div className="mb-4 flex justify-end">
        <button
          onClick={() => setAberto(true)}
          className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700"
        >
          + Novo Escritório
        </button>
      </div>
      <table className="w-full border-collapse text-sm">
        <thead>
          <tr className="border-b bg-slate-50">
            <th className="px-4 py-2 text-left font-medium text-slate-600">Nome</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">CNPJ</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">Status</th>
          </tr>
        </thead>
        <tbody>
          {lista.map((t) => (
            <tr key={t.id} className="border-b hover:bg-slate-50">
              <td className="px-4 py-2">{t.nome}</td>
              <td className="px-4 py-2 font-mono text-xs">{t.cnpj}</td>
              <td className="px-4 py-2">
                <span className={`rounded px-2 py-0.5 text-xs ${t.ativo ? "bg-green-100 text-green-700" : "bg-slate-100 text-slate-500"}`}>
                  {t.ativo ? "Ativo" : "Inativo"}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <Modal aberto={aberto} onFechar={() => setAberto(false)} titulo="Novo Escritório">
        <div className="space-y-4">
          {erro && <p className="text-sm text-red-600">{erro}</p>}
          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">Nome</label>
            <input
              value={nome}
              onChange={(e) => setNome(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">CNPJ (14 dígitos)</label>
            <input
              value={cnpj}
              onChange={(e) => setCnpj(e.target.value)}
              maxLength={14}
              className="w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm focus:border-brand-500 focus:outline-none"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button onClick={() => setAberto(false)} className="rounded-md border px-4 py-2 text-sm text-slate-600 hover:bg-slate-50">
              Cancelar
            </button>
            <button
              onClick={criar}
              disabled={salvando || !nome || !cnpj}
              className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50"
            >
              {salvando ? "Salvando..." : "Criar"}
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

// ─── Prefeituras ──────────────────────────────────────────────────────────

function AbaPrefeituras() {
  const [lista, setLista] = useState<Prefeitura[]>([]);
  const [escritorios, setEscritorios] = useState<Tenant[]>([]);
  const [aberto, setAberto] = useState(false);
  const [nome, setNome] = useState("");
  const [cnpj, setCnpj] = useState("");
  const [tenantId, setTenantId] = useState("");
  const [salvando, setSalvando] = useState(false);
  const [erro, setErro] = useState("");

  useEffect(() => {
    apiGet<Prefeitura[]>("/api/admin/prefeituras").then(setLista).catch(() => {});
    apiGet<Tenant[]>("/api/admin/escritorios").then(setEscritorios).catch(() => {});
  }, []);

  const nomeEscritorio = (id: string) =>
    escritorios.find((e) => e.id === id)?.nome ?? id.slice(0, 8);

  async function criar() {
    setSalvando(true);
    setErro("");
    try {
      const nova = await apiPost<Prefeitura>("/api/admin/prefeituras", {
        nome,
        cnpj,
        tenant_id: tenantId,
      });
      setLista((l) => [...l, nova]);
      setAberto(false);
      setNome("");
      setCnpj("");
      setTenantId("");
    } catch (e: unknown) {
      const err = e as { detail?: string };
      setErro(err.detail ?? "Erro ao criar prefeitura");
    } finally {
      setSalvando(false);
    }
  }

  return (
    <div>
      <div className="mb-4 flex justify-end">
        <button
          onClick={() => setAberto(true)}
          className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700"
        >
          + Nova Prefeitura
        </button>
      </div>
      <table className="w-full border-collapse text-sm">
        <thead>
          <tr className="border-b bg-slate-50">
            <th className="px-4 py-2 text-left font-medium text-slate-600">Nome</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">CNPJ</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">Escritório</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">Status</th>
          </tr>
        </thead>
        <tbody>
          {lista.map((p) => (
            <tr key={p.id} className="border-b hover:bg-slate-50">
              <td className="px-4 py-2">{p.nome}</td>
              <td className="px-4 py-2 font-mono text-xs">{p.cnpj}</td>
              <td className="px-4 py-2 text-xs text-slate-500">{nomeEscritorio(p.tenant_id)}</td>
              <td className="px-4 py-2">
                <span className={`rounded px-2 py-0.5 text-xs ${p.ativo ? "bg-green-100 text-green-700" : "bg-slate-100 text-slate-500"}`}>
                  {p.ativo ? "Ativa" : "Inativa"}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <Modal aberto={aberto} onFechar={() => setAberto(false)} titulo="Nova Prefeitura">
        <div className="space-y-4">
          {erro && <p className="text-sm text-red-600">{erro}</p>}
          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">Escritório</label>
            <select
              value={tenantId}
              onChange={(e) => setTenantId(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
            >
              <option value="">Selecionar...</option>
              {escritorios.map((e) => (
                <option key={e.id} value={e.id}>{e.nome}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">Nome da Prefeitura</label>
            <input
              value={nome}
              onChange={(e) => setNome(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">CNPJ (14 dígitos)</label>
            <input
              value={cnpj}
              onChange={(e) => setCnpj(e.target.value)}
              maxLength={14}
              className="w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm focus:border-brand-500 focus:outline-none"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button onClick={() => setAberto(false)} className="rounded-md border px-4 py-2 text-sm text-slate-600 hover:bg-slate-50">
              Cancelar
            </button>
            <button
              onClick={criar}
              disabled={salvando || !nome || !cnpj || !tenantId}
              className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50"
            >
              {salvando ? "Salvando..." : "Criar"}
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

// ─── Usuários ─────────────────────────────────────────────────────────────

function AbaUsuarios() {
  const [lista, setLista] = useState<Usuario[]>([]);
  const [escritorios, setEscritorios] = useState<Tenant[]>([]);
  const [prefeituras, setPrefeituras] = useState<Prefeitura[]>([]);
  const [aberto, setAberto] = useState(false);
  const [email, setEmail] = useState("");
  const [nome, setNome] = useState("");
  const [senha, setSenha] = useState("");
  const [tenantId, setTenantId] = useState("");
  const [prefeituraId, setPrefeituraIdLocal] = useState("");
  const [salvando, setSalvando] = useState(false);
  const [erro, setErro] = useState("");

  useEffect(() => {
    apiGet<Usuario[]>("/api/admin/usuarios").then(setLista).catch(() => {});
    apiGet<Tenant[]>("/api/admin/escritorios").then(setEscritorios).catch(() => {});
    apiGet<Prefeitura[]>("/api/admin/prefeituras").then(setPrefeituras).catch(() => {});
  }, []);

  const prefeiturasFiltradas = prefeituras.filter(
    (p) => !tenantId || p.tenant_id === tenantId,
  );
  const nomeEscritorio = (id: string) =>
    escritorios.find((e) => e.id === id)?.nome ?? "—";
  const nomePrefeitura = (id: string | null) =>
    id ? (prefeituras.find((p) => p.id === id)?.nome ?? id.slice(0, 8)) : "Todas (escritório)";

  async function criar() {
    setSalvando(true);
    setErro("");
    try {
      const novo = await apiPost<Usuario>("/api/admin/usuarios", {
        email,
        nome,
        senha,
        tenant_id: tenantId,
        prefeitura_id: prefeituraId || null,
        papel: "contador",
      });
      setLista((l) => [...l, novo]);
      setAberto(false);
      setEmail(""); setNome(""); setSenha(""); setTenantId(""); setPrefeituraIdLocal("");
    } catch (e: unknown) {
      const err = e as { detail?: string };
      setErro(err.detail ?? "Erro ao criar usuário");
    } finally {
      setSalvando(false);
    }
  }

  return (
    <div>
      <div className="mb-4 flex justify-end">
        <button
          onClick={() => setAberto(true)}
          className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700"
        >
          + Novo Usuário
        </button>
      </div>
      <table className="w-full border-collapse text-sm">
        <thead>
          <tr className="border-b bg-slate-50">
            <th className="px-4 py-2 text-left font-medium text-slate-600">Nome</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">E-mail</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">Escritório</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">Acesso</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">Status</th>
          </tr>
        </thead>
        <tbody>
          {lista.map((u) => (
            <tr key={u.id} className="border-b hover:bg-slate-50">
              <td className="px-4 py-2">{u.nome}</td>
              <td className="px-4 py-2 text-xs text-slate-600">{u.email}</td>
              <td className="px-4 py-2 text-xs text-slate-500">{nomeEscritorio(u.tenant_id)}</td>
              <td className="px-4 py-2 text-xs">{nomePrefeitura(u.prefeitura_id)}</td>
              <td className="px-4 py-2">
                <span className={`rounded px-2 py-0.5 text-xs ${u.ativo ? "bg-green-100 text-green-700" : "bg-slate-100 text-slate-500"}`}>
                  {u.ativo ? "Ativo" : "Inativo"}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <Modal aberto={aberto} onFechar={() => setAberto(false)} titulo="Novo Usuário">
        <div className="space-y-4">
          {erro && <p className="text-sm text-red-600">{erro}</p>}
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="mb-1 block text-sm font-medium text-slate-700">Nome</label>
              <input value={nome} onChange={(e) => setNome(e.target.value)}
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none" />
            </div>
            <div>
              <label className="mb-1 block text-sm font-medium text-slate-700">E-mail</label>
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none" />
            </div>
          </div>
          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">Senha inicial</label>
            <input type="password" value={senha} onChange={(e) => setSenha(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none" />
          </div>
          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">Escritório</label>
            <select value={tenantId} onChange={(e) => { setTenantId(e.target.value); setPrefeituraIdLocal(""); }}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none">
              <option value="">Selecionar...</option>
              {escritorios.map((e) => <option key={e.id} value={e.id}>{e.nome}</option>)}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">
              Prefeitura (vazio = acesso a todas)
            </label>
            <select value={prefeituraId} onChange={(e) => setPrefeituraIdLocal(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none">
              <option value="">— Acesso a todas as prefeituras —</option>
              {prefeiturasFiltradas.map((p) => <option key={p.id} value={p.id}>{p.nome}</option>)}
            </select>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button onClick={() => setAberto(false)} className="rounded-md border px-4 py-2 text-sm text-slate-600 hover:bg-slate-50">
              Cancelar
            </button>
            <button onClick={criar} disabled={salvando || !nome || !email || !senha || !tenantId}
              className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50">
              {salvando ? "Salvando..." : "Criar"}
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
