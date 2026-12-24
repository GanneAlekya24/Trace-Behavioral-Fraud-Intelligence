# Put TRACE online (free)

- **Render** runs the API and the PostgreSQL database (`render.yaml`).
- **Vercel** runs the website (`frontend/`).

Do the steps in this order. The code must be on GitHub first, and TRACE must be running on your computer for step 2.

## 1. Render: API and database
1. Sign in at https://dashboard.render.com with GitHub.
2. **New > Blueprint**, then choose the `Trace-Behavioral-Fraud-Intelligence` repository.
3. It asks for `GROQ_API_KEY`: paste the one from your `.env` file. Click **Apply** and wait until `trace-api` says **Live**.
4. Open `trace-api` and copy its address (like `https://trace-api-xxxx.onrender.com`).
   Adding `/health` to it in the browser should show `{"status":"ok"}`.

## 2. Copy your data to Render
1. In Render, open `trace-db` > **Connect** > **External** and copy the **External Database URL**. It contains a password: do not share it.
2. In a terminal in the project folder, run this and paste the URL when asked:
   ```
   powershell -ExecutionPolicy Bypass -File scripts/upload-database.ps1
   ```
It finishes with the number of payments and `Done.` Running it again replaces everything in the hosted database.
Sign-in names and passwords are copied too, so they are the same as on your computer.

## 3. Vercel: website
1. Sign in at https://vercel.com with GitHub. **Add New > Project**, then import the same repository.
2. Set **Root Directory** to `frontend`.
3. Under **Environment Variables** add `API_URL` = the Render address from step 1, without a `/` at the end.
4. Click **Deploy**, open the address Vercel gives you and sign in.

## Good to know
- **First visit is slow.** Render's free API sleeps after 15 minutes without visitors and takes a minute or more to wake.
  Open the website a few minutes before a demo.
- **The free database expires 30 days after it is created**, and is deleted 14 days later. To continue, make a new one and repeat step 2.
- **What works online:** sign-in, cases, decisions, AI reports, customers, network, patterns, rules gap, settings, activity log.
- **What needs your computer:** demo attacks, scoring new payments and retraining. They use the stream, scorer and trainer,
  which do not fit in the free plan. "Retrain now" says so online.
- Anyone with the website address can reach the sign-in page, so use a strong password.
- After a push to `main`, Render and Vercel update themselves.
