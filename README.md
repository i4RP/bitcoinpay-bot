# BitcoinPay Discord Bot (@btcp)

A Discord bot for creating and managing cryptocurrency invoices with USDC payments on Solana and Polygon networks.

## Features

- **Invoice Creation**: Question-based flow for creating invoices
- **History Reference**: Auto-fill from previous invoices for faster creation
- **QR Code Generation**: Payment QR codes displayed in Discord
- **Payment Detection**: Monitor blockchain for incoming USDC payments
- **PDF Receipts**: Downloadable receipts upon payment completion
- **Supported Networks**: Solana, Polygon
- **Supported Token**: USDC

## Project Structure

```
bitcoinpay-bot/
├── bitcoinpay-backend/    # FastAPI backend
│   ├── app/
│   │   ├── main.py        # API endpoints
│   │   ├── models.py      # Data models
│   │   ├── storage.py     # In-memory storage
│   │   ├── services.py    # QR code & PDF generation
│   │   └── blockchain.py  # Payment detection
│   └── pyproject.toml
└── discord-bot/           # Discord bot
    ├── bot.py             # Main bot code
    └── .env.example       # Environment variables template
```

## Setup Instructions

### 1. Backend Setup

```bash
cd bitcoinpay-backend
poetry install
poetry run fastapi dev app/main.py --host 0.0.0.0 --port 8000
```

### 2. Discord Bot Setup

1. Create a Discord Application at https://discord.com/developers/applications
2. Create a Bot and copy the token
3. Enable the following Privileged Gateway Intents:
   - MESSAGE CONTENT INTENT
   - SERVER MEMBERS INTENT
4. Generate an invite URL with the following permissions:
   - Send Messages
   - Embed Links
   - Attach Files
   - Read Message History
   - Use Slash Commands

5. Configure the bot:
```bash
cd discord-bot
cp .env.example .env
# Edit .env and add your Discord bot token
```

6. Run the bot:
```bash
source venv/bin/activate
python bot.py
```

## Discord Commands

- `/invoice` - Create a new invoice (question-based flow)
- `/view_invoice <invoice_id>` - View an existing invoice
- `/my_invoices` - List your invoices
- `!btcp` - Show bot help

## API Endpoints

- `POST /invoices` - Create invoice
- `GET /invoices/{id}` - Get invoice
- `GET /invoices` - List invoices
- `GET /invoices/{id}/qr` - Get payment QR code
- `GET /invoices/{id}/payment-info` - Get full payment info
- `POST /invoices/{id}/mark-paid` - Mark invoice as paid
- `GET /invoices/{id}/check-payment` - Check payment status
- `POST /invoices/{id}/simulate-payment` - Simulate payment (testing)
- `GET /invoices/{id}/receipt` - Download PDF receipt
- `GET /history/{creator_id}` - Get invoice history

## Environment Variables

### Discord Bot (.env)
```
DISCORD_BOT_TOKEN=your_discord_bot_token
API_BASE_URL=http://localhost:8000  # or deployed backend URL
```

## Notes

- This is a proof of concept using in-memory storage (data is lost on restart)
- For production, implement persistent database storage
- Payment detection uses public RPC endpoints; for production, use dedicated RPC providers
