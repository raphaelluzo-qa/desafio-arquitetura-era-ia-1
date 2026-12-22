"""Feature F2 — sugestão de resposta ao ticket."""

from .ports import LLMPort
from .schemas import ReplySuggestion, TicketInput


def suggest(
    llm: LLMPort,
    capability: str,
    ticket: TicketInput,
    timeout: float | None = None,
) -> ReplySuggestion:
    text = llm.generate(capability, ticket.text, timeout=timeout)
    return ReplySuggestion(ticket_id=ticket.ticket_id, suggestion=text)
