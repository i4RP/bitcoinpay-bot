from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from typing import List, Optional

from app.models import (
    Invoice, 
    InvoiceCreate, 
    InvoiceResponse, 
    InvoiceStatus,
    PaymentUpdate,
    HistoryItem,
    NetworkType
)
from app.storage import storage
from app.services import (
    generate_payment_qr, 
    generate_receipt_pdf,
    get_network_display_name,
    get_usdc_contract_address
)
from app.blockchain import check_payment, simulate_payment_received, get_current_block_number
from app.wallet import address_manager

app = FastAPI(title="BitcoinPay API", version="1.0.0")

# Disable CORS. Do not remove this for full-stack development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins
    allow_credentials=True,
    allow_methods=["*"],  # Allows all methods
    allow_headers=["*"],  # Allows all headers
)


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.post("/invoices", response_model=InvoiceResponse)
async def create_invoice(invoice_data: InvoiceCreate):
    invoice = Invoice(
        creator_id=invoice_data.creator_id,
        recipient_name=invoice_data.recipient_name,
        description=invoice_data.description,
        amount=invoice_data.amount,
        network=invoice_data.network,
        receiving_address=invoice_data.receiving_address
    )
    created = storage.create_invoice(invoice)
    return InvoiceResponse(**created.model_dump())


@app.get("/invoices/{invoice_id}", response_model=InvoiceResponse)
async def get_invoice(invoice_id: str):
    invoice = storage.get_invoice(invoice_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return InvoiceResponse(**invoice.model_dump())


@app.get("/invoices", response_model=List[InvoiceResponse])
async def list_invoices(creator_id: Optional[str] = None):
    if creator_id:
        invoices = storage.get_invoices_by_creator(creator_id)
    else:
        invoices = storage.get_all_invoices()
    return [InvoiceResponse(**inv.model_dump()) for inv in invoices]


@app.get("/invoices/{invoice_id}/qr")
async def get_invoice_qr(invoice_id: str):
    invoice = storage.get_invoice(invoice_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    
    qr_base64 = generate_payment_qr(
        invoice.receiving_address,
        invoice.amount,
        invoice.network.value
    )
    
    return {
        "qr_code": qr_base64,
        "address": invoice.receiving_address,
        "amount": invoice.amount,
        "network": get_network_display_name(invoice.network.value),
        "token": "USDC",
        "usdc_contract": get_usdc_contract_address(invoice.network.value)
    }


@app.get("/invoices/{invoice_id}/payment-info")
async def get_payment_info(invoice_id: str):
    invoice = storage.get_invoice(invoice_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    
    qr_base64 = generate_payment_qr(
        invoice.receiving_address,
        invoice.amount,
        invoice.network.value
    )
    
    return {
        "invoice_id": invoice.id,
        "qr_code": qr_base64,
        "receiving_address": invoice.receiving_address,
        "amount": invoice.amount,
        "network": get_network_display_name(invoice.network.value),
        "token": "USDC",
        "usdc_contract": get_usdc_contract_address(invoice.network.value),
        "status": invoice.status.value,
        "recipient_name": invoice.recipient_name,
        "description": invoice.description
    }


@app.post("/invoices/{invoice_id}/mark-paid")
async def mark_invoice_paid(invoice_id: str, payment: PaymentUpdate):
    invoice = storage.get_invoice(invoice_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    
    if invoice.status == InvoiceStatus.PAID:
        raise HTTPException(status_code=400, detail="Invoice already paid")
    
    updated = storage.update_invoice_status(
        invoice_id, 
        InvoiceStatus.PAID, 
        payment.transaction_hash
    )
    
    return {"status": "success", "invoice": InvoiceResponse(**updated.model_dump())}


@app.get("/invoices/{invoice_id}/check-payment")
async def check_invoice_payment(invoice_id: str):
    invoice = storage.get_invoice(invoice_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    
    if invoice.status == InvoiceStatus.PAID:
        return {
            "paid": True,
            "transaction_hash": invoice.transaction_hash,
            "paid_at": invoice.paid_at
        }
    
    payment_result = await check_payment(
        invoice.network.value,
        invoice.receiving_address,
        invoice.amount
    )
    
    if payment_result and payment_result.get("found"):
        updated = storage.update_invoice_status(
            invoice_id,
            InvoiceStatus.PAID,
            payment_result.get("transaction_hash")
        )
        return {
            "paid": True,
            "transaction_hash": payment_result.get("transaction_hash"),
            "paid_at": updated.paid_at
        }
    
    return {"paid": False}


@app.post("/invoices/{invoice_id}/simulate-payment")
async def simulate_payment(invoice_id: str):
    invoice = storage.get_invoice(invoice_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    
    if invoice.status == InvoiceStatus.PAID:
        raise HTTPException(status_code=400, detail="Invoice already paid")
    
    result = await simulate_payment_received(invoice_id)
    
    updated = storage.update_invoice_status(
        invoice_id,
        InvoiceStatus.PAID,
        result.get("transaction_hash")
    )
    
    return {
        "status": "success",
        "transaction_hash": result.get("transaction_hash"),
        "invoice": InvoiceResponse(**updated.model_dump())
    }


@app.get("/invoices/{invoice_id}/receipt")
async def get_receipt(invoice_id: str):
    invoice = storage.get_invoice(invoice_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    
    if invoice.status != InvoiceStatus.PAID:
        raise HTTPException(status_code=400, detail="Invoice not yet paid")
    
    pdf_bytes = generate_receipt_pdf(invoice)
    
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename=receipt_{invoice_id}.pdf"
        }
    )


@app.get("/history/{creator_id}", response_model=List[HistoryItem])
async def get_creator_history(creator_id: str):
    return storage.get_history_for_creator(creator_id)


@app.post("/invoices/generate-address")
async def generate_invoice_address(network: str, invoice_id: str):
    """
    Generate a unique receiving address for an invoice using HD wallet derivation.
    """
    if network not in ["solana", "polygon"]:
        raise HTTPException(status_code=400, detail="Invalid network. Must be 'solana' or 'polygon'")
    
    address_info = address_manager.generate_address_for_invoice(invoice_id, network)
    
    result = {
        "invoice_id": invoice_id,
        "network": network,
        "receiving_address": address_info["receiving_address"],
    }
    
    if network == "solana":
        result["owner_address"] = address_info.get("owner_address")
        result["usdc_ata"] = address_info.get("usdc_ata")
    
    return result


@app.post("/invoices/create-with-address")
async def create_invoice_with_generated_address(
    creator_id: str,
    recipient_name: str,
    description: str,
    amount: float,
    network: str
):
    """
    Create an invoice with an automatically generated unique receiving address using HD wallet.
    """
    if network not in ["solana", "polygon"]:
        raise HTTPException(status_code=400, detail="Invalid network. Must be 'solana' or 'polygon'")
    
    invoice_id = str(__import__('uuid').uuid4())
    
    address_info = address_manager.generate_address_for_invoice(invoice_id, network)
    
    receiving_address = address_info["receiving_address"]
    
    created_at_block = None
    if network == "polygon":
        created_at_block = await get_current_block_number("polygon")
    
    solana_owner_address = None
    if network == "solana":
        solana_owner_address = address_info.get("owner_address")
    
    invoice = Invoice(
        id=invoice_id,
        creator_id=creator_id,
        recipient_name=recipient_name,
        description=description,
        amount=amount,
        network=NetworkType(network),
        receiving_address=receiving_address,
        solana_owner_address=solana_owner_address,
        created_at_block=created_at_block
    )
    
    created = storage.create_invoice(invoice)
    
    return {
        "invoice": InvoiceResponse(**created.model_dump()),
        "payment_info": {
            "receiving_address": receiving_address,
            "amount": amount,
            "network": get_network_display_name(network),
            "token": "USDC",
            "usdc_contract": get_usdc_contract_address(network)
        }
    }
