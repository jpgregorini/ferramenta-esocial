"""Cria um tenant + usuario inicial.

Uso:
    docker-compose exec backend python -m scripts.criar_usuario \\
        --nome-tenant "Escritorio Contabil X" \\
        --cnpj-tenant 12345678000190 \\
        --email admin@exemplo.com \\
        --senha admin123 \\
        --nome "Administrador"

Se os argumentos forem omitidos, usa defaults de desenvolvimento.
"""
from __future__ import annotations

import argparse
import sys

from app.auth import hash_senha
from app.database import SessionLocal
from app.models import Tenant, Usuario


def main() -> int:
    parser = argparse.ArgumentParser(description="Cria tenant e usuario inicial.")
    parser.add_argument("--nome-tenant", default="Escritorio Dev")
    parser.add_argument("--cnpj-tenant", default="00000000000191")
    parser.add_argument("--email", default="admin@exemplo.com")
    parser.add_argument("--senha", default="admin123")
    parser.add_argument("--nome", default="Administrador")
    parser.add_argument("--papel", default="contador")
    parser.add_argument("--superadmin", action="store_true", default=False,
                        help="Cria usuario com privilegios de superadmin global")
    args = parser.parse_args()

    email = args.email.lower().strip()
    cnpj = "".join(c for c in args.cnpj_tenant if c.isdigit())
    if len(cnpj) != 14:
        print(f"ERRO: CNPJ precisa de 14 digitos, recebi {len(cnpj)}.", file=sys.stderr)
        return 1

    with SessionLocal() as db:
        tenant = db.query(Tenant).filter(Tenant.cnpj == cnpj).first()
        if not tenant:
            tenant = Tenant(nome=args.nome_tenant, cnpj=cnpj)
            db.add(tenant)
            db.flush()
            print(f"Tenant criado: {tenant.nome} ({tenant.cnpj}) id={tenant.id}")
        else:
            print(f"Tenant ja existia: {tenant.nome} ({tenant.cnpj}) id={tenant.id}")

        usuario_existente = db.query(Usuario).filter(Usuario.email == email).first()
        if usuario_existente:
            print(f"ERRO: usuario {email} ja existe.", file=sys.stderr)
            return 1

        usuario = Usuario(
            tenant_id=tenant.id,
            email=email,
            senha_hash=hash_senha(args.senha),
            nome=args.nome,
            papel=args.papel,
            superadmin=args.superadmin,
            ativo=True,
        )
        db.add(usuario)
        db.commit()
        print(f"Usuario criado: {usuario.email} id={usuario.id}")
        print("\nLogin:")
        print(f"  email: {email}")
        print(f"  senha: {args.senha}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
