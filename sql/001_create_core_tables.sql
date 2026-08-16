/*
    Kidde Product & Competitive Intelligence Hub
    Migration: 001_create_core_tables.sql
    Target: Microsoft Azure SQL Database / SQL Server (T-SQL)

    V1 design notes
    ---------------
    - Products are canonical records. Product listings represent the same product
      as published by a manufacturer, retailer, or other approved data source.
    - Price and rating/review data are append-only observations so history is
      preserved for trend and competitive analysis.
    - All application timestamps are UTC DATETIME2 values. Defaults use
      SYSUTCDATETIME(); applications are responsible for advancing updated_at.
    - CREATE statements are guarded so this script can be rerun safely during
      early development. This is not a substitute for later incremental migrations.
    - No database, schema, or login is created by this script. Objects are created
      in dbo in the database selected by the migration runner.
*/

SET NOCOUNT ON;
SET XACT_ABORT ON;
/* Required SET options for indexes/unique constraints on computed columns. */
SET ANSI_NULLS ON;
SET ANSI_PADDING ON;
SET ANSI_WARNINGS ON;
SET ARITHABORT ON;
SET CONCAT_NULL_YIELDS_NULL ON;
SET QUOTED_IDENTIFIER ON;
SET NUMERIC_ROUNDABORT OFF;

BEGIN TRY
    BEGIN TRANSACTION;

    /* Brand dimension. brand_role makes Kidde-versus-competitor filtering explicit. */
    IF OBJECT_ID(N'dbo.brands', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.brands
        (
            brand_id            INT IDENTITY(1,1) NOT NULL,
            brand_name          NVARCHAR(200) NOT NULL,
            brand_role          VARCHAR(20) NOT NULL
                CONSTRAINT DF_brands_brand_role DEFAULT ('competitor'),
            website_url         NVARCHAR(2048) NULL,
            is_active           BIT NOT NULL CONSTRAINT DF_brands_is_active DEFAULT (1),
            created_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_brands_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_brands_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_brands PRIMARY KEY CLUSTERED (brand_id),
            CONSTRAINT UQ_brands_brand_name UNIQUE (brand_name),
            CONSTRAINT CK_brands_brand_role
                CHECK (brand_role IN ('kidde', 'competitor', 'other'))
        );
    END;

    /* Simple category dimension for stable grouping in reporting. */
    IF OBJECT_ID(N'dbo.product_categories', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.product_categories
        (
            category_id         INT IDENTITY(1,1) NOT NULL,
            category_name       NVARCHAR(200) NOT NULL,
            description         NVARCHAR(1000) NULL,
            is_active           BIT NOT NULL
                CONSTRAINT DF_product_categories_is_active DEFAULT (1),
            created_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_categories_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_categories_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_product_categories PRIMARY KEY CLUSTERED (category_id),
            CONSTRAINT UQ_product_categories_category_name UNIQUE (category_name)
        );
    END;

    /* Canonical product record, independent of any one retailer or source. */
    IF OBJECT_ID(N'dbo.products', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.products
        (
            product_id          BIGINT IDENTITY(1,1) NOT NULL,
            brand_id            INT NOT NULL,
            category_id         INT NOT NULL,
            product_name        NVARCHAR(500) NOT NULL,
            model_number        NVARCHAR(200) NULL,
            description         NVARCHAR(MAX) NULL,
            product_url         NVARCHAR(2048) NULL,
            image_url           NVARCHAR(2048) NULL,
            lifecycle_status    VARCHAR(20) NOT NULL
                CONSTRAINT DF_products_lifecycle_status DEFAULT ('unknown'),
            created_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_products_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_products_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_products PRIMARY KEY CLUSTERED (product_id),
            CONSTRAINT FK_products_brands FOREIGN KEY (brand_id)
                REFERENCES dbo.brands (brand_id),
            CONSTRAINT FK_products_product_categories FOREIGN KEY (category_id)
                REFERENCES dbo.product_categories (category_id),
            CONSTRAINT CK_products_lifecycle_status
                CHECK (lifecycle_status IN ('active', 'discontinued', 'unknown'))
        );
    END;

    /*
       Manufacturer sites, retailers, and other approved product-data providers.
       brand_id is optional and normally populated only for manufacturer sources.
    */
    IF OBJECT_ID(N'dbo.data_sources', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.data_sources
        (
            source_id           INT IDENTITY(1,1) NOT NULL,
            source_name         NVARCHAR(300) NOT NULL,
            source_type         VARCHAR(30) NOT NULL,
            brand_id            INT NULL,
            base_url            NVARCHAR(2048) NULL,
            is_approved         BIT NOT NULL
                CONSTRAINT DF_data_sources_is_approved DEFAULT (0),
            is_active           BIT NOT NULL
                CONSTRAINT DF_data_sources_is_active DEFAULT (1),
            created_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_data_sources_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_data_sources_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_data_sources PRIMARY KEY CLUSTERED (source_id),
            CONSTRAINT UQ_data_sources_source_name UNIQUE (source_name),
            CONSTRAINT FK_data_sources_brands FOREIGN KEY (brand_id)
                REFERENCES dbo.brands (brand_id),
            CONSTRAINT CK_data_sources_source_type
                CHECK (source_type IN ('manufacturer', 'retailer', 'other'))
        );
    END;

    /*
       One execution of a collector for one source. started_at is the effective
       run timestamp; created_at/updated_at audit changes to the run record itself.
    */
    IF OBJECT_ID(N'dbo.collection_runs', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.collection_runs
        (
            collection_run_id   BIGINT IDENTITY(1,1) NOT NULL,
            source_id           INT NOT NULL,
            collector_name      NVARCHAR(200) NOT NULL,
            collector_version   NVARCHAR(100) NULL,
            run_status          VARCHAR(20) NOT NULL
                CONSTRAINT DF_collection_runs_run_status DEFAULT ('running'),
            started_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_collection_runs_started_at DEFAULT (SYSUTCDATETIME()),
            completed_at        DATETIME2(3) NULL,
            records_processed   INT NOT NULL
                CONSTRAINT DF_collection_runs_records_processed DEFAULT (0),
            records_succeeded   INT NOT NULL
                CONSTRAINT DF_collection_runs_records_succeeded DEFAULT (0),
            records_failed      INT NOT NULL
                CONSTRAINT DF_collection_runs_records_failed DEFAULT (0),
            error_message       NVARCHAR(MAX) NULL,
            created_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_collection_runs_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_collection_runs_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_collection_runs PRIMARY KEY CLUSTERED (collection_run_id),
            CONSTRAINT FK_collection_runs_data_sources FOREIGN KEY (source_id)
                REFERENCES dbo.data_sources (source_id),
            CONSTRAINT CK_collection_runs_run_status
                CHECK (run_status IN ('running', 'succeeded', 'partial', 'failed', 'cancelled')),
            CONSTRAINT CK_collection_runs_record_counts
                CHECK (records_processed >= 0 AND records_succeeded >= 0 AND records_failed >= 0),
            CONSTRAINT CK_collection_runs_completed_at
                CHECK (completed_at IS NULL OR completed_at >= started_at)
        );
    END;

    /* Source-specific representation of a canonical product. */
    IF OBJECT_ID(N'dbo.product_listings', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.product_listings
        (
            listing_id          BIGINT IDENTITY(1,1) NOT NULL,
            product_id          BIGINT NOT NULL,
            source_id           INT NOT NULL,
            source_product_id   NVARCHAR(300) NULL,
            listing_url         NVARCHAR(2048) NOT NULL,
            /* Hash permits URL deduplication without exceeding SQL Server's index key limit. */
            listing_url_hash    AS CONVERT(BINARY(32), HASHBYTES('SHA2_256', listing_url)) PERSISTED,
            listing_title       NVARCHAR(1000) NULL,
            availability_status VARCHAR(30) NOT NULL
                CONSTRAINT DF_product_listings_availability_status DEFAULT ('unknown'),
            first_seen_at       DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_listings_first_seen_at DEFAULT (SYSUTCDATETIME()),
            last_seen_at        DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_listings_last_seen_at DEFAULT (SYSUTCDATETIME()),
            created_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_listings_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at          DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_listings_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_product_listings PRIMARY KEY CLUSTERED (listing_id),
            CONSTRAINT FK_product_listings_products FOREIGN KEY (product_id)
                REFERENCES dbo.products (product_id),
            CONSTRAINT FK_product_listings_data_sources FOREIGN KEY (source_id)
                REFERENCES dbo.data_sources (source_id),
            CONSTRAINT UQ_product_listings_source_url_hash UNIQUE (source_id, listing_url_hash),
            /* Candidate key supports a composite FK from sourced specifications. */
            CONSTRAINT UQ_product_listings_listing_product_source
                UNIQUE (listing_id, product_id, source_id),
            CONSTRAINT CK_product_listings_availability_status
                CHECK (availability_status IN
                    ('in_stock', 'out_of_stock', 'limited', 'preorder', 'discontinued', 'unknown')),
            CONSTRAINT CK_product_listings_seen_at
                CHECK (last_seen_at >= first_seen_at)
        );
    END;

    /*
       Reusable specification vocabulary. category_id may scope similarly named
       specifications by category; NULL represents a cross-category definition.
    */
    IF OBJECT_ID(N'dbo.specification_definitions', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.specification_definitions
        (
            specification_definition_id INT IDENTITY(1,1) NOT NULL,
            category_id                 INT NULL,
            specification_name          NVARCHAR(300) NOT NULL,
            display_name                NVARCHAR(300) NOT NULL,
            value_type                  VARCHAR(20) NOT NULL
                CONSTRAINT DF_specification_definitions_value_type DEFAULT ('text'),
            default_unit                NVARCHAR(100) NULL,
            created_at                  DATETIME2(3) NOT NULL
                CONSTRAINT DF_specification_definitions_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at                  DATETIME2(3) NOT NULL
                CONSTRAINT DF_specification_definitions_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_specification_definitions
                PRIMARY KEY CLUSTERED (specification_definition_id),
            CONSTRAINT FK_specification_definitions_product_categories
                FOREIGN KEY (category_id) REFERENCES dbo.product_categories (category_id),
            CONSTRAINT CK_specification_definitions_value_type
                CHECK (value_type IN ('text', 'number', 'boolean', 'date'))
        );
    END;

    /*
       Sourced specification assertions. spec_value preserves the source text;
       numeric_value provides an optional analysis-ready number without losing it.
       listing_id is optional because some approved sources may not have a listing.
    */
    IF OBJECT_ID(N'dbo.product_specifications', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.product_specifications
        (
            product_specification_id    BIGINT IDENTITY(1,1) NOT NULL,
            product_id                  BIGINT NOT NULL,
            specification_definition_id INT NOT NULL,
            source_id                   INT NOT NULL,
            listing_id                  BIGINT NULL,
            spec_value                  NVARCHAR(2000) NOT NULL,
            numeric_value               DECIMAL(38,10) NULL,
            unit                         NVARCHAR(100) NULL,
            source_url                   NVARCHAR(2048) NULL,
            observed_at                  DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_specifications_observed_at DEFAULT (SYSUTCDATETIME()),
            collection_run_id            BIGINT NULL,
            created_at                   DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_specifications_created_at DEFAULT (SYSUTCDATETIME()),
            updated_at                   DATETIME2(3) NOT NULL
                CONSTRAINT DF_product_specifications_updated_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_product_specifications
                PRIMARY KEY CLUSTERED (product_specification_id),
            CONSTRAINT FK_product_specifications_products FOREIGN KEY (product_id)
                REFERENCES dbo.products (product_id),
            CONSTRAINT FK_product_specifications_definitions
                FOREIGN KEY (specification_definition_id)
                REFERENCES dbo.specification_definitions (specification_definition_id),
            CONSTRAINT FK_product_specifications_data_sources FOREIGN KEY (source_id)
                REFERENCES dbo.data_sources (source_id),
            CONSTRAINT FK_product_specifications_product_listings
                FOREIGN KEY (listing_id, product_id, source_id)
                REFERENCES dbo.product_listings (listing_id, product_id, source_id),
            CONSTRAINT FK_product_specifications_collection_runs FOREIGN KEY (collection_run_id)
                REFERENCES dbo.collection_runs (collection_run_id)
        );
    END;

    /* Append-only listing price history. */
    IF OBJECT_ID(N'dbo.price_observations', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.price_observations
        (
            price_observation_id BIGINT IDENTITY(1,1) NOT NULL,
            listing_id           BIGINT NOT NULL,
            price                 DECIMAL(19,4) NOT NULL,
            original_price        DECIMAL(19,4) NULL,
            currency_code         CHAR(3) NOT NULL CONSTRAINT DF_price_observations_currency DEFAULT ('USD'),
            observed_at           DATETIME2(3) NOT NULL
                CONSTRAINT DF_price_observations_observed_at DEFAULT (SYSUTCDATETIME()),
            collection_run_id     BIGINT NULL,
            created_at            DATETIME2(3) NOT NULL
                CONSTRAINT DF_price_observations_created_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_price_observations PRIMARY KEY CLUSTERED (price_observation_id),
            CONSTRAINT FK_price_observations_product_listings FOREIGN KEY (listing_id)
                REFERENCES dbo.product_listings (listing_id),
            CONSTRAINT FK_price_observations_collection_runs FOREIGN KEY (collection_run_id)
                REFERENCES dbo.collection_runs (collection_run_id),
            CONSTRAINT CK_price_observations_price CHECK (price >= 0),
            CONSTRAINT CK_price_observations_original_price
                CHECK (original_price IS NULL OR original_price >= 0),
            CONSTRAINT CK_price_observations_currency_code
                CHECK (currency_code COLLATE Latin1_General_100_BIN2 NOT LIKE '%[^A-Z]%')
        );
    END;

    /* Append-only rating and aggregate review-count history. */
    IF OBJECT_ID(N'dbo.rating_review_observations', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.rating_review_observations
        (
            rating_review_observation_id BIGINT IDENTITY(1,1) NOT NULL,
            listing_id                   BIGINT NOT NULL,
            rating                       DECIMAL(5,2) NULL,
            rating_scale                 DECIMAL(5,2) NOT NULL
                CONSTRAINT DF_rating_review_observations_rating_scale DEFAULT (5.00),
            review_count                 BIGINT NULL,
            observed_at                  DATETIME2(3) NOT NULL
                CONSTRAINT DF_rating_review_observations_observed_at DEFAULT (SYSUTCDATETIME()),
            collection_run_id            BIGINT NULL,
            created_at                   DATETIME2(3) NOT NULL
                CONSTRAINT DF_rating_review_observations_created_at DEFAULT (SYSUTCDATETIME()),

            CONSTRAINT PK_rating_review_observations
                PRIMARY KEY CLUSTERED (rating_review_observation_id),
            CONSTRAINT FK_rating_review_observations_product_listings FOREIGN KEY (listing_id)
                REFERENCES dbo.product_listings (listing_id),
            CONSTRAINT FK_rating_review_observations_collection_runs FOREIGN KEY (collection_run_id)
                REFERENCES dbo.collection_runs (collection_run_id),
            CONSTRAINT CK_rating_review_observations_values
                CHECK
                (
                    rating_scale > 0
                    AND (rating IS NULL OR (rating >= 0 AND rating <= rating_scale))
                    AND (review_count IS NULL OR review_count >= 0)
                    AND (rating IS NOT NULL OR review_count IS NOT NULL)
                )
        );
    END;

    /* Lookup and reporting indexes. Guard each index for development reruns. */
    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.products') AND name = N'IX_products_brand_category')
        CREATE INDEX IX_products_brand_category
            ON dbo.products (brand_id, category_id, lifecycle_status)
            INCLUDE (product_name, model_number);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.products') AND name = N'IX_products_brand_model_number')
        CREATE INDEX IX_products_brand_model_number
            ON dbo.products (brand_id, model_number)
            INCLUDE (product_name, category_id)
            WHERE model_number IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.data_sources') AND name = N'IX_data_sources_type_active')
        CREATE INDEX IX_data_sources_type_active
            ON dbo.data_sources (source_type, is_active, is_approved);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.collection_runs') AND name = N'IX_collection_runs_source_started_at')
        CREATE INDEX IX_collection_runs_source_started_at
            ON dbo.collection_runs (source_id, started_at DESC)
            INCLUDE (run_status, records_processed, records_succeeded, records_failed);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_listings') AND name = N'IX_product_listings_product_source')
        CREATE INDEX IX_product_listings_product_source
            ON dbo.product_listings (product_id, source_id)
            INCLUDE (availability_status, source_product_id, last_seen_at);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_listings') AND name = N'IX_product_listings_source_product_id')
        CREATE INDEX IX_product_listings_source_product_id
            ON dbo.product_listings (source_id, source_product_id)
            INCLUDE (product_id, listing_url)
            WHERE source_product_id IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.specification_definitions') AND name = N'UX_specification_definitions_category_name')
        CREATE UNIQUE INDEX UX_specification_definitions_category_name
            ON dbo.specification_definitions (category_id, specification_name)
            WHERE category_id IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.specification_definitions') AND name = N'UX_specification_definitions_global_name')
        CREATE UNIQUE INDEX UX_specification_definitions_global_name
            ON dbo.specification_definitions (specification_name)
            WHERE category_id IS NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_specifications') AND name = N'IX_product_specifications_product_definition')
        CREATE INDEX IX_product_specifications_product_definition
            ON dbo.product_specifications (product_id, specification_definition_id, observed_at DESC)
            INCLUDE (spec_value, numeric_value, unit, source_id, listing_id);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_specifications') AND name = N'IX_product_specifications_source')
        CREATE INDEX IX_product_specifications_source
            ON dbo.product_specifications (source_id, observed_at DESC)
            INCLUDE (product_id, specification_definition_id, collection_run_id);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.product_specifications') AND name = N'IX_product_specifications_collection_run')
        CREATE INDEX IX_product_specifications_collection_run
            ON dbo.product_specifications (collection_run_id)
            INCLUDE (product_id, source_id, specification_definition_id)
            WHERE collection_run_id IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.price_observations') AND name = N'IX_price_observations_listing_observed_at')
        CREATE INDEX IX_price_observations_listing_observed_at
            ON dbo.price_observations (listing_id, observed_at DESC)
            INCLUDE (price, original_price, currency_code, collection_run_id);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.price_observations') AND name = N'IX_price_observations_observed_at')
        CREATE INDEX IX_price_observations_observed_at
            ON dbo.price_observations (observed_at DESC)
            INCLUDE (listing_id, price, original_price, currency_code);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.price_observations') AND name = N'IX_price_observations_collection_run')
        CREATE INDEX IX_price_observations_collection_run
            ON dbo.price_observations (collection_run_id)
            INCLUDE (listing_id, observed_at, price)
            WHERE collection_run_id IS NOT NULL;

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.rating_review_observations') AND name = N'IX_rating_review_observations_listing_observed_at')
        CREATE INDEX IX_rating_review_observations_listing_observed_at
            ON dbo.rating_review_observations (listing_id, observed_at DESC)
            INCLUDE (rating, rating_scale, review_count, collection_run_id);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.rating_review_observations') AND name = N'IX_rating_review_observations_observed_at')
        CREATE INDEX IX_rating_review_observations_observed_at
            ON dbo.rating_review_observations (observed_at DESC)
            INCLUDE (listing_id, rating, rating_scale, review_count);

    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.rating_review_observations') AND name = N'IX_rating_review_observations_collection_run')
        CREATE INDEX IX_rating_review_observations_collection_run
            ON dbo.rating_review_observations (collection_run_id)
            INCLUDE (listing_id, observed_at, rating, review_count)
            WHERE collection_run_id IS NOT NULL;

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;

    THROW;
END CATCH;
