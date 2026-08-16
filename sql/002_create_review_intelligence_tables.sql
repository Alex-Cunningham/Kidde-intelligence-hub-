/*
    Kidde Product & Competitive Intelligence Hub
    Migration: 002_create_review_intelligence_tables.sql
    Target: Microsoft Azure SQL Database / SQL Server (T-SQL)

    V1 design notes
    ---------------
    - dbo.reviews contains source facts only. AI-generated interpretation is kept
      in separate analysis, assignment, and signal tables.
    - A shared taxonomy supports themes, purchase drivers, strengths, and
      weaknesses. The assignment_role on each review-term relationship describes
      how the term is used in that review, avoiding duplicate vocabularies.
    - Emerging terms use the same taxonomy with governance_status = 'candidate'
      and origin_type = 'emerging'. They can be classified before human approval.
    - Reviews and analyses preserve history. Future ingestion/AI processes should
      insert new analysis rows and mark the former row is_current = 0.
    - All application timestamps are UTC DATETIME2 values. Defaults use
      SYSUTCDATETIME(); applications are responsible for advancing updated_at.
    - CREATE statements and indexes are guarded for development reruns. This does
      not replace incremental migrations after the schema begins evolving.
    - This migration creates no seed data and does not modify migration 001.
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

/* Fail clearly when migration 001 has not been applied to the selected database. */
IF OBJECT_ID(N'dbo.brands', N'U') IS NULL
   OR OBJECT_ID(N'dbo.products', N'U') IS NULL
   OR OBJECT_ID(N'dbo.data_sources', N'U') IS NULL
   OR OBJECT_ID(N'dbo.collection_runs', N'U') IS NULL
   OR OBJECT_ID(N'dbo.product_listings', N'U') IS NULL
BEGIN
    THROW 50002, 'Migration 002 requires the core tables created by migration 001.', 1;
END;

BEGIN TRY
    BEGIN TRANSACTION;

    /*
       Individual source reviews. listing_id is nullable so a review can be
       retained and sent to the manual queue before product/listing mapping.

       review_fingerprint is a collector-generated SHA-256 binary value based on
       stable source fields (normally source review ID, or normalized reviewer,
       date, title, body, rating, and source product reference). Mutable fields
       such as helpful_vote_count must not be part of the fingerprint.
    */
    IF OBJECT_ID(N'dbo.reviews', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.reviews
        (
            review_id               BIGINT IDENTITY(1,1) NOT NULL,
            source_id               INT NOT NULL,
            listing_id              BIGINT NULL,
            external_review_id      NVARCHAR(500) NULL,
            source_product_reference NVARCHAR(500) NULL,
            review_fingerprint      BINARY(32) NOT NULL,
            star_rating             DECIMAL(5,2) NULL,
            rating_scale            DECIMAL(5,2) NOT NULL
                CONSTRAINT DF_reviews_rating_scale DEFAULT (5.00),
            review_title            NVARCHAR(1000) NULL,
            review_text             NVARCHAR(MAX) NULL,
            review_date             DATE NULL,
            reviewer_display_name   NVARCHAR(500) NULL,
            is_verified_purchase    BIT NULL,
            is_incentivized         BIT NULL,
            helpful_vote_count      BIGINT NULL,
            review_url              NVARCHAR(2048) NULL,
            collection_run_id       BIGINT NULL,
            collected_at            DATETIME2(3) NOT NULL
                CONSTRAINT DF_reviews_collected_at DEFAULT (SYSUTCDATETIME()),
            raw_metadata_json       NVARCHAR(MAX) NULL,
            created_at              DATETIME2(3) NOT NULL
                CONSTRAINT DF_reviews_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at              DATETIME2(3) NOT NULL
                CONSTRAINT DF_reviews_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_reviews PRIMARY KEY CLUSTERED (review_id),
            CONSTRAINT FK_reviews_data_sources FOREIGN KEY (source_id)
                REFERENCES dbo.data_sources (source_id),
            CONSTRAINT FK_reviews_product_listings FOREIGN KEY (listing_id)
                REFERENCES dbo.product_listings (listing_id),
            CONSTRAINT FK_reviews_collection_runs FOREIGN KEY (collection_run_id)
                REFERENCES dbo.collection_runs (collection_run_id),
            CONSTRAINT CK_reviews_rating
                CHECK
                (
                    rating_scale > 0
                    AND (star_rating IS NULL OR
                         (star_rating >= 0 AND star_rating <= rating_scale))
                ),
            CONSTRAINT CK_reviews_helpful_vote_count
                CHECK (helpful_vote_count IS NULL OR helpful_vote_count >= 0),
            CONSTRAINT CK_reviews_raw_metadata_json
                CHECK (raw_metadata_json IS NULL OR ISJSON(raw_metadata_json) = 1)
        );
    END;

    /*
       Shared governed vocabulary. A term can be used as a review theme, purchase
       driver, strength, or weakness without duplicating the underlying concept.
       canonical_term_id supports merging an emerging candidate into an approved
       term while preserving the candidate and its historical assignments.
    */
    IF OBJECT_ID(N'dbo.review_taxonomy_terms', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.review_taxonomy_terms
        (
            taxonomy_term_id       INT IDENTITY(1,1) NOT NULL,
            term_code              VARCHAR(150) NOT NULL,
            term_name              NVARCHAR(300) NOT NULL,
            term_group             NVARCHAR(200) NULL,
            description            NVARCHAR(2000) NULL,
            origin_type            VARCHAR(20) NOT NULL
                CONSTRAINT DF_review_taxonomy_terms_origin_type DEFAULT ('established'),
            governance_status      VARCHAR(20) NOT NULL
                CONSTRAINT DF_review_taxonomy_terms_governance_status DEFAULT ('approved'),
            canonical_term_id      INT NULL,
            is_active              BIT NOT NULL
                CONSTRAINT DF_review_taxonomy_terms_is_active DEFAULT (1),
            discovered_at          DATETIME2(3) NULL,
            approved_at            DATETIME2(3) NULL,
            created_at             DATETIME2(3) NOT NULL
                CONSTRAINT DF_review_taxonomy_terms_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at             DATETIME2(3) NOT NULL
                CONSTRAINT DF_review_taxonomy_terms_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_review_taxonomy_terms PRIMARY KEY CLUSTERED (taxonomy_term_id),
            CONSTRAINT UQ_review_taxonomy_terms_term_code UNIQUE (term_code),
            CONSTRAINT FK_review_taxonomy_terms_canonical_term FOREIGN KEY (canonical_term_id)
                REFERENCES dbo.review_taxonomy_terms (taxonomy_term_id),
            CONSTRAINT CK_review_taxonomy_terms_origin_type
                CHECK (origin_type IN ('established', 'emerging')),
            CONSTRAINT CK_review_taxonomy_terms_governance_status
                CHECK (governance_status IN ('candidate', 'approved', 'rejected', 'retired')),
            CONSTRAINT CK_review_taxonomy_terms_canonical_term
                CHECK (canonical_term_id IS NULL OR canonical_term_id <> taxonomy_term_id),
            CONSTRAINT CK_review_taxonomy_terms_approval
                CHECK (approved_at IS NULL OR governance_status IN ('approved', 'retired'))
        );
    END;

    /*
       Versioned AI interpretation of a review. This table deliberately contains
       no raw review text. Flexible, sparse signals are stored separately in
       dbo.review_analysis_attributes instead of as many boolean columns.
    */
    IF OBJECT_ID(N'dbo.review_analyses', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.review_analyses
        (
            review_analysis_id      BIGINT IDENTITY(1,1) NOT NULL,
            review_id               BIGINT NOT NULL,
            overall_sentiment       VARCHAR(20) NOT NULL,
            sentiment_score         DECIMAL(6,5) NULL,
            sentiment_confidence    DECIMAL(5,4) NULL,
            primary_taxonomy_term_id INT NULL,
            issue_severity          VARCHAR(20) NOT NULL
                CONSTRAINT DF_review_analyses_issue_severity DEFAULT ('unknown'),
            ai_summary              NVARCHAR(2000) NULL,
            provider_identifier     NVARCHAR(100) NOT NULL,
            model_identifier        NVARCHAR(200) NOT NULL,
            analysis_version        NVARCHAR(100) NOT NULL,
            analysis_metadata_json  NVARCHAR(MAX) NULL,
            is_current              BIT NOT NULL
                CONSTRAINT DF_review_analyses_is_current DEFAULT (1),
            analyzed_at             DATETIME2(3) NOT NULL
                CONSTRAINT DF_review_analyses_analyzed_at DEFAULT (SYSUTCDATETIME()),
            created_at              DATETIME2(3) NOT NULL
                CONSTRAINT DF_review_analyses_created_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_review_analyses PRIMARY KEY CLUSTERED (review_analysis_id),
            CONSTRAINT FK_review_analyses_reviews FOREIGN KEY (review_id)
                REFERENCES dbo.reviews (review_id),
            CONSTRAINT FK_review_analyses_primary_taxonomy_term
                FOREIGN KEY (primary_taxonomy_term_id)
                REFERENCES dbo.review_taxonomy_terms (taxonomy_term_id),
            CONSTRAINT UQ_review_analyses_version
                UNIQUE (review_id, provider_identifier, model_identifier, analysis_version),
            /* Candidate key lets assignments prove analysis and review agree. */
            CONSTRAINT UQ_review_analyses_analysis_review
                UNIQUE (review_analysis_id, review_id),
            CONSTRAINT CK_review_analyses_overall_sentiment
                CHECK (overall_sentiment IN ('positive', 'negative', 'neutral', 'mixed', 'unknown')),
            CONSTRAINT CK_review_analyses_sentiment_score
                CHECK (sentiment_score IS NULL OR sentiment_score BETWEEN -1.0 AND 1.0),
            CONSTRAINT CK_review_analyses_sentiment_confidence
                CHECK (sentiment_confidence IS NULL OR sentiment_confidence BETWEEN 0.0 AND 1.0),
            CONSTRAINT CK_review_analyses_issue_severity
                CHECK (issue_severity IN ('none', 'low', 'medium', 'high', 'critical', 'unknown')),
            CONSTRAINT CK_review_analyses_metadata_json
                CHECK (analysis_metadata_json IS NULL OR ISJSON(analysis_metadata_json) = 1)
        );
    END;

    /*
       Extensible review-level AI signals. Example attribute codes include
       installation_setup, professional_installer, customer_support_issue,
       product_issue, content_education_opportunity, and emerging_theme.
    */
    IF OBJECT_ID(N'dbo.review_analysis_attributes', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.review_analysis_attributes
        (
            review_analysis_attribute_id BIGINT IDENTITY(1,1) NOT NULL,
            review_analysis_id           BIGINT NOT NULL,
            attribute_code               VARCHAR(150) NOT NULL,
            attribute_value              NVARCHAR(500) NULL,
            confidence_score             DECIMAL(5,4) NULL,
            evidence_excerpt             NVARCHAR(2000) NULL,
            attribute_metadata_json      NVARCHAR(MAX) NULL,
            created_at                   DATETIME2(3) NOT NULL
                CONSTRAINT DF_review_analysis_attributes_created_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_review_analysis_attributes
                PRIMARY KEY CLUSTERED (review_analysis_attribute_id),
            CONSTRAINT FK_review_analysis_attributes_review_analyses
                FOREIGN KEY (review_analysis_id)
                REFERENCES dbo.review_analyses (review_analysis_id),
            CONSTRAINT UQ_review_analysis_attributes_analysis_code
                UNIQUE (review_analysis_id, attribute_code),
            CONSTRAINT CK_review_analysis_attributes_confidence
                CHECK (confidence_score IS NULL OR confidence_score BETWEEN 0.0 AND 1.0),
            CONSTRAINT CK_review_analysis_attributes_metadata_json
                CHECK (attribute_metadata_json IS NULL OR ISJSON(attribute_metadata_json) = 1)
        );
    END;

    /*
       Many-to-many review-to-taxonomy assignments. assignment_role states whether
       the term acts as a theme, purchase driver, strength, or weakness in this
       review. Sentiment is specific to the term, not merely the overall review.
       Historical assignments remain available after is_current is cleared.
    */
    IF OBJECT_ID(N'dbo.review_term_assignments', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.review_term_assignments
        (
            review_term_assignment_id BIGINT IDENTITY(1,1) NOT NULL,
            review_id                 BIGINT NOT NULL,
            taxonomy_term_id          INT NOT NULL,
            review_analysis_id        BIGINT NULL,
            assignment_role           VARCHAR(30) NOT NULL,
            theme_sentiment           VARCHAR(20) NULL,
            sentiment_score           DECIMAL(6,5) NULL,
            confidence_score          DECIMAL(5,4) NULL,
            evidence_excerpt          NVARCHAR(2000) NULL,
            classification_method     VARCHAR(20) NOT NULL,
            classified_by             NVARCHAR(200) NULL,
            is_current                BIT NOT NULL
                CONSTRAINT DF_review_term_assignments_is_current DEFAULT (1),
            classified_at             DATETIME2(3) NOT NULL
                CONSTRAINT DF_review_term_assignments_classified_at DEFAULT (SYSUTCDATETIME()),
            created_at                DATETIME2(3) NOT NULL
                CONSTRAINT DF_review_term_assignments_created_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_review_term_assignments
                PRIMARY KEY CLUSTERED (review_term_assignment_id),
            CONSTRAINT FK_review_term_assignments_reviews FOREIGN KEY (review_id)
                REFERENCES dbo.reviews (review_id),
            CONSTRAINT FK_review_term_assignments_taxonomy_terms FOREIGN KEY (taxonomy_term_id)
                REFERENCES dbo.review_taxonomy_terms (taxonomy_term_id),
            CONSTRAINT FK_review_term_assignments_review_analyses
                FOREIGN KEY (review_analysis_id, review_id)
                REFERENCES dbo.review_analyses (review_analysis_id, review_id),
            CONSTRAINT CK_review_term_assignments_role
                CHECK (assignment_role IN ('theme', 'purchase_driver', 'strength', 'weakness')),
            CONSTRAINT CK_review_term_assignments_sentiment
                CHECK (theme_sentiment IS NULL OR
                       theme_sentiment IN ('positive', 'negative', 'neutral', 'mixed', 'unknown')),
            CONSTRAINT CK_review_term_assignments_sentiment_score
                CHECK (sentiment_score IS NULL OR sentiment_score BETWEEN -1.0 AND 1.0),
            CONSTRAINT CK_review_term_assignments_confidence
                CHECK (confidence_score IS NULL OR confidence_score BETWEEN 0.0 AND 1.0),
            CONSTRAINT CK_review_term_assignments_method
                CHECK (classification_method IN ('ai', 'human', 'rule')),
            CONSTRAINT CK_review_term_assignments_ai_analysis
                CHECK (classification_method <> 'ai' OR review_analysis_id IS NOT NULL)
        );
    END;

    /*
       Higher-level product and competitive intelligence findings. Optional foreign
       keys identify the primary subject; comparisons and richer calculation input
       can be retained in supporting_metadata_json and linked supporting reviews.
    */
    IF OBJECT_ID(N'dbo.intelligence_signals', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.intelligence_signals
        (
            intelligence_signal_id   BIGINT IDENTITY(1,1) NOT NULL,
            signal_type              VARCHAR(150) NOT NULL,
            signal_title             NVARCHAR(500) NOT NULL,
            signal_description       NVARCHAR(MAX) NULL,
            severity                 VARCHAR(20) NOT NULL
                CONSTRAINT DF_intelligence_signals_severity DEFAULT ('medium'),
            priority                 TINYINT NOT NULL
                CONSTRAINT DF_intelligence_signals_priority DEFAULT (3),
            brand_id                 INT NULL,
            product_id               BIGINT NULL,
            listing_id               BIGINT NULL,
            taxonomy_term_id         INT NULL,
            measurement_period_start DATE NULL,
            measurement_period_end   DATE NULL,
            metric_name              NVARCHAR(200) NULL,
            metric_value             DECIMAL(38,10) NULL,
            metric_unit              NVARCHAR(100) NULL,
            signal_status            VARCHAR(20) NOT NULL
                CONSTRAINT DF_intelligence_signals_status DEFAULT ('new'),
            generator_identifier     NVARCHAR(200) NULL,
            generation_version       NVARCHAR(100) NULL,
            supporting_metadata_json NVARCHAR(MAX) NULL,
            generated_at             DATETIME2(3) NOT NULL
                CONSTRAINT DF_intelligence_signals_generated_at DEFAULT (SYSUTCDATETIME()),
            reviewed_at              DATETIME2(3) NULL,
            created_at               DATETIME2(3) NOT NULL
                CONSTRAINT DF_intelligence_signals_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at               DATETIME2(3) NOT NULL
                CONSTRAINT DF_intelligence_signals_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_intelligence_signals PRIMARY KEY CLUSTERED (intelligence_signal_id),
            CONSTRAINT FK_intelligence_signals_brands FOREIGN KEY (brand_id)
                REFERENCES dbo.brands (brand_id),
            CONSTRAINT FK_intelligence_signals_products FOREIGN KEY (product_id)
                REFERENCES dbo.products (product_id),
            CONSTRAINT FK_intelligence_signals_product_listings FOREIGN KEY (listing_id)
                REFERENCES dbo.product_listings (listing_id),
            CONSTRAINT FK_intelligence_signals_taxonomy_terms FOREIGN KEY (taxonomy_term_id)
                REFERENCES dbo.review_taxonomy_terms (taxonomy_term_id),
            CONSTRAINT CK_intelligence_signals_severity
                CHECK (severity IN ('info', 'low', 'medium', 'high', 'critical')),
            CONSTRAINT CK_intelligence_signals_priority CHECK (priority BETWEEN 1 AND 5),
            CONSTRAINT CK_intelligence_signals_status
                CHECK (signal_status IN ('new', 'reviewed', 'dismissed', 'actioned')),
            CONSTRAINT CK_intelligence_signals_measurement_period
                CHECK
                (
                    measurement_period_start IS NULL
                    OR measurement_period_end IS NULL
                    OR measurement_period_end >= measurement_period_start
                ),
            CONSTRAINT CK_intelligence_signals_metadata_json
                CHECK (supporting_metadata_json IS NULL OR ISJSON(supporting_metadata_json) = 1)
        );
    END;

    /* Explicit evidence links support explainability and drill-through from signals. */
    IF OBJECT_ID(N'dbo.intelligence_signal_reviews', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.intelligence_signal_reviews
        (
            intelligence_signal_id BIGINT NOT NULL,
            review_id              BIGINT NOT NULL,
            evidence_note          NVARCHAR(1000) NULL,
            relevance_score        DECIMAL(5,4) NULL,
            created_at             DATETIME2(3) NOT NULL
                CONSTRAINT DF_intelligence_signal_reviews_created_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_intelligence_signal_reviews
                PRIMARY KEY CLUSTERED (intelligence_signal_id, review_id),
            CONSTRAINT FK_intelligence_signal_reviews_signals
                FOREIGN KEY (intelligence_signal_id)
                REFERENCES dbo.intelligence_signals (intelligence_signal_id),
            CONSTRAINT FK_intelligence_signal_reviews_reviews FOREIGN KEY (review_id)
                REFERENCES dbo.reviews (review_id),
            CONSTRAINT CK_intelligence_signal_reviews_relevance
                CHECK (relevance_score IS NULL OR relevance_score BETWEEN 0.0 AND 1.0)
        );
    END;

    /*
       Lightweight queue for human resolution. Explicit nullable FKs cover the
       common entities; entity_type/entity_reference supports unmapped external
       records and future entity types without another migration.
    */
    IF OBJECT_ID(N'dbo.manual_review_queue', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.manual_review_queue
        (
            manual_review_queue_id BIGINT IDENTITY(1,1) NOT NULL,
            queue_type             VARCHAR(100) NOT NULL,
            review_id              BIGINT NULL,
            listing_id             BIGINT NULL,
            taxonomy_term_id       INT NULL,
            intelligence_signal_id BIGINT NULL,
            entity_type            VARCHAR(100) NULL,
            entity_reference       NVARCHAR(500) NULL,
            reason                 NVARCHAR(2000) NOT NULL,
            priority               TINYINT NOT NULL
                CONSTRAINT DF_manual_review_queue_priority DEFAULT (3),
            queue_status           VARCHAR(20) NOT NULL
                CONSTRAINT DF_manual_review_queue_status DEFAULT ('new'),
            assigned_to            NVARCHAR(200) NULL,
            assigned_at            DATETIME2(3) NULL,
            reviewed_at            DATETIME2(3) NULL,
            notes                  NVARCHAR(MAX) NULL,
            created_at             DATETIME2(3) NOT NULL
                CONSTRAINT DF_manual_review_queue_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at             DATETIME2(3) NOT NULL
                CONSTRAINT DF_manual_review_queue_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_manual_review_queue PRIMARY KEY CLUSTERED (manual_review_queue_id),
            CONSTRAINT FK_manual_review_queue_reviews FOREIGN KEY (review_id)
                REFERENCES dbo.reviews (review_id),
            CONSTRAINT FK_manual_review_queue_product_listings FOREIGN KEY (listing_id)
                REFERENCES dbo.product_listings (listing_id),
            CONSTRAINT FK_manual_review_queue_taxonomy_terms FOREIGN KEY (taxonomy_term_id)
                REFERENCES dbo.review_taxonomy_terms (taxonomy_term_id),
            CONSTRAINT FK_manual_review_queue_intelligence_signals
                FOREIGN KEY (intelligence_signal_id)
                REFERENCES dbo.intelligence_signals (intelligence_signal_id),
            CONSTRAINT CK_manual_review_queue_priority CHECK (priority BETWEEN 1 AND 5),
            CONSTRAINT CK_manual_review_queue_status
                CHECK (queue_status IN ('new', 'assigned', 'resolved', 'dismissed')),
            CONSTRAINT CK_manual_review_queue_entity_reference
                CHECK
                (
                    review_id IS NOT NULL
                    OR listing_id IS NOT NULL
                    OR taxonomy_term_id IS NOT NULL
                    OR intelligence_signal_id IS NOT NULL
                    OR (entity_type IS NOT NULL AND entity_reference IS NOT NULL)
                ),
            CONSTRAINT CK_manual_review_queue_assignment
                CHECK
                (
                    assigned_at IS NULL
                    OR (assigned_to IS NOT NULL AND assigned_at >= created_at)
                ),
            CONSTRAINT CK_manual_review_queue_reviewed_at
                CHECK (reviewed_at IS NULL OR reviewed_at >= created_at)
        );
    END;

    /* Review deduplication: source identifiers when present plus a required fallback fingerprint. */
    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.reviews') AND name = N'UX_reviews_source_external_review_id')
        CREATE UNIQUE INDEX UX_reviews_source_external_review_id
            ON dbo.reviews (source_id, external_review_id)
            WHERE external_review_id IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.reviews') AND name = N'UX_reviews_source_fingerprint')
        CREATE UNIQUE INDEX UX_reviews_source_fingerprint
            ON dbo.reviews (source_id, review_fingerprint);

    /* Review collection, product/SKU drill-through, and time-trend indexes. */
    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.reviews') AND name = N'IX_reviews_listing_review_date')
        CREATE INDEX IX_reviews_listing_review_date
            ON dbo.reviews (listing_id, review_date DESC)
            INCLUDE (source_id, star_rating, is_verified_purchase, is_incentivized, helpful_vote_count)
            WHERE listing_id IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.reviews') AND name = N'IX_reviews_source_review_date')
        CREATE INDEX IX_reviews_source_review_date
            ON dbo.reviews (source_id, review_date DESC)
            INCLUDE (listing_id, star_rating, external_review_id, collected_at);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.reviews') AND name = N'IX_reviews_review_date')
        CREATE INDEX IX_reviews_review_date
            ON dbo.reviews (review_date DESC)
            INCLUDE (listing_id, source_id, star_rating)
            WHERE review_date IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.reviews') AND name = N'IX_reviews_collection_run')
        CREATE INDEX IX_reviews_collection_run
            ON dbo.reviews (collection_run_id)
            INCLUDE (source_id, listing_id, collected_at)
            WHERE collection_run_id IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.review_taxonomy_terms') AND name = N'IX_review_taxonomy_terms_governance')
        CREATE INDEX IX_review_taxonomy_terms_governance
            ON dbo.review_taxonomy_terms (governance_status, origin_type, is_active)
            INCLUDE (term_code, term_name, term_group);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.review_taxonomy_terms') AND name = N'IX_review_taxonomy_terms_group')
        CREATE INDEX IX_review_taxonomy_terms_group
            ON dbo.review_taxonomy_terms (term_group, is_active)
            INCLUDE (term_code, term_name, governance_status)
            WHERE term_group IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.review_analyses') AND name = N'UX_review_analyses_current')
        CREATE UNIQUE INDEX UX_review_analyses_current
            ON dbo.review_analyses (review_id)
            WHERE is_current = 1;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.review_analyses') AND name = N'IX_review_analyses_analyzed_at')
        CREATE INDEX IX_review_analyses_analyzed_at
            ON dbo.review_analyses (analyzed_at DESC)
            INCLUDE (review_id, overall_sentiment, sentiment_score, issue_severity, is_current);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.review_analyses') AND name = N'IX_review_analyses_sentiment_severity')
        CREATE INDEX IX_review_analyses_sentiment_severity
            ON dbo.review_analyses (overall_sentiment, issue_severity, analyzed_at DESC)
            INCLUDE (review_id, sentiment_score, sentiment_confidence)
            WHERE is_current = 1;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.review_analysis_attributes') AND name = N'IX_review_analysis_attributes_code')
        CREATE INDEX IX_review_analysis_attributes_code
            ON dbo.review_analysis_attributes (attribute_code, attribute_value)
            INCLUDE (review_analysis_id, confidence_score);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.review_term_assignments') AND name = N'UX_review_term_assignments_current')
        CREATE UNIQUE INDEX UX_review_term_assignments_current
            ON dbo.review_term_assignments (review_id, taxonomy_term_id, assignment_role)
            WHERE is_current = 1;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.review_term_assignments') AND name = N'IX_review_term_assignments_term_classified_at')
        CREATE INDEX IX_review_term_assignments_term_classified_at
            ON dbo.review_term_assignments (taxonomy_term_id, classified_at DESC)
            INCLUDE (review_id, assignment_role, theme_sentiment, sentiment_score, confidence_score)
            WHERE is_current = 1;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.review_term_assignments') AND name = N'IX_review_term_assignments_review_classified_at')
        CREATE INDEX IX_review_term_assignments_review_classified_at
            ON dbo.review_term_assignments (review_id, classified_at DESC)
            INCLUDE (taxonomy_term_id, assignment_role, theme_sentiment, confidence_score, is_current);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.review_term_assignments') AND name = N'IX_review_term_assignments_analysis')
        CREATE INDEX IX_review_term_assignments_analysis
            ON dbo.review_term_assignments (review_analysis_id)
            INCLUDE (review_id, taxonomy_term_id, assignment_role)
            WHERE review_analysis_id IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.intelligence_signals') AND name = N'IX_intelligence_signals_status_priority')
        CREATE INDEX IX_intelligence_signals_status_priority
            ON dbo.intelligence_signals (signal_status, priority, generated_at DESC)
            INCLUDE (signal_type, severity, brand_id, product_id, listing_id, taxonomy_term_id);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.intelligence_signals') AND name = N'IX_intelligence_signals_product_generated_at')
        CREATE INDEX IX_intelligence_signals_product_generated_at
            ON dbo.intelligence_signals (product_id, generated_at DESC)
            INCLUDE (signal_type, signal_status, severity, metric_value, taxonomy_term_id)
            WHERE product_id IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.intelligence_signals') AND name = N'IX_intelligence_signals_brand_generated_at')
        CREATE INDEX IX_intelligence_signals_brand_generated_at
            ON dbo.intelligence_signals (brand_id, generated_at DESC)
            INCLUDE (signal_type, signal_status, severity, product_id, metric_value)
            WHERE brand_id IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.intelligence_signals') AND name = N'IX_intelligence_signals_listing_generated_at')
        CREATE INDEX IX_intelligence_signals_listing_generated_at
            ON dbo.intelligence_signals (listing_id, generated_at DESC)
            INCLUDE (signal_type, signal_status, severity, product_id, metric_value)
            WHERE listing_id IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.intelligence_signals') AND name = N'IX_intelligence_signals_term_period')
        CREATE INDEX IX_intelligence_signals_term_period
            ON dbo.intelligence_signals (taxonomy_term_id, measurement_period_start, measurement_period_end)
            INCLUDE (signal_type, signal_status, severity, product_id, metric_value)
            WHERE taxonomy_term_id IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.intelligence_signal_reviews') AND name = N'IX_intelligence_signal_reviews_review')
        CREATE INDEX IX_intelligence_signal_reviews_review
            ON dbo.intelligence_signal_reviews (review_id, intelligence_signal_id)
            INCLUDE (relevance_score);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.manual_review_queue') AND name = N'IX_manual_review_queue_status_priority')
        CREATE INDEX IX_manual_review_queue_status_priority
            ON dbo.manual_review_queue (queue_status, priority, created_at)
            INCLUDE (queue_type, assigned_to, review_id, listing_id, taxonomy_term_id, intelligence_signal_id);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.manual_review_queue') AND name = N'IX_manual_review_queue_review')
        CREATE INDEX IX_manual_review_queue_review
            ON dbo.manual_review_queue (review_id, queue_status)
            INCLUDE (queue_type, priority, created_at)
            WHERE review_id IS NOT NULL;

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;

    THROW;
END CATCH;
