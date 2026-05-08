import { FormEvent, useEffect, useState } from "react";
import { ApiError, apiGet, apiPost, apiUpload } from "../api/client";
import type {
  Certificado,
  DeducaoResponse,
  Har,
  HarCandidato,
  HarInspecao,
} from "../api/tipos";
import { usePrefeitura } from "../auth/PrefeituraContext";
import { Badge } from "../components/Badge";
import { Modal } from "../components/Modal";
import { Spinner } from "../components/Spinner";
import { useToast } from "../components/Toast";
import { formatarData, formatarMoeda, diasAte, hojeIso } from "../utils/format";

export function Configuracoes() {
  const { selecionada, pronto } = usePrefeitura();
  const [cert, setCert] = useState<Certificado | null>(null);
  const [har, setHar] = useState<Har | null>(null);
  const [deducao, setDeducao] = useState<DeducaoResponse | null>(null);
  const [modalCert, setModalCert] = useState(false);
  const [modalHar, setModalHar] = useState(false);
  const [modalDeducao, setModalDeducao] = useState(false);
  const [versao, setVersao] = useState(0);

  useEffect(() => {
    if (!selecionada) {
      setCert(null);
      setHar(null);
      setDeducao(null);
      return;
    }
    apiGet<Certificado | null>("/api/configuracoes/certificado").then(setCert).catch(() => setCert(null));
    apiGet<Har | null>("/api/configuracoes/har").then(setHar).catch(() => setHar(null));
    apiGet<DeducaoResponse>("/api/configuracoes/deducao-dependente").then(setDeducao).catch(() => {});
  }, [versao, selecionada?.id]);

  if (pronto && !selecionada) {
    return (
      <div className="space-y-6 max-w-4xl">
        <h1 className="text-2xl font-semibold text-slate-800">Configurações</h1>
        <div className="rounded-md border border-amber-300 bg-amber-50 p-4 text-sm text-amber-900">
          Cadastre uma prefeitura no menu lateral antes de configurar o
          certificado, o HAR e a dedução por dependente.
        </div>
      </div>
    );
  }

  const dias = cert ? diasAte(cert.valido_ate) : null;
  const tomCert = dias === null ? "cinza" : dias < 0 ? "vermelho" : dias <= 30 ? "amarelo" : "verde";
  const rotuloCert = dias === null ? "Sem certificado" : dias < 0 ? "Expirado" : dias <= 30 ? `Vence em ${dias}d` : "Válido";

  return (
    <div className="space-y-6 max-w-4xl">
      <h1 className="text-2xl font-semibold text-slate-800">Configurações</h1>

      <section className="card p-6 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-slate-800">Certificado digital A1</h2>
          <Badge tom={tomCert as "verde" | "vermelho" | "amarelo" | "cinza"}>{rotuloCert}</Badge>
        </div>
        {cert ? (
          <div className="grid grid-cols-2 gap-3 text-sm">
            <div>
              <div className="text-slate-500">Prefeitura</div>
              <div className="font-medium">{cert.nome_prefeitura}</div>
            </div>
            <div>
              <div className="text-slate-500">CNPJ</div>
              <div className="font-mono">{cert.cnpj_prefeitura}</div>
            </div>
            <div>
              <div className="text-slate-500">Válido até</div>
              <div className="font-medium">{formatarData(cert.valido_ate)}</div>
            </div>
            <div>
              <div className="text-slate-500">Cadastrado em</div>
              <div>{formatarData(cert.criado_em)}</div>
            </div>
          </div>
        ) : (
          <p className="text-sm text-slate-600">Nenhum certificado cadastrado.</p>
        )}
        <div>
          <button className="btn-primary" onClick={() => setModalCert(true)}>
            {cert ? "Atualizar certificado" : "Cadastrar certificado"}
          </button>
        </div>
      </section>

      <section className="card p-6 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-slate-800">HAR do scraper web</h2>
          <Badge tom={har ? "verde" : "cinza"}>
            {har ? "Cadastrado" : "Pendente"}
          </Badge>
        </div>
        <p className="text-sm text-slate-600">
          O HAR é o molde técnico de uma consulta manual no portal eSocial. É
          cadastrado uma única vez e reutilizado em todas as execuções —
          recapture só quando o portal mudar a tela.
        </p>
        {har ? (
          <div className="grid grid-cols-2 gap-3 text-sm">
            <div>
              <div className="text-slate-500">Índice do POST no HAR</div>
              <div className="font-mono">{har.template_index}</div>
            </div>
            <div>
              <div className="text-slate-500">Atualizado em</div>
              <div>{formatarData(har.atualizado_em)}</div>
            </div>
            <div>
              <div className="text-slate-500">CPF de teste usado na captura</div>
              <div className="font-mono">{har.template_cpf}</div>
            </div>
            <div>
              <div className="text-slate-500">Competência de teste</div>
              <div>{har.template_competencia}</div>
            </div>
          </div>
        ) : !cert ? (
          <p className="text-sm text-amber-700">
            Cadastre o certificado primeiro — o HAR fica vinculado a ele.
          </p>
        ) : (
          <p className="text-sm text-slate-600">Nenhum HAR cadastrado.</p>
        )}
        <div>
          <button
            className="btn-primary"
            onClick={() => setModalHar(true)}
            disabled={!cert}
          >
            {har ? "Atualizar HAR" : "Cadastrar HAR"}
          </button>
        </div>
      </section>

      <section className="card p-6 space-y-4">
        <h2 className="text-lg font-semibold text-slate-800">Dedução por dependente IRRF</h2>
        <p className="text-sm text-slate-600">
          Utilizado para calcular a dedução de dependentes na ficha financeira. Atualize
          quando a tabela da Receita Federal for revisada.
        </p>
        <div className="rounded border border-slate-200 bg-slate-50 p-4">
          <div className="text-sm text-slate-500">Valor vigente</div>
          <div className="text-2xl font-bold text-slate-800">
            {deducao?.valor_vigente != null ? formatarMoeda(deducao.valor_vigente) : "—"}
          </div>
        </div>
        <div className="table-wrap">
          <table className="min-w-full">
            <thead>
              <tr>
                <th className="th">Valor</th>
                <th className="th">Vigente desde</th>
                <th className="th">Vigente até</th>
              </tr>
            </thead>
            <tbody>
              {deducao && deducao.historico.length === 0 && (
                <tr>
                  <td className="td text-slate-500" colSpan={3}>
                    Nenhum histórico.
                  </td>
                </tr>
              )}
              {deducao?.historico.map((h, idx) => (
                <tr key={h.id}>
                  <td className="td">
                    {formatarMoeda(h.valor)}
                    {idx === 0 && h.vigencia_fim === null && (
                      <Badge tom="verde">Atual</Badge>
                    )}
                  </td>
                  <td className="td">{formatarData(h.vigencia_inicio)}</td>
                  <td className="td">{h.vigencia_fim ? formatarData(h.vigencia_fim) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div>
          <button className="btn-primary" onClick={() => setModalDeducao(true)}>
            Atualizar valor
          </button>
        </div>
      </section>

      {modalCert && (
        <ModalCertificado
          onFechar={() => setModalCert(false)}
          onSalvo={() => {
            setModalCert(false);
            setVersao((v) => v + 1);
          }}
        />
      )}

      {modalHar && (
        <ModalHar
          onFechar={() => setModalHar(false)}
          onSalvo={() => {
            setModalHar(false);
            setVersao((v) => v + 1);
          }}
        />
      )}

      {modalDeducao && (
        <ModalDeducao
          onFechar={() => setModalDeducao(false)}
          onSalvo={() => {
            setModalDeducao(false);
            setVersao((v) => v + 1);
          }}
        />
      )}
    </div>
  );
}

function ModalCertificado({ onFechar, onSalvo }: { onFechar: () => void; onSalvo: () => void }) {
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [senha, setSenha] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const { toast } = useToast();

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!arquivo) {
      setErro("Selecione o arquivo PFX");
      return;
    }
    setEnviando(true);
    setErro(null);
    try {
      const fd = new FormData();
      fd.append("pfx_file", arquivo);
      fd.append("senha", senha);
      await apiUpload("/api/configuracoes/certificado", fd);
      toast("sucesso", "Certificado atualizado");
      onSalvo();
    } catch (exc) {
      setErro(exc instanceof ApiError ? exc.detail : "Falha ao salvar certificado");
    } finally {
      setEnviando(false);
    }
  }

  return (
    <Modal aberto titulo="Atualizar certificado digital" onFechar={onFechar}>
      <form onSubmit={onSubmit} className="space-y-4">
        <div>
          <label className="label">Arquivo .pfx</label>
          <input
            type="file"
            accept=".pfx,application/x-pkcs12"
            onChange={(e) => setArquivo(e.target.files?.[0] ?? null)}
          />
        </div>
        <div>
          <label className="label">Senha do certificado</label>
          <input
            type="password"
            className="input"
            value={senha}
            onChange={(e) => setSenha(e.target.value)}
            autoComplete="off"
          />
        </div>
        {erro && <div className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{erro}</div>}
        <div className="flex justify-end gap-2">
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

function ModalHar({ onFechar, onSalvo }: { onFechar: () => void; onSalvo: () => void }) {
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [candidatos, setCandidatos] = useState<HarCandidato[] | null>(null);
  const [indiceSelecionado, setIndiceSelecionado] = useState<number | null>(null);
  const [cpfTeste, setCpfTeste] = useState("");
  const [competenciaTeste, setCompetenciaTeste] = useState("");
  const [inspecionando, setInspecionando] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const { toast } = useToast();

  function selecionarArquivo(f: File | null) {
    setArquivo(f);
    setCandidatos(null);
    setIndiceSelecionado(null);
    setErro(null);
  }

  async function inspecionar() {
    if (!arquivo) {
      setErro("Selecione o arquivo HAR");
      return;
    }
    setInspecionando(true);
    setErro(null);
    try {
      const fd = new FormData();
      fd.append("har_file", arquivo);
      const res = await apiUpload<HarInspecao>(
        "/api/configuracoes/har/inspecionar",
        fd,
      );
      setCandidatos(res.candidatos);
      // Pre-seleciona o de maior score se for claramente vencedor
      if (res.candidatos.length > 0 && res.candidatos[0].score >= 100) {
        setIndiceSelecionado(res.candidatos[0].index);
      }
      if (res.candidatos.length === 0) {
        setErro(
          "Nenhum POST candidato encontrado no HAR. " +
            "Confirme que voce capturou uma consulta de S-5002 que funcionou.",
        );
      }
    } catch (exc) {
      setErro(exc instanceof ApiError ? exc.detail : "Falha ao inspecionar");
    } finally {
      setInspecionando(false);
    }
  }

  async function salvar(e: FormEvent) {
    e.preventDefault();
    if (!arquivo || indiceSelecionado === null) {
      setErro("Selecione o HAR e o índice do POST");
      return;
    }
    if (!/^\d{11}$/.test(cpfTeste.replace(/\D/g, ""))) {
      setErro("CPF de teste inválido (11 dígitos)");
      return;
    }
    if (!/^\d{4}-\d{2}$/.test(competenciaTeste)) {
      setErro("Competência de teste no formato YYYY-MM");
      return;
    }
    setEnviando(true);
    setErro(null);
    try {
      const fd = new FormData();
      fd.append("har_file", arquivo);
      fd.append("template_index", String(indiceSelecionado));
      fd.append("template_cpf", cpfTeste.replace(/\D/g, ""));
      fd.append("template_competencia", competenciaTeste);
      await apiUpload("/api/configuracoes/har", fd);
      toast("sucesso", "HAR cadastrado");
      onSalvo();
    } catch (exc) {
      setErro(exc instanceof ApiError ? exc.detail : "Falha ao salvar HAR");
    } finally {
      setEnviando(false);
    }
  }

  return (
    <Modal aberto titulo="Cadastrar HAR do scraper web" onFechar={onFechar}>
      <form onSubmit={salvar} className="space-y-4">
        <div className="rounded border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
          <strong>Como capturar:</strong> abra o eSocial no Chrome com perfil
          de procurador, abra DevTools → Network, faça uma consulta manual de
          S-5002 que retorne XML, e exporte o fluxo (clique direito → Save all
          as HAR with content).
        </div>

        <div>
          <label className="label">Arquivo HAR</label>
          <input
            type="file"
            accept=".har,application/json"
            onChange={(e) => selecionarArquivo(e.target.files?.[0] ?? null)}
          />
        </div>

        {arquivo && !candidatos && (
          <div>
            <button
              type="button"
              className="btn-secondary"
              onClick={inspecionar}
              disabled={inspecionando}
            >
              {inspecionando && <Spinner />} Inspecionar HAR
            </button>
          </div>
        )}

        {candidatos && candidatos.length > 0 && (
          <div className="space-y-2">
            <div className="label">POSTs candidatos a serem a consulta</div>
            <div className="max-h-64 overflow-y-auto space-y-2">
              {candidatos.map((c) => (
                <label
                  key={c.index}
                  className={`flex cursor-pointer items-start gap-3 rounded border p-3 text-sm ${
                    indiceSelecionado === c.index
                      ? "border-brand-600 bg-brand-50"
                      : "border-slate-200 bg-white hover:bg-slate-50"
                  }`}
                >
                  <input
                    type="radio"
                    className="mt-1"
                    checked={indiceSelecionado === c.index}
                    onChange={() => setIndiceSelecionado(c.index)}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs text-slate-500">
                        #{c.index}
                      </span>
                      <Badge tom={c.score >= 100 ? "verde" : "amarelo"}>
                        score {c.score}
                      </Badge>
                    </div>
                    <div className="mt-1 truncate font-mono text-xs text-slate-700">
                      {c.url}
                    </div>
                    {c.motivos.length > 0 && (
                      <ul className="mt-1 text-xs text-slate-500">
                        {c.motivos.map((m, i) => (
                          <li key={i}>• {m}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                </label>
              ))}
            </div>
          </div>
        )}

        {indiceSelecionado !== null && (
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="label">CPF usado na consulta de teste</label>
              <input
                className="input"
                placeholder="00852624123"
                value={cpfTeste}
                onChange={(e) => setCpfTeste(e.target.value)}
              />
            </div>
            <div>
              <label className="label">Competência (YYYY-MM)</label>
              <input
                className="input"
                placeholder="2025-12"
                value={competenciaTeste}
                onChange={(e) => setCompetenciaTeste(e.target.value)}
              />
            </div>
          </div>
        )}

        {erro && (
          <div className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
            {erro}
          </div>
        )}

        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onFechar}>
            Cancelar
          </button>
          <button
            type="submit"
            className="btn-primary"
            disabled={enviando || indiceSelecionado === null}
          >
            {enviando && <Spinner />} Salvar
          </button>
        </div>
      </form>
    </Modal>
  );
}

function ModalDeducao({ onFechar, onSalvo }: { onFechar: () => void; onSalvo: () => void }) {
  const [valor, setValor] = useState("");
  const [vigencia, setVigencia] = useState(hojeIso());
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const { toast } = useToast();

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const num = parseFloat(valor.replace(",", "."));
    if (!Number.isFinite(num) || num <= 0) {
      setErro("Valor inválido");
      return;
    }
    setEnviando(true);
    setErro(null);
    try {
      await apiPost("/api/configuracoes/deducao-dependente", {
        valor: num,
        vigencia_inicio: vigencia,
      });
      toast("sucesso", "Valor atualizado");
      onSalvo();
    } catch (exc) {
      setErro(exc instanceof ApiError ? exc.detail : "Falha ao salvar");
    } finally {
      setEnviando(false);
    }
  }

  return (
    <Modal aberto titulo="Atualizar dedução por dependente" onFechar={onFechar}>
      <form onSubmit={onSubmit} className="space-y-4">
        <div>
          <label className="label">Valor (R$)</label>
          <input
            className="input"
            inputMode="decimal"
            placeholder="189,59"
            value={valor}
            onChange={(e) => setValor(e.target.value)}
          />
        </div>
        <div>
          <label className="label">Vigente a partir de</label>
          <input
            type="date"
            className="input"
            value={vigencia}
            onChange={(e) => setVigencia(e.target.value)}
          />
        </div>
        <div className="rounded border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
          A alteração afeta apenas execuções futuras. Resultados anteriores não são recalculados.
        </div>
        {erro && <div className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{erro}</div>}
        <div className="flex justify-end gap-2">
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
