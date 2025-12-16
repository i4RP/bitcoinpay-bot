import discord
from discord.ext import commands
from discord import app_commands
import aiohttp
import asyncio
import os
import io
import base64
from dotenv import load_dotenv
from typing import Optional, Dict, List
from datetime import datetime

load_dotenv()

DISCORD_BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN")
API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")

intents = discord.Intents.default()

bot = commands.Bot(command_prefix="!", intents=intents)

invoice_sessions: Dict[int, dict] = {}


class InvoiceModal(discord.ui.Modal, title="Create Invoice"):
    recipient_name = discord.ui.TextInput(
        label="Recipient Name",
        placeholder="Company or person name",
        required=True,
        max_length=100
    )
    description = discord.ui.TextInput(
        label="Description",
        placeholder="What is this invoice for?",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=500
    )
    amount = discord.ui.TextInput(
        label="Amount (USDC)",
        placeholder="e.g., 100.50",
        required=True,
        max_length=20
    )
    receiving_address = discord.ui.TextInput(
        label="Receiving Wallet Address",
        placeholder="Your wallet address for receiving payment",
        required=True,
        max_length=100
    )

    def __init__(self, network: str, prefill: Optional[dict] = None):
        super().__init__()
        self.network = network
        if prefill:
            self.recipient_name.default = prefill.get("recipient_name", "")
            self.description.default = prefill.get("description", "")
            self.receiving_address.default = prefill.get("receiving_address", "")

    async def on_submit(self, interaction: discord.Interaction):
        try:
            amount_value = float(str(self.amount).replace(",", "").strip())
            if amount_value <= 0:
                await interaction.response.send_message("Amount must be greater than 0.", ephemeral=True)
                return
        except ValueError:
            await interaction.response.send_message("Invalid amount. Please enter a valid number.", ephemeral=True)
            return

        invoice_data = {
            "creator_id": str(interaction.user.id),
            "recipient_name": str(self.recipient_name),
            "description": str(self.description),
            "amount": amount_value,
            "network": self.network,
            "receiving_address": str(self.receiving_address)
        }

        embed = discord.Embed(
            title="Confirm Invoice Details",
            color=discord.Color.gold()
        )
        embed.add_field(name="Recipient", value=str(self.recipient_name), inline=True)
        embed.add_field(name="Amount", value=f"{amount_value} USDC", inline=True)
        embed.add_field(name="Network", value=self.network.capitalize(), inline=True)
        embed.add_field(name="Description", value=str(self.description), inline=False)
        embed.add_field(name="Receiving Address", value=f"`{str(self.receiving_address)}`", inline=False)

        view = ConfirmInvoiceView(invoice_data)
        await interaction.response.send_message("Please confirm the invoice details:", embed=embed, view=view)


class AutoAddressInvoiceModal(discord.ui.Modal, title="Create Invoice (Auto Address)"):
    """Invoice modal that uses auto-generated unique receiving addresses."""
    recipient_name = discord.ui.TextInput(
        label="Recipient Name",
        placeholder="Company or person name",
        required=True,
        max_length=100
    )
    description = discord.ui.TextInput(
        label="Description",
        placeholder="What is this invoice for?",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=500
    )
    amount = discord.ui.TextInput(
        label="Amount (USDC)",
        placeholder="e.g., 100.50",
        required=True,
        max_length=20
    )

    def __init__(self, network: str, prefill: Optional[dict] = None):
        super().__init__()
        self.network = network
        if prefill:
            self.recipient_name.default = prefill.get("recipient_name", "")
            self.description.default = prefill.get("description", "")

    async def on_submit(self, interaction: discord.Interaction):
        try:
            amount_value = float(str(self.amount).replace(",", "").strip())
            if amount_value <= 0:
                await interaction.response.send_message("Amount must be greater than 0.", ephemeral=True)
                return
        except ValueError:
            await interaction.response.send_message("Invalid amount. Please enter a valid number.", ephemeral=True)
            return

        await interaction.response.defer()
        
        async with aiohttp.ClientSession() as session:
            params = {
                "creator_id": str(interaction.user.id),
                "recipient_name": str(self.recipient_name),
                "description": str(self.description),
                "amount": amount_value,
                "network": self.network
            }
            async with session.post(f"{API_BASE_URL}/invoices/create-with-address", params=params) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    invoice = data["invoice"]
                    payment_info = data["payment_info"]
                    
                    async with session.get(f"{API_BASE_URL}/invoices/{invoice['id']}/qr") as qr_resp:
                        if qr_resp.status == 200:
                            qr_data = await qr_resp.json()
                            qr_bytes = base64.b64decode(qr_data["qr_code"])
                            qr_file = discord.File(io.BytesIO(qr_bytes), filename="payment_qr.png")
                            
                            embed = discord.Embed(
                                title="Invoice Created - Payment Required",
                                description=f"**{str(self.recipient_name)}**\n{str(self.description)}",
                                color=discord.Color.blue()
                            )
                            embed.add_field(name="Amount", value=f"**{amount_value} USDC**", inline=True)
                            embed.add_field(name="Network", value=payment_info["network"], inline=True)
                            embed.add_field(name="Token", value=payment_info["token"], inline=True)
                            embed.add_field(name="Receiving Address", value=f"`{payment_info['receiving_address']}`", inline=False)
                            embed.add_field(name="USDC Contract", value=f"`{payment_info['usdc_contract']}`", inline=False)
                            
                            if invoice.get("solana_owner_address"):
                                embed.add_field(name="Solana Owner (for reference)", value=f"`{invoice['solana_owner_address']}`", inline=False)
                            
                            embed.set_image(url="attachment://payment_qr.png")
                            embed.set_footer(text=f"Invoice ID: {invoice['id']} | Unique address generated for this invoice")
                            
                            payment_view = PaymentCheckView(invoice["id"])
                            await interaction.followup.send(embed=embed, file=qr_file, view=payment_view)
                        else:
                            await interaction.followup.send("Invoice created but error getting QR code.", ephemeral=True)
                else:
                    error = await resp.json()
                    await interaction.followup.send(f"Error creating invoice: {error.get('detail', 'Unknown error')}", ephemeral=True)


class NetworkSelect(discord.ui.Select):
    def __init__(self, prefill: Optional[dict] = None, use_auto_address: bool = True):
        options = [
            discord.SelectOption(label="Solana", value="solana", description="Solana blockchain"),
            discord.SelectOption(label="Polygon", value="polygon", description="Polygon blockchain"),
        ]
        super().__init__(placeholder="Select blockchain network...", options=options)
        self.prefill = prefill
        self.use_auto_address = use_auto_address

    async def callback(self, interaction: discord.Interaction):
        network = self.values[0]
        if self.use_auto_address:
            modal = AutoAddressInvoiceModal(network=network, prefill=self.prefill)
        else:
            modal = InvoiceModal(network=network, prefill=self.prefill)
        await interaction.response.send_modal(modal)


class NetworkSelectView(discord.ui.View):
    def __init__(self, prefill: Optional[dict] = None, use_auto_address: bool = True):
        super().__init__(timeout=300)
        self.add_item(NetworkSelect(prefill=prefill, use_auto_address=use_auto_address))


class HistorySelect(discord.ui.Select):
    def __init__(self, history_items: List[dict], use_auto_address: bool = True):
        options = []
        for i, item in enumerate(history_items[:25]):
            label = f"{item['recipient_name'][:50]}"
            desc = f"{item['network'].capitalize()} - {item['receiving_address'][:20]}..."
            options.append(discord.SelectOption(label=label, value=str(i), description=desc))
        options.append(discord.SelectOption(label="Create New Invoice", value="new", description="Start fresh"))
        super().__init__(placeholder="Select from history or create new...", options=options)
        self.history_items = history_items
        self.use_auto_address = use_auto_address

    async def callback(self, interaction: discord.Interaction):
        if self.values[0] == "new":
            view = NetworkSelectView(use_auto_address=self.use_auto_address)
            await interaction.response.send_message(
                "Starting new invoice creation.\n\nPlease select the **blockchain network**:",
                view=view,
                ephemeral=True
            )
        else:
            idx = int(self.values[0])
            item = self.history_items[idx]
            prefill = {
                "recipient_name": item["recipient_name"],
            }
            if self.use_auto_address:
                modal = AutoAddressInvoiceModal(network=item["network"], prefill=prefill)
            else:
                prefill["receiving_address"] = item["receiving_address"]
                modal = InvoiceModal(network=item["network"], prefill=prefill)
            await interaction.response.send_modal(modal)


class HistorySelectView(discord.ui.View):
    def __init__(self, history_items: List[dict], use_auto_address: bool = True):
        super().__init__(timeout=300)
        self.add_item(HistorySelect(history_items, use_auto_address=use_auto_address))


class PaymentCheckView(discord.ui.View):
    def __init__(self, invoice_id: str):
        super().__init__(timeout=None)
        self.invoice_id = invoice_id
        self.check_btn = discord.ui.Button(
            label="Check Payment Status",
            style=discord.ButtonStyle.primary,
            custom_id=f"check_payment:{invoice_id}"
        )
        self.check_btn.callback = self.check_payment
        self.add_item(self.check_btn)
        
        self.simulate_btn = discord.ui.Button(
            label="Simulate Payment (Test)",
            style=discord.ButtonStyle.secondary,
            custom_id=f"simulate_payment:{invoice_id}"
        )
        self.simulate_btn.callback = self.simulate_payment
        self.add_item(self.simulate_btn)

    async def check_payment(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{API_BASE_URL}/invoices/{self.invoice_id}/payment-info") as info_resp:
                    invoice_info = await info_resp.json() if info_resp.status == 200 else {}
                
                async with session.get(f"{API_BASE_URL}/invoices/{self.invoice_id}/check-payment") as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        if data.get("paid"):
                            embed = discord.Embed(
                                title="Payment Completed!",
                                description="The payment has been received successfully.",
                                color=discord.Color.green()
                            )
                            embed.add_field(name="Invoice ID", value=f"`{self.invoice_id[:8]}...`", inline=True)
                            embed.add_field(name="Recipient", value=invoice_info.get("recipient_name", "N/A"), inline=True)
                            embed.add_field(name="Amount", value=f"{invoice_info.get('amount', 'N/A')} USDC", inline=True)
                            embed.add_field(name="Network", value=invoice_info.get("network", "N/A").capitalize(), inline=True)
                            embed.add_field(name="Transaction Hash", value=f"`{data.get('transaction_hash', 'N/A')}`", inline=False)
                            embed.add_field(name="Paid At", value=data.get("paid_at", "N/A"), inline=False)
                            
                            receipt_view = ReceiptDownloadView(self.invoice_id)
                            await interaction.followup.send(embed=embed, view=receipt_view)
                        else:
                            await interaction.followup.send("Payment not yet received. Please try again after sending the payment.", ephemeral=True)
                    else:
                        await interaction.followup.send("Error checking payment status.", ephemeral=True)
        except Exception as e:
            print(f"Error in check_payment: {e}")
            try:
                await interaction.followup.send("An error occurred. Please try again.", ephemeral=True)
            except:
                pass

    async def simulate_payment(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{API_BASE_URL}/invoices/{self.invoice_id}/payment-info") as info_resp:
                    invoice_info = await info_resp.json() if info_resp.status == 200 else {}
                
                async with session.post(f"{API_BASE_URL}/invoices/{self.invoice_id}/simulate-payment") as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        embed = discord.Embed(
                            title="Payment Completed! (Simulated)",
                            description="The payment has been simulated successfully.",
                            color=discord.Color.green()
                        )
                        embed.add_field(name="Invoice ID", value=f"`{self.invoice_id[:8]}...`", inline=True)
                        embed.add_field(name="Recipient", value=invoice_info.get("recipient_name", "N/A"), inline=True)
                        embed.add_field(name="Amount", value=f"{invoice_info.get('amount', 'N/A')} USDC", inline=True)
                        embed.add_field(name="Network", value=invoice_info.get("network", "N/A").capitalize(), inline=True)
                        embed.add_field(name="Transaction Hash", value=f"`{data.get('transaction_hash', 'N/A')}`", inline=False)
                        
                        receipt_view = ReceiptDownloadView(self.invoice_id)
                        await interaction.followup.send(embed=embed, view=receipt_view)
                    else:
                        error_data = await resp.json()
                        await interaction.followup.send(f"Error: {error_data.get('detail', 'Unknown error')}", ephemeral=True)
        except Exception as e:
            print(f"Error in simulate_payment: {e}")
            try:
                await interaction.followup.send("An error occurred. Please try again.", ephemeral=True)
            except:
                pass


class ReceiptDownloadView(discord.ui.View):
    def __init__(self, invoice_id: str):
        super().__init__(timeout=None)
        self.invoice_id = invoice_id
        self.download_btn = discord.ui.Button(
            label="Download Receipt (PDF)",
            style=discord.ButtonStyle.success,
            custom_id=f"download_receipt:{invoice_id}"
        )
        self.download_btn.callback = self.download_receipt
        self.add_item(self.download_btn)

    async def download_receipt(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{API_BASE_URL}/invoices/{self.invoice_id}/receipt") as resp:
                    if resp.status == 200:
                        pdf_data = await resp.read()
                        file = discord.File(io.BytesIO(pdf_data), filename=f"receipt_{self.invoice_id}.pdf")
                        await interaction.followup.send("Here is your receipt:", file=file)
                    else:
                        await interaction.followup.send("Error downloading receipt.", ephemeral=True)
        except Exception as e:
            print(f"Error in download_receipt: {e}")
            try:
                await interaction.followup.send("An error occurred. Please try again.", ephemeral=True)
            except:
                pass


class PersistentPaymentView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Check Payment Status", style=discord.ButtonStyle.primary, custom_id="persistent_check_payment")
    async def check_payment(self, interaction: discord.Interaction, button: discord.ui.Button):
        pass

    @discord.ui.button(label="Simulate Payment (Test)", style=discord.ButtonStyle.secondary, custom_id="persistent_simulate_payment")
    async def simulate_payment(self, interaction: discord.Interaction, button: discord.ui.Button):
        pass

    @discord.ui.button(label="Download Receipt (PDF)", style=discord.ButtonStyle.success, custom_id="persistent_download_receipt")
    async def download_receipt(self, interaction: discord.Interaction, button: discord.ui.Button):
        pass


class ConfirmInvoiceView(discord.ui.View):
    def __init__(self, invoice_data: dict):
        super().__init__(timeout=300)
        self.invoice_data = invoice_data

    @discord.ui.button(label="Confirm & Create Invoice", style=discord.ButtonStyle.success)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            await interaction.response.defer()
            async with aiohttp.ClientSession() as session:
                async with session.post(f"{API_BASE_URL}/invoices", json=self.invoice_data) as resp:
                    if resp.status == 200:
                        invoice = await resp.json()
                        
                        async with session.get(f"{API_BASE_URL}/invoices/{invoice['id']}/payment-info") as qr_resp:
                            if qr_resp.status == 200:
                                payment_info = await qr_resp.json()
                                
                                qr_bytes = base64.b64decode(payment_info["qr_code"])
                                qr_file = discord.File(io.BytesIO(qr_bytes), filename="payment_qr.png")
                                
                                embed = discord.Embed(
                                    title="Invoice Created - Payment Required",
                                    description=f"**{payment_info['recipient_name']}**\n{payment_info['description']}",
                                    color=discord.Color.blue()
                                )
                                embed.add_field(name="Amount", value=f"**{payment_info['amount']} USDC**", inline=True)
                                embed.add_field(name="Network", value=payment_info["network"], inline=True)
                                embed.add_field(name="Token", value=payment_info["token"], inline=True)
                                embed.add_field(name="Receiving Address", value=f"`{payment_info['receiving_address']}`", inline=False)
                                embed.add_field(name="USDC Contract", value=f"`{payment_info['usdc_contract']}`", inline=False)
                                embed.set_image(url="attachment://payment_qr.png")
                                embed.set_footer(text=f"Invoice ID: {invoice['id']}")
                                
                                payment_view = PaymentCheckView(invoice["id"])
                                await interaction.followup.send(embed=embed, file=qr_file, view=payment_view)
                                
                                user_id = interaction.user.id
                                if user_id in invoice_sessions:
                                    del invoice_sessions[user_id]
                            else:
                                await interaction.followup.send("Invoice created but error getting payment info.", ephemeral=True)
                    else:
                        error = await resp.json()
                        await interaction.followup.send(f"Error creating invoice: {error.get('detail', 'Unknown error')}", ephemeral=True)
        except Exception as e:
            print(f"Error in confirm: {e}")
            try:
                await interaction.followup.send("An error occurred. Please try again.", ephemeral=True)
            except:
                pass

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.danger)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        user_id = interaction.user.id
        if user_id in invoice_sessions:
            del invoice_sessions[user_id]
        await interaction.response.send_message("Invoice creation cancelled.", ephemeral=True)
        self.stop()


@bot.event
async def on_ready():
    print(f"{bot.user} has connected to Discord!")
    try:
        synced = await bot.tree.sync()
        print(f"Synced {len(synced)} command(s)")
    except Exception as e:
        print(f"Error syncing commands: {e}")


@bot.event
async def on_interaction(interaction: discord.Interaction):
    if interaction.type != discord.InteractionType.component:
        return
    
    custom_id = interaction.data.get("custom_id", "")
    
    if custom_id.startswith("check_payment:"):
        invoice_id = custom_id.split(":", 1)[1]
        view = PaymentCheckView(invoice_id)
        await view.check_payment(interaction)
    elif custom_id.startswith("simulate_payment:"):
        invoice_id = custom_id.split(":", 1)[1]
        view = PaymentCheckView(invoice_id)
        await view.simulate_payment(interaction)
    elif custom_id.startswith("download_receipt:"):
        invoice_id = custom_id.split(":", 1)[1]
        view = ReceiptDownloadView(invoice_id)
        await view.download_receipt(interaction)


@bot.tree.command(name="invoice", description="Create a new invoice for USDC payment")
async def create_invoice_command(interaction: discord.Interaction):
    user_id = interaction.user.id
    
    async with aiohttp.ClientSession() as session:
        async with session.get(f"{API_BASE_URL}/history/{user_id}") as resp:
            if resp.status == 200:
                history = await resp.json()
                if history:
                    view = HistorySelectView(history)
                    await interaction.response.send_message(
                        "Welcome to BitcoinPay!\n\nYou have previous invoices. Would you like to use a previous recipient or create a new invoice?",
                        view=view,
                        ephemeral=True
                    )
                    return
    
    view = NetworkSelectView()
    await interaction.response.send_message(
        "Welcome to BitcoinPay!\n\nLet's create a new invoice.\n\nPlease select the **blockchain network**:",
        view=view,
        ephemeral=True
    )


@bot.tree.command(name="view_invoice", description="View an existing invoice")
@app_commands.describe(invoice_id="The invoice ID to view")
async def view_invoice_command(interaction: discord.Interaction, invoice_id: str):
    async with aiohttp.ClientSession() as session:
        async with session.get(f"{API_BASE_URL}/invoices/{invoice_id}/payment-info") as resp:
            if resp.status == 200:
                payment_info = await resp.json()
                
                if payment_info["status"] == "paid":
                    embed = discord.Embed(
                        title="Invoice - PAID",
                        description=f"**{payment_info['recipient_name']}**\n{payment_info['description']}",
                        color=discord.Color.green()
                    )
                    embed.add_field(name="Amount", value=f"**{payment_info['amount']} USDC**", inline=True)
                    embed.add_field(name="Network", value=payment_info["network"], inline=True)
                    embed.add_field(name="Status", value="PAID", inline=True)
                    
                    receipt_view = ReceiptDownloadView(invoice_id)
                    await interaction.response.send_message(embed=embed, view=receipt_view)
                else:
                    qr_bytes = base64.b64decode(payment_info["qr_code"])
                    qr_file = discord.File(io.BytesIO(qr_bytes), filename="payment_qr.png")
                    
                    embed = discord.Embed(
                        title="Invoice - Payment Required",
                        description=f"**{payment_info['recipient_name']}**\n{payment_info['description']}",
                        color=discord.Color.blue()
                    )
                    embed.add_field(name="Amount", value=f"**{payment_info['amount']} USDC**", inline=True)
                    embed.add_field(name="Network", value=payment_info["network"], inline=True)
                    embed.add_field(name="Token", value=payment_info["token"], inline=True)
                    embed.add_field(name="Receiving Address", value=f"`{payment_info['receiving_address']}`", inline=False)
                    embed.set_image(url="attachment://payment_qr.png")
                    
                    payment_view = PaymentCheckView(invoice_id)
                    await interaction.response.send_message(embed=embed, file=qr_file, view=payment_view)
            elif resp.status == 404:
                await interaction.response.send_message("Invoice not found.", ephemeral=True)
            else:
                await interaction.response.send_message("Error retrieving invoice.", ephemeral=True)


@bot.tree.command(name="my_invoices", description="List your invoices")
async def my_invoices_command(interaction: discord.Interaction):
    user_id = str(interaction.user.id)
    
    async with aiohttp.ClientSession() as session:
        async with session.get(f"{API_BASE_URL}/invoices", params={"creator_id": user_id}) as resp:
            if resp.status == 200:
                invoices = await resp.json()
                if not invoices:
                    await interaction.response.send_message("You don't have any invoices yet.", ephemeral=True)
                    return
                
                embed = discord.Embed(
                    title="Your Invoices",
                    color=discord.Color.blue()
                )
                
                for inv in invoices[:10]:
                    status_emoji = "" if inv["status"] == "paid" else ""
                    embed.add_field(
                        name=f"{status_emoji} {inv['recipient_name']} - {inv['amount']} USDC",
                        value=f"ID: `{inv['id'][:8]}...`\nNetwork: {inv['network'].capitalize()}\nStatus: {inv['status'].upper()}",
                        inline=False
                    )
                
                if len(invoices) > 10:
                    embed.set_footer(text=f"Showing 10 of {len(invoices)} invoices")
                
                await interaction.response.send_message(embed=embed, ephemeral=True)
            else:
                await interaction.response.send_message("Error retrieving invoices.", ephemeral=True)


@bot.tree.command(name="btcp", description="Show BitcoinPay bot help")
async def btcp_command(interaction: discord.Interaction):
    embed = discord.Embed(
        title="BitcoinPay Bot",
        description="Create and manage cryptocurrency invoices with USDC payments.",
        color=discord.Color.blue()
    )
    embed.add_field(
        name="Commands",
        value=(
            "**/invoice** - Create a new invoice\n"
            "**/view_invoice** - View an existing invoice\n"
            "**/my_invoices** - List your invoices\n"
            "**/btcp** - Show this help"
        ),
        inline=False
    )
    embed.add_field(
        name="Supported Networks",
        value="Solana, Polygon",
        inline=True
    )
    embed.add_field(
        name="Supported Tokens",
        value="USDC",
        inline=True
    )
    await interaction.response.send_message(embed=embed)


if __name__ == "__main__":
    if not DISCORD_BOT_TOKEN:
        print("Error: DISCORD_BOT_TOKEN not set in environment variables")
        print("Please create a .env file with your Discord bot token")
        exit(1)
    
    bot.run(DISCORD_BOT_TOKEN)
