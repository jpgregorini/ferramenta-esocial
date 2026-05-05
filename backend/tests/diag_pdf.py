"""Diagnostico — pdfplumber + PyMuPDF no PDF Betha."""
from pathlib import Path

import fitz  # PyMuPDF
import pdfplumber


CAMINHO = Path(__file__).parent / "fixtures" / "ficha_betha_exemplo.pdf"


def diag_pdfplumber() -> None:
    print("========= PDFPLUMBER =========")
    with pdfplumber.open(CAMINHO) as pdf:
        for i, pagina in enumerate(pdf.pages, start=1):
            print(f"pag {i}: chars={len(pagina.chars)} extract_text_len={len(pagina.extract_text() or '')}")


def diag_fitz() -> None:
    print("\n========= PYMUPDF (fitz) =========")
    doc = fitz.open(CAMINHO)
    try:
        for i, pagina in enumerate(doc, start=1):
            texto = pagina.get_text("text") or ""
            blocks = pagina.get_text("blocks") or []
            dicionario = pagina.get_text("dict")
            n_spans = sum(
                1
                for b in dicionario.get("blocks", [])
                for linha in b.get("lines", [])
                for s in linha.get("spans", [])
            )
            print(f"pag {i}: get_text chars={len(texto)} blocks={len(blocks)} spans={n_spans}")
            if texto:
                print(f"  primeiros 500 chars: {texto[:500]!r}")
            if not texto and blocks:
                print(f"  primeiros blocks: {blocks[:3]}")
    finally:
        doc.close()


if __name__ == "__main__":
    diag_pdfplumber()
    diag_fitz()
