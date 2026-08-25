/*
    Kidde Product & Competitive Intelligence Hub
    Migration: 005_backend_v1_evidence_and_operations.sql
    Target: Microsoft Azure SQL Database / SQL Server (T-SQL)

    Backend V1 evidence-contract notes
    ----------------------------------
    - dbo.reviews remains the raw source-review authority. Additive columns label
      whether its rating was source-observed, calculated, or missing.
    - Review-to-SKU conclusions are separate governed relationships so uncertain,
      pooled, candidate, and rejected mappings never destroy raw review evidence.
    - Calculated metrics are separate from both source observations and AI signals.
    - Generic signal evidence links supplement the review-only relationship created
      by migration 002 without changing or removing that historical structure.
    - Collection attempts retain sanitized operational outcomes, never credentials
      or raw authentication material.
    - All timestamps are UTC DATETIME2 values.
*/

SET NOCOUNT ON;
SET XACT_ABORT ON;
SET ANSI_NULLS ON;
SET ANSI_PADDING ON;
SET ANSI_WARNINGS ON;
SET ARITHABORT ON;
SET CONCAT_NULL_YIELDS_NULL ON;
SET QUOTED_IDENTIFIER ON;
SET NUMERIC_ROUNDABORT OFF;

/* Fail clearly unless immutable migrations 001-004 have been applied. */
IF OBJECT_ID(N'dbo.reviews', N'U') IS NULL
   OR OBJECT_ID(N'dbo.brands', N'U') IS NULL
   OR OBJECT_ID(N'dbo.product_categories', N'U') IS NULL
   OR OBJECT_ID(N'dbo.products', N'U') IS NULL
   OR OBJECT_ID(N'dbo.product_skus', N'U') IS NULL
   OR OBJECT_ID(N'dbo.product_listings', N'U') IS NULL
   OR OBJECT_ID(N'dbo.collection_runs', N'U') IS NULL
   OR OBJECT_ID(N'dbo.data_sources', N'U') IS NULL
   OR OBJECT_ID(N'dbo.review_taxonomy_terms', N'U') IS NULL
   OR OBJECT_ID(N'dbo.intelligence_signals', N'U') IS NULL
   OR OBJECT_ID(N'dbo.price_observations', N'U') IS NULL
   OR OBJECT_ID(N'dbo.rating_review_observations', N'U') IS NULL
   OR OBJECT_ID(N'dbo.product_specifications', N'U') IS NULL
BEGIN
    THROW 50005, 'Migration 005 requires the objects created by migrations 001-004.', 1;
END;

BEGIN TRY
    BEGIN TRANSACTION;

    /* Sources present in the approved preliminary review evidence but not in 004. */
    DECLARE @review_source_seed TABLE
    (
        source_name NVARCHAR(300) NOT NULL PRIMARY KEY,
        source_type VARCHAR(30) NOT NULL,
        base_url    NVARCHAR(2048) NOT NULL
    );

    INSERT INTO @review_source_seed (source_name, source_type, base_url)
    VALUES
        (N'eBay US',          'retailer', N'https://www.ebay.com'),
        (N'eBay Canada',      'retailer', N'https://www.ebay.ca'),
        (N'Walmart Business', 'retailer', N'https://business.walmart.com');

    INSERT INTO dbo.data_sources
        (source_name, source_type, base_url, is_approved, is_active)
    SELECT source_name, source_type, base_url, 1, 1
    FROM @review_source_seed AS seed
    WHERE NOT EXISTS
    (
        SELECT 1 FROM dbo.data_sources AS existing
        WHERE existing.source_name = seed.source_name
    );

    IF EXISTS
    (
        SELECT 1
        FROM @review_source_seed AS seed
        LEFT JOIN dbo.data_sources AS existing
            ON existing.source_name = seed.source_name
        WHERE existing.source_id IS NULL
           OR existing.source_type <> seed.source_type
           OR existing.is_approved <> 1
           OR existing.is_active <> 1
    )
        THROW 50051, 'A reviewed-evidence source conflicts with its governed seed.', 1;

    /*
       Existing ratings are conservatively backfilled as source-observed when a
       value exists and missing otherwise. No rating value or raw review changes.
    */
    IF COL_LENGTH(N'dbo.reviews', N'rating_evidence_type') IS NULL
    BEGIN
        ALTER TABLE dbo.reviews ADD rating_evidence_type VARCHAR(30) NULL;
        /*
           SQL Server compiles static column references against the metadata at
           the start of a batch. Compile these statements only after ADD runs.
        */
        EXEC sys.sp_executesql N'
            UPDATE dbo.reviews
            SET rating_evidence_type =
                CASE WHEN star_rating IS NULL
                     THEN ''missing'' ELSE ''source_observed'' END;';
        EXEC sys.sp_executesql N'
            ALTER TABLE dbo.reviews
            ALTER COLUMN rating_evidence_type VARCHAR(30) NOT NULL;';
    END;

    IF COL_LENGTH(N'dbo.reviews', N'rating_evidence_notes') IS NULL
        ALTER TABLE dbo.reviews ADD rating_evidence_notes NVARCHAR(1000) NULL;

    /* Stable generator key makes accepted deterministic signals rerun-idempotent. */
    IF COL_LENGTH(N'dbo.intelligence_signals', N'signal_key') IS NULL
        ALTER TABLE dbo.intelligence_signals ADD signal_key NVARCHAR(500) NULL;

    IF NOT EXISTS
    (
        SELECT 1 FROM sys.default_constraints
        WHERE parent_object_id = OBJECT_ID(N'dbo.reviews')
          AND name = N'DF_reviews_rating_evidence_type'
    )
        EXEC sys.sp_executesql N'
            ALTER TABLE dbo.reviews
            ADD CONSTRAINT DF_reviews_rating_evidence_type
                DEFAULT (''missing'') FOR rating_evidence_type;';

    IF NOT EXISTS
    (
        SELECT 1 FROM sys.check_constraints
        WHERE parent_object_id = OBJECT_ID(N'dbo.reviews')
          AND name = N'CK_reviews_rating_evidence_type'
    )
        EXEC sys.sp_executesql N'
            ALTER TABLE dbo.reviews
            ADD CONSTRAINT CK_reviews_rating_evidence_type
                CHECK
                (
                    (rating_evidence_type = ''missing'' AND star_rating IS NULL)
                    OR
                    (rating_evidence_type IN (''source_observed'', ''calculated'')
                     AND star_rating IS NOT NULL)
                );';

    /* Preserve every candidate or rejected relationship independently of reviews. */
    IF OBJECT_ID(N'dbo.review_sku_mappings', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.review_sku_mappings
        (
            review_sku_mapping_id BIGINT IDENTITY(1,1) NOT NULL,
            review_id             BIGINT NOT NULL,
            product_sku_id        BIGINT NULL,
            mapping_status        VARCHAR(40) NOT NULL,
            confidence_score      DECIMAL(5,4) NULL,
            mapping_rationale     NVARCHAR(2000) NULL,
            mapped_by             NVARCHAR(200) NULL,
            mapped_at             DATETIME2(3) NOT NULL
                CONSTRAINT DF_review_sku_mappings_mapped_at DEFAULT (SYSUTCDATETIME()),
            reviewed_by           NVARCHAR(200) NULL,
            reviewed_at           DATETIME2(3) NULL,
            created_at            DATETIME2(3) NOT NULL
                CONSTRAINT DF_review_sku_mappings_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at            DATETIME2(3) NOT NULL
                CONSTRAINT DF_review_sku_mappings_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_review_sku_mappings PRIMARY KEY CLUSTERED (review_sku_mapping_id),
            CONSTRAINT FK_review_sku_mappings_reviews FOREIGN KEY (review_id)
                REFERENCES dbo.reviews (review_id),
            CONSTRAINT FK_review_sku_mappings_product_skus FOREIGN KEY (product_sku_id)
                REFERENCES dbo.product_skus (product_sku_id),
            CONSTRAINT CK_review_sku_mappings_status
                CHECK (mapping_status IN
                    ('exact', 'candidate', 'pooled_variant_ambiguous',
                     'rejected_cross_variant')),
            CONSTRAINT CK_review_sku_mappings_target
                CHECK
                (
                    mapping_status = 'pooled_variant_ambiguous'
                    OR product_sku_id IS NOT NULL
                ),
            CONSTRAINT CK_review_sku_mappings_confidence
                CHECK (confidence_score IS NULL OR confidence_score BETWEEN 0.0 AND 1.0),
            CONSTRAINT CK_review_sku_mappings_reviewed_at
                CHECK (reviewed_at IS NULL OR reviewed_at >= mapped_at),
            CONSTRAINT CK_review_sku_mappings_reviewer
                CHECK (reviewed_at IS NULL OR reviewed_by IS NOT NULL)
        );
    END;

    /* Governed, reproducible metrics; never source observations or AI signals. */
    IF OBJECT_ID(N'dbo.calculated_metrics', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.calculated_metrics
        (
            calculated_metric_id BIGINT IDENTITY(1,1) NOT NULL,
            calculation_key      NVARCHAR(500) NOT NULL,
            metric_code          VARCHAR(150) NOT NULL,
            metric_name          NVARCHAR(300) NOT NULL,
            scope_type           VARCHAR(40) NOT NULL,
            brand_id             INT NULL,
            category_id          INT NULL,
            product_id           BIGINT NULL,
            product_sku_id       BIGINT NULL,
            listing_id           BIGINT NULL,
            source_id            INT NULL,
            taxonomy_term_id     INT NULL,
            scope_reference      NVARCHAR(500) NULL,
            numeric_value        DECIMAL(38,10) NULL,
            text_value           NVARCHAR(2000) NULL,
            metric_unit          NVARCHAR(100) NULL,
            numerator            DECIMAL(38,10) NULL,
            denominator          DECIMAL(38,10) NULL,
            sample_size          BIGINT NULL,
            calculation_method   NVARCHAR(200) NOT NULL,
            calculation_version  NVARCHAR(100) NOT NULL,
            measurement_period_start DATE NULL,
            measurement_period_end   DATE NULL,
            calculated_at        DATETIME2(3) NOT NULL
                CONSTRAINT DF_calculated_metrics_calculated_at DEFAULT (SYSUTCDATETIME()),
            calculation_metadata_json NVARCHAR(MAX) NULL,
            created_at            DATETIME2(3) NOT NULL
                CONSTRAINT DF_calculated_metrics_created_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_calculated_metrics PRIMARY KEY CLUSTERED (calculated_metric_id),
            CONSTRAINT UQ_calculated_metrics_calculation_key UNIQUE (calculation_key),
            CONSTRAINT FK_calculated_metrics_brands FOREIGN KEY (brand_id)
                REFERENCES dbo.brands (brand_id),
            CONSTRAINT FK_calculated_metrics_categories FOREIGN KEY (category_id)
                REFERENCES dbo.product_categories (category_id),
            CONSTRAINT FK_calculated_metrics_products FOREIGN KEY (product_id)
                REFERENCES dbo.products (product_id),
            CONSTRAINT FK_calculated_metrics_product_skus FOREIGN KEY (product_sku_id)
                REFERENCES dbo.product_skus (product_sku_id),
            CONSTRAINT FK_calculated_metrics_listings FOREIGN KEY (listing_id)
                REFERENCES dbo.product_listings (listing_id),
            CONSTRAINT FK_calculated_metrics_sources FOREIGN KEY (source_id)
                REFERENCES dbo.data_sources (source_id),
            CONSTRAINT FK_calculated_metrics_taxonomy_terms FOREIGN KEY (taxonomy_term_id)
                REFERENCES dbo.review_taxonomy_terms (taxonomy_term_id),
            CONSTRAINT CK_calculated_metrics_scope_type
                CHECK (scope_type IN
                    ('dataset', 'brand', 'category', 'product', 'product_sku',
                     'listing', 'source', 'taxonomy_term', 'custom')),
            CONSTRAINT CK_calculated_metrics_scope
                CHECK
                (
                    (scope_type = 'dataset' AND scope_reference IS NOT NULL)
                    OR (scope_type = 'brand' AND brand_id IS NOT NULL)
                    OR (scope_type = 'category' AND category_id IS NOT NULL)
                    OR (scope_type = 'product' AND product_id IS NOT NULL)
                    OR (scope_type = 'product_sku' AND product_sku_id IS NOT NULL)
                    OR (scope_type = 'listing' AND listing_id IS NOT NULL)
                    OR (scope_type = 'source' AND source_id IS NOT NULL)
                    OR (scope_type = 'taxonomy_term' AND taxonomy_term_id IS NOT NULL)
                    OR (scope_type = 'custom' AND scope_reference IS NOT NULL)
                ),
            CONSTRAINT CK_calculated_metrics_value
                CHECK
                (
                    (numeric_value IS NOT NULL AND text_value IS NULL)
                    OR (numeric_value IS NULL AND text_value IS NOT NULL)
                ),
            CONSTRAINT CK_calculated_metrics_counts
                CHECK
                (
                    (numerator IS NULL OR numerator >= 0)
                    AND (denominator IS NULL OR denominator >= 0)
                    AND (sample_size IS NULL OR sample_size >= 0)
                ),
            CONSTRAINT CK_calculated_metrics_period
                CHECK
                (
                    measurement_period_start IS NULL
                    OR measurement_period_end IS NULL
                    OR measurement_period_end >= measurement_period_start
                ),
            CONSTRAINT CK_calculated_metrics_metadata_json
                CHECK
                (
                    calculation_metadata_json IS NULL
                    OR ISJSON(calculation_metadata_json) = 1
                )
        );
    END;

    /* One durable operational record per source/entity attempt. */
    IF OBJECT_ID(N'dbo.collection_attempts', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.collection_attempts
        (
            collection_attempt_id BIGINT IDENTITY(1,1) NOT NULL,
            collection_run_id     BIGINT NULL,
            source_id             INT NOT NULL,
            entity_type           VARCHAR(100) NOT NULL,
            entity_reference      NVARCHAR(500) NOT NULL,
            request_url           NVARCHAR(2048) NULL,
            collection_stage      VARCHAR(100) NOT NULL,
            attempt_status        VARCHAR(20) NOT NULL,
            http_status_code      SMALLINT NULL,
            result_classification VARCHAR(100) NULL,
            error_category        VARCHAR(100) NULL,
            is_retryable          BIT NOT NULL
                CONSTRAINT DF_collection_attempts_is_retryable DEFAULT (0),
            sanitized_error_message NVARCHAR(1000) NULL,
            retry_state           VARCHAR(20) NOT NULL
                CONSTRAINT DF_collection_attempts_retry_state DEFAULT ('not_applicable'),
            retry_count           INT NOT NULL
                CONSTRAINT DF_collection_attempts_retry_count DEFAULT (0),
            next_retry_at         DATETIME2(3) NULL,
            attempted_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_collection_attempts_attempted_at DEFAULT (SYSUTCDATETIME()),
            completed_at          DATETIME2(3) NULL,
            resolved_at           DATETIME2(3) NULL,
            resolution_notes      NVARCHAR(2000) NULL,
            created_at            DATETIME2(3) NOT NULL
                CONSTRAINT DF_collection_attempts_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at            DATETIME2(3) NOT NULL
                CONSTRAINT DF_collection_attempts_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_collection_attempts PRIMARY KEY CLUSTERED (collection_attempt_id),
            CONSTRAINT FK_collection_attempts_runs FOREIGN KEY (collection_run_id)
                REFERENCES dbo.collection_runs (collection_run_id),
            CONSTRAINT FK_collection_attempts_sources FOREIGN KEY (source_id)
                REFERENCES dbo.data_sources (source_id),
            CONSTRAINT CK_collection_attempts_status
                CHECK (attempt_status IN ('started', 'succeeded', 'failed', 'blocked', 'skipped')),
            CONSTRAINT CK_collection_attempts_http_status
                CHECK (http_status_code IS NULL OR http_status_code BETWEEN 100 AND 599),
            CONSTRAINT CK_collection_attempts_retry_state
                CHECK (retry_state IN
                    ('not_applicable', 'pending', 'scheduled', 'exhausted', 'resolved')),
            CONSTRAINT CK_collection_attempts_retry_count
                CHECK (retry_count >= 0),
            CONSTRAINT CK_collection_attempts_retry_schedule
                CHECK (next_retry_at IS NULL OR is_retryable = 1),
            CONSTRAINT CK_collection_attempts_completed_at
                CHECK (completed_at IS NULL OR completed_at >= attempted_at),
            CONSTRAINT CK_collection_attempts_resolved_at
                CHECK (resolved_at IS NULL OR resolved_at >= attempted_at),
            CONSTRAINT CK_collection_attempts_error_context
                CHECK
                (
                    attempt_status NOT IN ('failed', 'blocked')
                    OR error_category IS NOT NULL
                    OR result_classification IS NOT NULL
                )
        );
    END;

    /* Generic, typed signal evidence; exactly one evidence target per row. */
    IF OBJECT_ID(N'dbo.intelligence_signal_evidence', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.intelligence_signal_evidence
        (
            intelligence_signal_evidence_id BIGINT IDENTITY(1,1) NOT NULL,
            intelligence_signal_id       BIGINT NOT NULL,
            evidence_type                VARCHAR(40) NOT NULL,
            review_id                    BIGINT NULL,
            calculated_metric_id          BIGINT NULL,
            price_observation_id          BIGINT NULL,
            rating_review_observation_id  BIGINT NULL,
            product_specification_id      BIGINT NULL,
            evidence_note                NVARCHAR(1000) NULL,
            relevance_score              DECIMAL(5,4) NULL,
            created_at                   DATETIME2(3) NOT NULL
                CONSTRAINT DF_intelligence_signal_evidence_created_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_intelligence_signal_evidence
                PRIMARY KEY CLUSTERED (intelligence_signal_evidence_id),
            CONSTRAINT FK_signal_evidence_signals FOREIGN KEY (intelligence_signal_id)
                REFERENCES dbo.intelligence_signals (intelligence_signal_id),
            CONSTRAINT FK_signal_evidence_reviews FOREIGN KEY (review_id)
                REFERENCES dbo.reviews (review_id),
            CONSTRAINT FK_signal_evidence_metrics FOREIGN KEY (calculated_metric_id)
                REFERENCES dbo.calculated_metrics (calculated_metric_id),
            CONSTRAINT FK_signal_evidence_prices FOREIGN KEY (price_observation_id)
                REFERENCES dbo.price_observations (price_observation_id),
            CONSTRAINT FK_signal_evidence_ratings FOREIGN KEY (rating_review_observation_id)
                REFERENCES dbo.rating_review_observations (rating_review_observation_id),
            CONSTRAINT FK_signal_evidence_specifications FOREIGN KEY (product_specification_id)
                REFERENCES dbo.product_specifications (product_specification_id),
            CONSTRAINT CK_signal_evidence_relevance
                CHECK (relevance_score IS NULL OR relevance_score BETWEEN 0.0 AND 1.0),
            CONSTRAINT CK_signal_evidence_target
                CHECK
                (
                    (CASE WHEN review_id IS NULL THEN 0 ELSE 1 END)
                    + (CASE WHEN calculated_metric_id IS NULL THEN 0 ELSE 1 END)
                    + (CASE WHEN price_observation_id IS NULL THEN 0 ELSE 1 END)
                    + (CASE WHEN rating_review_observation_id IS NULL THEN 0 ELSE 1 END)
                    + (CASE WHEN product_specification_id IS NULL THEN 0 ELSE 1 END) = 1
                ),
            CONSTRAINT CK_signal_evidence_type
                CHECK
                (
                    (evidence_type = 'review' AND review_id IS NOT NULL)
                    OR (evidence_type = 'calculated_metric' AND calculated_metric_id IS NOT NULL)
                    OR (evidence_type = 'price_observation' AND price_observation_id IS NOT NULL)
                    OR (evidence_type = 'rating_review_observation'
                        AND rating_review_observation_id IS NOT NULL)
                    OR (evidence_type = 'product_specification'
                        AND product_specification_id IS NOT NULL)
                )
        );
    END;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.review_sku_mappings') AND name = N'UX_review_sku_mappings_exact')
        EXEC sys.sp_executesql N'
            CREATE UNIQUE INDEX UX_review_sku_mappings_exact
                ON dbo.review_sku_mappings (review_id)
                WHERE mapping_status = ''exact'';';

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.review_sku_mappings') AND name = N'IX_review_sku_mappings_review_status')
        EXEC sys.sp_executesql N'
            CREATE INDEX IX_review_sku_mappings_review_status
                ON dbo.review_sku_mappings (review_id, mapping_status, mapped_at DESC)
                INCLUDE (product_sku_id, confidence_score, reviewed_at);';

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.review_sku_mappings') AND name = N'IX_review_sku_mappings_sku_status')
        EXEC sys.sp_executesql N'
            CREATE INDEX IX_review_sku_mappings_sku_status
                ON dbo.review_sku_mappings (product_sku_id, mapping_status, mapped_at DESC)
                INCLUDE (review_id, confidence_score)
                WHERE product_sku_id IS NOT NULL;';

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.calculated_metrics') AND name = N'IX_calculated_metrics_code_scope_time')
        EXEC sys.sp_executesql N'
            CREATE INDEX IX_calculated_metrics_code_scope_time
                ON dbo.calculated_metrics (metric_code, scope_type, calculated_at DESC)
                INCLUDE (numeric_value, text_value, metric_unit, sample_size,
                         calculation_version);';

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.collection_attempts') AND name = N'IX_collection_attempts_run_status')
        EXEC sys.sp_executesql N'
            CREATE INDEX IX_collection_attempts_run_status
                ON dbo.collection_attempts
                    (collection_run_id, attempt_status, attempted_at DESC)
                INCLUDE (source_id, collection_stage, error_category,
                         is_retryable, retry_state)
                WHERE collection_run_id IS NOT NULL;';

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.collection_attempts') AND name = N'IX_collection_attempts_retry_state')
        EXEC sys.sp_executesql N'
            CREATE INDEX IX_collection_attempts_retry_state
                ON dbo.collection_attempts (retry_state, next_retry_at, attempted_at)
                INCLUDE (source_id, entity_type, entity_reference, error_category,
                         retry_count)
                WHERE is_retryable = 1;';

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.collection_attempts') AND name = N'IX_collection_attempts_source_entity')
        EXEC sys.sp_executesql N'
            CREATE INDEX IX_collection_attempts_source_entity
                ON dbo.collection_attempts
                    (source_id, entity_type, entity_reference, attempted_at DESC)
                INCLUDE (attempt_status, collection_stage, result_classification,
                         retry_state);';

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.intelligence_signal_evidence') AND name = N'IX_signal_evidence_signal')
        EXEC sys.sp_executesql N'
            CREATE INDEX IX_signal_evidence_signal
                ON dbo.intelligence_signal_evidence
                    (intelligence_signal_id, evidence_type)
                INCLUDE (review_id, calculated_metric_id, price_observation_id,
                         rating_review_observation_id, product_specification_id,
                         relevance_score);';

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.intelligence_signal_evidence') AND name = N'UX_signal_evidence_review')
        EXEC sys.sp_executesql N'
            CREATE UNIQUE INDEX UX_signal_evidence_review
                ON dbo.intelligence_signal_evidence (intelligence_signal_id, review_id)
                WHERE review_id IS NOT NULL;';

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.intelligence_signal_evidence') AND name = N'UX_signal_evidence_metric')
        EXEC sys.sp_executesql N'
            CREATE UNIQUE INDEX UX_signal_evidence_metric
                ON dbo.intelligence_signal_evidence
                    (intelligence_signal_id, calculated_metric_id)
                WHERE calculated_metric_id IS NOT NULL;';

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.intelligence_signal_evidence') AND name = N'UX_signal_evidence_price')
        EXEC sys.sp_executesql N'
            CREATE UNIQUE INDEX UX_signal_evidence_price
                ON dbo.intelligence_signal_evidence
                    (intelligence_signal_id, price_observation_id)
                WHERE price_observation_id IS NOT NULL;';

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.intelligence_signal_evidence') AND name = N'UX_signal_evidence_rating')
        EXEC sys.sp_executesql N'
            CREATE UNIQUE INDEX UX_signal_evidence_rating
                ON dbo.intelligence_signal_evidence
                    (intelligence_signal_id, rating_review_observation_id)
                WHERE rating_review_observation_id IS NOT NULL;';

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.intelligence_signal_evidence') AND name = N'UX_signal_evidence_specification')
        EXEC sys.sp_executesql N'
            CREATE UNIQUE INDEX UX_signal_evidence_specification
                ON dbo.intelligence_signal_evidence
                    (intelligence_signal_id, product_specification_id)
                WHERE product_specification_id IS NOT NULL;';

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.intelligence_signals') AND name = N'UX_intelligence_signals_signal_key')
        EXEC sys.sp_executesql N'
            CREATE UNIQUE INDEX UX_intelligence_signals_signal_key
                ON dbo.intelligence_signals (signal_key)
                WHERE signal_key IS NOT NULL;';

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;

    THROW;
END CATCH;
