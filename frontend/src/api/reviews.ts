import type { ErrorResponse, ReviewRequest, ReviewResponse } from '../types/api.ts';

export class ReviewApiError extends Error {
  readonly status: number;
  readonly errorCode: string;
  readonly correlationId: string | null;
  readonly retryable: boolean;

  constructor(params: {
    message: string;
    status: number;
    errorCode: string;
    correlationId?: string | null;
    retryable?: boolean;
  }) {
    super(params.message);
    this.name = 'ReviewApiError';
    this.status = params.status;
    this.errorCode = params.errorCode;
    this.correlationId = params.correlationId ?? null;
    this.retryable = params.retryable ?? false;
  }
}

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL;
  if (typeof configured === 'string' && configured.trim().length > 0) {
    return configured.trim().replace(/\/$/, '');
  }
  return 'https://briefready-7sy6.onrender.com';
}

export async function submitReview(
  payload: ReviewRequest,
  options?: { signal?: AbortSignal; baseUrl?: string },
): Promise<ReviewResponse> {
  const baseUrl = (options?.baseUrl ?? getApiBaseUrl()).replace(/\/$/, '');
  let response: Response;

  try {
    response = await fetch(`${baseUrl}/api/v1/reviews`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: options?.signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err;
    }
    throw new ReviewApiError({
      message: 'Could not reach the BriefReady API. Check that the backend server is running.',
      status: 0,
      errorCode: 'network_error',
      retryable: true,
    });
  }

  if (!response.ok) {
    let parsed: Partial<ErrorResponse> | null;
    try {
      parsed = (await response.json()) as Partial<ErrorResponse>;
    } catch {
      parsed = null;
    }
    throw new ReviewApiError({
      message:
        parsed?.message ?? `Review request failed with HTTP status ${String(response.status)}.`,
      status: response.status,
      errorCode: parsed?.error_code ?? 'http_error',
      correlationId: parsed?.correlation_id ?? response.headers.get('x-correlation-id'),
      retryable: Boolean(parsed?.retryable),
    });
  }

  const data = (await response.json()) as ReviewResponse;
  if (
    !data ||
    typeof data.run_id !== 'string' ||
    typeof data.source_revision_id !== 'string' ||
    !data.brief
  ) {
    throw new ReviewApiError({
      message: 'The server returned an unexpected response shape.',
      status: response.status,
      errorCode: 'invalid_response',
      retryable: false,
    });
  }
  return data;
}
