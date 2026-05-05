import { ChangeEvent, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError, apiGet, apiPost, apiUpload } from "../api/client";
import type { Execucao, ServidorListagem, Servidor, Upload } from "../api/tipos";
import { Spinner } from "../components/Spinner";
import { useToast } from "../components/Toast";
import { competenciaLegivel, formatarData } from "../utils/format";
import { formatarCpf } from "../utils/cpf";

type Passo = 1 | 2 | 3 | 4 | 5;

function competenciaValida(c: string): boolean {
  return /^\d{4}-(0[1-9]|1[0-2])$/.test(c);
}

function diffMeses(inicio: string, fim: string): number {
  const [ai, mi] = inicio.split("-").map(Number);
  const [af, mf] = fim.split("-").map(Number);
  return (af - ai) * 12 + (mf - mi) + 1;
}

export function NovaExecucao() {
  const navegar = useNavigate();
  const { toast } = useToast();
  const [passo, setPasso] = useState<Passo>(1);

  const [inicio, setInicio] = useState("");
  const [fim, setFim] = useState("");
  const [erroPeriodo, setErroPeriodo] = useState<string | null>(null);

  const [modoSelecao, setModoSelecao] = useState<"todos" | "manual">("todos");
  const [servidoresTodos, setServidoresTodos] = useState<Servidor[]>([]);
  const [selecionados, setSelecionados] = useState<Set<string>>(new Set());
  const [buscaServ, setBuscaServ] = useState("");
  const [carregandoServ, setCarregandoServ] = useState(false);

  const [cookie, setCookie] = useState("");
  const [apenasBaixar, setApenasBaixar] = useState(false);
  const [erroCookie, setErroCookie] = useState<string | null>(null);

  const [arquivoPdf, setArquivoPdf] = useState<File | null>(null);
  const [upload, setUpload] = useState<Upload | null>(null);
  const [detectando, setDetectando] = useState(false);
  const [erroUpload, setErroUpload] = useState<string | null>(null);

  const [enviando, setEnviando] = useState(false);

  useEffect(() => {
    if (passo !== 2 || modoSelecao !== "manual") return;
    setCarregandoServ(true);
    apiGet<ServidorListagem>("/api/servidores?pagina=1&por_pagina=100")
      .then((r) => setServidoresTodos(r.itens))
      .finally(() => setCarregandoServ(false));
  }, [passo, modoSelecao]);

  useEffect(() => {
    if (passo !== 2 || modoSelecao !== "todos") return;
    let cancelado = false;
    setCarregandoServ(true);
    (async () => {
      try {
        // Backend limita por_pagina <= 100 (servidores.py:49). Paginamos
        // ate cobrir o total para nao deixar o usuario com "0 selecionados"
        // quando o tenant tem mais de 100 servidores. Limite de 50 paginas
        // como protecao caso o backend devolva total desatualizado.
        const ids: string[] = [];
        let pagina = 1;
        let total = Infinity;
        while (ids.length < total && pagina <= 50) {
          const r = await apiGet<ServidorListagem>(
            `/api/servidores?pagina=${pagina}&por_pagina=100`,
          );
          total = r.total;
          for (const s of r.itens) {
            if (s.ativo) ids.push(s.id);
          }
          if (r.itens.length === 0) break;
          pagina += 1;
        }
        if (!cancelado) setSelecionados(new Set(ids));
      } catch (exc) {
        if (!cancelado) {
          toast(
            "erro",
            exc instanceof ApiError ? exc.detail : "Falha ao carregar servidores ativos",
          );
        }
      } finally {
        if (!cancelado) setCarregandoServ(false);
      }
    })();
    return () => {
      cancelado = true;
    };
  }, [passo, modoSelecao, toast]);

  const servidoresFiltrados = useMemo(() => {
    const termo = buscaServ.trim().toLowerCase();
    if (!termo) return servidoresTodos;
    return servidoresTodos.filter(
      (s) => (s.nome || "").toLowerCase().includes(termo) || s.cpf.includes(termo.replace(/\D/g, "")),
    );
  }, [servidoresTodos, buscaServ]);

  function validarPasso1(): boolean {
    setErroPeriodo(null);
    if (!competenciaValida(inicio) || !competenciaValida(fim)) {
      setErroPeriodo("Informe competência no formato YYYY-MM");
      return false;
    }
    if (inicio > fim) {
      setErroPeriodo("competência fim deve ser >= competência início");
      return false;
    }
    if (diffMeses(inicio, fim) > 12) {
      setErroPeriodo("Período máximo: 12 meses");
      return false;
    }
    return true;
  }

  function validarPasso3(): boolean {
    setErroCookie(null);
    const c = cookie.trim();
    if (!c) {
      setErroCookie("Cole o cookie copiado do Chrome");
      return false;
    }
    if (!c.includes("ASP.NET_SessionId")) {
      setErroCookie(
        "Cookie inválido — não contém ASP.NET_SessionId. " +
          "Copie o valor inteiro do cabeçalho Cookie de uma requisição " +
          "autenticada do eSocial WEB Geral.",
      );
      return false;
    }
    return true;
  }

  function avancarDoPasso3() {
    if (!validarPasso3()) return;
    // Modo so-download pula a etapa de upload de ficha.
    setPasso(apenasBaixar ? 5 : 4);
  }

  function voltarDoPasso5() {
    setPasso(apenasBaixar ? 3 : 4);
  }

  async function onPdfSelecionado(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (!f) return;
    setArquivoPdf(f);
    setUpload(null);
    setErroUpload(null);
    setDetectando(true);
    try {
      const fd = new FormData();
      fd.append("arquivo", f);
      const up = await apiUpload<Upload>("/api/uploads", fd);
      setUpload(up);
    } catch (exc) {
      setErroUpload(exc instanceof ApiError ? exc.detail : "Falha no upload");
    } finally {
      setDetectando(false);
    }
  }

  async function iniciar() {
    setEnviando(true);
    try {
      const body = {
        competencia_inicio: inicio,
        competencia_fim: fim,
        servidores_ids: Array.from(selecionados),
        cookie: cookie.trim(),
        upload_id: apenasBaixar ? null : upload?.id ?? null,
        apenas_baixar_xmls: apenasBaixar,
      };
      const exec = await apiPost<Execucao>("/api/execucoes", body);
      toast("sucesso", "Execução iniciada");
      navegar(`/execucoes/${exec.id}/progresso`);
    } catch (exc) {
      toast("erro", exc instanceof ApiError ? exc.detail : "Falha ao iniciar");
    } finally {
      setEnviando(false);
    }
  }

  return (
    <div className="space-y-6 max-w-4xl">
      <h1 className="text-2xl font-semibold text-slate-800">Nova Execução</h1>

      <Stepper passo={passo} apenasBaixar={apenasBaixar} />

      {passo === 1 && (
        <div className="card p-6 space-y-4">
          <h2 className="text-lg font-semibold text-slate-800">Selecione o período de apuração</h2>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="label">Competência início (YYYY-MM)</label>
              <input
                className="input"
                placeholder="2025-01"
                value={inicio}
                onChange={(e) => setInicio(e.target.value)}
              />
            </div>
            <div>
              <label className="label">Competência fim (YYYY-MM)</label>
              <input
                className="input"
                placeholder="2025-12"
                value={fim}
                onChange={(e) => setFim(e.target.value)}
              />
            </div>
          </div>
          {erroPeriodo && (
            <div className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
              {erroPeriodo}
            </div>
          )}
          <div className="flex justify-end">
            <button className="btn-primary" onClick={() => validarPasso1() && setPasso(2)}>
              Próximo
            </button>
          </div>
        </div>
      )}

      {passo === 2 && (
        <div className="card p-6 space-y-4">
          <h2 className="text-lg font-semibold text-slate-800">Selecione os servidores</h2>
          <div className="space-y-2 text-sm">
            <label className="flex items-center gap-2">
              <input
                type="radio"
                checked={modoSelecao === "todos"}
                onChange={() => setModoSelecao("todos")}
              />
              Todos os servidores ativos
            </label>
            <label className="flex items-center gap-2">
              <input
                type="radio"
                checked={modoSelecao === "manual"}
                onChange={() => {
                  setModoSelecao("manual");
                  setSelecionados(new Set());
                }}
              />
              Selecionar manualmente
            </label>
          </div>

          {modoSelecao === "manual" && (
            <div className="space-y-3">
              <div className="flex items-center gap-3">
                <input
                  className="input max-w-sm"
                  placeholder="Buscar por nome ou CPF"
                  value={buscaServ}
                  onChange={(e) => setBuscaServ(e.target.value)}
                />
                {carregandoServ && <Spinner className="h-4 w-4 text-slate-500" />}
                <button
                  type="button"
                  className="text-sm text-brand-600 hover:underline"
                  onClick={() => setSelecionados(new Set(servidoresFiltrados.map((s) => s.id)))}
                >
                  Selecionar todos visíveis
                </button>
              </div>
              <div className="table-wrap max-h-80 overflow-y-auto">
                <table className="min-w-full">
                  <thead>
                    <tr>
                      <th className="th w-10" />
                      <th className="th">CPF</th>
                      <th className="th">Nome</th>
                      <th className="th">Ativo</th>
                    </tr>
                  </thead>
                  <tbody>
                    {servidoresFiltrados.map((s) => {
                      const sel = selecionados.has(s.id);
                      return (
                        <tr key={s.id} className="hover:bg-slate-50">
                          <td className="td">
                            <input
                              type="checkbox"
                              checked={sel}
                              onChange={(e) => {
                                const novo = new Set(selecionados);
                                if (e.target.checked) novo.add(s.id);
                                else novo.delete(s.id);
                                setSelecionados(novo);
                              }}
                            />
                          </td>
                          <td className="td font-mono">{formatarCpf(s.cpf)}</td>
                          <td className="td">{s.nome || "—"}</td>
                          <td className="td">{s.ativo ? "Sim" : "Não"}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          <div className="flex items-center gap-2 text-sm text-slate-600">
            {modoSelecao === "todos" && carregandoServ && (
              <Spinner className="h-4 w-4 text-slate-500" />
            )}
            {selecionados.size} servidores selecionados
          </div>

          <div className="flex justify-between">
            <button className="btn-secondary" onClick={() => setPasso(1)}>Voltar</button>
            <button
              className="btn-primary"
              onClick={() => setPasso(3)}
              disabled={selecionados.size === 0}
            >
              Próximo
            </button>
          </div>
        </div>
      )}

      {passo === 3 && (
        <div className="card p-6 space-y-4">
          <h2 className="text-lg font-semibold text-slate-800">
            Cookie do eSocial WEB
          </h2>
          <div className="rounded border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700 space-y-1">
            <p><strong>Como capturar:</strong></p>
            <ol className="list-decimal pl-5 space-y-0.5">
              <li>Abra o eSocial no Chrome com seu certificado digital e selecione o perfil de procurador correto.</li>
              <li>Abra DevTools (F12) → aba Network.</li>
              <li>Clique em qualquer requisição autenticada → Headers → Request Headers → copie o valor inteiro do <code>Cookie:</code>.</li>
              <li>Cole abaixo. O cookie expira em algumas horas — use o mais recente possível.</li>
            </ol>
          </div>
          <div>
            <label className="label">Cookie</label>
            <textarea
              className="input min-h-[120px] font-mono text-xs"
              placeholder="ASP.NET_SessionId=...; TipoAcessoGovBr=x509; SeloGovBr=3; Origem=govbr; ..."
              value={cookie}
              onChange={(e) => setCookie(e.target.value)}
              spellCheck={false}
              autoComplete="off"
            />
          </div>
          <label className="flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              className="mt-0.5"
              checked={apenasBaixar}
              onChange={(e) => setApenasBaixar(e.target.checked)}
            />
            <span>
              <strong>Apenas baixar XMLs</strong> — não fazer confronto com
              ficha financeira. Útil para adiantar os downloads enquanto o
              PDF da folha não está pronto.
            </span>
          </label>
          {erroCookie && (
            <div className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
              {erroCookie}
            </div>
          )}
          <div className="flex justify-between">
            <button className="btn-secondary" onClick={() => setPasso(2)}>Voltar</button>
            <button className="btn-primary" onClick={avancarDoPasso3}>
              Próximo
            </button>
          </div>
        </div>
      )}

      {passo === 4 && (
        <div className="card p-6 space-y-4">
          <h2 className="text-lg font-semibold text-slate-800">Upload da ficha financeira (PDF)</h2>
          <div className="rounded-md border-2 border-dashed border-slate-300 p-6 text-center">
            <input type="file" accept="application/pdf" onChange={onPdfSelecionado} />
            {arquivoPdf && (
              <p className="mt-2 text-sm text-slate-700">
                {arquivoPdf.name} ({Math.round(arquivoPdf.size / 1024)} KB)
              </p>
            )}
            {detectando && (
              <div className="mt-2 flex items-center justify-center gap-2 text-sm text-slate-500">
                <Spinner /> Detectando formato...
              </div>
            )}
            {upload && upload.parser_detectado && (
              <div className="mt-3 rounded border border-green-200 bg-green-50 px-3 py-2 text-sm text-green-800">
                ✅ Formato reconhecido: <strong>{upload.parser_detectado}</strong>
              </div>
            )}
            {upload && !upload.parser_detectado && (
              <div className="mt-3 rounded border border-yellow-200 bg-yellow-50 px-3 py-2 text-sm text-yellow-800">
                ⚠ Formato não reconhecido. Será processado por IA (Claude) com custo adicional estimado.
              </div>
            )}
          </div>
          {erroUpload && (
            <div className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
              {erroUpload}
            </div>
          )}
          <div className="flex justify-between">
            <button className="btn-secondary" onClick={() => setPasso(3)}>Voltar</button>
            <button
              className="btn-primary"
              onClick={() => setPasso(5)}
              disabled={!upload}
            >
              Próximo
            </button>
          </div>
        </div>
      )}

      {passo === 5 && (
        <div className="card p-6 space-y-4">
          <h2 className="text-lg font-semibold text-slate-800">Confirme os dados</h2>
          <ul className="divide-y rounded border border-slate-200 bg-slate-50 text-sm">
            <li className="flex justify-between px-4 py-2">
              <span className="text-slate-500">Período</span>
              <strong>{competenciaLegivel(inicio)} a {competenciaLegivel(fim)}</strong>
            </li>
            <li className="flex justify-between px-4 py-2">
              <span className="text-slate-500">Servidores</span>
              <strong>{selecionados.size}</strong>
            </li>
            <li className="flex justify-between px-4 py-2">
              <span className="text-slate-500">Modo</span>
              <strong>
                {apenasBaixar ? "Apenas baixar XMLs (sem confronto)" : "Confronto completo"}
              </strong>
            </li>
            <li className="flex justify-between px-4 py-2">
              <span className="text-slate-500">Cookie</span>
              <strong>{cookie.length} caracteres</strong>
            </li>
            {!apenasBaixar && (
              <li className="flex justify-between px-4 py-2">
                <span className="text-slate-500">Ficha</span>
                <strong>
                  {upload?.nome_arquivo} {upload?.parser_detectado ? `(${upload.parser_detectado})` : "(IA)"}
                </strong>
              </li>
            )}
            <li className="flex justify-between px-4 py-2">
              <span className="text-slate-500">Criado em</span>
              <strong>{formatarData(new Date().toISOString())}</strong>
            </li>
          </ul>
          <div className="flex justify-between">
            <button className="btn-secondary" onClick={voltarDoPasso5}>Voltar</button>
            <button className="btn-primary" onClick={iniciar} disabled={enviando}>
              {enviando && <Spinner />} Iniciar Execução
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function Stepper({ passo, apenasBaixar }: { passo: Passo; apenasBaixar: boolean }) {
  const rotulos = ["Período", "Servidores", "Cookie", "Ficha", "Confirmar"];
  return (
    <ol className="flex items-center gap-2 text-sm">
      {rotulos.map((r, idx) => {
        const n = (idx + 1) as Passo;
        const pulado = apenasBaixar && n === 4;
        const atual = n === passo;
        const feito = n < passo && !pulado;
        return (
          <li key={r} className="flex items-center gap-2">
            <span
              className={`flex h-7 w-7 items-center justify-center rounded-full border text-xs font-semibold ${
                pulado
                  ? "border-slate-200 bg-slate-100 text-slate-400 line-through"
                  : atual
                    ? "border-brand-600 bg-brand-600 text-white"
                    : feito
                      ? "border-green-600 bg-green-600 text-white"
                      : "border-slate-300 bg-white text-slate-500"
              }`}
            >
              {n}
            </span>
            <span
              className={
                pulado
                  ? "text-slate-400 line-through"
                  : atual
                    ? "font-medium text-slate-800"
                    : "text-slate-500"
              }
            >
              {r}
            </span>
            {idx < 4 && <span className="mx-2 text-slate-300">→</span>}
          </li>
        );
      })}
    </ol>
  );
}
