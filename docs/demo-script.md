# BriefReady Repeatable Manual Demo Script

## Scenario (Playbook Appendix B)

```text
Build up to five pages. We have a shop. Leave it out. Launch ASAP. We will send the photos.
```

## Steps

1. Start the backend (`backend/`):
   ```powershell
   uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
2. Start the frontend (`frontend/`):
   ```powershell
   npm run dev
   ```
3. Open `http://127.0.0.1:5173`.
4. Click **Load sample** (fills the exact Appendix B request above).
5. Click **Analyze request**.

## Expected Behaviour Checklist

- [ ] **Processing notice** truthfully reports `privacy_scan_unavailable` (since Presidio is not installed).
- [ ] **Confirmed scope** shows `"Build up to five pages."` with badge **Confirmed** and verbatim quote.
- [ ] **Builder deliverables checklist** shows **only** `"Build five pages"` with constraint **`up to five pages`** (not "exactly five").
- [ ] **Client responsibilities** lists `"We have a shop."` and `"We will send the photos."` — **photos never appear as a builder deliverable**.
- [ ] **Exclusions** lists `"Leave it out."` (shop exclusion preserved, zero payment/e-commerce tasks invented).
- [ ] **Open decisions** keeps **`[Unclear] Launch ASAP.`** distinct from **`[Missing]`** checklist gaps (no invented launch date).
- [ ] **Questions for client** surfaces up to **3** prioritized questions immediately, deduplicates the launch-date question, and asks **zero** payment-gateway questions.
- [ ] Click **Highlight quote** on any confirmed item → highlights the exact matching phrase inside the immutable **Approved-text preview**.
- [ ] Edit the deliverable label → badge immediately changes to **`Freelancer edit · Not client confirmed`**, while the original client quote stays untouched.
- [ ] Click **Undo** → reverts the edit and restores the original state.
- [ ] Click **Copy full draft** → copies formatted plain text (or opens selectable fallback textarea if Clipboard API is restricted).
- [ ] Edit the source textarea → bumps `Revision rev-N`, clears stale brief output, and ignores any late in-flight responses.
- [ ] Click **Reset** → clears all working state cleanly.
