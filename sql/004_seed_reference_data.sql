/*
    Kidde Product & Competitive Intelligence Hub
    Migration: 004_seed_reference_data.sql
    Target: Microsoft Azure SQL Database / SQL Server (T-SQL)

    Seed policy
    -----------
    - Inserts stable V1 reference data only; no products, SKUs, listings, reviews,
      observations, assessments, or competitive product mappings are inserted.
    - Stable names/codes resolve identity keys; no identity value is hardcoded.
    - Existing rows are never updated. If a stable code/name already exists with
      conflicting governed values, the migration fails instead of overwriting it.
    - INSERT ... WHERE NOT EXISTS and unique constraints make normal reruns safe.
    - No URLs or unapproved future/confidential families are invented.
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

/* Verify only the prerequisite tables used by this seed migration. */
IF OBJECT_ID(N'dbo.brands', N'U') IS NULL
   OR OBJECT_ID(N'dbo.product_categories', N'U') IS NULL
   OR OBJECT_ID(N'dbo.data_sources', N'U') IS NULL
   OR OBJECT_ID(N'dbo.review_taxonomy_terms', N'U') IS NULL
   OR OBJECT_ID(N'dbo.product_families', N'U') IS NULL
   OR OBJECT_ID(N'dbo.competitive_comparison_types', N'U') IS NULL
BEGIN
    THROW 50004, 'Migration 004 requires reference tables created by migrations 001, 002, and 003.', 1;
END;

BEGIN TRY
    BEGIN TRANSACTION;

    /* Client/focal brand and approved primary competitors. */
    DECLARE @brand_seed TABLE
    (
        brand_name  NVARCHAR(200) NOT NULL PRIMARY KEY,
        brand_role  VARCHAR(20) NOT NULL
    );

    INSERT INTO @brand_seed (brand_name, brand_role)
    VALUES
        (N'Kidde',       'kidde'),
        (N'First Alert', 'competitor'),
        (N'USI',         'competitor'),
        (N'X-Sense',     'competitor');

    INSERT INTO dbo.brands (brand_name, brand_role, is_active)
    SELECT s.brand_name, s.brand_role, 1
    FROM @brand_seed AS s
    WHERE NOT EXISTS
    (
        SELECT 1
        FROM dbo.brands AS b
        WHERE b.brand_name = s.brand_name
    );

    /* Do not silently change an existing brand's governed focal/competitor role. */
    IF EXISTS
    (
        SELECT 1
        FROM @brand_seed AS s
        LEFT JOIN dbo.brands AS b
            ON b.brand_name = s.brand_name
        WHERE b.brand_id IS NULL OR b.brand_role <> s.brand_role
    )
    BEGIN
        THROW 50041, 'A seeded brand exists with a conflicting or missing brand_role.', 1;
    END;

    /*
       Broad product categories. Migration 001 has no category code/slug column,
       so category_name is the stable natural key for this seed set.
    */
    DECLARE @category_seed TABLE
    (
        category_name NVARCHAR(200) NOT NULL PRIMARY KEY,
        description   NVARCHAR(1000) NULL
    );

    INSERT INTO @category_seed (category_name, description)
    VALUES
        (N'Smoke Alarm',
         N'Standalone smoke detection and alarm products.'),
        (N'Carbon Monoxide Alarm',
         N'Standalone carbon monoxide detection and alarm products.'),
        (N'Smoke + Carbon Monoxide Combo Alarm',
         N'Combination smoke and carbon monoxide detection and alarm products.'),
        (N'Fire Extinguisher',
         N'Portable fire extinguisher products.'),
        (N'Fire Escape / Emergency Escape Product',
         N'Fire escape ladders and other emergency escape products.'),
        (N'Fire Blanket',
         N'Fire suppression blankets.'),
        (N'Accessory / Adapter',
         N'Accessories, adapters, mounting components, and related supporting products.'),
        (N'Other Safety Product',
         N'Other approved safety products not covered by a primary category.');

    INSERT INTO dbo.product_categories (category_name, description, is_active)
    SELECT s.category_name, s.description, 1
    FROM @category_seed AS s
    WHERE NOT EXISTS
    (
        SELECT 1
        FROM dbo.product_categories AS c
        WHERE c.category_name = s.category_name
    );

    /*
       Approved retail, manufacturer, and review-platform sources. The migration-001
       source_type constraint has no review-platform value, so Bazaarvoice uses
       'other'. Only Kidde.com is associated directly with a brand.
    */
    DECLARE @source_seed TABLE
    (
        source_name NVARCHAR(300) NOT NULL PRIMARY KEY,
        source_type VARCHAR(30) NOT NULL,
        brand_name  NVARCHAR(200) NULL
    );

    INSERT INTO @source_seed (source_name, source_type, brand_name)
    VALUES
        (N'Amazon',             'retailer',     NULL),
        (N'Home Depot US',      'retailer',     NULL),
        (N'Home Depot Canada',  'retailer',     NULL),
        (N'Lowe''s',            'retailer',     NULL),
        (N'Walmart',            'retailer',     NULL),
        (N'Target',             'retailer',     NULL),
        (N'Costco US',          'retailer',     NULL),
        (N'Costco Canada',      'retailer',     NULL),
        (N'Kidde.com',          'manufacturer', N'Kidde'),
        (N'Bazaarvoice',        'other',        NULL);

    INSERT INTO dbo.data_sources
    (
        source_name,
        source_type,
        brand_id,
        is_approved,
        is_active
    )
    SELECT
        s.source_name,
        s.source_type,
        b.brand_id,
        1,
        1
    FROM @source_seed AS s
    LEFT JOIN dbo.brands AS b
        ON b.brand_name = s.brand_name
    WHERE NOT EXISTS
    (
        SELECT 1
        FROM dbo.data_sources AS ds
        WHERE ds.source_name = s.source_name
    );

    /* Preserve existing source settings, but fail if the stable type conflicts. */
    IF EXISTS
    (
        SELECT 1
        FROM @source_seed AS s
        LEFT JOIN dbo.data_sources AS ds
            ON ds.source_name = s.source_name
        LEFT JOIN dbo.brands AS b
            ON b.brand_id = ds.brand_id
        WHERE ds.source_id IS NULL
           OR ds.source_type <> s.source_type
           OR (s.brand_name IS NOT NULL AND
               (b.brand_name IS NULL OR b.brand_name <> s.brand_name))
    )
    BEGIN
        THROW 50042, 'A seeded data source has a conflicting type or manufacturer brand.', 1;
    END;

    /*
       Approved Kidde families/generations. Years remain NULL because exact launch
       and discontinuation years were not supplied. display_order is presentation
       metadata only and does not imply chronology beyond the approved list.
    */
    DECLARE @family_seed TABLE
    (
        family_code       VARCHAR(150) NOT NULL PRIMARY KEY,
        family_name       NVARCHAR(300) NOT NULL UNIQUE,
        description       NVARCHAR(2000) NULL,
        lifecycle_status  VARCHAR(20) NOT NULL,
        display_order     INT NOT NULL
    );

    INSERT INTO @family_seed
    (
        family_code,
        family_name,
        description,
        lifecycle_status,
        display_order
    )
    VALUES
        ('legacy',
         N'Legacy',
         N'Older and pre-2024 Kidde smoke and combination products, including older ionization-sensing designs and the current installed base.',
         'legacy',
         10),
        ('iris_detect',
         N'Iris / Detect',
         N'Photoelectric-sensing generation designed around newer certification requirements; Iris and Detect are preserved in the canonical family name.',
         'current',
         20),
        ('tulip',
         N'Tulip',
         N'Newer certified, value-oriented generation reflecting ETL and UL-related product evolution.',
         'current',
         30),
        ('zinnia',
         N'Zinnia',
         N'Newer voice-alert smoke and combination alarm family.',
         'current',
         40),
        ('theo',
         N'Theo',
         N'Newer-generation carbon monoxide alarm family.',
         'current',
         50);

    DECLARE @kidde_brand_id INT;

    SELECT @kidde_brand_id = b.brand_id
    FROM dbo.brands AS b
    WHERE b.brand_name = N'Kidde';

    IF @kidde_brand_id IS NULL
    BEGIN
        THROW 50043, 'Kidde brand could not be resolved for product-family seeds.', 1;
    END;

    INSERT INTO dbo.product_families
    (
        brand_id,
        family_code,
        family_name,
        description,
        launch_year,
        discontinued_year,
        lifecycle_status,
        display_order
    )
    SELECT
        @kidde_brand_id,
        s.family_code,
        s.family_name,
        s.description,
        NULL,
        NULL,
        s.lifecycle_status,
        s.display_order
    FROM @family_seed AS s
    WHERE NOT EXISTS
    (
        SELECT 1
        FROM dbo.product_families AS pf
        WHERE pf.brand_id = @kidde_brand_id
          AND (pf.family_code = s.family_code OR pf.family_name = s.family_name)
    );

    /* Same name/different code (or vice versa) is a conflict, not a new family. */
    IF EXISTS
    (
        SELECT 1
        FROM @family_seed AS s
        LEFT JOIN dbo.product_families AS pf
            ON pf.brand_id = @kidde_brand_id
           AND pf.family_code = s.family_code
           AND pf.family_name = s.family_name
        WHERE pf.product_family_id IS NULL
           OR pf.lifecycle_status <> s.lifecycle_status
    )
    BEGIN
        THROW 50044, 'A Kidde family seed conflicts with an existing code, name, or lifecycle status.', 1;
    END;

    /*
       Shared controlled taxonomy. The same term can later be assigned as a theme,
       purchase_driver, strength, or weakness through review_term_assignments.
       Positive concepts are separate only when they add meaning beyond a broad
       theme (for example, Easy Installation versus Installation / Setup).
    */
    DECLARE @taxonomy_seed TABLE
    (
        term_code   VARCHAR(150) NOT NULL PRIMARY KEY,
        term_name   NVARCHAR(300) NOT NULL UNIQUE,
        term_group  NVARCHAR(200) NULL,
        description NVARCHAR(2000) NULL
    );

    INSERT INTO @taxonomy_seed (term_code, term_name, term_group, description)
    VALUES
        ('installation_setup',
         N'Installation / Setup',
         N'Installation and Support',
         N'Installation, mounting, activation, pairing, and initial setup experience.'),
        ('battery_life',
         N'Battery Life',
         N'Power and Product Life',
         N'Battery longevity, replacement frequency, low-battery behavior, and battery expectations.'),
        ('brand_trust_reliability',
         N'Brand Trust / Reliability',
         N'Trust and Sentiment',
         N'Customer trust in the brand and perceptions of product dependability or reliability.'),
        ('peace_of_mind',
         N'Peace of Mind',
         N'Trust and Sentiment',
         N'Confidence, reassurance, and perceived household safety.'),
        ('false_nuisance_alarm',
         N'False / Nuisance Alarm',
         N'Alarm Performance',
         N'Unwanted, unexplained, or nuisance alarm activations.'),
        ('premature_failure',
         N'Premature Failure',
         N'Power and Product Life',
         N'Product failure or replacement earlier than reasonably expected.'),
        ('bright_led_light',
         N'Bright LED Light',
         N'Product Experience',
         N'Concerns or feedback about indicator-light brightness, especially in sleeping areas.'),
        ('troubleshooting_information_gap',
         N'Troubleshooting / Information Gap',
         N'Installation and Support',
         N'Difficulty diagnosing behavior or finding clear instructions and support information.'),
        ('product_placement',
         N'Product Placement',
         N'Installation and Support',
         N'Feedback about recommended location, room placement, spacing, or environmental suitability.'),
        ('professional_installer_feedback',
         N'Professional / Installer Feedback',
         N'Installation and Support',
         N'Feedback supplied by electricians, contractors, property professionals, or other installers.'),
        ('alarm_experience',
         N'Alarm Experience',
         N'Alarm Performance',
         N'Alarm audibility, alerts, silencing, test behavior, and overall alarm interaction.'),
        ('product_features',
         N'Product Features',
         N'Features and Connectivity',
         N'General feedback about capabilities, functions, and feature usefulness.'),
        ('packaging_fulfillment',
         N'Packaging / Fulfillment',
         N'Commerce and Value',
         N'Packaging quality, shipping condition, completeness, and order fulfillment.'),
        ('manufacturing_age',
         N'Manufacturing Age',
         N'Power and Product Life',
         N'Feedback about manufacturing date, shelf age, remaining service life, or product freshness.'),
        ('value_price',
         N'Value / Price',
         N'Commerce and Value',
         N'Price, affordability, perceived value, and value for money.'),
        ('easy_installation',
         N'Easy Installation',
         N'Installation and Support',
         N'Ease of installation or setup as a positive product strength or purchase driver.'),
        ('voice_alerts',
         N'Voice Alerts',
         N'Features and Connectivity',
         N'Voice warnings, spoken status information, or location-specific voice alerts.'),
        ('wifi_connectivity',
         N'Wi-Fi Connectivity',
         N'Features and Connectivity',
         N'Wi-Fi setup, connected functionality, remote awareness, and related purchase motivation.'),
        ('interconnect_capability',
         N'Interconnect Capability',
         N'Features and Connectivity',
         N'Wired or wireless interconnection between alarms and related purchase motivation.'),
        ('long_battery_life',
         N'Long Battery Life',
         N'Power and Product Life',
         N'Long battery life as a positive product strength or purchase driver.'),
        ('product_design',
         N'Product Design',
         N'Product Experience',
         N'Physical design, appearance, form factor, controls, and perceived design quality.');

    INSERT INTO dbo.review_taxonomy_terms
    (
        term_code,
        term_name,
        term_group,
        description,
        origin_type,
        governance_status,
        canonical_term_id,
        is_active,
        discovered_at,
        approved_at
    )
    SELECT
        s.term_code,
        s.term_name,
        s.term_group,
        s.description,
        'established',
        'approved',
        NULL,
        1,
        NULL,
        NULL
    FROM @taxonomy_seed AS s
    WHERE NOT EXISTS
    (
        SELECT 1
        FROM dbo.review_taxonomy_terms AS t
        WHERE t.term_code = s.term_code OR t.term_name = s.term_name
    );

    IF EXISTS
    (
        SELECT 1
        FROM @taxonomy_seed AS s
        LEFT JOIN dbo.review_taxonomy_terms AS t
            ON t.term_code = s.term_code
           AND t.term_name = s.term_name
        WHERE t.taxonomy_term_id IS NULL
           OR t.origin_type <> 'established'
           OR t.governance_status <> 'approved'
    )
    BEGIN
        THROW 50045, 'A controlled taxonomy seed conflicts with an existing code, name, origin, or governance status.', 1;
    END;

    /* Flexible comparison-type lookup; product mappings are deliberately not seeded. */
    DECLARE @comparison_type_seed TABLE
    (
        comparison_type_code VARCHAR(100) NOT NULL PRIMARY KEY,
        comparison_type_name NVARCHAR(300) NOT NULL UNIQUE,
        description          NVARCHAR(2000) NULL
    );

    INSERT INTO @comparison_type_seed
    (
        comparison_type_code,
        comparison_type_name,
        description
    )
    VALUES
        ('direct_equivalent',
         N'Direct Equivalent',
         N'An apples-to-apples product or SKU serving substantially the same use case and feature set.'),
        ('closest_comparable',
         N'Closest Comparable',
         N'The nearest practical comparison when no direct equivalent is available.'),
        ('feature_competitor',
         N'Feature Competitor',
         N'A product or SKU compared because of an overlapping or differentiating feature set.'),
        ('price_tier_competitor',
         N'Price-Tier Competitor',
         N'A product or SKU competing in a similar price tier or value position.');

    INSERT INTO dbo.competitive_comparison_types
    (
        comparison_type_code,
        comparison_type_name,
        description,
        is_active
    )
    SELECT
        s.comparison_type_code,
        s.comparison_type_name,
        s.description,
        1
    FROM @comparison_type_seed AS s
    WHERE NOT EXISTS
    (
        SELECT 1
        FROM dbo.competitive_comparison_types AS ct
        WHERE ct.comparison_type_code = s.comparison_type_code
           OR ct.comparison_type_name = s.comparison_type_name
    );

    IF EXISTS
    (
        SELECT 1
        FROM @comparison_type_seed AS s
        LEFT JOIN dbo.competitive_comparison_types AS ct
            ON ct.comparison_type_code = s.comparison_type_code
           AND ct.comparison_type_name = s.comparison_type_name
        WHERE ct.comparison_type_id IS NULL
    )
    BEGIN
        THROW 50046, 'A comparison-type seed conflicts with an existing code or name.', 1;
    END;

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;

    THROW;
END CATCH;
