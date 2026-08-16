/*
    Kidde Product & Competitive Intelligence Hub
    Migration: 003_create_product_hierarchy_tables.sql
    Target: Microsoft Azure SQL Database / SQL Server (T-SQL)

    V1 design notes
    ---------------
    - This migration is additive. It does not alter objects from migrations 001/002.
    - Family membership and listing-to-SKU mapping use relationship tables so
      existing products/listings remain valid and uncertain mappings can be governed.
    - A listing may remain product-level only until a SKU mapping is confirmed.
    - SKU assessments contain derived analyst/AI recommendations, not raw SKU facts.
    - Competitive mappings are directional and may be product-level or SKU-level.
    - All application timestamps are UTC DATETIME2 values. Defaults use
      SYSUTCDATETIME(); applications are responsible for advancing updated_at.
    - CREATE statements and indexes are guarded for development reruns. This does
      not replace incremental migrations after the schema begins evolving.
    - This migration creates no seed data.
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

/* Fail clearly when either prerequisite migration has not been applied. */
IF OBJECT_ID(N'dbo.brands', N'U') IS NULL
   OR OBJECT_ID(N'dbo.products', N'U') IS NULL
   OR OBJECT_ID(N'dbo.data_sources', N'U') IS NULL
   OR OBJECT_ID(N'dbo.collection_runs', N'U') IS NULL
   OR OBJECT_ID(N'dbo.product_listings', N'U') IS NULL
   OR OBJECT_ID(N'dbo.reviews', N'U') IS NULL
   OR OBJECT_ID(N'dbo.manual_review_queue', N'U') IS NULL
BEGIN
    THROW 50003, 'Migration 003 requires the tables created by migrations 001 and 002.', 1;
END;

BEGIN TRY
    BEGIN TRANSACTION;

    /*
       Brand-owned product family or generation. Family names are data, not schema,
       so Legacy, Iris/Detect, Tulip, Zinnia, Theo, and future families are seeded
       later without migrations.
    */
    IF OBJECT_ID(N'dbo.product_families', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.product_families
        (
            product_family_id   INT IDENTITY(1,1) NOT NULL,
            brand_id            INT NOT NULL,
            family_code         VARCHAR(150) NOT NULL,
            family_name         NVARCHAR(300) NOT NULL,
            description         NVARCHAR(2000) NULL,
            launch_year         SMALLINT NULL,
            discontinued_year   SMALLINT NULL,
            lifecycle_status    VARCHAR(20) NOT NULL
                CONSTRAINT DF_product_families_lifecycle_status DEFAULT ('unknown'),
            display_order       INT NULL,
            created_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_families_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_families_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_product_families PRIMARY KEY CLUSTERED (product_family_id),
            CONSTRAINT FK_product_families_brands FOREIGN KEY (brand_id)
                REFERENCES dbo.brands (brand_id),
            CONSTRAINT UQ_product_families_brand_code UNIQUE (brand_id, family_code),
            CONSTRAINT UQ_product_families_brand_name UNIQUE (brand_id, family_name),
            CONSTRAINT CK_product_families_lifecycle_status
                CHECK (lifecycle_status IN
                    ('current', 'legacy', 'discontinued', 'upcoming', 'unknown')),
            CONSTRAINT CK_product_families_launch_year
                CHECK (launch_year IS NULL OR launch_year BETWEEN 1800 AND 9999),
            CONSTRAINT CK_product_families_discontinued_year
                CHECK (discontinued_year IS NULL OR discontinued_year BETWEEN 1800 AND 9999),
            CONSTRAINT CK_product_families_year_range
                CHECK
                (
                    launch_year IS NULL
                    OR discontinued_year IS NULL
                    OR discontinued_year >= launch_year
                )
        );
    END;

    /*
       Governed many-to-many family membership. Most products will have one
       confirmed primary family, while candidate/secondary/historical mappings
       remain possible. Uncertain rows can be referenced through manual_review_queue
       using entity_type = 'product_family_membership'.
    */
    IF OBJECT_ID(N'dbo.product_family_memberships', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.product_family_memberships
        (
            product_family_membership_id BIGINT IDENTITY(1,1) NOT NULL,
            product_id                  BIGINT NOT NULL,
            product_family_id           INT NOT NULL,
            membership_type             VARCHAR(20) NOT NULL
                CONSTRAINT DF_product_family_memberships_type DEFAULT ('primary'),
            mapping_status              VARCHAR(20) NOT NULL
                CONSTRAINT DF_product_family_memberships_status DEFAULT ('candidate'),
            confidence_score            DECIMAL(5,4) NULL,
            valid_from                  DATE NULL,
            valid_to                    DATE NULL,
            mapping_notes               NVARCHAR(2000) NULL,
            provenance_source_id        INT NULL,
            provenance_url              NVARCHAR(2048) NULL,
            mapped_by                   NVARCHAR(200) NULL,
            mapped_at                   DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_family_memberships_mapped_at DEFAULT (SYSUTCDATETIME()),
            reviewed_at                 DATETIME2(3) NULL,
            created_at                  DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_family_memberships_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at                  DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_family_memberships_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_product_family_memberships
                PRIMARY KEY CLUSTERED (product_family_membership_id),
            CONSTRAINT FK_product_family_memberships_products FOREIGN KEY (product_id)
                REFERENCES dbo.products (product_id),
            CONSTRAINT FK_product_family_memberships_product_families
                FOREIGN KEY (product_family_id)
                REFERENCES dbo.product_families (product_family_id),
            CONSTRAINT FK_product_family_memberships_provenance_source
                FOREIGN KEY (provenance_source_id)
                REFERENCES dbo.data_sources (source_id),
            CONSTRAINT UQ_product_family_memberships_product_family
                UNIQUE (product_id, product_family_id),
            CONSTRAINT CK_product_family_memberships_type
                CHECK (membership_type IN ('primary', 'secondary', 'historical')),
            CONSTRAINT CK_product_family_memberships_status
                CHECK (mapping_status IN ('candidate', 'confirmed', 'rejected', 'needs_review')),
            CONSTRAINT CK_product_family_memberships_confidence
                CHECK (confidence_score IS NULL OR confidence_score BETWEEN 0.0 AND 1.0),
            CONSTRAINT CK_product_family_memberships_valid_range
                CHECK (valid_from IS NULL OR valid_to IS NULL OR valid_to >= valid_from),
            CONSTRAINT CK_product_family_memberships_reviewed_at
                CHECK (reviewed_at IS NULL OR reviewed_at >= mapped_at)
        );
    END;

    /*
       First-class manufacturer model/SKU. product_id scopes model/manufacturer SKU
       uniqueness so overlapping identifiers across brands/products are permitted.
       GTIN and internal client SKU have their own stronger uniqueness rules below.

       Migration-001 products.model_number remains untouched; this table is the
       normalized SKU-level authority for new hierarchy work.
    */
    IF OBJECT_ID(N'dbo.product_skus', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.product_skus
        (
            product_sku_id        BIGINT IDENTITY(1,1) NOT NULL,
            product_id            BIGINT NOT NULL,
            model_number          NVARCHAR(300) NULL,
            manufacturer_sku      NVARCHAR(300) NULL,
            gtin                  VARCHAR(14) NULL,
            internal_sku          NVARCHAR(200) NULL,
            variant_name          NVARCHAR(500) NULL,
            variant_description   NVARCHAR(2000) NULL,
            variant_attributes_json NVARCHAR(MAX) NULL,
            lifecycle_status      VARCHAR(20) NOT NULL
                CONSTRAINT DF_product_skus_lifecycle_status DEFAULT ('unknown'),
            is_currently_sold     BIT NULL,
            is_active_record      BIT NOT NULL
                CONSTRAINT DF_product_skus_is_active_record DEFAULT (1),
            launch_date           DATE NULL,
            discontinued_date     DATE NULL,
            created_at            DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_skus_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at            DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_skus_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_product_skus PRIMARY KEY CLUSTERED (product_sku_id),
            CONSTRAINT FK_product_skus_products FOREIGN KEY (product_id)
                REFERENCES dbo.products (product_id),
            /* Candidate key supports product-consistent listing/comparison FKs. */
            CONSTRAINT UQ_product_skus_sku_product UNIQUE (product_sku_id, product_id),
            CONSTRAINT CK_product_skus_identifier
                CHECK
                (
                    model_number IS NOT NULL
                    OR manufacturer_sku IS NOT NULL
                    OR gtin IS NOT NULL
                    OR internal_sku IS NOT NULL
                ),
            CONSTRAINT CK_product_skus_gtin
                CHECK
                (
                    gtin IS NULL
                    OR
                    (
                        LEN(gtin) IN (8, 12, 13, 14)
                        AND gtin COLLATE Latin1_General_100_BIN2 NOT LIKE '%[^0-9]%'
                    )
                ),
            CONSTRAINT CK_product_skus_lifecycle_status
                CHECK (lifecycle_status IN
                    ('current', 'legacy', 'discontinued', 'upcoming', 'unknown')),
            CONSTRAINT CK_product_skus_date_range
                CHECK
                (
                    launch_date IS NULL
                    OR discontinued_date IS NULL
                    OR discontinued_date >= launch_date
                ),
            CONSTRAINT CK_product_skus_current_sale
                CHECK
                (
                    is_currently_sold IS NULL
                    OR lifecycle_status NOT IN ('discontinued', 'upcoming')
                    OR is_currently_sold = 0
                ),
            CONSTRAINT CK_product_skus_variant_attributes_json
                CHECK
                (
                    variant_attributes_json IS NULL
                    OR ISJSON(variant_attributes_json) = 1
                )
        );
    END;

    /*
       Governed SKU mapping for existing listings. product_id/source_id are carried
       to enforce that the SKU and listing resolve to the same canonical product
       and to use migration 001's existing composite candidate key. A listing can
       have multiple candidate/secondary SKUs, but only one confirmed primary SKU.
    */
    IF OBJECT_ID(N'dbo.product_listing_skus', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.product_listing_skus
        (
            listing_id          BIGINT NOT NULL,
            product_sku_id      BIGINT NOT NULL,
            product_id          BIGINT NOT NULL,
            source_id           INT NOT NULL,
            is_primary          BIT NOT NULL
                CONSTRAINT DF_product_listing_skus_is_primary DEFAULT (1),
            mapping_status      VARCHAR(20) NOT NULL
                CONSTRAINT DF_product_listing_skus_status DEFAULT ('candidate'),
            confidence_score    DECIMAL(5,4) NULL,
            collection_run_id   BIGINT NULL,
            mapping_notes       NVARCHAR(2000) NULL,
            mapped_by           NVARCHAR(200) NULL,
            mapped_at           DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_listing_skus_mapped_at DEFAULT (SYSUTCDATETIME()),
            reviewed_at         DATETIME2(3) NULL,
            created_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_listing_skus_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_listing_skus_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_product_listing_skus
                PRIMARY KEY CLUSTERED (listing_id, product_sku_id),
            CONSTRAINT FK_product_listing_skus_product_listings
                FOREIGN KEY (listing_id, product_id, source_id)
                REFERENCES dbo.product_listings (listing_id, product_id, source_id),
            CONSTRAINT FK_product_listing_skus_product_skus
                FOREIGN KEY (product_sku_id, product_id)
                REFERENCES dbo.product_skus (product_sku_id, product_id),
            CONSTRAINT FK_product_listing_skus_collection_runs
                FOREIGN KEY (collection_run_id)
                REFERENCES dbo.collection_runs (collection_run_id),
            CONSTRAINT CK_product_listing_skus_status
                CHECK (mapping_status IN ('candidate', 'confirmed', 'rejected', 'needs_review')),
            CONSTRAINT CK_product_listing_skus_confidence
                CHECK (confidence_score IS NULL OR confidence_score BETWEEN 0.0 AND 1.0),
            CONSTRAINT CK_product_listing_skus_reviewed_at
                CHECK (reviewed_at IS NULL OR reviewed_at >= mapped_at)
        );
    END;

    /*
       Derived SKU assessment history, initially intended for Bazaarvoice legacy-SKU
       validation. Facts remain in products/SKUs/listings/reviews; this table stores
       a point-in-time analytical result and recommendation without overwriting them.
    */
    IF OBJECT_ID(N'dbo.sku_performance_assessments', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.sku_performance_assessments
        (
            sku_performance_assessment_id BIGINT IDENTITY(1,1) NOT NULL,
            product_sku_id                BIGINT NOT NULL,
            source_id                     INT NOT NULL,
            assessment_type               VARCHAR(100) NOT NULL,
            measurement_period_start      DATE NULL,
            measurement_period_end        DATE NULL,
            is_currently_sold_assessed     BIT NULL,
            is_still_receiving_reviews    BIT NULL,
            historical_review_count       BIGINT NULL,
            average_rating                DECIMAL(5,2) NULL,
            rating_scale                  DECIMAL(5,2) NOT NULL
                CONSTRAINT DF_sku_performance_assessments_rating_scale DEFAULT (5.00),
            aggregate_rating_impact       DECIMAL(12,6) NULL,
            recommendation_status         VARCHAR(20) NOT NULL
                CONSTRAINT DF_sku_performance_assessments_recommendation DEFAULT ('review_manually'),
            recommendation_reason         NVARCHAR(MAX) NULL,
            supporting_metrics_json       NVARCHAR(MAX) NULL,
            analysis_version              NVARCHAR(100) NULL,
            assessed_by                   NVARCHAR(200) NULL,
            assessed_at                   DATETIME2(3) NOT NULL
                CONSTRAINT DF_sku_performance_assessments_assessed_at DEFAULT (SYSUTCDATETIME()),
            reviewed_by                   NVARCHAR(200) NULL,
            reviewed_at                   DATETIME2(3) NULL,
            created_at                    DATETIME2(3) NOT NULL
                CONSTRAINT DF_sku_performance_assessments_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at                    DATETIME2(3) NOT NULL
                CONSTRAINT DF_sku_performance_assessments_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_sku_performance_assessments
                PRIMARY KEY CLUSTERED (sku_performance_assessment_id),
            CONSTRAINT FK_sku_performance_assessments_product_skus
                FOREIGN KEY (product_sku_id)
                REFERENCES dbo.product_skus (product_sku_id),
            CONSTRAINT FK_sku_performance_assessments_data_sources
                FOREIGN KEY (source_id)
                REFERENCES dbo.data_sources (source_id),
            CONSTRAINT CK_sku_performance_assessments_period
                CHECK
                (
                    measurement_period_start IS NULL
                    OR measurement_period_end IS NULL
                    OR measurement_period_end >= measurement_period_start
                ),
            CONSTRAINT CK_sku_performance_assessments_review_count
                CHECK (historical_review_count IS NULL OR historical_review_count >= 0),
            CONSTRAINT CK_sku_performance_assessments_rating
                CHECK
                (
                    rating_scale > 0
                    AND (average_rating IS NULL OR
                         (average_rating >= 0 AND average_rating <= rating_scale))
                ),
            CONSTRAINT CK_sku_performance_assessments_recommendation
                CHECK (recommendation_status IN ('keep', 'remove', 'review_manually')),
            CONSTRAINT CK_sku_performance_assessments_metrics_json
                CHECK
                (
                    supporting_metrics_json IS NULL
                    OR ISJSON(supporting_metrics_json) = 1
                ),
            CONSTRAINT CK_sku_performance_assessments_reviewed_at
                CHECK (reviewed_at IS NULL OR reviewed_at >= assessed_at),
            CONSTRAINT CK_sku_performance_assessments_reviewer
                CHECK (reviewed_at IS NULL OR reviewed_by IS NOT NULL)
        );
    END;

    /* Extensible lookup for direct equivalent, closest comparable, and future types. */
    IF OBJECT_ID(N'dbo.competitive_comparison_types', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.competitive_comparison_types
        (
            comparison_type_id  INT IDENTITY(1,1) NOT NULL,
            comparison_type_code VARCHAR(100) NOT NULL,
            comparison_type_name NVARCHAR(300) NOT NULL,
            description         NVARCHAR(2000) NULL,
            is_active           BIT NOT NULL
                CONSTRAINT DF_competitive_comparison_types_is_active DEFAULT (1),
            created_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_competitive_comparison_types_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_competitive_comparison_types_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_competitive_comparison_types
                PRIMARY KEY CLUSTERED (comparison_type_id),
            CONSTRAINT UQ_competitive_comparison_types_code UNIQUE (comparison_type_code),
            CONSTRAINT UQ_competitive_comparison_types_name UNIQUE (comparison_type_name)
        );
    END;

    /*
       Directional many-to-many competitive mapping. Products are required; SKU IDs
       are optional for product-level comparisons. Composite FKs guarantee that an
       optional SKU belongs to its stated product. Candidate mappings can enter the
       existing manual_review_queue using entity_type = 'competitive_product_mapping'.
    */
    IF OBJECT_ID(N'dbo.competitive_product_mappings', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.competitive_product_mappings
        (
            competitive_product_mapping_id BIGINT IDENTITY(1,1) NOT NULL,
            source_product_id              BIGINT NOT NULL,
            source_product_sku_id          BIGINT NULL,
            competitor_product_id          BIGINT NOT NULL,
            competitor_product_sku_id      BIGINT NULL,
            comparison_type_id             INT NOT NULL,
            mapping_status                 VARCHAR(20) NOT NULL
                CONSTRAINT DF_competitive_product_mappings_status DEFAULT ('candidate'),
            confidence_score               DECIMAL(5,4) NULL,
            rationale                      NVARCHAR(MAX) NULL,
            provenance_source_id           INT NULL,
            provenance_url                 NVARCHAR(2048) NULL,
            created_by                     NVARCHAR(200) NULL,
            created_at                     DATETIME2(3) NOT NULL
                CONSTRAINT DF_competitive_product_mappings_created_at DEFAULT (SYSUTCDATETIME()),
            reviewed_by                    NVARCHAR(200) NULL,
            reviewed_at                    DATETIME2(3) NULL,
            updated_at                     DATETIME2(3) NOT NULL
                CONSTRAINT DF_competitive_product_mappings_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_competitive_product_mappings
                PRIMARY KEY CLUSTERED (competitive_product_mapping_id),
            CONSTRAINT FK_competitive_product_mappings_source_product
                FOREIGN KEY (source_product_id)
                REFERENCES dbo.products (product_id),
            CONSTRAINT FK_competitive_product_mappings_source_sku
                FOREIGN KEY (source_product_sku_id, source_product_id)
                REFERENCES dbo.product_skus (product_sku_id, product_id),
            CONSTRAINT FK_competitive_product_mappings_competitor_product
                FOREIGN KEY (competitor_product_id)
                REFERENCES dbo.products (product_id),
            CONSTRAINT FK_competitive_product_mappings_competitor_sku
                FOREIGN KEY (competitor_product_sku_id, competitor_product_id)
                REFERENCES dbo.product_skus (product_sku_id, product_id),
            CONSTRAINT FK_competitive_product_mappings_comparison_types
                FOREIGN KEY (comparison_type_id)
                REFERENCES dbo.competitive_comparison_types (comparison_type_id),
            CONSTRAINT FK_competitive_product_mappings_provenance_source
                FOREIGN KEY (provenance_source_id)
                REFERENCES dbo.data_sources (source_id),
            CONSTRAINT UQ_competitive_product_mappings_pair_type
                UNIQUE
                (
                    source_product_id,
                    source_product_sku_id,
                    competitor_product_id,
                    competitor_product_sku_id,
                    comparison_type_id
                ),
            CONSTRAINT CK_competitive_product_mappings_distinct_products
                CHECK (source_product_id <> competitor_product_id),
            CONSTRAINT CK_competitive_product_mappings_status
                CHECK (mapping_status IN ('candidate', 'confirmed', 'rejected', 'needs_review')),
            CONSTRAINT CK_competitive_product_mappings_confidence
                CHECK (confidence_score IS NULL OR confidence_score BETWEEN 0.0 AND 1.0),
            CONSTRAINT CK_competitive_product_mappings_reviewed_at
                CHECK (reviewed_at IS NULL OR reviewed_at >= created_at),
            CONSTRAINT CK_competitive_product_mappings_reviewer
                CHECK (reviewed_at IS NULL OR reviewed_by IS NOT NULL)
        );
    END;

    /* Family hierarchy and mapping-governance indexes. */
    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_families') AND name = N'IX_product_families_brand_lifecycle')
        CREATE INDEX IX_product_families_brand_lifecycle
            ON dbo.product_families (brand_id, lifecycle_status, display_order)
            INCLUDE (family_code, family_name, launch_year, discontinued_year);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_family_memberships') AND name = N'UX_product_family_memberships_confirmed_primary')
        CREATE UNIQUE INDEX UX_product_family_memberships_confirmed_primary
            ON dbo.product_family_memberships (product_id)
            WHERE membership_type = 'primary' AND mapping_status = 'confirmed';

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_family_memberships') AND name = N'IX_product_family_memberships_family_status')
        CREATE INDEX IX_product_family_memberships_family_status
            ON dbo.product_family_memberships (product_family_id, mapping_status)
            INCLUDE (product_id, membership_type, confidence_score, valid_from, valid_to);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_family_memberships') AND name = N'IX_product_family_memberships_status')
        CREATE INDEX IX_product_family_memberships_status
            ON dbo.product_family_memberships (mapping_status, mapped_at DESC)
            INCLUDE (product_id, product_family_id, membership_type, confidence_score);

    /* SKU identifiers, product drill-through, and lifecycle reporting indexes. */
    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_skus') AND name = N'UX_product_skus_product_model_number')
        CREATE UNIQUE INDEX UX_product_skus_product_model_number
            ON dbo.product_skus (product_id, model_number)
            WHERE model_number IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_skus') AND name = N'UX_product_skus_product_manufacturer_sku')
        CREATE UNIQUE INDEX UX_product_skus_product_manufacturer_sku
            ON dbo.product_skus (product_id, manufacturer_sku)
            WHERE manufacturer_sku IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_skus') AND name = N'UX_product_skus_gtin')
        CREATE UNIQUE INDEX UX_product_skus_gtin
            ON dbo.product_skus (gtin)
            WHERE gtin IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_skus') AND name = N'UX_product_skus_internal_sku')
        CREATE UNIQUE INDEX UX_product_skus_internal_sku
            ON dbo.product_skus (internal_sku)
            WHERE internal_sku IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_skus') AND name = N'IX_product_skus_product_lifecycle')
        CREATE INDEX IX_product_skus_product_lifecycle
            ON dbo.product_skus (product_id, lifecycle_status, is_currently_sold)
            INCLUDE (model_number, manufacturer_sku, gtin, internal_sku, variant_name);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_skus') AND name = N'IX_product_skus_model_number')
        CREATE INDEX IX_product_skus_model_number
            ON dbo.product_skus (model_number)
            INCLUDE (product_id, manufacturer_sku, lifecycle_status)
            WHERE model_number IS NOT NULL;

    /* Listing-to-SKU navigation and governance indexes. */
    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_listing_skus') AND name = N'UX_product_listing_skus_confirmed_primary')
        CREATE UNIQUE INDEX UX_product_listing_skus_confirmed_primary
            ON dbo.product_listing_skus (listing_id)
            WHERE is_primary = 1 AND mapping_status = 'confirmed';

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_listing_skus') AND name = N'IX_product_listing_skus_sku_source')
        CREATE INDEX IX_product_listing_skus_sku_source
            ON dbo.product_listing_skus (product_sku_id, source_id)
            INCLUDE (listing_id, product_id, is_primary, mapping_status, confidence_score);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_listing_skus') AND name = N'IX_product_listing_skus_status')
        CREATE INDEX IX_product_listing_skus_status
            ON dbo.product_listing_skus (mapping_status, mapped_at DESC)
            INCLUDE (listing_id, product_sku_id, product_id, source_id, confidence_score);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_listing_skus') AND name = N'IX_product_listing_skus_collection_run')
        CREATE INDEX IX_product_listing_skus_collection_run
            ON dbo.product_listing_skus (collection_run_id)
            INCLUDE (listing_id, product_sku_id, mapping_status)
            WHERE collection_run_id IS NOT NULL;

    /* Assessment history and recommendation-review indexes. */
    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.sku_performance_assessments') AND name = N'IX_sku_performance_assessments_sku_source')
        CREATE INDEX IX_sku_performance_assessments_sku_source
            ON dbo.sku_performance_assessments (product_sku_id, source_id, assessed_at DESC)
            INCLUDE (assessment_type, recommendation_status, historical_review_count, average_rating, aggregate_rating_impact);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.sku_performance_assessments') AND name = N'IX_sku_performance_assessments_recommendation')
        CREATE INDEX IX_sku_performance_assessments_recommendation
            ON dbo.sku_performance_assessments (recommendation_status, assessed_at DESC)
            INCLUDE (product_sku_id, source_id, assessment_type, is_currently_sold_assessed, is_still_receiving_reviews);

    /* Competitive lookup, forward comparison, reverse comparison, and review queues. */
    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.competitive_comparison_types') AND name = N'IX_competitive_comparison_types_active')
        CREATE INDEX IX_competitive_comparison_types_active
            ON dbo.competitive_comparison_types (is_active, comparison_type_name);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.competitive_product_mappings') AND name = N'IX_competitive_product_mappings_source')
        CREATE INDEX IX_competitive_product_mappings_source
            ON dbo.competitive_product_mappings (source_product_id, source_product_sku_id, mapping_status)
            INCLUDE (competitor_product_id, competitor_product_sku_id, comparison_type_id, confidence_score);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.competitive_product_mappings') AND name = N'IX_competitive_product_mappings_competitor')
        CREATE INDEX IX_competitive_product_mappings_competitor
            ON dbo.competitive_product_mappings (competitor_product_id, competitor_product_sku_id, mapping_status)
            INCLUDE (source_product_id, source_product_sku_id, comparison_type_id, confidence_score);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.competitive_product_mappings') AND name = N'IX_competitive_product_mappings_status')
        CREATE INDEX IX_competitive_product_mappings_status
            ON dbo.competitive_product_mappings (mapping_status, created_at DESC)
            INCLUDE (source_product_id, source_product_sku_id, competitor_product_id, competitor_product_sku_id, comparison_type_id, confidence_score);

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;

    THROW;
END CATCH;
