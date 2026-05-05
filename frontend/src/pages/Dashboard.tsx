import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiGet } from "../api/client";
import type { Certificado, Execucao, ServidorListagem } from "../api/tipos";
import { BadgeStatusExecucao } from "../components/Badge";
import { formatarData, formatarDataHora, diasAte, competenciaLegivel } from "../utils/format";

function resumoProgresso(progresso: Record<string, unknown>): {
  divergentes: number | null;
  total: number | null;
} {
  const r = (progresso?.resumo ?? null) as Record<string, number> | null;
  if (!r) return { divergentes: null, total: null };
  return {
    divergentes: typeof r.divergentes === "number" ? r.divergentes : null,
    total: typeof r.total_resultados === "number" ? r.total_resultados : null,
  };
}

export function Dashboard() {
  const [servidores, setServidores] = useState<ServidorListagem | null>(null);
  const [execucoes, setExecucoes] = useState<Execucao[]>([]);
  const [cert, setCert] = useState<Certificado | null>(null);
  const [pagina, setPagina] = useState(1);
  const porPagina = 10;

  useEffect(() => {
    apiGet<ServidorListagem>("/api/servidores?pagina=1&por_pagina=1").then(setServidores).catch(() => {});
    apiGet<Execucao[]>("/api/execucoes").then(setExecucoes).catch(() => {});
    apiGet<Certificado | null>("/api/configuracoes/certificado").then(setCert).catch(() => {});
  }, []);

  const hoje = new Date();
  const mesAtual = hoje.toISOString().slice(0, 7);
  const execMes = execucoes.filter((e) => (e.criado_em || "").startsWith(mesAtual));
  const divergenciasMes = execMes.reduce((s, e) => {
    const { divergentes } = resumoProgresso(e.progresso || {});
    return s + (divergentes || 0);
  }, 0);

  const diasParaVencer = cert ? diasAte(cert.valido_ate) : null;
  const certExpirado = diasParaVencer !== null && diasParaVencer < 0;
  const certVenceEmBreve = diasParaVencer !== null && diasParaVencer >= 0 && diasParaVencer <= 30;

  const totalPaginas = Math.max(1, Math.ceil(execucoes.length / porPagina));
  const paginaAtual = Math.min(pagina, totalPaginas);
  const inicio = (paginaAtual - 1) * porPagina;
  const fatia = execucoes.slice(inicio, inicio + porPagina);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold text-slate-800">Dashboard</h1>
        <Link to="/execucoes/nova" className="btn-primary">
          Nova Execução
        </Link>
      </div>

      {certExpirado && (
        <div className="rounded-md border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-800">
          Certificado digital expirado. Acesse <Link to="/configuracoes" className="underline">Configurações</Link> para renovar.
        </div>
      )}
      {!certExpirado && certVenceEmBreve && (
        <div className="rounded-md border border-yellow-300 bg-yellow-50 px-4 py-3 text-sm text-yellow-800">
          Certificado vence em {diasParaVencer} dias.
        </div>
      )}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
        <Card titulo="Servidores cadastrados" valor={servidores ? String(servidores.total) : "—"} />
        <Card titulo="Execuções este mês" valor={String(execMes.length)} />
        <Card titulo="Divergências este mês" valor={String(divergenciasMes)} />
        <Card
          titulo="Certificado"
          valor={cert ? `Válido até ${formatarData(cert.valido_ate)}` : "Não cadastrado"}
          tomValor={certExpirado ? "text-red-600" : certVenceEmBreve ? "text-yellow-700" : cert ? "text-green-700" : "text-slate-500"}
        />
      </div>

      <div className="card overflow-hidden">
        <div className="border-b px-5 py-3 text-base font-semibold text-slate-800">
          Execuções recentes
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full">
            <thead>
              <tr>
                <th className="th">Data</th>
                <th className="th">Período</th>
                <th className="th">Servidores</th>
                <th className="th">Divergências</th>
                <th className="th">Status</th>
                <th className="th">Ações</th>
              </tr>
            </thead>
            <tbody>
              {fatia.length === 0 && (
                <tr>
                  <td className="td text-slate-500" colSpan={6}>
                    Nenhuma execução ainda.
                  </td>
                </tr>
              )}
              {fatia.map((e) => {
                const { divergentes } = resumoProgresso(e.progresso || {});
                const ids = ((e.progresso as Record<string, unknown>)?.servidores_ids as string[] | undefined) || [];
                return (
                  <tr key={e.id} className="hover:bg-slate-50">
                    <td className="td">{formatarDataHora(e.criado_em)}</td>
                    <td className="td">
                      {competenciaLegivel(e.periodo_inicio.slice(0, 7))} a {competenciaLegivel(e.periodo_fim.slice(0, 7))}
                    </td>
                    <td className="td">{ids.length || "—"}</td>
                    <td className="td">{divergentes ?? "—"}</td>
                    <td className="td"><BadgeStatusExecucao status={e.status} /></td>
                    <td className="td space-x-3">
                      {["concluido", "erro_parcial"].includes(e.status) && (
                        <Link to={`/relatorios/${e.id}`} className="text-brand-600 hover:underline">
                          Ver relatório
                        </Link>
                      )}
                      {["em_andamento", "pendente"].includes(e.status) && (
                        <Link to={`/execucoes/${e.id}/progresso`} className="text-brand-600 hover:underline">
                          Acompanhar
                        </Link>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {totalPaginas > 1 && (
          <div className="flex items-center justify-between border-t px-5 py-3 text-sm">
            <span className="text-slate-600">
              Página {paginaAtual} de {totalPaginas}
            </span>
            <div className="space-x-2">
              <button className="btn-secondary" disabled={paginaAtual <= 1} onClick={() => setPagina(paginaAtual - 1)}>
                Anterior
              </button>
              <button className="btn-secondary" disabled={paginaAtual >= totalPaginas} onClick={() => setPagina(paginaAtual + 1)}>
                Próximo
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function Card({ titulo, valor, tomValor }: { titulo: string; valor: string; tomValor?: string }) {
  return (
    <div className="card p-5">
      <div className="text-sm text-slate-500">{titulo}</div>
      <div className={`mt-2 text-2xl font-semibold ${tomValor ?? "text-slate-800"}`}>{valor}</div>
    </div>
  );
}
