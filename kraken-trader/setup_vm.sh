#!/bin/bash
# ============================================================
# KrakenAI Trader — VM Setup Script
# Run this on your Google Cloud e2-micro VM
# Usage: chmod +x setup_vm.sh && ./setup_vm.sh
# ============================================================

set -e

echo "=========================================="
echo "  KrakenAI Trader — VM Setup"
echo "=========================================="

# Update system
echo "[1/7] Updating system packages..."
sudo apt update && sudo apt upgrade -y

# Install Python 3.11+
echo "[2/7] Installing Python..."
sudo apt install -y python3 python3-pip python3-venv

# Create project directory
echo "[3/7] Setting up project directory..."
mkdir -p ~/kraken-trader/backend
cd ~/kraken-trader/backend

# Create virtual environment
echo "[4/7] Creating Python virtual environment..."
python3 -m venv venv
source venv/bin/activate

# Install dependencies
echo "[5/7] Installing Python dependencies..."
pip install --upgrade pip
pip install -r requirements.txt

# Set up environment variables
echo "[6/7] Setting up environment variables..."
if [ ! -f ~/.env ]; then
    cat > ~/.env << 'EOF'
# KrakenAI Trader Environment Variables
# FILL THESE IN:
export KRAKEN_API_KEY="your_kraken_api_key_here"
export KRAKEN_API_SECRET="your_kraken_api_secret_here"
export ANTHROPIC_API_KEY="your_anthropic_api_key_here"
export FIREBASE_CREDS="/home/$USER/kraken-trader/firebase-credentials.json"
EOF
    echo "Created ~/.env — EDIT THIS FILE with your API keys!"
    echo "  nano ~/.env"
else
    echo "~/.env already exists, skipping..."
fi

# Create systemd service for auto-start
echo "[7/7] Creating systemd service..."
sudo tee /etc/systemd/system/kraken-trader.service > /dev/null << EOF
[Unit]
Description=KrakenAI Trading Bot
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=/home/$USER/kraken-trader/backend
Environment="PATH=/home/$USER/kraken-trader/backend/venv/bin"
EnvironmentFile=/home/$USER/.env
ExecStart=/home/$USER/kraken-trader/backend/venv/bin/python main.py
Restart=always
RestartSec=30
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

echo ""
echo "=========================================="
echo "  Setup Complete!"
echo "=========================================="
echo ""
echo "NEXT STEPS:"
echo ""
echo "1. Edit your API keys:"
echo "   nano ~/.env"
echo ""
echo "2. Copy the backend files to ~/kraken-trader/backend/"
echo ""
echo "3. Test the bot manually first:"
echo "   cd ~/kraken-trader/backend"
echo "   source venv/bin/activate"
echo "   source ~/.env"
echo "   python main.py"
echo ""
echo "4. Once tested, enable auto-start:"
echo "   sudo systemctl daemon-reload"
echo "   sudo systemctl enable kraken-trader"
echo "   sudo systemctl start kraken-trader"
echo ""
echo "5. View logs:"
echo "   sudo journalctl -u kraken-trader -f"
echo ""
echo "6. Open firewall for Android app API:"
echo "   sudo ufw allow 8080/tcp"
echo ""
