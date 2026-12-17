# GuardianX → n8n Data Collection Setup Guide (Option 1)

This kit lets participants who installed `GuardianX_Setup_v0.3.0-rc.5.exe` upload their locally recorded, anonymous behavioral timing epochs directly to an **n8n Webhook**—without modifying the installed app or saving plaintext CSVs on disk.

## Files in this kit
| File | Purpose |
|---|---|
| `agent/tools/upload_epochs_n8n.py` | Read-only Python (stdlib-only) script that decrypts `%USERPROFILE%\.guardianx\epochs.gxdb` in memory and POSTs only new epochs to n8n over HTTPS. |
| `n8n/Upload_GuardianX_Data.bat` | One-click Windows launcher for participants. |
| `n8n/n8n_upload_config.example.json` | Template config — copy to `n8n/n8n_upload_config.json` and enter your webhook URL + secret token. |
| `n8n/guardianx_epochs_workflow.json` | Ready-to-import n8n workflow (Webhook → Auth & Validation → Expand Epochs → PostgreSQL Upsert → 200 OK). |
| `n8n/schema.sql` | PostgreSQL / Supabase table (`guardianx_epochs`) + clean ML export view (`guardianx_training_epochs`). |

---

## Step 1: Set up PostgreSQL (or Supabase)
1. Run `n8n/schema.sql` against your PostgreSQL or Supabase database.
2. This creates:
   - `guardianx_epochs` (with `batch_id PRIMARY KEY` so retries never create duplicates)
   - `guardianx_training_epochs` (filtered to `training_eligible = 1` for ML training exports)

*(Alternative: If you prefer **Google Sheets** instead of PostgreSQL, import the workflow below and replace the single **Upsert Epoch (PostgreSQL)** node with a **Google Sheets → Append or Update Row** node matching on `batch_id`.)*

---

## Step 2: Import and activate the n8n workflow
1. In n8n, open **Workflows → Add workflow → Import from File** and select `n8n/guardianx_epochs_workflow.json`.
2. Generate a strong random secret token (for example in PowerShell):
   ```powershell
   [Convert]::ToBase64String((1..32 | ForEach-Object { Get-Random -Maximum 256 }))
   ```
3. Configure the token in n8n:
   - **Self-hosted n8n:** set environment variable `GUARDIANX_N8N_TOKEN=<your-token>`, **or**
   - **n8n Cloud / quick setup:** open the **Verify Token & Validate Payload** node and replace `REPLACE_WITH_A_STRONG_RANDOM_SECRET_TOKEN` with your token.
4. Open the **Upsert Epoch (PostgreSQL)** node and attach your PostgreSQL / Supabase credential.
5. **Activate** the workflow (toggle **Active** ON) and copy the **Production Webhook URL** from the **Webhook (GuardianX Epochs)** node (e.g., `https://your-n8n.example.com/webhook/guardianx/epochs`).

---

## Step 3: Configure and run the uploader on each laptop
1. Copy `n8n/n8n_upload_config.example.json` to `n8n/n8n_upload_config.json` and fill in your real `webhook_url` and `auth_token`:
   ```json
   {
     "webhook_url": "https://your-n8n.example.com/webhook/guardianx/epochs",
     "auth_token": "YOUR_SECRET_TOKEN_HERE"
   }
   ```
2. Double-click **`n8n\Upload_GuardianX_Data.bat`** (on the same Windows account that ran GuardianX).
3. The uploader tracks already-uploaded `batch_id`s in `%LOCALAPPDATA%\GuardianX\n8n_upload_state.json`, so clicking it again later only uploads new epochs.

## Useful CLI flags
- Preview without uploading: `python -B agent\tools\upload_epochs_n8n.py --dry-run`
- Re-upload everything (safe due to `ON CONFLICT (batch_id) DO NOTHING`): `python -B agent\tools\upload_epochs_n8n.py --resend-all`
- Upload only clean training-eligible rows: `python -B agent\tools\upload_epochs_n8n.py --only-eligible`
