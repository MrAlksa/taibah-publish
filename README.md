# Taibah Publish (نشر طيبة)

A Taibah University research-to-publisher matcher, live global journal discovery engine, and fast-track revision advisor.

## Features
- **Manuscript Upload & Auto-Analysis (`POST /api/manuscripts/analyze`)**: Accepts `.pdf`, `.docx`, `.txt`, and `.md` drafts; extracts title, language (Arabic / English / Bilingual), word count, discipline, methodology, reference estimate, and structural checks (Abstract, Keywords, Methods, Results, Taibah Affiliation, IRB, Data Availability, ORCID).
- **Global Publisher Matcher (`POST /api/submissions`)**: Ranks **34 global and regional peer-reviewed publishers & journals accepted by Taibah University** (`Nature`, `Lancet`, `IEEE`, `Elsevier`, `Springer Nature`, `Taylor & Francis`, `Wiley`, `PLOS`, `Frontiers`, `MDPI`, `ACM`, `RSC`, `ACS`, `Cureus`, Saudi & Taibah journals) using a transparent 7-factor weighted fit score separated from hard eligibility gates (language, IRB/ethics, indexing, APC cap, methodology).
- **Live DOAJ & Crossref Discovery (`POST /api/discover` & inside `POST /api/submissions`)**: Discovers additional live global Open Access journals from DOAJ plus Taibah University faculty co-author connections and cited papers from Crossref, alongside Taibah DSR / SDL / APC support contacts.
- **Fast-Track Revision Agent**: Produces prioritized `Blocker`, `High Impact`, and `Quick Win` recommendations plus per-publisher edits and a tailored Cover Letter draft to help researchers avoid desk rejection and publish faster.
- **RTL-First Bilingual UI**: Opens in Arabic (`dir="rtl"`) with an instant English toggle, served from `public/`.

## Local Development (Python / FastAPI)
```bash
uvicorn api:app --host 127.0.0.1 --port 8005
python3 smoke_test.py
```

## Cloudflare Workers + D1 Deployment
- Worker entrypoint: `src/worker.ts`
- Static assets: `public/`
- D1 schema: `schema.sql`
- Config: `wrangler.jsonc` (custom domain `taibah.almohanad.org`)

```bash
npm install
npm run typecheck
npx wrangler d1 execute taibah-publish --remote --file=schema.sql
npx wrangler deploy
```
