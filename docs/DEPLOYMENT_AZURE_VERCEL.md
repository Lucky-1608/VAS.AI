# Deploying VAS: Azure Container Apps (Backend) + Vercel (Frontend) + Supabase (DB)

This guide deploys **VAS — Autonomous Multi-Agent Intelligence Platform** from `https://github.com/Lucky-1608/VAS.AI` using **Azure for Students** (\$0 out-of-pocket), **Vercel Hobby** (\$0), **Supabase Free** (\$0), and **GitHub Container Registry (`ghcr.io`)** (\$0).

---

## Step 1 — Use Supabase's IPv4 Pooler URI in `.env`
Azure Container Apps outbound networking is **IPv4-only**, whereas Supabase's direct host (`db.<project>.supabase.co:5432`) is IPv6-only on the free plan.

1. Open **Supabase Dashboard → Connect → Method → Transaction pooler (port `6543`)** (or **Session pooler**, port `5432`).
2. Copy the `*.pooler.supabase.com` URI and paste it into `VAS_DATABASE_URL=` in your local gitignored `.env` file:
   ```text
   VAS_DATABASE_URL=postgresql://postgres.<PROJECT_REF>:<DB_PASSWORD>@aws-0-<REGION>.pooler.supabase.com:6543/postgres
   ```
   *(VAS automatically converts `postgresql://` → `postgresql+asyncpg://`, enables `ssl=require`, and sets `statement_cache_size=0` for PgBouncer.)*

---

## Step 2 — Push to GitHub to Publish the Backend Container Image
Pushing to `main` triggers [.github/workflows/publish-api-image.yml](../.github/workflows/publish-api-image.yml), which builds [infra/Dockerfile.api](../infra/Dockerfile.api) and publishes:
```text
ghcr.io/lucky-1608/vas-api:latest
```
1. Commit and push your repository changes to `https://github.com/Lucky-1608/VAS.AI`.
2. Wait for the **Publish VAS API Image to GHCR** workflow under the GitHub **Actions** tab to complete (green checkmark).
3. On GitHub → **Packages → `vas-api` → Package settings → Change visibility → Public** so Azure Container Apps can pull the image with zero paid registry overhead. *(The image contains zero secrets because `.dockerignore` excludes `.env` and `data/`.)*

---

## Step 3 — Deploy Backend to Azure Container Apps
Run the automated PowerShell deploy script (reads secrets strictly from your local `.env`, stores them in Azure Container Apps Secrets via `secretref:`, and keeps 1 Always-Warm replica for instant hackathon demos):

```powershell
az login
.\infra\azure\deploy-container-app.ps1 -VercelOrigin "https://<your-vercel-app>.vercel.app"
```
*(Optional: pass `-MinReplicas 0` if you prefer scale-to-zero / \$0.00 credit usage instead of Always Warm ~\$1–\$3.50/week of student credit.)*

The Container App starts `infra/azure/start-demo.sh`. It applies the Alembic migrations, then starts FastAPI and the durable worker in the same revision. Keep at least one replica running while judges test background work. The separately deployed API and worker in the Render blueprint keep their own entry points.

Verify both endpoints printed by the script:
- `https://<your-azure-fqdn>/health` → `{"status":"ok"}`
- `https://<your-azure-fqdn>/ready` → `{"status":"ready"}`

---

## Step 4 — Deploy Frontend to Vercel
1. Add the Azure backend URL as the **first** rewrite in `apps/web/vercel.json` so `/api/*` is proxied same-origin (ensuring `HttpOnly; SameSite=Lax` JWT cookies work in every browser without CORS issues):
   ```json
   "rewrites": [
     { "source": "/api/:path*", "destination": "https://<your-azure-fqdn>/api/:path*" },
     { "source": "/(.*)", "destination": "/index.html" }
   ]
   ```
2. Push that 1-line `vercel.json` change, then in **Vercel → Add New Project**:
   - Import `Lucky-1608/VAS.AI`
   - Set **Root Directory** to `apps/web`
   - Framework Preset: **Vite**
   - Click **Deploy** (zero secrets needed in Vercel!).
3. If your final Vercel URL differs from the `-VercelOrigin` passed in Step 3, re-run `.\infra\azure\deploy-container-app.ps1 -VercelOrigin "https://<actual-vercel-domain>"` to sync `VAS_CORS_ORIGINS`.

---

## Cleanup After Judging Week
Delete the entire Azure Resource Group so student credit stops accruing immediately:
```powershell
az group delete --name rg-vas-hackathon --yes --no-wait
```
