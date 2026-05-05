import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { apiGet } from "../api/client";
import type { EventoLog, Progresso as ProgressoTipo } from "../api/tipos";
import { BadgeStatusExecucao } from "../components/Badge";
import { Spinner } from "../components/Spinner";

interface ResumoExec {
  total_resultados?: number;
  ok?: number;
  divergentes?: number;
  ausente_xml?: number;
  ausente_ficha?: number;
  erros?: number;
}

export function Progresso() {
  const { id } = useParams();
  const [prog, setProg] = useState<ProgressoTipo | null>(null);
  const logBoxRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!id) return;
    let ativo = true;
    async function poll() {
      try {
        const p = await apiGet<ProgressoTipo>(`/api/execucoes/${id}/progresso`);
        if (!ativo) return;
        setProg(p);
      } catch {
        /* ignora erros transitorios */
      }
    }
    poll();
    const timer = setInterval(poll, 2000);
    return () => {
      ativo = false;
      clearInterval(timer);
    };
  }, [id]);

  const progresso = (prog?.progresso ?? {}) as Record<string, unknown>;
  const fase = String(progresso.fase ?? "pendente");
  const mensagem = String(progresso.mensagem ?? "");
  const totalPares = Number(progresso.total_pares ?? 0);
  const xmlsBaixados = Number(progresso.xmls_baixados ?? 0);
  const cacheAproveitado = Number(progresso.xmls_cache ?? 0);
  const semEvento = Number(progresso.xmls_sem_evento ?? 0);
  const errosDownload = Number(progresso.xmls_erros ?? 0);
  const processados = Number(
    progresso.processados ?? xmlsBaixados + cacheAproveitado + semEvento + errosDownload,
  );
  const percentual =
    totalPares > 0 ? Math.min(100, Math.round((processados / totalPares) * 100)) : 0;
  const eventos = ((progresso.eventos as EventoLog[] | undefined) ?? []).slice();
  const resumo = (progresso.resumo ?? {}) as ResumoExec;

  // Auto-scroll do log para o final quando chega evento novo.
  useEffect(() => {
    if (logBoxRef.current) {
      logBoxRef.current.scrollTop = logBoxRef.current.scrollHeight;
    }
  }, [eventos.length]);

  const status = prog?.status ?? "pendente";
  const finalizado = [
    "concluido",
    "erro_parcial",
    "erro",
    "erro_sessao",
    "erro_har",
    "cancelado",
  ].includes(status);

  const tituloFase = useMemo(() => {
    const mapa: Record<string, string> = {
      pendente: "Preparando execução...",
      iniciando: "Iniciando...",
      baixando_xmls: `Baixando XMLs do eSocial... (${processados}/${totalPares})`,
      processando_ficha: "Processando ficha financeira...",
      parseando_xmls: "Consolidando XMLs em modo anual...",
      confrontando: `Confrontando dados... (${processados}/${totalPares})`,
      finalizando: "Finalizando...",
      concluido: "Execução concluída",
      erro: "Execução com erro",
      erro_sessao: "Cookie do eSocial expirou",
      erro_har: "HAR está incompatível com o portal",
    };
    return mapa[fase] || mensagem || fase;
  }, [fase, mensagem, totalPares, processados]);

  return (
    <div className="space-y-6 max-w-4xl">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold text-slate-800">Progresso da Execução</h1>
        <BadgeStatusExecucao status={status} />
      </div>

      <div className="card p-6 space-y-4">
        <div className="flex items-center gap-3">
          {!finalizado && <Spinner className="h-5 w-5 text-brand-600" />}
          <div className="text-xl font-medium text-slate-800">{tituloFase}</div>
        </div>
        <div className="h-3 w-full overflow-hidden rounded-full bg-slate-100">
          <div
            className="h-full bg-brand-600 transition-all"
            style={{ width: `${percentual}%` }}
          />
        </div>
        <div className="grid grid-cols-4 gap-3 text-sm">
          <ContCard rotulo="Processados" valor={`${processados} / ${totalPares || "—"}`} />
          <ContCard rotulo="XMLs baixados" valor={String(xmlsBaixados)} />
          <ContCard rotulo="Cache aproveitado" valor={String(cacheAproveitado)} />
          <ContCard rotulo="Sem evento / Erros" valor={`${semEvento} / ${errosDownload}`} />
        </div>
      </div>

      <div className="card p-6">
        <h3 className="mb-3 text-base font-semibold text-slate-800">
          Log de atividade {eventos.length > 0 && (
            <span className="text-xs font-normal text-slate-500">
              ({eventos.length} eventos)
            </span>
          )}
        </h3>
        <div
          ref={logBoxRef}
          className="max-h-96 space-y-1 overflow-y-auto rounded border border-slate-200 bg-slate-900 p-3 font-mono text-xs text-slate-100"
        >
          {eventos.length === 0 && (
            <div className="text-slate-400">Aguardando mensagens do worker...</div>
          )}
          {eventos.map((e, i) => (
            <div key={i} className="leading-relaxed">
              <span className="text-slate-400">
                {new Date(e.ts).toLocaleTimeString("pt-BR")}
              </span>
              {" "}
              <span className="text-slate-100">{e.texto}</span>
            </div>
          ))}
        </div>
      </div>

      {status === "concluido" && (
        <div className="rounded-md border border-green-300 bg-green-50 p-5">
          <div className="mb-2 text-base font-semibold text-green-800">✅ Execução concluída com sucesso</div>
          <p className="text-sm text-green-800">
            {resumo.ok ?? 0} sem divergências · {resumo.divergentes ?? 0} com divergências · {(resumo.ausente_xml ?? 0) + (resumo.ausente_ficha ?? 0) + (resumo.erros ?? 0)} não processados
          </p>
          <Link to={`/relatorios/${id}`} className="btn-primary mt-3">
            Ver Relatório
          </Link>
        </div>
      )}
      {status === "erro_parcial" && (
        <div className="rounded-md border border-yellow-300 bg-yellow-50 p-5">
          <div className="mb-2 text-base font-semibold text-yellow-800">⚠ Execução concluída com erros</div>
          <div className="flex gap-2">
            <Link to={`/relatorios/${id}`} className="btn-primary">Ver Relatório</Link>
          </div>
        </div>
      )}
      {status === "erro" && (
        <div className="rounded-md border border-red-300 bg-red-50 p-5">
          <div className="mb-2 text-base font-semibold text-red-800">Erro na execução</div>
          <p className="text-sm text-red-700">{mensagem}</p>
        </div>
      )}
      {status === "erro_sessao" && (
        <div className="rounded-md border border-orange-300 bg-orange-50 p-5">
          <div className="mb-2 text-base font-semibold text-orange-800">
            🔒 Cookie do eSocial expirou
          </div>
          <p className="text-sm text-orange-800">{mensagem}</p>
          <p className="mt-2 text-sm text-orange-800">
            <strong>Próximo passo:</strong> volte ao Chrome, faça login no
            eSocial novamente com o mesmo perfil de procurador, copie o cookie
            atualizado e crie uma nova execução.
          </p>
          <Link to="/execucoes/nova" className="btn-primary mt-3 inline-block">
            Nova Execução
          </Link>
        </div>
      )}
      {status === "erro_har" && (
        <div className="rounded-md border border-purple-300 bg-purple-50 p-5">
          <div className="mb-2 text-base font-semibold text-purple-800">
            ⚙ HAR está incompatível com o portal
          </div>
          <p className="text-sm text-purple-800">{mensagem}</p>
          <p className="mt-2 text-sm text-purple-800">
            <strong>Próximo passo:</strong> o portal eSocial provavelmente mudou
            a tela de consulta. Capture um HAR novo de uma consulta manual que
            funcione e atualize em Configurações.
          </p>
          <Link to="/configuracoes" className="btn-primary mt-3 inline-block">
            Ir para Configurações
          </Link>
        </div>
      )}
    </div>
  );
}

function ContCard({ rotulo, valor }: { rotulo: string; valor: string }) {
  return (
    <div className="rounded border border-slate-200 bg-slate-50 px-4 py-3">
      <div className="text-xs uppercase tracking-wide text-slate-500">{rotulo}</div>
      <div className="mt-1 text-lg font-semibold text-slate-800">{valor}</div>
    </div>
  );
}
