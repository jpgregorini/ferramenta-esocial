/**
 * Camada de mock para o modo demo. Intercepta chamadas do `client.ts` e
 * devolve respostas realistas sem tocar em nenhum backend.
 *
 * Ativado quando `VITE_DEMO_MODE === "true"` (definido em `.env.development`).
 * NUNCA deve ser ativado em produção.
 */

import * as D from "./mock-data";
import type {
  Dependente,
  Execucao,
  ImportacaoCsvResultado,
  LinhaDivergencia,
  Servidor,
  Upload,
} from "./tipos";

export const DEMO_ATIVO: boolean = import.meta.env.VITE_DEMO_MODE === "true";

// --- Estado mutavel em memoria (reinicia a cada reload) -------------------

const servidoresDemo: Servidor[] = [...D.servidores];

const depMap: Record<string, Dependente[]> = {};
for (const [k, v] of Object.entries(D.dependentesPorServidor)) {
  depMap[k] = [...v];
}

const execucoesDemo: Execucao[] = [...D.execucoes];
const execIniciadaEm: Record<string, number> = {};

// --- Helpers de resposta --------------------------------------------------

function json(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function vazio(status = 204): Response {
  return new Response(null, { status });
}

function erro(status: number, detail: string): Response {
  return new Response(JSON.stringify({ detail }), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function delay(ms: number): Promise<void> {
  return new Promise((r) => setTimeout(r, ms));
}

function uuid(): string {
  const c = typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx`.replace(/[xy]/g, (c) => {
        const r = (Math.random() * 16) | 0;
        const v = c === "x" ? r : (r & 0x3) | 0x8;
        return v.toString(16);
      });
  return c;
}

// --- Progresso simulado ---------------------------------------------------

type EstadoProgresso = {
  status: string;
  progresso: Record<string, unknown>;
};

function simularProgresso(execId: string, total: number): EstadoProgresso {
  const inicio = execIniciadaEm[execId];
  if (!inicio) {
    return {
      status: "pendente",
      progresso: { fase: "pendente", mensagem: "Aguardando worker", total, processados: 0 },
    };
  }
  const seg = (Date.now() - inicio) / 1000;
  let status = "em_andamento";
  let fase = "pendente";
  let mensagem = "Preparando execucao";
  let processados = 0;
  let xmls_baixados = 0;
  let cache = 0;
  let erros_download = 0;
  let resumo: Record<string, number> | null = null;

  if (seg < 2) {
    fase = "pendente";
    mensagem = "Preparando execucao...";
  } else if (seg < 12) {
    fase = "baixando_xmls";
    xmls_baixados = Math.min(total, Math.floor((seg - 2) * 3));
    processados = xmls_baixados;
    cache = Math.floor(xmls_baixados * 0.2);
    mensagem = `Baixando XMLs do eSocial... (${xmls_baixados}/${total})`;
  } else if (seg < 15) {
    fase = "processando_ficha";
    xmls_baixados = total;
    processados = total;
    mensagem = "Processando ficha financeira...";
  } else if (seg < 25) {
    fase = "confrontando";
    xmls_baixados = total;
    processados = Math.min(total, Math.floor((seg - 15) * 3));
    mensagem = `Confrontando dados... (${processados}/${total})`;
  } else {
    status = "concluido";
    fase = "concluido";
    xmls_baixados = total;
    processados = total;
    mensagem = "Execucao concluida com sucesso";
    resumo = {
      total_resultados: total,
      ok: Math.max(0, total - 5),
      divergentes: 5,
      ausente_xml: 0,
      ausente_ficha: 0,
      erros: 0,
    };
    // Atualiza lista global tambem.
    const e = execucoesDemo.find((x) => x.id === execId);
    if (e && e.status !== "concluido") {
      e.status = "concluido";
      e.concluido_em = new Date().toISOString();
      e.progresso = { ...(e.progresso as object), fase, mensagem, resumo };
    }
  }

  return {
    status,
    progresso: {
      fase,
      mensagem,
      total,
      processados,
      xmls_baixados,
      cache,
      erros_download,
      resumo,
      servidores_ids: [],
    },
  };
}

// --- Roteamento -----------------------------------------------------------

type RotaHandler = (
  corpo: unknown,
  params: RegExpMatchArray,
  query: URLSearchParams,
) => Response | Promise<Response>;

interface Rota {
  metodo: string;
  regex: RegExp;
  handler: RotaHandler;
}

const rotas: Rota[] = [
  // --- Auth ---
  {
    metodo: "POST",
    regex: /^\/api\/auth\/login$/,
    handler: () => json({ access_token: "demo-token", token_type: "bearer" }),
  },
  {
    metodo: "GET",
    regex: /^\/api\/auth\/me$/,
    handler: () => json(D.usuario),
  },
  {
    metodo: "POST",
    regex: /^\/api\/auth\/logout$/,
    handler: () => vazio(204),
  },

  // --- Configuracoes ---
  {
    metodo: "GET",
    regex: /^\/api\/configuracoes\/certificado$/,
    handler: () => json(D.certificado),
  },
  {
    metodo: "POST",
    regex: /^\/api\/configuracoes\/certificado$/,
    handler: () => json(D.certificado, 201),
  },
  {
    metodo: "GET",
    regex: /^\/api\/configuracoes\/deducao-dependente$/,
    handler: () => json(D.deducao),
  },
  {
    metodo: "POST",
    regex: /^\/api\/configuracoes\/deducao-dependente$/,
    handler: (corpo) => {
      const body = corpo as { valor?: number; vigencia_inicio?: string };
      const nova = {
        id: uuid(),
        valor: body.valor ?? 0,
        vigencia_inicio: body.vigencia_inicio ?? new Date().toISOString().slice(0, 10),
        vigencia_fim: null,
      };
      D.deducao.valor_vigente = body.valor ?? D.deducao.valor_vigente;
      if (D.deducao.historico[0] && D.deducao.historico[0].vigencia_fim === null) {
        D.deducao.historico[0].vigencia_fim = nova.vigencia_inicio;
      }
      D.deducao.historico.unshift(nova);
      return json(nova, 201);
    },
  },

  // --- Servidores ---
  {
    metodo: "GET",
    regex: /^\/api\/servidores$/,
    handler: (_c, _p, query) => {
      const pagina = parseInt(query.get("pagina") || "1", 10);
      const porPagina = parseInt(query.get("por_pagina") || "25", 10);
      const busca = (query.get("busca") || "").trim().toLowerCase();
      let filtrados = servidoresDemo;
      if (busca) {
        const somenteNum = busca.replace(/\D/g, "");
        filtrados = servidoresDemo.filter(
          (s) =>
            (s.nome || "").toLowerCase().includes(busca) ||
            (somenteNum && s.cpf.includes(somenteNum)),
        );
      }
      const inicio = (pagina - 1) * porPagina;
      const itens = filtrados.slice(inicio, inicio + porPagina);
      return json({ total: filtrados.length, pagina, por_pagina: porPagina, itens });
    },
  },
  {
    metodo: "POST",
    regex: /^\/api\/servidores$/,
    handler: (corpo) => {
      const body = corpo as { cpf: string; nome?: string; matricula?: string; ativo?: boolean };
      const cpfLimpo = body.cpf.replace(/\D/g, "");
      if (servidoresDemo.some((s) => s.cpf === cpfLimpo)) {
        return erro(409, "Servidor com este CPF ja cadastrado neste tenant");
      }
      const novo: Servidor = {
        id: uuid(),
        cpf: cpfLimpo,
        nome: body.nome || null,
        matricula: body.matricula || null,
        ativo: body.ativo ?? true,
        criado_em: new Date().toISOString(),
      };
      servidoresDemo.unshift(novo);
      return json(novo, 201);
    },
  },
  {
    metodo: "PUT",
    regex: /^\/api\/servidores\/([^/]+)$/,
    handler: (corpo, params) => {
      const id = params[1];
      const s = servidoresDemo.find((x) => x.id === id);
      if (!s) return erro(404, "Servidor nao encontrado");
      const body = corpo as { nome?: string; matricula?: string; ativo?: boolean };
      if (body.nome !== undefined) s.nome = body.nome || null;
      if (body.matricula !== undefined) s.matricula = body.matricula || null;
      if (body.ativo !== undefined) s.ativo = body.ativo;
      return json(s);
    },
  },
  {
    metodo: "DELETE",
    regex: /^\/api\/servidores\/([^/]+)$/,
    handler: (_c, params) => {
      const id = params[1];
      const idx = servidoresDemo.findIndex((x) => x.id === id);
      if (idx >= 0) servidoresDemo.splice(idx, 1);
      return vazio();
    },
  },
  {
    metodo: "POST",
    regex: /^\/api\/servidores\/importar-csv$/,
    handler: () => {
      const resultado: ImportacaoCsvResultado = {
        criados: 7,
        ignorados_duplicados: 2,
        ignorados_invalidos: 1,
      };
      return json(resultado, 201);
    },
  },

  // --- Dependentes ---
  {
    metodo: "GET",
    regex: /^\/api\/servidores\/([^/]+)\/dependentes$/,
    handler: (_c, params) => json(depMap[params[1]] || []),
  },
  {
    metodo: "POST",
    regex: /^\/api\/servidores\/([^/]+)\/dependentes$/,
    handler: (corpo, params) => {
      const id = params[1];
      const body = corpo as { cpf_dep?: string | null; nome?: string | null; dep_irrf?: boolean };
      const novo: D.Dependente = {
        id: uuid(),
        cpf_dep: body.cpf_dep || null,
        nome: body.nome || null,
        dep_irrf: body.dep_irrf ?? false,
        criado_em: new Date().toISOString(),
      };
      depMap[id] = [...(depMap[id] || []), novo];
      return json(novo, 201);
    },
  },
  {
    metodo: "DELETE",
    regex: /^\/api\/servidores\/([^/]+)\/dependentes\/([^/]+)$/,
    handler: (_c, params) => {
      const [, sid, did] = params;
      if (depMap[sid]) {
        depMap[sid] = depMap[sid].filter((d) => d.id !== did);
      }
      return vazio();
    },
  },

  // --- Uploads ---
  {
    metodo: "POST",
    regex: /^\/api\/uploads$/,
    handler: () => {
      const up: Upload = {
        id: uuid(),
        nome_arquivo: "ficha_financeira_demo.pdf",
        tamanho_bytes: 1_245_678,
        parser_detectado: "betha_v1",
        status: "pendente",
        criado_em: new Date().toISOString(),
      };
      return json(up, 201);
    },
  },

  // --- Execucoes ---
  {
    metodo: "GET",
    regex: /^\/api\/execucoes$/,
    handler: () => json(execucoesDemo),
  },
  {
    metodo: "POST",
    regex: /^\/api\/execucoes$/,
    handler: (corpo) => {
      const body = corpo as {
        competencia_inicio: string;
        competencia_fim: string;
        servidores_ids: string[];
        upload_id?: string | null;
      };
      const id = `exec-${Date.now()}`;
      const nova: Execucao = {
        id,
        periodo_inicio: `${body.competencia_inicio}-01`,
        periodo_fim: `${body.competencia_fim}-01`,
        cnpj_prefeitura: D.certificado.cnpj_prefeitura,
        upload_id: body.upload_id || null,
        status: "em_andamento",
        progresso: {
          fase: "pendente",
          mensagem: "Aguardando worker",
          servidores_ids: body.servidores_ids,
        },
        iniciado_em: new Date().toISOString(),
        concluido_em: null,
        criado_em: new Date().toISOString(),
      };
      execucoesDemo.unshift(nova);
      execIniciadaEm[id] = Date.now();
      return json(nova, 201);
    },
  },
  {
    metodo: "GET",
    regex: /^\/api\/execucoes\/([^/]+)$/,
    handler: (_c, params) => {
      const e = execucoesDemo.find((x) => x.id === params[1]);
      return e ? json(e) : erro(404, "Execucao nao encontrada");
    },
  },
  {
    metodo: "GET",
    regex: /^\/api\/execucoes\/([^/]+)\/progresso$/,
    handler: (_c, params) => {
      const id = params[1];
      const exec = execucoesDemo.find((x) => x.id === id);
      if (!exec) return erro(404, "Execucao nao encontrada");

      if (execIniciadaEm[id]) {
        const total = ((exec.progresso as { servidores_ids?: string[] })?.servidores_ids?.length) || 25;
        const estado = simularProgresso(id, total);
        return json({ id, status: estado.status, progresso: estado.progresso });
      }
      return json({ id, status: exec.status, progresso: exec.progresso });
    },
  },
  {
    metodo: "POST",
    regex: /^\/api\/execucoes\/([^/]+)\/cancelar$/,
    handler: (_c, params) => {
      const e = execucoesDemo.find((x) => x.id === params[1]);
      if (!e) return erro(404, "Execucao nao encontrada");
      e.status = "cancelado";
      e.concluido_em = new Date().toISOString();
      delete execIniciadaEm[e.id];
      return json(e);
    },
  },

  // --- Relatorios ---
  {
    metodo: "GET",
    regex: /^\/api\/relatorios\/([^/]+)$/,
    handler: (_c, params) => {
      const id = params[1];
      return D.resumoPorExecucao[id]
        ? json(D.resumoPorExecucao[id])
        : erro(404, "Execucao nao encontrada");
    },
  },
  {
    metodo: "GET",
    regex: /^\/api\/relatorios\/([^/]+)\/divergencias$/,
    handler: (_c, params, query) => {
      const id = params[1];
      let linhas: LinhaDivergencia[] = D.divergenciasPorExecucao[id] || [];
      const comp = query.get("competencia");
      const campo = query.get("campo");
      const busca = (query.get("busca") || "").trim().toLowerCase();
      if (comp) linhas = linhas.filter((l) => l.competencia === comp);
      if (campo) linhas = linhas.filter((l) => l.campo === campo);
      if (busca) {
        const somenteNum = busca.replace(/\D/g, "");
        linhas = linhas.filter(
          (l) =>
            (l.nome_servidor || "").toLowerCase().includes(busca) ||
            (somenteNum && l.cpf.includes(somenteNum)),
        );
      }
      return json(linhas);
    },
  },
  {
    metodo: "GET",
    regex: /^\/api\/relatorios\/([^/]+)\/exportar-xlsx$/,
    handler: (_c, params) => {
      const id = params[1];
      const linhas = D.divergenciasPorExecucao[id] || [];
      const cab = "Competencia\tCPF\tNome\tSecao\tCampo\teSocial\tFicha\tDelta\n";
      const corpo = linhas
        .map(
          (l) =>
            `${l.competencia}\t${l.cpf}\t${l.nome_servidor}\t${l.secao}\t${l.campo_label}\t${l.val_esocial ?? ""}\t${l.val_ficha ?? ""}\t${l.delta ?? ""}`,
        )
        .join("\n");
      const blob = new Blob(["﻿" + cab + corpo], {
        type: "application/vnd.ms-excel",
      });
      return new Response(blob, { status: 200 });
    },
  },
];

export async function dispatchMock(url: string, init: RequestInit): Promise<Response> {
  await delay(120 + Math.random() * 180); // latencia simulada

  const partes = url.split("?");
  const path = partes[0];
  const query = new URLSearchParams(partes[1] || "");
  const metodo = (init.method || "GET").toUpperCase();

  let corpo: unknown = undefined;
  if (init.body) {
    if (typeof init.body === "string") {
      try {
        corpo = JSON.parse(init.body);
      } catch {
        corpo = init.body;
      }
    } else {
      // FormData e outros — passamos adiante sem parse.
      corpo = init.body;
    }
  }

  for (const rota of rotas) {
    if (rota.metodo !== metodo) continue;
    const match = path.match(rota.regex);
    if (!match) continue;
    try {
      return await rota.handler(corpo, match, query);
    } catch (e) {
      // eslint-disable-next-line no-console
      console.error("[mock] erro no handler", metodo, path, e);
      return erro(500, "Erro no handler de demo");
    }
  }

  // eslint-disable-next-line no-console
  console.warn(`[mock] rota nao mapeada: ${metodo} ${path}`);
  return erro(404, `Rota nao mockada: ${metodo} ${path}`);
}
