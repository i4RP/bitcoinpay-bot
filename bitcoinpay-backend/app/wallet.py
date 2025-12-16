"""
HD Wallet generation for Solana and Polygon.
Generates unique receiving addresses per invoice using deterministic derivation.
"""
import os
import hashlib
from typing import Optional
from mnemonic import Mnemonic
from eth_account import Account
from solders.keypair import Keypair
from solders.pubkey import Pubkey

SOLANA_USDC_MINT = Pubkey.from_string("EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v")
TOKEN_PROGRAM_ID = Pubkey.from_string("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA")
ASSOCIATED_TOKEN_PROGRAM_ID = Pubkey.from_string("ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL")


def get_master_seed() -> bytes:
    """
    Get or generate the master seed for HD wallet derivation.
    In production, this should be stored securely (e.g., in Fly.io secrets).
    """
    seed_hex = os.environ.get("WALLET_MASTER_SEED")
    if seed_hex:
        return bytes.fromhex(seed_hex)
    
    mnemonic_phrase = os.environ.get("WALLET_MNEMONIC")
    if mnemonic_phrase:
        mnemo = Mnemonic("english")
        return mnemo.to_seed(mnemonic_phrase)
    
    mnemo = Mnemonic("english")
    new_mnemonic = mnemo.generate(strength=256)
    print(f"WARNING: Generated new mnemonic. Store this securely: {new_mnemonic}")
    seed = mnemo.to_seed(new_mnemonic)
    print(f"Master seed (hex): {seed.hex()}")
    return seed


def derive_solana_keypair(master_seed: bytes, invoice_index: int) -> Keypair:
    """
    Derive a Solana keypair from master seed and invoice index.
    Uses HMAC-SHA512 for deterministic derivation.
    """
    derivation_path = f"solana/invoice/{invoice_index}"
    derived = hashlib.pbkdf2_hmac(
        'sha512',
        master_seed,
        derivation_path.encode(),
        iterations=2048,
        dklen=32
    )
    return Keypair.from_seed(derived)


def derive_polygon_account(master_seed: bytes, invoice_index: int) -> Account:
    """
    Derive a Polygon/EVM account from master seed and invoice index.
    Uses HMAC-SHA512 for deterministic derivation.
    """
    derivation_path = f"polygon/invoice/{invoice_index}"
    derived = hashlib.pbkdf2_hmac(
        'sha512',
        master_seed,
        derivation_path.encode(),
        iterations=2048,
        dklen=32
    )
    return Account.from_key(derived)


def get_solana_ata(owner: Pubkey, mint: Pubkey = SOLANA_USDC_MINT) -> Pubkey:
    """
    Derive the Associated Token Account (ATA) address for a given owner and mint.
    This is where USDC tokens will be received.
    """
    seeds = [
        bytes(owner),
        bytes(TOKEN_PROGRAM_ID),
        bytes(mint),
    ]
    ata, _ = Pubkey.find_program_address(seeds, ASSOCIATED_TOKEN_PROGRAM_ID)
    return ata


def generate_invoice_addresses(invoice_index: int) -> dict:
    """
    Generate unique receiving addresses for both Solana and Polygon for an invoice.
    
    Returns:
        dict with 'solana' and 'polygon' addresses and related info
    """
    master_seed = get_master_seed()
    
    solana_keypair = derive_solana_keypair(master_seed, invoice_index)
    solana_owner = solana_keypair.pubkey()
    solana_ata = get_solana_ata(solana_owner)
    
    polygon_account = derive_polygon_account(master_seed, invoice_index)
    
    return {
        "solana": {
            "owner_address": str(solana_owner),
            "usdc_ata": str(solana_ata),
            "receiving_address": str(solana_ata),
        },
        "polygon": {
            "address": polygon_account.address,
            "receiving_address": polygon_account.address,
        }
    }


def get_receiving_address_for_network(invoice_index: int, network: str) -> str:
    """
    Get the receiving address for a specific network and invoice.
    
    For Solana: Returns the USDC ATA address (where USDC tokens are received)
    For Polygon: Returns the EOA address
    """
    addresses = generate_invoice_addresses(invoice_index)
    
    if network == "solana":
        return addresses["solana"]["receiving_address"]
    elif network == "polygon":
        return addresses["polygon"]["receiving_address"]
    else:
        raise ValueError(f"Unknown network: {network}")


class InvoiceAddressManager:
    """
    Manages invoice address generation with persistent index tracking.
    """
    
    def __init__(self):
        self._next_index = 1
        self._invoice_to_index: dict[str, int] = {}
        self._address_to_invoice: dict[str, str] = {}
    
    def get_or_create_index(self, invoice_id: str) -> int:
        """Get existing index or create new one for an invoice."""
        if invoice_id in self._invoice_to_index:
            return self._invoice_to_index[invoice_id]
        
        index = self._next_index
        self._next_index += 1
        self._invoice_to_index[invoice_id] = index
        return index
    
    def register_address(self, address: str, invoice_id: str):
        """Register an address to invoice mapping for payment detection."""
        self._address_to_invoice[address.lower()] = invoice_id
    
    def get_invoice_by_address(self, address: str) -> Optional[str]:
        """Look up invoice ID by receiving address."""
        return self._address_to_invoice.get(address.lower())
    
    def generate_address_for_invoice(self, invoice_id: str, network: str) -> dict:
        """
        Generate a unique receiving address for an invoice.
        Registers the address for later payment detection.
        
        Returns:
            dict with address info
        """
        index = self.get_or_create_index(invoice_id)
        addresses = generate_invoice_addresses(index)
        
        if network == "solana":
            address_info = addresses["solana"]
        elif network == "polygon":
            address_info = addresses["polygon"]
        else:
            raise ValueError(f"Unknown network: {network}")
        
        self.register_address(address_info["receiving_address"], invoice_id)
        
        return address_info


address_manager = InvoiceAddressManager()
