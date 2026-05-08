import { ChangeEvent, FormEvent, useEffect, useMemo, useState } from "react";
import { ApiError, apiDelete, apiGet, apiPost, apiPut, apiUpload } from "../api/client";
import type { Dependente, ImportacaoCsvResultado, Servidor, ServidorListagem } from "../api/tipos";
import { usePrefeitura } from "../auth/PrefeituraContext";
import { Badge } from "../components/Badge";
import { Modal } from "../components/Modal";
import { Spinner } from "../components/Spinner";
import { useToast } from "../components/Toast";
import { aplicarMascaraCpf, cpfValido, formatarCpf, somenteDigitos } from "../utils/cpf";

export function Servidores() {
  const { selecionada, pronto } = usePrefeitura();
  const [busca, setBusca] = useState("");
  const [buscaDebounced, setBuscaDebounced] = useState("");
  const [pagina, setPagina] = useState(1);
  const porPagina = 25;
  const [dados, setDados] = useState<ServidorListagem | null>(null);
  const [carregando, setCarregando] = useState(false);
  const [versao, setVersao] = useState(0);

  const [modalServidor, setModalServidor] = useState<{ modo: "novo" | "edicao"; servidor?: Servidor } | null>(null);
  const [modalDeps, setModalDeps] = useState<Servidor | null>(null);
  const [modalCsv, setModalCsv] = useState(false);

  useEffect(() => {
    const t = setTimeout(() => setBuscaDebounced(busca.trim()), 300);
    return () => clearTimeout(t);
  }, [busca]);

  useEffect(() => {
    setPagina(1);
  }, [buscaDebounced]);

  useEffect(() => {
    if (!selecionada) {
      setDados({ total: 0, pagina: 1, por_pagina: porPagina, itens: [] });
      return;
    }
    setCarregando(true);
    const q = new URLSearchParams({ pagina: String(pagina), por_pagina: String(porPagina) });
    if (buscaDebounced) q.set("busca", buscaDebounced);
    apiGet<ServidorListagem>(`/api/servidores?${q.toString()}`)
      .then(setDados)
      .catch(() => setDados({ total: 0, pagina: 1, por_pagina: porPagina, itens: [] }))
      .finally(() => setCarregando(false));
  }, [pagina, buscaDebounced, versao, selecionada?.id]);

  if (pronto && !selecionada) {
    return (
      <div className="space-y-6">
        <h1 className="text-2xl font-semibold text-slate-800">Servidores</h1>
        <div className="rounded-md border border-amber-300 bg-amber-50 p-4 text-sm text-amber-900">
          Cadastre uma prefeitura no menu lateral antes de gerenciar ou
          importar servidores.
        </div>
      </div>
    );
  }

  const totalPaginas = dados ? Math.max(1, Math.ceil(dados.total / porPagina)) : 1;

  function recarregar() {
    setVersao((v) => v + 1);
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold text-slate-800">Servidores</h1>
        <div className="flex gap-2">
          <button className="btn-secondary" onClick={() => setModalCsv(true)}>
            Importar CSV
          </button>
          <button className="btn-primary" onClick={() => setModalServidor({ modo: "novo" })}>
            Novo Servidor
          </button>
        </div>
      </div>

      <div className="flex items-center gap-3">
        <input
          className="input max-w-md"
          placeholder="Buscar por nome ou CPF"
          value={busca}
          onChange={(e) => setBusca(e.target.value)}
        />
        {carregando && <Spinner className="h-4 w-4 text-slate-500" />}
        {dados && <span className="text-sm text-slate-500">{dados.total} servidores</span>}
      </div>

      <div className="table-wrap">
        <table className="min-w-full">
          <thead>
            <tr>
              <th className="th">CPF</th>
              <th className="th">Nome</th>
              <th className="th">Matrícula</th>
              <th className="th">Status</th>
              <th className="th">Ações</th>
            </tr>
          </thead>
          <tbody>
            {!carregando && dados?.itens.length === 0 && (
              <tr>
                <td className="td text-slate-500" colSpan={5}>
                  Nenhum servidor encontrado.
                </td>
              </tr>
            )}
            {dados?.itens.map((s) => (
              <tr key={s.id} className="hover:bg-slate-50">
                <td className="td font-mono">{formatarCpf(s.cpf)}</td>
                <td className="td">{s.nome || "—"}</td>
                <td className="td">{s.matricula || "—"}</td>
                <td className="td">
                  {s.ativo ? <Badge tom="verde">Ativo</Badge> : <Badge tom="cinza">Inativo</Badge>}
                </td>
                <td className="td space-x-3">
                  <button className="text-brand-600 hover:underline" onClick={() => setModalServidor({ modo: "edicao", servidor: s })}>
                    Editar
                  </button>
                  <button className="text-brand-600 hover:underline" onClick={() => setModalDeps(s)}>
                    Dependentes
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {totalPaginas > 1 && (
        <div className="flex items-center justify-between text-sm">
          <span className="text-slate-600">
            Página {pagina} de {totalPaginas}
          </span>
          <div className="space-x-2">
            <button className="btn-secondary" disabled={pagina <= 1} onClick={() => setPagina(pagina - 1)}>
              Anterior
            </button>
            <button className="btn-secondary" disabled={pagina >= totalPaginas} onClick={() => setPagina(pagina + 1)}>
              Próximo
            </button>
          </div>
        </div>
      )}

      {modalServidor && (
        <ModalServidor
          modo={modalServidor.modo}
          servidor={modalServidor.servidor}
          onFechar={() => setModalServidor(null)}
          onSalvo={() => {
            setModalServidor(null);
            recarregar();
          }}
        />
      )}

      {modalDeps && (
        <ModalDependentes
          servidor={modalDeps}
          onFechar={() => setModalDeps(null)}
        />
      )}

      {modalCsv && (
        <ModalCsv
          onFechar={() => setModalCsv(false)}
          onImportado={() => {
            setModalCsv(false);
            recarregar();
          }}
        />
      )}
    </div>
  );
}

function ModalServidor({
  modo,
  servidor,
  onFechar,
  onSalvo,
}: {
  modo: "novo" | "edicao";
  servidor?: Servidor;
  onFechar: () => void;
  onSalvo: () => void;
}) {
  const [cpf, setCpf] = useState(servidor ? formatarCpf(servidor.cpf) : "");
  const [nome, setNome] = useState(servidor?.nome || "");
  const [matricula, setMatricula] = useState(servidor?.matricula || "");
  const [ativo, setAtivo] = useState(servidor?.ativo ?? true);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const { toast } = useToast();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setErro(null);
    if (modo === "novo" && !cpfValido(cpf)) {
      setErro("CPF inválido");
      return;
    }
    if (!nome.trim()) {
      setErro("Nome obrigatório");
      return;
    }
    setEnviando(true);
    try {
      if (modo === "novo") {
        await apiPost("/api/servidores", {
          cpf: somenteDigitos(cpf),
          nome: nome.trim(),
          matricula: matricula.trim() || null,
          ativo,
        });
        toast("sucesso", "Servidor criado");
      } else if (servidor) {
        await apiPut(`/api/servidores/${servidor.id}`, {
          nome: nome.trim(),
          matricula: matricula.trim() || null,
          ativo,
        });
        toast("sucesso", "Servidor atualizado");
      }
      onSalvo();
    } catch (exc) {
      setErro(exc instanceof ApiError ? exc.detail : "Erro ao salvar");
    } finally {
      setEnviando(false);
    }
  }

  return (
    <Modal aberto titulo={modo === "novo" ? "Novo servidor" : "Editar servidor"} onFechar={onFechar}>
      <form onSubmit={submit} className="space-y-4">
        <div>
          <label className="label">CPF</label>
          <input
            className="input"
            value={cpf}
            onChange={(e) => setCpf(aplicarMascaraCpf(e.target.value))}
            placeholder="000.000.000-00"
            disabled={modo === "edicao"}
            required
          />
        </div>
        <div>
          <label className="label">Nome</label>
          <input className="input" value={nome} onChange={(e) => setNome(e.target.value)} required />
        </div>
        <div>
          <label className="label">Matrícula</label>
          <input className="input" value={matricula} onChange={(e) => setMatricula(e.target.value)} />
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={ativo} onChange={(e) => setAtivo(e.target.checked)} />
          Ativo
        </label>
        {erro && <div className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{erro}</div>}
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" className="btn-secondary" onClick={onFechar}>
            Cancelar
          </button>
          <button type="submit" className="btn-primary" disabled={enviando}>
            {enviando && <Spinner />} Salvar
          </button>
        </div>
      </form>
    </Modal>
  );
}

function ModalDependentes({ servidor, onFechar }: { servidor: Servidor; onFechar: () => void }) {
  const [lista, setLista] = useState<Dependente[]>([]);
  const [carregando, setCarregando] = useState(true);
  const [novo, setNovo] = useState<{ cpf: string; nome: string; dep_irrf: boolean }>({
    cpf: "",
    nome: "",
    dep_irrf: true,
  });
  const [erro, setErro] = useState<string | null>(null);
  const { toast } = useToast();

  function recarregar() {
    setCarregando(true);
    apiGet<Dependente[]>(`/api/servidores/${servidor.id}/dependentes`)
      .then(setLista)
      .finally(() => setCarregando(false));
  }

  useEffect(() => {
    recarregar();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [servidor.id]);

  async function adicionar() {
    setErro(null);
    if (novo.cpf && !cpfValido(novo.cpf)) {
      setErro("CPF do dependente inválido");
      return;
    }
    try {
      await apiPost(`/api/servidores/${servidor.id}/dependentes`, {
        cpf_dep: novo.cpf ? somenteDigitos(novo.cpf) : null,
        nome: novo.nome.trim() || null,
        dep_irrf: novo.dep_irrf,
      });
      setNovo({ cpf: "", nome: "", dep_irrf: true });
      recarregar();
      toast("sucesso", "Dependente adicionado");
    } catch (exc) {
      setErro(exc instanceof ApiError ? exc.detail : "Erro ao adicionar");
    }
  }

  async function remover(id: string) {
    try {
      await apiDelete(`/api/servidores/${servidor.id}/dependentes/${id}`);
      recarregar();
    } catch (exc) {
      toast("erro", exc instanceof ApiError ? exc.detail : "Erro ao remover");
    }
  }

  return (
    <Modal aberto titulo={`Dependentes de ${servidor.nome || formatarCpf(servidor.cpf)}`} onFechar={onFechar} largura="lg">
      <div className="space-y-4">
        <div className="table-wrap">
          <table className="min-w-full">
            <thead>
              <tr>
                <th className="th">CPF</th>
                <th className="th">Nome</th>
                <th className="th">Dep. IRRF</th>
                <th className="th" />
              </tr>
            </thead>
            <tbody>
              {!carregando && lista.length === 0 && (
                <tr>
                  <td className="td text-slate-500" colSpan={4}>
                    Nenhum dependente cadastrado.
                  </td>
                </tr>
              )}
              {lista.map((d) => (
                <tr key={d.id}>
                  <td className="td font-mono">{d.cpf_dep ? formatarCpf(d.cpf_dep) : "—"}</td>
                  <td className="td">{d.nome || "—"}</td>
                  <td className="td">{d.dep_irrf ? "Sim" : "Não"}</td>
                  <td className="td text-right">
                    <button className="text-red-600 hover:underline" onClick={() => remover(d.id)}>
                      Remover
                    </button>
                  </td>
                </tr>
              ))}
              <tr className="bg-slate-50">
                <td className="td">
                  <input
                    className="input"
                    placeholder="CPF (opcional)"
                    value={novo.cpf}
                    onChange={(e) => setNovo({ ...novo, cpf: aplicarMascaraCpf(e.target.value) })}
                  />
                </td>
                <td className="td">
                  <input
                    className="input"
                    placeholder="Nome"
                    value={novo.nome}
                    onChange={(e) => setNovo({ ...novo, nome: e.target.value })}
                  />
                </td>
                <td className="td">
                  <label className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      checked={novo.dep_irrf}
                      onChange={(e) => setNovo({ ...novo, dep_irrf: e.target.checked })}
                    />
                    IRRF
                  </label>
                </td>
                <td className="td text-right">
                  <button className="btn-primary" onClick={adicionar} type="button">
                    Adicionar
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        {erro && <div className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{erro}</div>}
        <div className="flex justify-end">
          <button className="btn-secondary" onClick={onFechar}>
            Fechar
          </button>
        </div>
      </div>
    </Modal>
  );
}

const PREVIEW_MAX_LINHAS = 10;

function ModalCsv({ onFechar, onImportado }: { onFechar: () => void; onImportado: () => void }) {
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [preview, setPreview] = useState<string[][]>([]);
  const [totalLinhas, setTotalLinhas] = useState(0);
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const { toast } = useToast();

  async function onArquivo(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (!f) return;
    setArquivo(f);
    const texto = await f.text();
    const linhas = texto.split(/\r?\n/).filter((l) => l.trim());
    setTotalLinhas(linhas.length);
    setPreview(linhas.slice(0, PREVIEW_MAX_LINHAS).map((l) => l.split(";")));
  }

  async function confirmar() {
    if (!arquivo) return;
    setEnviando(true);
    setErro(null);
    try {
      const fd = new FormData();
      fd.append("arquivo", arquivo);
      const resultado = await apiUpload<ImportacaoCsvResultado>("/api/servidores/importar-csv", fd);
      toast("sucesso", `${resultado.criados} criados, ${resultado.ignorados_duplicados} duplicados, ${resultado.ignorados_invalidos} inválidos`);
      onImportado();
    } catch (exc) {
      setErro(exc instanceof ApiError ? exc.detail : "Falha ao importar");
    } finally {
      setEnviando(false);
    }
  }

  const cabecalhos = useMemo(() => ["CPF", "Nome", "Matrícula"], []);

  return (
    <Modal aberto titulo="Importar servidores (CSV)" onFechar={onFechar} largura="lg">
      <div className="space-y-4">
        <div className="rounded-md border-2 border-dashed border-slate-300 p-6 text-center">
          <p className="text-sm text-slate-600 mb-3">
            Formato esperado: <code>cpf;nome;matricula</code> (cabeçalho opcional)
          </p>
          <input type="file" accept=".csv,text/csv" onChange={onArquivo} />
          {arquivo && (
            <p className="mt-2 text-sm text-slate-700">
              {arquivo.name} ({Math.round(arquivo.size / 1024)} KB)
            </p>
          )}
        </div>
        {preview.length > 0 && (
          <>
            <div className="text-sm text-slate-700">
              {totalLinhas} {totalLinhas === 1 ? "linha detectada" : "linhas detectadas"}
              {totalLinhas > preview.length && (
                <> — pré-visualização das {preview.length} primeiras (todas serão importadas)</>
              )}
            </div>
            <div className="table-wrap max-h-64 overflow-y-auto">
              <table className="min-w-full">
                <thead className="sticky top-0 bg-white">
                  <tr>
                    {cabecalhos.map((c) => (
                      <th key={c} className="th">{c}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {preview.map((l, idx) => (
                    <tr key={idx}>
                      {cabecalhos.map((_, c) => (
                        <td key={c} className="td">{l[c] || ""}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
        {erro && <div className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{erro}</div>}
        <div className="flex justify-end gap-2">
          <button className="btn-secondary" onClick={onFechar}>Cancelar</button>
          <button className="btn-primary" onClick={confirmar} disabled={!arquivo || enviando}>
            {enviando && <Spinner />} Confirmar importação
          </button>
        </div>
      </div>
    </Modal>
  );
}
