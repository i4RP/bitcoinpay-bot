"""
Blockchain payment detection for Solana and Polygon USDC.
Implements proper USDC transfer detection with amount verification.
"""
import httpx
from typing import Optional, Dict, Any
import asyncio
import os

SOLANA_RPC_URL = os.environ.get("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")
POLYGON_RPC_URL = os.environ.get("POLYGON_RPC_URL", "https://polygon-rpc.com")

SOLANA_USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
POLYGON_USDC_ADDRESS = "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359"

USDC_DECIMALS_SOLANA = 6
USDC_DECIMALS_POLYGON = 6


async def check_solana_usdc_payment(
    receiving_address: str,
    expected_amount: float,
    created_at_slot: Optional[int] = None
) -> Optional[Dict[str, Any]]:
    """
    Check for USDC payments on Solana to a specific token account (ATA).
    
    Args:
        receiving_address: The USDC token account (ATA) address to check
        expected_amount: Expected USDC amount
        created_at_slot: Optional slot number to start checking from
    
    Returns:
        Transaction info if a matching payment is found, None otherwise
    """
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "getSignaturesForAddress",
                "params": [
                    receiving_address,
                    {"limit": 20}
                ]
            }
            
            response = await client.post(SOLANA_RPC_URL, json=payload)
            data = response.json()
            
            if "result" not in data or not data["result"]:
                return None
            
            for sig_info in data["result"]:
                if sig_info.get("err"):
                    continue
                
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
                
                if "result" not in tx_data or not tx_data["result"]:
                    continue
                
                tx = tx_data["result"]
                
                usdc_transfer = parse_solana_usdc_transfer(tx, receiving_address, expected_amount)
                if usdc_transfer:
                    return {
                        "found": True,
                        "transaction_hash": sig_info["signature"],
                        "network": "solana",
                        "amount": usdc_transfer["amount"],
                        "from_address": usdc_transfer.get("from_address")
                    }
            
            return None
    except Exception as e:
        print(f"Error checking Solana USDC payment: {e}")
        return None


def parse_solana_usdc_transfer(
    tx: Dict[str, Any],
    receiving_address: str,
    expected_amount: float
) -> Optional[Dict[str, Any]]:
    """
    Parse a Solana transaction to find USDC transfers to the receiving address.
    
    Args:
        tx: The parsed transaction data
        receiving_address: The expected destination token account
        expected_amount: Expected USDC amount
    
    Returns:
        Transfer info if found, None otherwise
    """
    try:
        meta = tx.get("meta", {})
        if meta.get("err"):
            return None
        
        message = tx.get("transaction", {}).get("message", {})
        instructions = message.get("instructions", [])
        inner_instructions = meta.get("innerInstructions", [])
        
        all_instructions = list(instructions)
        for inner in inner_instructions:
            all_instructions.extend(inner.get("instructions", []))
        
        for ix in all_instructions:
            parsed = ix.get("parsed")
            if not parsed:
                continue
            
            ix_type = parsed.get("type")
            info = parsed.get("info", {})
            
            if ix_type in ["transfer", "transferChecked"]:
                destination = info.get("destination", "")
                
                if destination.lower() == receiving_address.lower():
                    if ix_type == "transferChecked":
                        mint = info.get("mint", "")
                        if mint != SOLANA_USDC_MINT:
                            continue
                        
                        token_amount = info.get("tokenAmount", {})
                        amount = float(token_amount.get("uiAmount", 0))
                    else:
                        amount_raw = int(info.get("amount", 0))
                        amount = amount_raw / (10 ** USDC_DECIMALS_SOLANA)
                    
                    if amount >= expected_amount * 0.99:
                        return {
                            "amount": amount,
                            "from_address": info.get("source", info.get("authority"))
                        }
        
        pre_balances = meta.get("preTokenBalances", [])
        post_balances = meta.get("postTokenBalances", [])
        
        for post in post_balances:
            if post.get("mint") != SOLANA_USDC_MINT:
                continue
            
            account_index = post.get("accountIndex")
            account_keys = message.get("accountKeys", [])
            
            if account_index < len(account_keys):
                account_key = account_keys[account_index]
                if isinstance(account_key, dict):
                    account_key = account_key.get("pubkey", "")
                
                if str(account_key).lower() != receiving_address.lower():
                    continue
            
            post_amount = float(post.get("uiTokenAmount", {}).get("uiAmount", 0) or 0)
            
            pre_amount = 0
            for pre in pre_balances:
                if pre.get("accountIndex") == account_index and pre.get("mint") == SOLANA_USDC_MINT:
                    pre_amount = float(pre.get("uiTokenAmount", {}).get("uiAmount", 0) or 0)
                    break
            
            received = post_amount - pre_amount
            if received >= expected_amount * 0.99:
                return {
                    "amount": received,
                    "from_address": None
                }
        
        return None
    except Exception as e:
        print(f"Error parsing Solana USDC transfer: {e}")
        return None


async def check_polygon_usdc_payment(
    receiving_address: str,
    expected_amount: float,
    from_block: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """
    Check for USDC payments on Polygon to a specific address.
    
    Args:
        receiving_address: The EOA address to check
        expected_amount: Expected USDC amount
        from_block: Optional block number to start checking from (hex string)
    
    Returns:
        Transaction info if a matching payment is found, None otherwise
    """
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            if not from_block:
                block_payload = {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "eth_blockNumber",
                    "params": []
                }
                block_response = await client.post(POLYGON_RPC_URL, json=block_payload)
                block_data = block_response.json()
                current_block = int(block_data.get("result", "0x0"), 16)
                from_block = hex(max(0, current_block - 10000))
            
            to_address_padded = "0x" + receiving_address[2:].lower().zfill(64)
            
            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "eth_getLogs",
                "params": [{
                    "address": POLYGON_USDC_ADDRESS,
                    "topics": [
                        "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef",
                        None,
                        to_address_padded
                    ],
                    "fromBlock": from_block,
                    "toBlock": "latest"
                }]
            }
            
            response = await client.post(POLYGON_RPC_URL, json=payload)
            data = response.json()
            
            if "result" not in data or not data["result"]:
                return None
            
            expected_raw = int(expected_amount * (10 ** USDC_DECIMALS_POLYGON))
            
            for log in data["result"]:
                amount_hex = log.get("data", "0x0")
                amount_raw = int(amount_hex, 16)
                amount = amount_raw / (10 ** USDC_DECIMALS_POLYGON)
                
                if amount_raw >= expected_raw * 0.99:
                    from_address_padded = log.get("topics", [None, None])[1]
                    from_address = None
                    if from_address_padded:
                        from_address = "0x" + from_address_padded[-40:]
                    
                    return {
                        "found": True,
                        "transaction_hash": log.get("transactionHash", ""),
                        "network": "polygon",
                        "amount": amount,
                        "from_address": from_address,
                        "block_number": log.get("blockNumber")
                    }
            
            return None
    except Exception as e:
        print(f"Error checking Polygon USDC payment: {e}")
        return None


async def check_payment(
    network: str,
    address: str,
    expected_amount: float,
    from_block: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """
    Check for USDC payment on the specified network.
    
    Args:
        network: 'solana' or 'polygon'
        address: The receiving address (ATA for Solana, EOA for Polygon)
        expected_amount: Expected USDC amount
        from_block: Optional starting block for EVM chains
    
    Returns:
        Payment info if found, None otherwise
    """
    if network == "solana":
        return await check_solana_usdc_payment(address, expected_amount)
    elif network == "polygon":
        return await check_polygon_usdc_payment(address, expected_amount, from_block)
    return None


async def get_current_block_number(network: str) -> Optional[str]:
    """
    Get the current block number for a network.
    Used to record the starting point for payment detection.
    """
    if network == "polygon":
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                payload = {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "eth_blockNumber",
                    "params": []
                }
                response = await client.post(POLYGON_RPC_URL, json=payload)
                data = response.json()
                return data.get("result")
        except Exception as e:
            print(f"Error getting Polygon block number: {e}")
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
        "invoice_id": invoice_id,
        "amount": 0,
        "network": "test"
    }
