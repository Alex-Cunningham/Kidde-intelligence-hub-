/* SELECT-only. Run against approved target; no firewall or permission changes. */
SELECT DB_NAME() AS target_database, @@VERSION AS engine_version;
SELECT name,type_desc FROM sys.objects WHERE schema_id=SCHEMA_ID('dbo') AND name IN ('reviews','product_skus','product_families','product_models','vw_v2_review_performance','native_v2_candidate_batches','native_v2_review_candidates');
SELECT COUNT_BIG(*) AS baseline_reviews,COUNT(DISTINCT review_id) AS distinct_review_ids FROM dbo.reviews;
SELECT source_id,external_review_id,COUNT_BIG(*) AS identity_count FROM dbo.reviews WHERE external_review_id IS NOT NULL GROUP BY source_id,external_review_id HAVING COUNT_BIG(*)>1;
/* 011/012 application is separately approved. Preserve existing view definitions before CREATE OR ALTER. */
SELECT o.name,m.definition FROM sys.objects o JOIN sys.sql_modules m ON m.object_id=o.object_id WHERE o.name LIKE 'vw_v2_%';
/* Read-only column contract inventory; mismatch blocks migration/candidate apply. */
SELECT OBJECT_NAME(c.object_id) AS object_name,c.name AS column_name,TYPE_NAME(c.system_type_id) AS system_type,c.max_length,c.is_nullable
FROM sys.columns c WHERE c.object_id IN (OBJECT_ID(N'dbo.reviews'),OBJECT_ID(N'dbo.product_models'),OBJECT_ID(N'dbo.vw_v2_review_performance'))
ORDER BY object_name,c.column_id;
