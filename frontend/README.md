# PayCore Dashboard

A Next.js App Router dashboard for the PayCore FastAPI API.

## Run locally

1. Start the API from the repository root:

   ```cmd
   venv\Scripts\activate.bat
   python -m uvicorn paycore.main:app --reload
   ```

2. In a second terminal:

   ```cmd
   cd frontend
   copy .env.local.example .env.local
   npm install
   npm run dev
   ```

3. Open http://localhost:3000 and register or sign in.

`PAYCORE_API_URL` is read by the Next.js server and used by a rewrite proxy for `/backend/*`. The browser does not need direct cross-origin access to FastAPI.

## Included screens

- Overview and payment activity
- Payment search, creation and refund action
- Customer directory and creation
- Double-entry ledger statement and debit/credit check
- Payout history
- Webhook endpoint registration and one-time secret display
- API key creation and revocation
- Dispute listing

All data is read from the authenticated PayCore API. The payment create flow uses the backend's simulated `pm_sim_*` payment method only. Do not use real payment credentials.

## Notes

- The access token is held in `sessionStorage` for this local portfolio demo. Replace this with a reviewed HttpOnly-cookie session/BFF design before production deployment.
- The chart uses an explicitly labeled illustrative series when there are fewer than two payment records.
- Install dependencies with Node.js 20.9+ and npm. Build with `npm run build` after installation.
