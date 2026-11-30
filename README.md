# Search Visibility Auditor

**Live app:** https://seo-analyze.streamlit.app/  
**Project page:** [https://sujalsingh1704.github.io/SEO/](https://sujalsingh1704.github.io/SEO-site-auditor/)

A single-page Streamlit app that audits a web page for search visibility across five areas: SEO, GEO, AEO, ADO and SCO. Each area is handled by its own agent, and the agents are wired together as a LangGraph graph.

The main idea is governance. Before anything is fetched, the app loads a rulebook (`config/rulebook.yaml`), validates it and hashes it, then checks that the run is allowed. If a blocking rule fails, the run stops and the page says which rule stopped it. After the agents finish, a second set of rules checks the report before it is shown.

## What each agent checks

- **SEO (Search Engine Optimization):** title and meta description length, a single H1, heading order, canonical link, image alt text, `lang`, viewport, noindex, word count
- **GEO (Generative Engine Optimization):** a short answer up front, statistics, outbound sources, author, publish date, question headings, paragraph length, lists and tables
- **AEO (Answer Engine Optimization):** FAQ content, a definition near the top, 40–60 word answers under question headings, step lists or HowTo markup
- **ADO (Agent Discovery Optimization):** robots.txt allows AI crawlers, `llms.txt`, sitemap, content readable without JavaScript, Open Graph tags
- **SCO (Semantic Content Optimization):** JSON-LD, a known schema.org type, Organization or Person with `sameAs`, breadcrumbs, a shared topic term across title, H1 and body, internal links

Each check is a plain Python function with a weight in the rulebook, so the same page always gets the same score. If a Groq API key is set, an LLM adds short recommendations for the checks that failed. Each recommendation has to reference a rule id, otherwise it is dropped. Without a key, everything else still works.

## How a run works

```
preflight  ──►  fetch  ──►  prepare  ──►  seo | geo | aeo | ado | sco  ──►  judge  ──►  postflight
    │             │                         (run in parallel)
    └─────────────┴──► blocked (run stops, page shows the rule that failed)
```

1. **preflight:** rulebook is valid (GOV-01), user confirmed permission (GOV-02), https only (GOV-03), not a private or denied host (GOV-04), rate limit (GOV-08)
2. **fetch:** downloads the page plus robots.txt, llms.txt and the sitemap. It re-checks the host on every redirect, caps the size (GOV-05) and respects robots.txt (GOV-06).
3. **prepare:** parses the HTML and masks emails and phone numbers before any agent sees the text (GOV-07)
4. **agents:** each runs its enabled rules and produces a score out of 100
5. **judge:** the overall score is the average of the agent scores, mapped to Strong, Fair or Weak
6. **postflight:**
   - every finding cites a real rule (GOV-20)
   - no personal data in the report (GOV-21)
   - no "guaranteed ranking" claims (GOV-22)
   - AI text is labelled for review (GOV-23)
   - harmful text is withheld (GOV-24)

The governance rules are marked `locked`. The rulebook is rejected, and every run is blocked, in any of these cases:
- a locked rule is removed, disabled or downgraded from `block` to `warn`
- a rule points at a check that doesn't exist

The agent rules can be switched on and off from the Rulebook section of the page. Doing so changes the rulebook hash shown on the page and removes that check from the next report.

## Project layout

```
app.py               Streamlit page
pipeline.py          LangGraph graph and run_pipeline()
config/rulebook.yaml rules, weights and score bands
core/                rulebook loader, fetcher, PII redaction, page parsing, data models
checks/              one function per check, grouped by agent
governance/          pre-flight and post-flight rules
agents/              agent runner, optional LLM, judge
samples/             a bundled demo site served without network access
tests/               pytest suite
```

## Running locally

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m streamlit run app.py
```

To turn on the AI recommendations, copy `.env.example` to `.env` and set `GROQ_API_KEY`. Run the tests with:

```powershell
.venv\Scripts\python -m pytest
```

## Deploying

The app runs on Streamlit Community Cloud:

1. Create a new app from this repository, with branch `main` and main file `app.py`.
2. Optional: under **Advanced settings → Secrets**, add `GROQ_API_KEY = "..."`.

## Things to try

- **Sample page without ticking the permission box:** blocked by GOV-02, and nothing is fetched.
- **`http://example.com`:** blocked by GOV-03.
- **`https://localhost` or `https://192.168.1.1`:** blocked by GOV-04.
- **Sample page with permission:** full report. The governance log shows one email address masked.
- **Turn off GEO-01 in the Rulebook section:** the hash changes, and GEO-01 is gone from the next report.

## Limitations

- **One page at a time:** the checks are heuristics on a single page. The app doesn't crawl the whole site or measure real AI citations.
- **No JavaScript rendering:** pages built entirely with client-side JavaScript will look mostly empty.
- **Per-session rate limit:** it resets when the browser session does.
- **DNS lookups happen twice:** the address is resolved once for the safety check and again when connecting, so a host that changes its DNS answer in between isn't caught. HTTPS certificate checks limit what an attacker could get from that.
