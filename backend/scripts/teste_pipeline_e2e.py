"""Teste end-to-end do pipeline backend, sem cookie/HAR/scraper real.

O que este script faz:
    1. Garante tenant + usuario admin (idempotente)
    2. Cadastra certificado dummy + HAR fake (apenas para satisfazer fk)
    3. Cria servidor 008.526.241-23 com 4 dependentes IRRF
    4. Define dedução por dependente (R$ 189,59 a partir de 2025-01-01)
    5. Sobe o PDF anual da prefeitura como Upload
    6. Insere o XML S-5002 dezembro/2025 direto em CacheXml (simula download)
    7. Cria a Execucao em modo confronto (apenas_baixar_xmls=False)
    8. Roda helper_executar diretamente (sem Celery, sincrono)
    9. Valida que:
       - status=concluido
       - 1 Resultado criado (apenas dezembro, escopo do teste)
       - status=ok
       - 0 Divergencias (dezembro bate 100%)

Periodo do teste e restrito a dezembro/2025 — o unico mes para o qual
temos XML de exemplo. Para testar o ano todo seria preciso 12 XMLs ou
um cookie real para o scraper baixar os faltantes (cenario L3).

Como rodar:
    docker-compose up -d
    docker-compose exec backend alembic upgrade head
    docker-compose exec backend python -m scripts.teste_pipeline_e2e
"""
from __future__ import annotations

import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import delete

from app.database import SessionLocal
from app.models import (
    CacheXml,
    Certificado,
    Configuracao,
    Dependente,
    Divergencia,
    Execucao,
    RegistroFicha,
    Resultado,
    Servidor,
    Tenant,
    Upload,
    Usuario,
)
from app.services import uploads_storage
from app.services.certificado import criptografar_bytes, criptografar_str
from app.workers.tasks import helper_executar


CPF_TESTE = "00852624123"
COMPETENCIA_TESTE = "2025-12"
EXEMPLO_DIR = Path("/app").parent / "exemplo"
# Dentro do container backend o /app/data tem o uploads volume; o exemplo
# precisa ser montado ou copiado. Para simplificar, tentamos os 2 caminhos.
CANDIDATOS_EXEMPLO = [
    Path("/app/exemplo"),
    Path("/exemplo"),
    Path("exemplo"),
    Path(__file__).resolve().parents[2] / "exemplo",
]


def _achar_diretorio_exemplo() -> Path:
    for c in CANDIDATOS_EXEMPLO:
        if c.exists() and (c / "00852624123_2025-12.xml").exists():
            return c
    raise RuntimeError(
        "Pasta `exemplo/` nao encontrada nos caminhos esperados. "
        f"Tentei: {CANDIDATOS_EXEMPLO}"
    )


def _print_secao(titulo: str) -> None:
    print(f"\n=== {titulo} ===")


def _seed_tenant_e_usuario(db) -> Tenant:
    """Reaproveita ou cria tenant 'E2E Test' + usuario admin."""
    cnpj = "99999999000199"
    tenant = db.query(Tenant).filter(Tenant.cnpj == cnpj).first()
    if not tenant:
        tenant = Tenant(nome="E2E Test", cnpj=cnpj)
        db.add(tenant)
        db.flush()
        print(f"  Tenant criado: {tenant.id}")
    else:
        print(f"  Tenant ja existia: {tenant.id}")
    return tenant


def _limpar_estado_anterior(db, tenant: Tenant) -> None:
    """Apaga execucoes/resultados/divergencias/uploads de execucoes E2E anteriores
    para o teste ser idempotente."""
    db.execute(delete(Divergencia).where(Divergencia.tenant_id == tenant.id))
    db.execute(delete(Resultado).where(Resultado.tenant_id == tenant.id))
    db.execute(delete(RegistroFicha).where(RegistroFicha.tenant_id == tenant.id))
    db.execute(delete(Execucao).where(Execucao.tenant_id == tenant.id))
    db.execute(delete(Upload).where(Upload.tenant_id == tenant.id))
    db.execute(delete(CacheXml).where(CacheXml.tenant_id == tenant.id))
    db.commit()


def _seed_certificado_e_har(db, tenant: Tenant) -> Certificado:
    cnpj_pref = "37500949000160"
    cert = (
        db.query(Certificado)
        .filter(
            Certificado.tenant_id == tenant.id,
            Certificado.cnpj_prefeitura == cnpj_pref,
        )
        .first()
    )
    pfx_dummy = b"PFX-DUMMY-NAO-USADO"
    senha_dummy = "x"
    if not cert:
        cert = Certificado(
            tenant_id=tenant.id,
            cnpj_prefeitura=cnpj_pref,
            nome_prefeitura="Camara Municipal Sao Jose Rio Claro",
            pfx_criptografado=criptografar_bytes(pfx_dummy),
            senha_criptografada=criptografar_str(senha_dummy),
            valido_ate=date(2027, 12, 31),
            # HAR "cadastrado" mas nao sera usado (apenas_baixar_xmls=False
            # so dispara scraper se nao houver cache; vamos pre-popular o cache).
            har_storage_path="/dev/null",
            har_template_index=0,
            har_template_cpf=CPF_TESTE,
            har_template_competencia=COMPETENCIA_TESTE,
            har_atualizado_em=datetime.now(timezone.utc),
        )
        db.add(cert)
        db.flush()
        print(f"  Certificado criado: {cert.id}")
    else:
        print(f"  Certificado ja existia: {cert.id}")
    return cert


def _seed_servidor(db, tenant: Tenant) -> Servidor:
    servidor = (
        db.query(Servidor)
        .filter(Servidor.tenant_id == tenant.id, Servidor.cpf == CPF_TESTE)
        .first()
    )
    if not servidor:
        servidor = Servidor(
            tenant_id=tenant.id,
            cpf=CPF_TESTE,
            nome="EDMAR FIDELIS MAXIMIANO",
            matricula="181.2",
            ativo=True,
        )
        db.add(servidor)
        db.flush()
        print(f"  Servidor criado: {servidor.id}")
    else:
        print(f"  Servidor ja existia: {servidor.id}")

    deps_existentes = {
        d.cpf_dep
        for d in db.query(Dependente).filter(Dependente.servidor_id == servidor.id).all()
    }
    deps_para_criar = [
        ("04119542106", "FERNANDA RODRIGUES DA SILVA MAXIMIANO"),
        ("07560738125", "MARIA CLARA RODRIGUES MAXIMIANO"),
        ("09914473105", "MARIA EDUARDA RODRIGUES MAXIMIANO"),
        ("11038321158", "PEDRO MIGUEL RODRIGUES MAXIMIANO"),
    ]
    for cpf_dep, nome in deps_para_criar:
        if cpf_dep in deps_existentes:
            continue
        db.add(
            Dependente(
                servidor_id=servidor.id,
                cpf_dep=cpf_dep,
                nome=nome,
                dep_irrf=True,
            )
        )
    db.flush()
    print(f"  Dependentes IRRF: {len(deps_para_criar)}")
    return servidor


def _seed_deducao(db, tenant: Tenant) -> None:
    existe = (
        db.query(Configuracao)
        .filter(
            Configuracao.tenant_id == tenant.id,
            Configuracao.chave == "vlr_deducao_dependente",
        )
        .first()
    )
    if existe:
        print(f"  Deducao ja configurada: R$ {existe.valor}")
        return
    db.add(
        Configuracao(
            tenant_id=tenant.id,
            chave="vlr_deducao_dependente",
            valor="189.59",
            vigencia_inicio=date(2025, 1, 1),
            vigencia_fim=None,
        )
    )
    db.flush()
    print("  Deducao R$ 189,59 vigente desde 2025-01-01")


def _seed_upload(db, tenant: Tenant, exemplo_dir: Path) -> Upload:
    pdf_bytes = (exemplo_dir / "ficha_financeira_anual_individual.pdf").read_bytes()
    upload = Upload(
        tenant_id=tenant.id,
        nome_arquivo="ficha_financeira_anual_individual.pdf",
        tamanho_bytes=len(pdf_bytes),
        status="pendente",
    )
    db.add(upload)
    db.flush()
    uploads_storage.salvar_pdf(upload.id, pdf_bytes)
    print(f"  Upload criado: {upload.id} ({len(pdf_bytes)} bytes)")
    return upload


def _seed_cache_xml(db, tenant: Tenant, servidor: Servidor, exemplo_dir: Path) -> None:
    xml_bytes = (exemplo_dir / "00852624123_2025-12.xml").read_bytes()
    cache = CacheXml(
        tenant_id=tenant.id,
        servidor_id=servidor.id,
        competencia=COMPETENCIA_TESTE,
        xml_conteudo=xml_bytes.decode("utf-8"),
        id_evento="ID0020000000000000000000036698534394",
    )
    db.add(cache)
    db.flush()
    print(f"  CacheXml inserido para {COMPETENCIA_TESTE}")


def _criar_execucao(db, tenant: Tenant, cert: Certificado, servidor: Servidor, upload: Upload) -> Execucao:
    """Cria execucao para o ano todo (jan..dez 2025) em modo confronto.

    O cookie aqui e fake — nao sera usado porque o cache ja contem o XML
    de dezembro e os outros meses simplesmente nao terao XML (ausente_xml).
    Mas o helper precisa de um valor nao-nulo para passar pela validacao.
    """
    execucao = Execucao(
        tenant_id=tenant.id,
        cnpj_prefeitura=cert.cnpj_prefeitura,
        periodo_inicio=date(2025, 12, 1),
        periodo_fim=date(2025, 12, 1),
        upload_id=upload.id,
        status="pendente",
        progresso={
            "fase": "pendente",
            "mensagem": "E2E test",
            "servidores_ids": [str(servidor.id)],
        },
        cookie_criptografado=criptografar_str(
            "ASP.NET_SessionId=fake-nao-sera-usado-cache-tem-tudo"
        ),
        apenas_baixar_xmls=False,
    )
    db.add(execucao)
    db.commit()
    print(f"  Execucao criada: {execucao.id}")
    return execucao


def _validar_resultado(db, tenant: Tenant, execucao: Execucao) -> bool:
    """Verifica se o resultado bate com o esperado."""
    db.refresh(execucao)
    resultados = (
        db.query(Resultado).filter(Resultado.execucao_id == execucao.id).all()
    )
    divergencias = (
        db.query(Divergencia).filter(Divergencia.execucao_id == execucao.id).all()
    )
    print(f"\n  Status final: {execucao.status}")
    print(f"  Mensagem: {(execucao.progresso or {}).get('mensagem')}")
    print(f"  Resultados: {len(resultados)}")
    print(f"  Divergencias: {len(divergencias)}")

    por_status: dict[str, int] = {}
    for r in resultados:
        por_status[r.status] = por_status.get(r.status, 0) + 1
    print(f"  Por status: {por_status}")

    ok = True
    if execucao.status != "concluido":
        print(f"  FALHA: esperava status=concluido, obtive {execucao.status}")
        ok = False
    if len(resultados) != 1:
        print(f"  FALHA: esperava 1 resultado (dezembro), obtive {len(resultados)}")
        ok = False
    if por_status.get("ok", 0) != 1:
        print(
            f"  FALHA: esperava 1 status=ok (dezembro), "
            f"obtive {por_status.get('ok', 0)}"
        )
        ok = False
    if len(divergencias) != 0:
        print(f"  FALHA: esperava 0 divergencias, obtive {len(divergencias)}")
        for d in divergencias:
            print(
                f"    - {d.competencia} {d.campo}: "
                f"esocial={d.val_esocial} ficha={d.val_ficha} delta={d.delta}"
            )
        ok = False
    return ok


def main() -> int:
    exemplo_dir = _achar_diretorio_exemplo()
    print(f"Exemplo: {exemplo_dir}")

    with SessionLocal() as db:
        _print_secao("1) Seed tenant + usuario")
        tenant = _seed_tenant_e_usuario(db)

        _print_secao("2) Limpando estado de runs anteriores")
        _limpar_estado_anterior(db, tenant)
        print("  Limpeza concluida")

        _print_secao("3) Cadastrando certificado + HAR")
        cert = _seed_certificado_e_har(db, tenant)

        _print_secao("4) Cadastrando servidor + dependentes")
        servidor = _seed_servidor(db, tenant)

        _print_secao("5) Configurando deducao por dependente")
        _seed_deducao(db, tenant)

        _print_secao("6) Subindo PDF da ficha")
        upload = _seed_upload(db, tenant, exemplo_dir)

        _print_secao("7) Inserindo XML no cache (simula download ja feito)")
        _seed_cache_xml(db, tenant, servidor, exemplo_dir)

        db.commit()

        _print_secao("8) Criando execucao em modo confronto")
        execucao = _criar_execucao(db, tenant, cert, servidor, upload)

        _print_secao("9) Rodando helper_executar (sincrono, sem Celery)")
        try:
            helper_executar(db, execucao.id)
        except Exception as exc:
            print(f"  ERRO durante helper_executar: {exc}")
            import traceback
            traceback.print_exc()
            return 2

        _print_secao("10) Validando resultado")
        sucesso = _validar_resultado(db, tenant, execucao)
        if sucesso:
            print("\nOK — pipeline E2E concluido com sucesso.")
            return 0
        print("\nFALHA — pipeline E2E divergiu do esperado.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
