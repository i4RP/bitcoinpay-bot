from typing import Dict, List, Optional
from app.models import Invoice, InvoiceStatus, HistoryItem
from datetime import datetime


class InMemoryStorage:
    def __init__(self):
        self.invoices: Dict[str, Invoice] = {}
    
    def create_invoice(self, invoice: Invoice) -> Invoice:
        self.invoices[invoice.id] = invoice
        return invoice
    
    def get_invoice(self, invoice_id: str) -> Optional[Invoice]:
        return self.invoices.get(invoice_id)
    
    def get_invoices_by_creator(self, creator_id: str) -> List[Invoice]:
        return [inv for inv in self.invoices.values() if inv.creator_id == creator_id]
    
    def get_all_invoices(self) -> List[Invoice]:
        return list(self.invoices.values())
    
    def update_invoice_status(
        self, 
        invoice_id: str, 
        status: InvoiceStatus, 
        transaction_hash: Optional[str] = None
    ) -> Optional[Invoice]:
        invoice = self.invoices.get(invoice_id)
        if invoice:
            invoice.status = status
            if status == InvoiceStatus.PAID:
                invoice.paid_at = datetime.utcnow()
            if transaction_hash:
                invoice.transaction_hash = transaction_hash
            self.invoices[invoice_id] = invoice
            return invoice
        return None
    
    def get_history_for_creator(self, creator_id: str) -> List[HistoryItem]:
        invoices = self.get_invoices_by_creator(creator_id)
        seen = set()
        history = []
        for inv in sorted(invoices, key=lambda x: x.created_at, reverse=True):
            key = (inv.recipient_name, inv.receiving_address)
            if key not in seen:
                seen.add(key)
                history.append(HistoryItem(
                    recipient_name=inv.recipient_name,
                    description=inv.description,
                    network=inv.network,
                    receiving_address=inv.receiving_address
                ))
        return history[:10]


storage = InMemoryStorage()
