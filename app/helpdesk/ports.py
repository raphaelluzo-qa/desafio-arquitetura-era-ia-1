"""Contrato entre as features e o adaptador de IA."""

from typing import Protocol


class LLMPort(Protocol):
    """Contrato mínimo para gerar texto a partir de uma capacidade lógica.

    `capability` é o nome lógico da tarefa (ex.: "classify", "suggest", "topics",
    "extract"). O adaptador concreto decide qual modelo físico atende cada
    capacidade — as features não sabem nem se importam com isso.
    """

    def generate(self, capability: str, content: str, timeout: float | None = None) -> str:
        """Gera a resposta textual completa (síncrona) para a capacidade e o conteúdo.

        `timeout` é o teto explícito de tempo da chamada, em segundos. Ao estourar,
        a implementação levanta erro — nenhuma feature síncrona fica pendurada.
        """
        ...
