"""Origem, versão e atualização das bases de dados."""


class DataError(Exception):
    """Base recusada ou etapa da atualização que falhou; a base em uso não muda."""
