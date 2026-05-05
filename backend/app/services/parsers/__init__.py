"""Parsers de ficha financeira."""
from app.services.parsers.base import BaseParser, RegistroServidor
from app.services.parsers.betha_v1 import ParserBethaV1

__all__ = ["BaseParser", "RegistroServidor", "ParserBethaV1"]
