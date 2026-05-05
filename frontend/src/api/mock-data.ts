import type {
  Certificado,
  DeducaoResponse,
  Dependente,
  Execucao,
  LinhaDivergencia,
  ResumoRelatorio,
  Servidor,
  Usuario,
} from "./tipos";

// Re-export para o `mock.ts` poder referir como `D.Dependente`.
export type { Dependente } from "./tipos";

export const TENANT_ID = "tenant-demo-0001";

export const usuario: Usuario = {
  id: "user-demo-0001",
  tenant_id: TENANT_ID,
  email: "demo@contabilidade.com.br",
  nome: "Contador Demo",
  papel: "admin",
  ativo: true,
  criado_em: "2024-01-15T10:00:00Z",
  superadmin: false,
  prefeitura_id: null,
};

export const certificado: Certificado = {
  id: "cert-demo-0001",
  nome_prefeitura: "Prefeitura Municipal de São Benedito do Sul",
  cnpj_prefeitura: "12.345.678/0001-90",
  valido_ate: "2026-10-15",
  criado_em: "2024-10-15T09:00:00Z",
};

export const deducao: DeducaoResponse = {
  valor_vigente: 189.59,
  historico: [
    {
      id: "ded-0002",
      valor: 189.59,
      vigencia_inicio: "2024-02-01",
      vigencia_fim: null,
    },
    {
      id: "ded-0001",
      valor: 171.97,
      vigencia_inicio: "2019-01-01",
      vigencia_fim: "2024-01-31",
    },
  ],
};

// CPFs validos reais (passam no algoritmo de digitos verificadores).
const CPFS: string[] = [
  "00852624123", "11144477735", "93541134780", "52998224725", "12345678909",
  "87390390100", "18284356917", "04605209027", "07038693614", "61148691063",
  "79824830030", "04105216906", "36027924107", "15384927074", "54839824070",
  "77289641081", "43106895080", "89417346010", "10983487036", "24817365003",
  "91307485000", "37219864051", "68504913070", "40198275064", "52810739035",
];

const NOMES: string[] = [
  "Ana Lucia Ferreira Silva", "Bruno Carvalho de Souza", "Carla Maria Rodrigues",
  "Daniel Oliveira Santos", "Edmar Fidelis Maximiano", "Fernanda Lima Alves",
  "Gabriel Henrique Costa", "Helena Martins Pereira", "Igor Almeida Teixeira",
  "Juliana Barros Mendes", "Kaique Rocha Oliveira", "Larissa Castro Nunes",
  "Marcos Antonio Ribeiro", "Natalia Fonseca Pinto", "Otavio Augusto Moreira",
  "Patricia Silva Monteiro", "Quiteria Dias Araujo", "Rafael Souza Campos",
  "Sandra Regina Lopes", "Tiago Cardoso Farias", "Ursula Borges Machado",
  "Vinicius Melo Azevedo", "Wagner Tavares Cunha", "Ximena Reis Batista",
  "Yasmin Correia Siqueira",
];

export const servidores: Servidor[] = NOMES.map((nome, idx) => ({
  id: `serv-${String(idx + 1).padStart(4, "0")}`,
  cpf: CPFS[idx],
  nome,
  matricula: `M${String(idx + 1001).padStart(4, "0")}`,
  ativo: idx !== 7 && idx !== 18,
  criado_em: "2024-02-10T10:00:00Z",
}));

export const dependentesPorServidor: Record<string, Dependente[]> = {
  "serv-0005": [
    { id: "dep-0001", cpf_dep: "88445712009", nome: "Lucas Maximiano", dep_irrf: true, criado_em: "2024-02-10T10:00:00Z" },
    { id: "dep-0002", cpf_dep: "02134587056", nome: "Mariana Maximiano", dep_irrf: true, criado_em: "2024-02-10T10:00:00Z" },
  ],
  "serv-0010": [
    { id: "dep-0003", cpf_dep: "45678912300", nome: "Pedro Mendes", dep_irrf: true, criado_em: "2024-03-05T10:00:00Z" },
  ],
  "serv-0013": [
    { id: "dep-0004", cpf_dep: null, nome: "Sofia Ribeiro", dep_irrf: false, criado_em: "2024-03-05T10:00:00Z" },
  ],
};

// --- Execucoes ------------------------------------------------------------

function iso(daysAgo: number): string {
  const d = new Date();
  d.setDate(d.getDate() - daysAgo);
  return d.toISOString();
}

export const execucoes: Execucao[] = [
  {
    id: "exec-0003",
    periodo_inicio: "2024-11-01",
    periodo_fim: "2024-12-01",
    cnpj_prefeitura: certificado.cnpj_prefeitura,
    upload_id: "upload-003",
    status: "concluido",
    progresso: {
      fase: "concluido",
      mensagem: "Execucao concluida",
      servidores_ids: servidores.filter((s) => s.ativo).map((s) => s.id),
      resumo: {
        total_resultados: 23,
        ok: 15,
        divergentes: 8,
        ausente_xml: 0,
        ausente_ficha: 0,
        erros: 0,
      },
    },
    iniciado_em: iso(1),
    concluido_em: iso(1),
    criado_em: iso(1),
  },
  {
    id: "exec-0002",
    periodo_inicio: "2024-10-01",
    periodo_fim: "2024-10-01",
    cnpj_prefeitura: certificado.cnpj_prefeitura,
    upload_id: "upload-002",
    status: "erro_parcial",
    progresso: {
      fase: "concluido",
      mensagem: "Concluida com erros",
      servidores_ids: servidores.slice(0, 20).map((s) => s.id),
      resumo: {
        total_resultados: 20,
        ok: 14,
        divergentes: 3,
        ausente_xml: 2,
        ausente_ficha: 0,
        erros: 1,
      },
    },
    iniciado_em: iso(15),
    concluido_em: iso(15),
    criado_em: iso(15),
  },
  {
    id: "exec-0001",
    periodo_inicio: "2024-09-01",
    periodo_fim: "2024-09-01",
    cnpj_prefeitura: certificado.cnpj_prefeitura,
    upload_id: "upload-001",
    status: "concluido",
    progresso: {
      fase: "concluido",
      mensagem: "Execucao concluida",
      servidores_ids: servidores.slice(0, 18).map((s) => s.id),
      resumo: {
        total_resultados: 18,
        ok: 18,
        divergentes: 0,
        ausente_xml: 0,
        ausente_ficha: 0,
        erros: 0,
      },
    },
    iniciado_em: iso(45),
    concluido_em: iso(45),
    criado_em: iso(45),
  },
];

export const resumoExec0003: ResumoRelatorio = {
  execucao_id: "exec-0003",
  status: "concluido",
  total_resultados: 23,
  ok: 15,
  divergentes: 8,
  ausente_xml: 0,
  ausente_ficha: 0,
  erros: 0,
  competencias: ["2024-11", "2024-12"],
};

export const resumoExec0002: ResumoRelatorio = {
  execucao_id: "exec-0002",
  status: "erro_parcial",
  total_resultados: 20,
  ok: 14,
  divergentes: 3,
  ausente_xml: 2,
  ausente_ficha: 0,
  erros: 1,
  competencias: ["2024-10"],
};

export const resumoExec0001: ResumoRelatorio = {
  execucao_id: "exec-0001",
  status: "concluido",
  total_resultados: 18,
  ok: 18,
  divergentes: 0,
  ausente_xml: 0,
  ausente_ficha: 0,
  erros: 0,
  competencias: ["2024-09"],
};

export const divergenciasExec0003: LinhaDivergencia[] = [
  {
    id: "div-0001",
    servidor_id: "serv-0005",
    cpf: "12345678909",
    nome_servidor: "Edmar Fidelis Maximiano",
    competencia: "2024-11",
    secao: "mensal",
    campo: "vlrCRMen",
    campo_label: "IRRF mensal",
    val_esocial: 1500.46,
    val_ficha: 1356.78,
    delta: 143.68,
  },
  {
    id: "div-0002",
    servidor_id: "serv-0005",
    cpf: "12345678909",
    nome_servidor: "Edmar Fidelis Maximiano",
    competencia: "2024-12",
    secao: "decimo_terceiro",
    campo: "vlrCR13",
    campo_label: "IRRF 13o salario",
    val_esocial: 980.15,
    val_ficha: 875.22,
    delta: 104.93,
  },
  {
    id: "div-0003",
    servidor_id: "serv-0010",
    cpf: "61148691063",
    nome_servidor: "Juliana Barros Mendes",
    competencia: "2024-11",
    secao: "mensal",
    campo: "vlrPrevOficial",
    campo_label: "Previdencia oficial (INSS)",
    val_esocial: 458.90,
    val_ficha: 458.95,
    delta: -0.05,
  },
  {
    id: "div-0004",
    servidor_id: "serv-0012",
    cpf: "04105216906",
    nome_servidor: "Larissa Castro Nunes",
    competencia: "2024-11",
    secao: "mensal",
    campo: "vlrRendTrib",
    campo_label: "Rendimento tributavel",
    val_esocial: 6845.00,
    val_ficha: 6545.00,
    delta: 300.00,
  },
  {
    id: "div-0005",
    servidor_id: "serv-0013",
    cpf: "36027924107",
    nome_servidor: "Marcos Antonio Ribeiro",
    competencia: "2024-12",
    secao: "mensal",
    campo: "qtdDependentes",
    campo_label: "Quantidade de dependentes IRRF",
    val_esocial: 1,
    val_ficha: 2,
    delta: -1,
  },
  {
    id: "div-0006",
    servidor_id: "serv-0013",
    cpf: "36027924107",
    nome_servidor: "Marcos Antonio Ribeiro",
    competencia: "2024-12",
    secao: "mensal",
    campo: "vlrDedDependentes",
    campo_label: "Deducao por dependentes",
    val_esocial: 189.59,
    val_ficha: 379.18,
    delta: -189.59,
  },
  {
    id: "div-0007",
    servidor_id: "serv-0018",
    cpf: "10983487036",
    nome_servidor: "Rafael Souza Campos",
    competencia: "2024-11",
    secao: "mensal",
    campo: "vlrCRMen",
    campo_label: "IRRF mensal",
    val_esocial: 2125.00,
    val_ficha: 2100.00,
    delta: 25.00,
  },
  {
    id: "div-0008",
    servidor_id: "serv-0022",
    cpf: "37219864051",
    nome_servidor: "Vinicius Melo Azevedo",
    competencia: "2024-12",
    secao: "decimo_terceiro",
    campo: "vlrRendTrib13",
    campo_label: "Rendimento tributavel 13o",
    val_esocial: 5400.00,
    val_ficha: 5400.00,
    delta: 0.00,
  },
];

export const divergenciasExec0002: LinhaDivergencia[] = divergenciasExec0003
  .slice(0, 3)
  .map((d, i) => ({ ...d, id: `div-e2-${i + 1}`, competencia: "2024-10" }));

export const divergenciasPorExecucao: Record<string, LinhaDivergencia[]> = {
  "exec-0003": divergenciasExec0003,
  "exec-0002": divergenciasExec0002,
  "exec-0001": [],
};

export const resumoPorExecucao: Record<string, ResumoRelatorio> = {
  "exec-0003": resumoExec0003,
  "exec-0002": resumoExec0002,
  "exec-0001": resumoExec0001,
};
