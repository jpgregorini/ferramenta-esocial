export interface Usuario {
  id: string;
  tenant_id: string;
  email: string;
  nome: string;
  papel: string;
  ativo: boolean;
  criado_em: string;
  superadmin: boolean;
  prefeitura_id: string | null;
}

export interface Prefeitura {
  id: string;
  tenant_id: string;
  nome: string;
  cnpj: string;
  ativo: boolean;
  criado_em: string;
}

export interface Tenant {
  id: string;
  nome: string;
  cnpj: string;
  ativo: boolean;
  criado_em: string;
}

export interface Certificado {
  id: string;
  nome_prefeitura: string;
  cnpj_prefeitura: string;
  valido_ate: string;
  criado_em: string;
}

export interface Har {
  template_index: number;
  template_cpf: string;
  template_competencia: string;
  atualizado_em: string;
}

export interface HarCandidato {
  index: number;
  url: string;
  score: number;
  motivos: string[];
}

export interface HarInspecao {
  candidatos: HarCandidato[];
}

export interface Servidor {
  id: string;
  cpf: string;
  nome: string | null;
  matricula: string | null;
  ativo: boolean;
  criado_em: string;
}

export interface ServidorListagem {
  total: number;
  pagina: number;
  por_pagina: number;
  itens: Servidor[];
}

export interface Dependente {
  id: string;
  cpf_dep: string | null;
  nome: string | null;
  dep_irrf: boolean;
  criado_em: string;
}

export interface ImportacaoCsvResultado {
  criados: number;
  ignorados_duplicados: number;
  ignorados_invalidos: number;
}

export interface Execucao {
  id: string;
  periodo_inicio: string;
  periodo_fim: string;
  cnpj_prefeitura: string;
  upload_id: string | null;
  status: string;
  progresso: Record<string, unknown>;
  iniciado_em: string | null;
  concluido_em: string | null;
  criado_em: string;
}

export interface ExecucaoCreate {
  competencia_inicio: string;
  competencia_fim: string;
  servidores_ids: string[];
  cookie: string;
  upload_id: string | null;
  apenas_baixar_xmls: boolean;
}

export interface Progresso {
  id: string;
  status: string;
  progresso: Record<string, unknown>;
}

export interface Upload {
  id: string;
  nome_arquivo: string;
  tamanho_bytes: number | null;
  parser_detectado: string | null;
  status: string;
  criado_em: string;
}

export interface ResumoRelatorio {
  execucao_id: string;
  status: string;
  total_resultados: number;
  ok: number;
  divergentes: number;
  ausente_xml: number;
  ausente_ficha: number;
  erros: number;
  competencias: string[];
}

export interface LinhaDivergencia {
  id: string;
  servidor_id: string;
  cpf: string;
  nome_servidor: string | null;
  competencia: string;
  secao: "mensal" | "decimo_terceiro" | string;
  campo: string;
  campo_label: string;
  val_esocial: number | null;
  val_ficha: number | null;
  delta: number | null;
}

export interface CampoComparado {
  esocial: number;
  ficha: number;
  delta: number;
  status: "ok" | "divergente" | string;
}

export interface LinhaResultado {
  servidor_id: string;
  cpf: string;
  nome_servidor: string | null;
  competencia: string;
  status: "ok" | "divergente" | "ausente_xml" | "ausente_ficha" | "erro_scraping" | "erro_parser" | string;
  mensal: Record<string, CampoComparado> | null;
  decimo_terceiro: Record<string, CampoComparado> | null;
  tem_xml: boolean;
}

export interface EventoLog {
  ts: string;
  texto: string;
}

export interface DeducaoVigencia {
  id: string;
  valor: number;
  vigencia_inicio: string;
  vigencia_fim: string | null;
}

export interface DeducaoResponse {
  valor_vigente: number | null;
  historico: DeducaoVigencia[];
}
