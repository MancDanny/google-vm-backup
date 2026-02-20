# KrakenAI Trader — Complete Setup Guide
## From zero to live trading, step by step

---

## PHASE 1: ACCOUNTS & API KEYS
*Time: ~20 minutes*

### Step 1 — Kraken API Key (you already have this)
1. Go to https://www.kraken.com → Security → API
2. Create a new key with these permissions ONLY:
   - ✅ Query Funds
   - ✅ Query Open Orders & Trades
   - ✅ Query Closed Orders & Trades
   - ✅ Create & Modify Orders
   - ✅ Cancel/Close Orders
   - ❌ Withdraw Funds (NEVER enable this)
   - ❌ Query Ledger Entries (not needed)
3. Save the API Key and Private Key somewhere safe

### Step 2 — Anthropic API Key
1. Go to https://console.anthropic.com
2. Create an account (email + password)
3. Go to Billing → Add a credit card
4. Add $5 prepaid credit (minimum amount)
5. Go to API Keys → Create Key
6. Copy and save the key (starts with `sk-ant-...`)
7. This is pay-as-you-go: $5 will last 2-4 weeks at normal usage

### Step 3 — Google Cloud Account (for the VM)
1. Go to https://console.cloud.google.com
2. Sign in with your Google account
3. You get $300 free credit for 90 days + always-free tier
4. Enable Compute Engine API when prompted

---

## PHASE 2: CREATE THE VM
*Time: ~15 minutes*

### Step 4 — Create VM Instance
1. In Google Cloud Console → Compute Engine → VM Instances
2. Click "Create Instance"
3. Configure:
   - **Name:** `kraken-trader`
   - **Region:** `europe-west2` (London — closest to you)
   - **Machine type:** `e2-micro` (free tier eligible)
   - **Boot disk:** Click "Change"
     - OS: Ubuntu
     - Version: Ubuntu 22.04 LTS
     - Size: 30 GB (free tier max)
   - **Firewall:** ✅ Allow HTTP traffic, ✅ Allow HTTPS traffic
4. Click "Create" — wait 1-2 minutes

### Step 5 — Open Port 8080 (for Android app)
1. Go to VPC Network → Firewall
2. Click "Create Firewall Rule"
   - **Name:** `allow-8080`
   - **Targets:** All instances
   - **Source IP ranges:** `0.0.0.0/0`
   - **Protocols/ports:** TCP: `8080`
3. Click "Create"

### Step 6 — Note your VM's External IP
1. Go back to VM Instances
2. Copy the **External IP** (e.g., `34.142.xx.xx`)
3. Save this — you'll need it for the Android app

---

## PHASE 3: DEPLOY THE BACKEND
*Time: ~20 minutes*

### Step 7 — Upload Files to VM
Option A — Using gcloud CLI (if installed on your PC):
```bash
# Install gcloud if not already: https://cloud.google.com/sdk/docs/install
gcloud compute scp kraken-trader.tar.gz kraken-trader:~/ --zone=europe-west2-a
gcloud compute ssh kraken-trader --zone=europe-west2-a
```

Option B — Using the browser SSH:
1. In VM Instances, click "SSH" button next to your VM
2. A terminal opens in your browser
3. Upload the tar.gz:
   - Click the gear icon (⚙️) in the top-right of the SSH window
   - Click "Upload file"
   - Select `kraken-trader.tar.gz`
   - It uploads to your home directory

### Step 8 — Extract and Run Setup
```bash
cd ~
tar -xzf kraken-trader.tar.gz
cd kraken-trader
chmod +x setup_vm.sh
./setup_vm.sh
```
This installs Python, creates a virtual environment, and installs all dependencies.

### Step 9 — Configure API Keys
```bash
nano ~/.env
```
Fill in your keys:
```bash
export KRAKEN_API_KEY="your_kraken_api_key"
export KRAKEN_API_SECRET="your_kraken_private_key"
export ANTHROPIC_API_KEY="sk-ant-your_anthropic_key"
export CLAUDE_TIER="sonnet"
```
Save: `Ctrl+O`, `Enter`, `Ctrl+X`

### Step 10 — Test the Bot
```bash
cd ~/kraken-trader/backend
source venv/bin/activate
source ~/.env
python main.py
```
You should see:
```
KrakenAI Trader starting up
Monitoring pairs: ['SOL/USD', 'DOGE/USD', ...]
Fetching initial market data...
Available balance: $34.49
```
Let it run for 2-3 minutes to verify it's pulling data. `Ctrl+C` to stop.

### Step 11 — Enable Auto-Start (runs 24/7)
```bash
sudo systemctl daemon-reload
sudo systemctl enable kraken-trader
sudo systemctl start kraken-trader
```
Check it's running:
```bash
sudo systemctl status kraken-trader
```
View live logs:
```bash
sudo journalctl -u kraken-trader -f
```

### Step 12 — Verify API is Accessible
From your PC browser, visit:
```
http://YOUR_VM_IP:8080/api/status
```
You should see JSON with your balance and bot status.

---

## PHASE 4: ANDROID APP
*Time: ~30-45 minutes first time*

### Step 13 — Install Android Studio
1. Download from https://developer.android.com/studio
2. Install (it's a big download, ~1GB)
3. Open Android Studio
4. Accept SDK licenses when prompted

### Step 14 — Open the Project
1. In Android Studio → File → Open
2. Navigate to the extracted `kraken-trader/android/` folder
3. Click OK
4. Wait for Gradle sync (first time takes a few minutes)

### Step 15 — Set Your VM IP
1. Open `app/src/main/java/com/kraken/aitrader/MainActivity.kt`
2. Change this line:
```kotlin
private val serverUrl = "http://YOUR_VM_IP:8080/"
```
To your actual VM IP:
```kotlin
private val serverUrl = "http://34.142.xx.xx:8080/"
```

### Step 16 — Enable Developer Mode on Phone
1. Go to Settings → About Phone
2. Tap "Build Number" 7 times
3. Go back to Settings → Developer Options
4. Enable "USB Debugging"

### Step 17 — Build and Run
1. Connect phone via USB
2. Your phone should appear in the device dropdown at the top
3. Click the green ▶️ Run button
4. App installs on your phone

---

## PHASE 5: FIREBASE PUSH NOTIFICATIONS (Optional)
*Time: ~20 minutes. Skip this initially — the app works without it.*

### Step 18 — Create Firebase Project
1. Go to https://console.firebase.google.com
2. Create project: "KrakenAI Trader"
3. Add Android app:
   - Package name: `com.kraken.aitrader`
   - Download `google-services.json`
   - Put it in `android/app/` folder

### Step 19 — Get Firebase Server Key
1. In Firebase Console → Project Settings → Service Accounts
2. Click "Generate new private key"
3. Download the JSON file
4. Upload to VM as `~/kraken-trader/firebase-credentials.json`

---

## PHASE 6: GO LIVE CHECKLIST

### Before Turning on Auto-Trade:
- [ ] Bot connects to Kraken and shows correct balance
- [ ] API endpoint (`/api/status`) returns data from your browser
- [ ] Android app connects and shows dashboard
- [ ] Logs show "Tier 1 triggers" being detected
- [ ] Claude is making analysis calls (check `/api/claude-logs`)
- [ ] Claude decisions look sensible (correct entries, stops, TPs)
- [ ] You've watched it for at least 24 hours in log-only mode

### Model Selection:
- Start with `CLAUDE_TIER="sonnet"` (~$10-30/month)
- Upgrade to `"opus"` if you want better analysis (~$20-60/month)
- Downgrade to `"haiku"` to save money (~$3-10/month)
- Change in `~/.env` on the VM, then restart:
  ```bash
  sudo systemctl restart kraken-trader
  ```

---

## DAILY OPERATIONS

### Check on the Bot:
- Open the Android app — dashboard shows everything
- Or visit `http://YOUR_VM_IP:8080/api/status` in a browser

### View Logs:
```bash
# SSH into VM
sudo journalctl -u kraken-trader -f        # Live logs
sudo journalctl -u kraken-trader --since today  # Today's logs
```

### Emergency Stop:
- **App:** Tap "CLOSE" on active position
- **SSH:** `sudo systemctl stop kraken-trader`
- **Kraken:** Log into kraken.com and close manually

### Restart Bot:
```bash
sudo systemctl restart kraken-trader
```

### Update Code:
```bash
sudo systemctl stop kraken-trader
# Upload new files
sudo systemctl start kraken-trader
```

---

## COST SUMMARY

| Item | Cost |
|------|------|
| Google Cloud VM (free tier) | **$0/month** |
| Anthropic API (Sonnet) | **$10-30/month** |
| Anthropic API (Opus) | **$20-60/month** |
| Anthropic API (Haiku) | **$3-10/month** |
| Firebase push (free tier) | **$0/month** |
| Kraken trading fees | ~0.26% per trade |
| **Total (Sonnet)** | **~$10-30/month** |

Initial setup costs:
- Anthropic: $5 minimum prepaid credit
- Google Cloud: $0 (free tier / $300 trial credit)
- Android Studio: Free
- Firebase: Free
