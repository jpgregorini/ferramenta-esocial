import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { apiDownload, apiGet } from "../api/client";
import type { LinhaDivergencia, LinhaResultado, ResumoRelatorio } from "../api/tipos";
import { Badge } from "../components/Badge";
import { Spinner } from "../components/Spinner";
import { competenciaLegivel, formatarMoeda } from "../utils/format";
import { formatarCpf } from "../utils/cpf";

type Aba = "resultados" | "divergentes_por_campo";

const STATUS_LABEL: Record<string, string> = {
  ok: "OK",
  divergente: "Divergente",
  ausente_xml: "Sem XML",
  ausente_ficha: "Sem ficha",
  erro_scraping: "Erro download",
  erro_parser: "Erro parser",
};

function corDaLinha(status: string): string {
  if (status === "ok") return "bg-green-50 hover:bg-green-100";
  if (status === "divergente") return "bg-red-50 hover:bg-red-100";
  return "bg-slate-50 hover:bg-slate-100";
}

function celulaComparada(
  esocial: number | undefined,
  ficha: number | undefined,
  divergente: boolean,
): JSX.Element {
  const cor = divergente ? "text-red-700 font-semibold" : "text-slate-700";
  return (
    <div className="text-right text-xs">
      <div className={cor}>{formatarMoeda(esocial ?? 0)}</div>
      <div className="text-slate-400">{formatarMoeda(ficha ?? 0)}</div>
    </div>
  );
}

export function Relatorio() {
  const { id } = useParams();
  const [resumo, setResumo] = useState<ResumoRelatorio | null>(null);
  const [linhas, setLinhas] = useState<LinhaResultado[]>([]);
  const [divs, setDivs] = useState<LinhaDivergencia[]>([]);
  const [carregando, setCarregando] = useState(false);
  const [aba, setAba] = useState<Aba>("resultados");
  const [filtroComp, setFiltroComp] = useState("");
  const [filtroStatus, setFiltroStatus] = useState<"" | "ok" | "divergente" | "outros">("");
  const [filtroBusca, setFiltroBusca] = useState("");
  const [pagina, setPagina] = useState(1);
  const porPagina = 50;

  useEffect(() => {
    if (!id) return;
    apiGet<ResumoRelatorio>(`/api/relatorios/${id}`).then(setResumo).catch(() => {});
  }, [id]);

  useEffect(() => {
    if (!id || aba !== "resultados") return;
    setCarregando(true);
    apiGet<LinhaResultado[]>(`/api/relatorios/${id}/resultados`)
      .then(setLinhas)
      .finally(() => setCarregando(false));
  }, [id, aba]);

  useEffect(() => {
    if (!id || aba !== "divergentes_por_campo") return;
    setCarregando(true);
    apiGet<LinhaDivergencia[]>(`/api/relatorios/${id}/divergencias`)
      .then(setDivs)
      .finally(() => setCarregando(false));
  }, [id, aba]);

  useEffect(() => {
    setPagina(1);
  }, [aba, filtroComp, filtroStatus, filtroBusca]);

  const linhasFiltradas = useMemo(() => {
    const termo = filtroBusca.trim().toLowerCase();
    const cpfTermo = termo.replace(/\D/g, "");
    return linhas.filter((l) => {
      if (filtroComp && l.competencia !== filtroComp) return false;
      if (filtroStatus === "ok" && l.status !== "ok") return false;
      if (filtroStatus === "divergente" && l.status !== "divergente") return false;
      if (filtroStatus === "outros" && (l.status === "ok" || l.status === "divergente")) return false;
      if (termo) {
        const nome = (l.nome_servidor || "").toLowerCase();
        const cpf = l.cpf || "";
        if (!nome.includes(termo) && !(cpfTermo && cpf.includes(cpfTermo))) return false;
      }
      return true;
    });
  }, [linhas, filtroComp, filtroStatus, filtroBusca]);

  const totalPaginas = Math.max(1, Math.ceil(linhasFiltradas.length / porPagina));
  const inicio = (pagina - 1) * porPagina;
  const fatia = linhasFiltradas.slice(inicio, inicio + porPagina);

  async function exportar() {
    if (!id) return;
    const blob = await apiDownload(`/api/relatorios/${id}/exportar-xlsx`);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `relatorio_${id}.xlsx`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function baixarXml(linha: LinhaResultado) {
    if (!id || !linha.tem_xml) return;
    const url = `/api/relatorios/${id}/xml?servidor_id=${linha.servidor_id}&competencia=${linha.competencia}`;
    const blob = await apiDownload(url);
    const obj = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = obj;
    a.download = `s5002_${linha.competencia}_${linha.cpf}.xml`;
    a.click();
    URL.revokeObjectURL(obj);
  }

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-slate-800">Relatório da Execução</h1>
          {resumo && (
            <div className="mt-1 text-sm text-slate-600">
              {resumo.competencias.length > 0 && (
                <>Competências: {resumo.competencias.map(competenciaLegivel).join(", ")} · </>
              )}
              {resumo.total_resultados} servidor(es) processados
            </div>
          )}
        </div>
        <button className="btn-secondary" onClick={exportar}>
          Exportar Excel
        </button>
      </div>

      {resumo && (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
          <CardNumero tom="verde" rotulo="OK" valor={resumo.ok} />
          <CardNumero tom="vermelho" rotulo="Divergentes" valor={resumo.divergentes} />
          <CardNumero
            tom="cinza"
            rotulo="Ausente (XML/Ficha)"
            valor={resumo.ausente_xml + resumo.ausente_ficha}
          />
          <CardNumero tom="amarelo" rotulo="Erros" valor={resumo.erros} />
        </div>
      )}

      <div className="flex items-center gap-1 border-b border-slate-200">
        <TabBtn ativa={aba === "resultados"} onClick={() => setAba("resultados")}>
          Resultados <Badge tom="cinza">{resumo?.total_resultados ?? 0}</Badge>
        </TabBtn>
        <TabBtn
          ativa={aba === "divergentes_por_campo"}
          onClick={() => setAba("divergentes_por_campo")}
        >
          Divergências por campo <Badge tom="vermelho">{resumo?.divergentes ?? 0}</Badge>
        </TabBtn>
      </div>

      {aba === "resultados" && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-end gap-3">
            <div>
              <label className="label">Competência</label>
              <select
                className="input"
                value={filtroComp}
                onChange={(e) => setFiltroComp(e.target.value)}
              >
                <option value="">Todas</option>
                {resumo?.competencias.map((c) => (
                  <option key={c} value={c}>
                    {competenciaLegivel(c)}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="label">Status</label>
              <select
                className="input"
                value={filtroStatus}
                onChange={(e) => setFiltroStatus(e.target.value as typeof filtroStatus)}
              >
                <option value="">Todos</option>
                <option value="ok">OK</option>
                <option value="divergente">Divergente</option>
                <option value="outros">Não processados / Erros</option>
              </select>
            </div>
            <div className="flex-1 min-w-[200px]">
              <label className="label">Servidor (CPF ou nome)</label>
              <input
                className="input"
                value={filtroBusca}
                onChange={(e) => setFiltroBusca(e.target.value)}
              />
            </div>
            {carregando && <Spinner className="h-4 w-4 text-slate-500 mb-2" />}
          </div>

          <div className="text-xs text-slate-500">
            Cada célula numérica mostra <strong>eSocial</strong> (em cima) e{" "}
            <strong>Ficha</strong> (em baixo). Linha verde = sem divergência, vermelha = ao menos
            um campo divergente.
          </div>

          <div className="table-wrap">
            <table className="min-w-full text-sm">
              <thead>
                <tr>
                  <th className="th">Servidor</th>
                  <th className="th">Competência</th>
                  <th className="th">Status</th>
                  <th className="th text-right">Rend. Tributável</th>
                  <th className="th text-right">INSS</th>
                  <th className="th text-right">IRRF</th>
                  <th className="th text-right">Dependentes</th>
                  <th className="th text-right">Dedução Dep.</th>
                  <th className="th text-right">13º (IRRF)</th>
                  <th className="th text-center">XML</th>
                </tr>
              </thead>
              <tbody>
                {!carregando && fatia.length === 0 && (
                  <tr>
                    <td className="td text-slate-500" colSpan={10}>
                      Nenhum resultado com esses filtros.
                    </td>
                  </tr>
                )}
                {fatia.map((l) => {
                  const m = l.mensal || {};
                  const d13 = l.decimo_terceiro || {};
                  const div = (campo: string) =>
                    (m[campo]?.status ?? d13[campo]?.status) === "divergente";
                  return (
                    <tr
                      key={`${l.servidor_id}-${l.competencia}`}
                      className={corDaLinha(l.status)}
                    >
                      <td className="td">
                        <div className="font-mono text-xs">{formatarCpf(l.cpf)}</div>
                        <div className="text-xs text-slate-600">{l.nome_servidor || "—"}</div>
                      </td>
                      <td className="td">{competenciaLegivel(l.competencia)}</td>
                      <td className="td">
                        <span
                          className={
                            l.status === "ok"
                              ? "text-green-700 font-semibold"
                              : l.status === "divergente"
                                ? "text-red-700 font-semibold"
                                : "text-slate-600"
                          }
                        >
                          {STATUS_LABEL[l.status] || l.status}
                        </span>
                      </td>
                      <td className="td">
                        {celulaComparada(m.vlrRendTrib?.esocial, m.vlrRendTrib?.ficha, div("vlrRendTrib"))}
                      </td>
                      <td className="td">
                        {celulaComparada(m.vlrPrevOficial?.esocial, m.vlrPrevOficial?.ficha, div("vlrPrevOficial"))}
                      </td>
                      <td className="td">
                        {celulaComparada(m.vlrCRMen?.esocial, m.vlrCRMen?.ficha, div("vlrCRMen"))}
                      </td>
                      <td className="td">
                        <div className="text-right text-xs">
                          <div className={div("qtdDependentes") ? "text-red-700 font-semibold" : "text-slate-700"}>
                            {m.qtdDependentes?.esocial ?? 0}
                          </div>
                          <div className="text-slate-400">{m.qtdDependentes?.ficha ?? 0}</div>
                        </div>
                      </td>
                      <td className="td">
                        {celulaComparada(m.vlrDedDependentes?.esocial, m.vlrDedDependentes?.ficha, div("vlrDedDependentes"))}
                      </td>
                      <td className="td">
                        {d13.vlrCR13Men ? (
                          celulaComparada(d13.vlrCR13Men.esocial, d13.vlrCR13Men.ficha, div("vlrCR13Men"))
                        ) : (
                          <div className="text-right text-xs text-slate-300">—</div>
                        )}
                      </td>
                      <td className="td text-center">
                        <button
                          type="button"
                          disabled={!l.tem_xml}
                          onClick={() => baixarXml(l)}
                          className={`text-xs ${
                            l.tem_xml
                              ? "text-brand-600 hover:underline"
                              : "text-slate-300 cursor-not-allowed"
                          }`}
                          title={l.tem_xml ? "Baixar XML S-5002" : "Sem XML para esta competência"}
                        >
                          Baixar
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {totalPaginas > 1 && (
            <div className="flex items-center justify-between text-sm">
              <span className="text-slate-600">
                Página {pagina} de {totalPaginas} · {linhasFiltradas.length} linhas
              </span>
              <div className="space-x-2">
                <button
                  className="btn-secondary"
                  disabled={pagina <= 1}
                  onClick={() => setPagina(pagina - 1)}
                >
                  Anterior
                </button>
                <button
                  className="btn-secondary"
                  disabled={pagina >= totalPaginas}
                  onClick={() => setPagina(pagina + 1)}
                >
                  Próximo
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {aba === "divergentes_por_campo" && (
        <div className="space-y-3">
          <div className="text-xs text-slate-500">
            Uma linha por campo divergente. Útil para focar exatamente em quais valores não bateram.
          </div>
          <div className="table-wrap">
            <table className="min-w-full text-sm">
              <thead>
                <tr>
                  <th className="th">Servidor</th>
                  <th className="th">Competência</th>
                  <th className="th">Seção</th>
                  <th className="th">Campo</th>
                  <th className="th text-right">eSocial</th>
                  <th className="th text-right">Ficha</th>
                  <th className="th text-right">Delta</th>
                </tr>
              </thead>
              <tbody>
                {!carregando && divs.length === 0 && (
                  <tr>
                    <td className="td text-slate-500" colSpan={7}>
                      Nenhuma divergência registrada nesta execução.
                    </td>
                  </tr>
                )}
                {divs.map((d) => (
                  <tr key={d.id} className="bg-red-50 hover:bg-red-100">
                    <td className="td">
                      <div className="font-mono text-xs">{formatarCpf(d.cpf)}</div>
                      <div className="text-xs text-slate-600">{d.nome_servidor || "—"}</div>
                    </td>
                    <td className="td">{competenciaLegivel(d.competencia)}</td>
                    <td className="td">{d.secao === "decimo_terceiro" ? "13º" : "Mensal"}</td>
                    <td className="td">{d.campo_label}</td>
                    <td className="td text-right">{formatarMoeda(d.val_esocial)}</td>
                    <td className="td text-right">{formatarMoeda(d.val_ficha)}</td>
                    <td className="td text-right font-semibold text-red-700">
                      {formatarMoeda(d.delta)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

function CardNumero({
  rotulo,
  valor,
  tom,
}: {
  rotulo: string;
  valor: number;
  tom: "verde" | "vermelho" | "amarelo" | "cinza";
}) {
  const cores = {
    verde: "text-green-700",
    vermelho: "text-red-700",
    amarelo: "text-yellow-700",
    cinza: "text-slate-700",
  };
  return (
    <div className="card p-4">
      <div className="text-sm text-slate-500">{rotulo}</div>
      <div className={`mt-1 text-2xl font-bold ${cores[tom]}`}>{valor}</div>
    </div>
  );
}

function TabBtn({
  ativa,
  onClick,
  children,
}: {
  ativa: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      className={`relative flex items-center gap-2 px-4 py-2 text-sm font-medium transition-colors ${
        ativa
          ? "border-b-2 border-brand-600 text-brand-700"
          : "text-slate-600 hover:text-slate-800"
      }`}
    >
      {children}
    </button>
  );
}
