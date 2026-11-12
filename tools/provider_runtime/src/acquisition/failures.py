"""Fail-closed, redacted failure scopes. Never trusts provider error prose."""

# Only a narrow set of failures can be confined to an exact requested listing.
LISTING_CODES = frozenset({
    'PRODUCT_CONTEXT_MISSING', 'RETURNED_PRODUCT_ID_MISMATCH',
    'PRODUCT_ID_MISMATCH', 'PRODUCT_URL_MISMATCH',
    'CAMPAIGN_NEXT_PAGE_CONFLICT', 'CAMPAIGN_NEXT_PAGE_INVALID',
    'CAMPAIGN_REPEATED_OR_OVERLAPPING_PAGE_IDS',
    'CAMPAIGN_EXHAUSTED_PAGE_TOTAL_MISMATCH', 'REPEATED_PAGE_REVIEW_IDS',
    'RAW_PRODUCT_ATTRIBUTION_MISMATCH', 'LISTING_REVIEW_IDS_MISSING', 'EMPTY_LISTING_RESULT', 'INCOMPLETE_LISTING_RESULT', 'LISTING_PROVENANCE_MISSING',
})
ROUTE_CODES = frozenset({
    'CAMPAIGN_CAPTURE_OUTCOME_UNKNOWN', 'CAMPAIGN_EVIDENCE_HASH_MISMATCH',
    'CAMPAIGN_RECEIPT_BINDING_INVALID', 'CAMPAIGN_PROVIDER_JOB_NOT_COMPLETE',
    'CAMPAIGN_PROVIDER_VALIDATION_FAILED', 'CAMPAIGN_RESPONSE_SCHEMA_MISSING',
    'CAMPAIGN_EMPTY_OR_DUPLICATE_REVIEW_IDS', 'CAMPAIGN_PAGINATION_UNVERIFIED',
    'CAMPAIGN_TOTAL_PAGES_UNVERIFIED', 'CAMPAIGN_FINANCIAL_RESERVATION_INVALID',
    'MALFORMED_RESPONSE_OBJECT', 'REVIEWS_ARRAY_MISSING',
    'HTTP_REQUEST_FAILED', 'REDIRECT_PROHIBITED', 'PROVIDER_ERROR_OR_QUOTA_FAILURE',
    'SOURCE_CONTRACT_UNVERIFIED', 'TRANSPORT_OUTCOME_UNKNOWN', 'RESPONSE_PAGE_MISMATCH_OR_MISSING',
})
ACCOUNT_CODES = frozenset({'ACCOUNT_AUTHENTICATION_FAILED', 'ACCOUNT_RATE_OR_QUOTA_LIMIT',
                           'CAMPAIGN_PROVIDER_CREDIT_OVERRUN'})
ROW_CODES = frozenset({
    'RAW_PRODUCT_ATTRIBUTION_MISMATCH',
    'REVIEW_ID_MISSING_OR_INVALID', 'REVIEW_UUID_INVALID', 'LEGACY_ID_INVALID',
    'SOURCE_DATE_MISSING_INVALID_OR_FUTURE', 'SOURCE_DATE_INVALID',
    'TITLE_NOT_STRING', 'TITLE_INVALID', 'BODY_NOT_STRING_OR_NULL', 'TEXT_INVALID',
    'RATING_INVALID', 'RATING_SCALE_NOT_FIVE', 'EXTERNAL_SOURCE_NAME_MISSING',
    'SOURCE_PROVENANCE_UNDECLARED', 'SYNDICATION_FLAG_INVALID', 'SOURCE_INVALID',
    'RAW_OBJECT_MISSING', 'NORMALIZED_RAW_FIELDS_DISAGREE', 'ROW_NOT_OBJECT',
})


def classify_failure(report=None, additional=()):
    """Return constant codes only; unknown/malformed diagnostics keep a route hold.

    Generic raw-field disagreements are NOT listing-only. Only recomputed probe
    metadata proving that product_id is the sole mismatch gets that narrower scope.
    """
    report = report if isinstance(report, dict) else {}
    codes = set()
    status = report.get('http_status')
    if status in (401, 403):
        return {'scope': 'account', 'codes': ['ACCOUNT_AUTHENTICATION_FAILED']}
    if status == 429:
        return {'scope': 'account', 'codes': ['ACCOUNT_RATE_OR_QUOTA_LIMIT']}
    allowed = LISTING_CODES | ROUTE_CODES | ACCOUNT_CODES
    for code in list(report.get('errors') or []) + list(additional):
        if code == 'CAMPAIGN_PROVIDER_VALIDATION_FAILED' and (report.get('errors') or report.get('row_issues')):
            continue
        codes.add(code if isinstance(code, str) and code in allowed else 'SOURCE_CONTRACT_UNVERIFIED')
    for issue in report.get('row_issues') or []:
        if (isinstance(issue, dict) and issue.get('issues') == ['NORMALIZED_RAW_FIELDS_DISAGREE']
                and issue.get('mismatch_fields') == ['product_id']):
            codes.add('RAW_PRODUCT_ATTRIBUTION_MISMATCH')
        else:
            raw_codes=issue.get('issues') if isinstance(issue,dict) else None
            if isinstance(raw_codes,list) and raw_codes:
                codes.update(c if isinstance(c,str) and c in ROW_CODES else 'SOURCE_CONTRACT_UNVERIFIED' for c in raw_codes)
            else:codes.add('SOURCE_CONTRACT_UNVERIFIED')
    if (report.get('provider') == 'BlueCart' and report.get('http_status') == 200
            and report.get('empty_result_verified') is True
            and codes <= {'RESPONSE_PAGE_MISMATCH_OR_MISSING', 'REVIEWS_ARRAY_MISSING',
                          'CAMPAIGN_RESPONSE_SCHEMA_MISSING', 'CAMPAIGN_PROVIDER_VALIDATION_FAILED'}
            and codes):
        codes = {'EMPTY_LISTING_RESULT'}
    if (report.get('provider') == 'BlueCart' and report.get('http_status') == 200
            and report.get('incomplete_listing_verified') is True
            and codes and codes <= {'PRODUCT_CONTEXT_MISSING', 'RESPONSE_PAGE_MISMATCH_OR_MISSING',
                                    'REVIEWS_ARRAY_MISSING','CAMPAIGN_RESPONSE_SCHEMA_MISSING'}):
        codes = {'INCOMPLETE_LISTING_RESULT'}
    if (report.get('provider') == 'RedCircle' and report.get('http_status') == 200
            and report.get('incomplete_listing_verified') is True and codes
            and codes <= {'RESPONSE_PAGE_MISMATCH_OR_MISSING','REVIEWS_ARRAY_MISSING','CAMPAIGN_RESPONSE_SCHEMA_MISSING'}):
        codes = {'INCOMPLETE_LISTING_RESULT'}
    if (report.get('provider') == 'API.SH' and report.get('http_status') == 200
            and report.get('empty_listing_verified') is True
            and codes <= {'CAMPAIGN_EMPTY_OR_DUPLICATE_REVIEW_IDS'}):
        codes = {'EMPTY_LISTING_RESULT'}
    if (report.get('provider')=='API.SH Best Buy' and report.get('http_status')==404
            and report.get('no_reviews_listing_response') is True
            and codes and codes <= {'EMPTY_LISTING_RESULT','CAMPAIGN_RESPONSE_SCHEMA_MISSING','HTTP_REQUEST_FAILED'}):
        codes={'EMPTY_LISTING_RESULT'}
    # A partially populated Walmart page with verified listing/request context
    # is held in full, but does not establish that unrelated listings are bad.
    # Never narrow auth, transport, malformed or unknown failures. Partial row provenance stays held, never accepted.
    context = report.get('product_context', {})
    counts = report.get('counts', {})
    issues = report.get('row_issues')
    if (report.get('provider') == 'BlueCart' and report.get('http_status') == 200
            and isinstance(context, dict) and context.get('request_item_matches') is True
            and context.get('metadata_url_item_matches') is True
            and context.get('explicit_returned_item_id_matches') is not False
            and context.get('product_title_present') is True
            and isinstance(counts, dict) and type(counts.get('valid_schema_rows')) is int
            and counts['valid_schema_rows'] > 0
            and isinstance(issues, list) and issues
            and all(isinstance(i, dict) and type(i.get('row_number')) is int
                    and i['row_number'] > 0 and i.get('issues') in (['REVIEW_ID_MISSING_OR_INVALID'],['SOURCE_PROVENANCE_UNDECLARED'])
                    for i in issues)
            and codes <= LISTING_CODES | {'REVIEW_ID_MISSING_OR_INVALID', 'CAMPAIGN_EMPTY_OR_DUPLICATE_REVIEW_IDS','SOURCE_PROVENANCE_UNDECLARED'}):
        codes = (codes & LISTING_CODES) | ({'LISTING_PROVENANCE_MISSING'} if 'SOURCE_PROVENANCE_UNDECLARED' in codes else {'LISTING_REVIEW_IDS_MISSING'})
    if not codes and report.get('schema_usable_for_evaluation') is True:
        return {'scope': 'none', 'codes': []}
    if not codes:
        codes.add('SOURCE_CONTRACT_UNVERIFIED')
    scope = 'account' if codes & ACCOUNT_CODES else 'listing' if codes <= LISTING_CODES else 'route'
    return {'scope': scope, 'codes': sorted(codes)}


def safe_exception_code(exc):
    """Exception messages can contain credentials; only exact known codes escape."""
    value = str(exc)
    return value if value in LISTING_CODES | ROUTE_CODES | ACCOUNT_CODES else 'SOURCE_CONTRACT_UNVERIFIED'


def evaluation_exception_code(exc):
    """Allowlist diagnostics only; no change to uncertainty or retry policy."""
    allowed = {
        'TRANSPORT_FAILED_SESSION_STOPPED', 'RESPONSE_TIMEOUT', 'RESPONSE_TOO_LARGE',
        'INVALID_OR_OVERSIZED_TRANSPORT_RESPONSE', 'CREDENTIAL_ECHO_RESPONSE_NOT_PERSISTED',
        'AUTHENTICATED_CREDENTIAL_UNAVAILABLE', 'SESSION_STOPPED_AFTER_PROVIDER_FAILURE',
        'INVALID_OR_CHANGED_EVALUATION_SESSION', 'REQUEST_BUDGET_EXHAUSTED',
        'PAGE_ALREADY_REQUESTED', 'EVALUATION_SESSION_NOT_FOUND',
    }
    value = str(exc)
    return value if value in allowed else 'EVALUATION_FAILURE_DETAIL_REDACTED'
