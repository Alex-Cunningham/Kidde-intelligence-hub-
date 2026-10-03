/* SELECT-only: bind exact approved batch hash in @batch. */
DECLARE @batch CHAR(64)='e2683891f7f72dbd858a2b79ece226174bd0fde789ec20e715a832bfaccf6d41';
IF @batch IS NULL THROW 50116,'Set the exact approved batch hash before postflight.',1;
SELECT batch_sha256,expected_count,status FROM dbo.native_v2_candidate_batches WHERE batch_sha256=@batch;
SELECT COUNT_BIG(*) AS candidates,COUNT(DISTINCT review_key) AS identities,SUM(CONVERT(BIGINT,rating)) AS rating_sum,COUNT(review_submission_date) AS inferred_submission_dates,COUNT(model_id) AS approved_models FROM dbo.native_v2_review_candidates WHERE batch_sha256=@batch;
SELECT rating,COUNT_BIG(*) AS reviews FROM dbo.native_v2_review_candidates WHERE batch_sha256=@batch GROUP BY rating;
SELECT COUNT_BIG(*) AS canonical_reviews_after FROM dbo.reviews;
/* Compare to preflight: canonical reviews must be unchanged by candidate staging. */
IF (SELECT COUNT_BIG(*) FROM dbo.native_v2_review_candidates WHERE batch_sha256=@batch)<>4450 THROW 50119,'Expected 4450 candidates.',1;
IF (SELECT COUNT(DISTINCT review_key) FROM dbo.native_v2_review_candidates WHERE batch_sha256=@batch)<>4450 THROW 50120,'Candidate identity count mismatch.',1;
IF (SELECT SUM(CONVERT(BIGINT,rating)) FROM dbo.native_v2_review_candidates WHERE batch_sha256=@batch)<>12100 THROW 50121,'Rating sum mismatch.',1;
IF EXISTS(SELECT 1 FROM dbo.native_v2_review_candidates WHERE batch_sha256=@batch AND (review_submission_date IS NOT NULL OR model_id IS NOT NULL)) THROW 50122,'Unapproved canonical values.',1;

IF (SELECT COUNT_BIG(*) FROM dbo.reviews)<>765 THROW 50208,'Candidate step changed canonical baseline.',1;
IF (SELECT COUNT_BIG(*) FROM dbo.native_v2_candidate_batches WHERE batch_sha256=@batch AND status='quarantined' AND expected_count=4450)<>1 THROW 50209,'Batch status/count mismatch.',1;
SELECT source_name,destination_instance,COUNT_BIG(*) AS observed_candidates,COUNT(DISTINCT source_product_id) AS observed_products FROM dbo.native_v2_review_candidates WHERE batch_sha256=@batch GROUP BY source_name,destination_instance;
