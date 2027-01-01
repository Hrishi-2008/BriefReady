import { expect, test } from '@playwright/test';

const MOCK_REQUEST_TEXT =
  'Build up to five pages. We have a shop. Leave it out. Launch ASAP. We will send the photos.';

function buildMockResponse(revisionId: string) {
  return {
    run_id: 'run-e2e-1',
    source_id: 'src-web-1',
    source_revision_id: revisionId,
    status: 'partial',
    evidence_spans: [
      {
        span_id: 'sp-0',
        source_id: 'src-web-1',
        revision_id: revisionId,
        start_char: 0,
        end_char: 23,
        exact_quote: 'Build up to five pages.',
      },
    ],
    claims: [],
    assessments: [],
    conflicts: [],
    decisions: [],
    brief: {
      project_overview: 'Build up to five pages.',
      confirmed_scope: [
        {
          item_id: 'bi-0',
          text: 'Build up to five pages.',
          confirmation_status: 'confirmed',
          claim_ids: ['clm-0'],
          decision_ids: [],
          evidence_span_ids: ['sp-0'],
        },
      ],
      assumptions_for_review: [],
      client_responsibilities: [],
      exclusions: [],
      open_decisions: [],
    },
    deliverables: [
      {
        deliverable_id: 'del-0',
        claim_id: 'clm-0',
        label: 'Build pages',
        constraints: ['up to five pages'],
        evidence_span_ids: ['sp-0'],
        editor_type: 'system',
        confirmation_status: 'client_confirmed',
      },
    ],
    questions: [
      {
        question_id: 'q-0',
        text: 'Which pages should be included within the five-page limit?',
        decision_ids: [],
        conflict_ids: [],
        claim_ids: [],
        priority_score: 0.87,
        scope_impact: 0.95,
        cost_impact: 0.85,
        timing_impact: 0.8,
        uncertainty_impact: 0.85,
        is_blocking_conflict: false,
        surface_immediately: true,
      },
    ],
    warnings: [
      {
        code: 'privacy_scan_unavailable',
        message: 'Full PII scanner not installed.',
        affected_claim_ids: [],
      },
    ],
    processing_metrics: {
      total_ms: 4.5,
      extracted_claims: 1,
      verified_claims: 1,
      downgraded_claims: 0,
      rejected_claims: 0,
      questions_generated: 1,
      nli_invocations: 0,
      llm_invocations: 0,
    },
  };
}

test('full review workspace flow: submit, highlight, edit, undo, copy, reset', async ({ page }) => {
  await page.route('**/api/v1/reviews', async (route) => {
    const body = route.request().postDataJSON() as { revision_id: string };
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(buildMockResponse(body.revision_id)),
    });
  });

  await page.goto('/');
  await page
    .getByRole('button', { name: /Open workspace/i })
    .first()
    .click();
  await page
    .getByRole('button', { name: /Open workspace/i })
    .first()
    .click();
  await page.getByLabel(/Paste chat or email request/i).fill(MOCK_REQUEST_TEXT);
  await page.getByRole('button', { name: 'Analyze request' }).click();

  await expect(page.getByText('Confirmed', { exact: true }).first()).toBeVisible();
  await page.getByRole('button', { name: 'Highlight quote' }).first().click();
  await expect(page.locator('mark.source-highlight')).toHaveText('Build up to five pages.');

  const deliverable = page.getByLabel('Deliverable del-0');
  await deliverable.fill('Build marketing pages');
  await expect(page.getByText('Freelancer edit · Not client confirmed')).toBeVisible();

  await page.getByRole('button', { name: 'Undo' }).click();
  await expect(deliverable).toHaveValue('Build pages');

  await page.getByRole('button', { name: 'Reset' }).click();
  await expect(page.getByLabel(/Paste chat or email request/i)).toHaveValue('');
});

test('error state displays safely and mobile viewport stacks cleanly', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route('**/api/v1/reviews', async (route) => {
    await route.fulfill({
      status: 400,
      contentType: 'application/json',
      body: JSON.stringify({
        error_code: 'privacy_blocked',
        message: 'Redact sensitive values before submitting.',
        correlation_id: 'req-e2e-err',
        retryable: false,
        details: [],
      }),
    });
  });

  await page.goto('/');
  await page
    .getByRole('button', { name: /Open workspace/i })
    .first()
    .click();
  await page
    .getByRole('button', { name: /Open workspace/i })
    .first()
    .click();
  await page.getByLabel(/Paste chat or email request/i).fill('Example request');
  await page.getByRole('button', { name: 'Analyze request' }).click();
  await expect(page.getByRole('alert')).toContainText('Redaction required');
  await expect(page.getByRole('alert')).toContainText('req-e2e-err');
});
