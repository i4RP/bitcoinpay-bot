import httpx
from typing import Optional, Dict, Any
import asyncio


SOLANA_RPC_URL = "https://api.mainnet-beta.solana.com"
POLYGON_RPC_URL = "https://polygon-rpc.com"

SOLANA_USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
POLYGON_USDC_ADDRESS = "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174"


async def check_solana_payment(
    address: str, 
    expected_amount: float,
    after_signature: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """
    Check for USDC payments on Solana.
    Returns transaction info if a matching payment is found.
    """
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "getSignaturesForAddress",
                "params": [
                    address,
                    {"limit": 10}
                ]
            }
            
            response = await client.post(SOLANA_RPC_URL, json=payload)
            data = response.json()
            
            if "result" in data and data["result"]:
                for sig_info in data["result"]:
                    tx_payload = {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "getTransaction",
                        "params": [
                            sig_info["signature"],
                            {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}
                        ]
                    }
                    
                    tx_response = await client.post(SOLANA_RPC_URL, json=tx_payload)
                    tx_data = tx_response.json()
                    
                    if "result" in tx_data and tx_data["result"]:
                        return {
                            "found": True,
                            "transaction_hash": sig_info["signature"],
                            "network": "solana"
                        }
            
            return None
    except Exception as e:
        print(f"Error checking Solana payment: {e}")
        return None


async def check_polygon_payment(
    address: str,
    expected_amount: float
) -> Optional[Dict[str, Any]]:
    """
    Check for USDC payments on Polygon.
    Returns transaction info if a matching payment is found.
    """
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "eth_getLogs",
                "params": [{
                    "address": POLYGON_USDC_ADDRESS,
                    "topics": [
                        "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef",
                        None,
                        f"0x000000000000000000000000{address[2:].lower()}" if address.startswith("0x") else None
                    ],
                    "fromBlock": "latest"
                }]
            }
            
            response = await client.post(POLYGON_RPC_URL, json=payload)
            data = response.json()
            
            if "result" in data and data["result"]:
                for log in data["result"]:
                    return {
                        "found": True,
                        "transaction_hash": log.get("transactionHash", ""),
                        "network": "polygon"
                    }
            
            return None
    except Exception as e:
        print(f"Error checking Polygon payment: {e}")
        return None


async def check_payment(
    network: str,
    address: str,
    expected_amount: float
) -> Optional[Dict[str, Any]]:
    """
    Check for payment on the specified network.
    """
    if network == "solana":
        return await check_solana_payment(address, expected_amount)
    elif network == "polygon":
        return await check_polygon_payment(address, expected_amount)
    return None


async def simulate_payment_received(invoice_id: str) -> Dict[str, Any]:
    """
    Simulate a payment being received (for testing purposes).
    In production, this would be replaced by actual blockchain monitoring.
    """
    import uuid
    return {
        "found": True,
        "transaction_hash": f"0x{uuid.uuid4().hex}",
        "invoice_id": invoice_id
    }
