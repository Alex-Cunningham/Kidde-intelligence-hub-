/*
    Kidde Product & Competitive Intelligence Hub
    Migration: 006_power_bi_serving_views.sql
    Target: Microsoft Azure SQL Database / SQL Server (T-SQL)

    Additive Power BI V1 serving contract. Views are created through
    sp_executesql because CREATE OR ALTER VIEW must be compiled in its own batch
    while the Python migration path executes this file with cursor.execute(sql).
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

IF OBJECT_ID(N'dbo.product_skus', N'U') IS NULL
   OR OBJECT_ID(N'dbo.product_listing_skus', N'U') IS NULL
   OR OBJECT_ID(N'dbo.review_sku_mappings', N'U') IS NULL
   OR OBJECT_ID(N'dbo.calculated_metrics', N'U') IS NULL
   OR OBJECT_ID(N'dbo.intelligence_signal_evidence', N'U') IS NULL
   OR COL_LENGTH(N'dbo.reviews', N'rating_evidence_type') IS NULL
   OR COL_LENGTH(N'dbo.intelligence_signals', N'signal_key') IS NULL
BEGIN
    THROW 50006, 'Migration 006 requires migrations 001-005.', 1;
END;

BEGIN TRY
    BEGIN TRANSACTION;

    /* Grain: one row per canonical product SKU. Stable key: product_sku_id. */
    EXEC sys.sp_executesql N'
    CREATE OR ALTER VIEW dbo.vw_product_sku_master
    AS
    SELECT
        ps.product_sku_id,
        ps.product_sku_id AS sku_id,
        p.product_id,
        b.brand_id,
        b.brand_name AS brand,
        p.product_name,
        COALESCE(ps.model_number, p.model_number) AS canonical_model_number,
        ps.manufacturer_sku,
        ps.gtin,
        ps.internal_sku,
        pc.category_id,
        pc.category_name AS category,
        family.product_family_id,
        family.family_code,
        family.family_name,
        family.family_mapping_status,
        family.family_membership_type,
        p.lifecycle_status AS product_lifecycle_status,
        ps.lifecycle_status AS sku_lifecycle_status,
        ps.is_currently_sold,
        ps.is_active_record AS sku_is_active,
        b.is_active AS brand_is_active,
        pc.is_active AS category_is_active,
        p.created_at AS product_created_at_utc,
        p.updated_at AS product_updated_at_utc,
        ps.created_at AS sku_created_at_utc,
        ps.updated_at AS sku_updated_at_utc,
        CAST(''observed_product_identity'' AS VARCHAR(40)) AS evidence_layer
    FROM dbo.product_skus AS ps
    INNER JOIN dbo.products AS p ON p.product_id = ps.product_id
    INNER JOIN dbo.brands AS b ON b.brand_id = p.brand_id
    INNER JOIN dbo.product_categories AS pc ON pc.category_id = p.category_id
    OUTER APPLY
    (
        SELECT TOP (1)
            pf.product_family_id,
            pf.family_code,
            pf.family_name,
            pfm.mapping_status AS family_mapping_status,
            pfm.membership_type AS family_membership_type
        FROM dbo.product_family_memberships AS pfm
        INNER JOIN dbo.product_families AS pf
            ON pf.product_family_id = pfm.product_family_id
        WHERE pfm.product_id = p.product_id
          AND pfm.mapping_status = ''confirmed''
        ORDER BY
            CASE WHEN pfm.membership_type = ''primary'' THEN 0 ELSE 1 END,
            pfm.confidence_score DESC,
            pfm.product_family_membership_id
    ) AS family;';

    /* Grain: one row per retailer/source listing. Stable key: listing_id. */
    EXEC sys.sp_executesql N'
    CREATE OR ALTER VIEW dbo.vw_product_listing_current
    AS
    SELECT
        pl.listing_id,
        pl.product_id,
        sku.product_sku_id,
        sku.product_sku_id AS sku_id,
        p.brand_id,
        b.brand_name AS brand,
        p.product_name,
        COALESCE(sku.model_number, p.model_number) AS canonical_model_number,
        sku.manufacturer_sku,
        p.category_id,
        pc.category_name AS category,
        ds.source_id,
        ds.source_name AS source_retailer,
        ds.source_type,
        pl.source_product_id,
        pl.listing_title,
        pl.listing_url AS product_url,
        pl.availability_status,
        pl.first_seen_at AS listing_first_seen_at_utc,
        pl.last_seen_at AS listing_last_seen_at_utc,
        price.price_observation_id,
        price.price AS current_price,
        price.original_price AS current_original_price,
        price.currency_code,
        CASE WHEN price.price_observation_id IS NOT NULL
             THEN ''source_observed'' END AS price_evidence_type,
        price.observed_at AS latest_price_observed_at_utc,
        rating.rating_review_observation_id,
        rating.rating AS current_aggregate_rating,
        rating.rating_scale AS aggregate_rating_scale,
        rating.review_count AS current_retailer_aggregate_review_count,
        CASE WHEN rating.rating_review_observation_id IS NOT NULL
             THEN ''source_observed'' END AS aggregate_rating_evidence_type,
        CASE WHEN rating.rating_review_observation_id IS NOT NULL
             THEN ''source_observed_aggregate'' END AS retailer_review_count_evidence_type,
        rating.observed_at AS latest_rating_review_observed_at_utc,
        pl.updated_at AS listing_updated_at_utc
    FROM dbo.product_listings AS pl
    INNER JOIN dbo.products AS p ON p.product_id = pl.product_id
    INNER JOIN dbo.brands AS b ON b.brand_id = p.brand_id
    INNER JOIN dbo.product_categories AS pc ON pc.category_id = p.category_id
    INNER JOIN dbo.data_sources AS ds ON ds.source_id = pl.source_id
    OUTER APPLY
    (
        SELECT TOP (1)
            ps.product_sku_id,
            ps.model_number,
            ps.manufacturer_sku
        FROM dbo.product_listing_skus AS pls
        INNER JOIN dbo.product_skus AS ps
            ON ps.product_sku_id = pls.product_sku_id
           AND ps.product_id = pls.product_id
        WHERE pls.listing_id = pl.listing_id
          AND pls.product_id = pl.product_id
          AND pls.mapping_status = ''confirmed''
        ORDER BY pls.is_primary DESC, pls.confidence_score DESC,
                 pls.product_sku_id
    ) AS sku
    OUTER APPLY
    (
        SELECT TOP (1)
            po.price_observation_id,
            po.price,
            po.original_price,
            po.currency_code,
            po.observed_at
        FROM dbo.price_observations AS po
        WHERE po.listing_id = pl.listing_id
        ORDER BY po.observed_at DESC, po.price_observation_id DESC
    ) AS price
    OUTER APPLY
    (
        SELECT TOP (1)
            rro.rating_review_observation_id,
            rro.rating,
            rro.rating_scale,
            rro.review_count,
            rro.observed_at
        FROM dbo.rating_review_observations AS rro
        WHERE rro.listing_id = pl.listing_id
        ORDER BY rro.observed_at DESC,
                 rro.rating_review_observation_id DESC
    ) AS rating;';

    /* Grain: one row per governed captured review. Stable key: review_id. */
    EXEC sys.sp_executesql N'
    CREATE OR ALTER VIEW dbo.vw_review_evidence
    AS
    SELECT
        r.review_id,
        JSON_VALUE(r.raw_metadata_json, ''$.dataset_review_id'') AS dataset_review_id,
        JSON_VALUE(r.raw_metadata_json, ''$.evidence_origin'') AS dataset_origin,
        JSON_VALUE(r.raw_metadata_json, ''$.panel_pair_id'') AS matched_pair_identity,
        r.listing_id,
        rsm.product_sku_id,
        rsm.product_sku_id AS sku_id,
        ps.product_id,
        b.brand_id,
        b.brand_name AS brand,
        p.product_name,
        COALESCE(ps.model_number, p.model_number) AS canonical_model_number,
        ps.manufacturer_sku,
        pc.category_id,
        pc.category_name AS category,
        ds.source_id,
        ds.source_name AS source_retailer,
        JSON_VALUE(r.raw_metadata_json, ''$.retailer'') AS retailer_label,
        JSON_VALUE(r.raw_metadata_json, ''$.original_source'') AS source_domain,
        r.source_product_reference,
        r.review_url,
        r.review_date,
        r.collected_at AS captured_at_utc,
        r.star_rating AS captured_review_rating,
        r.rating_scale,
        r.rating_evidence_type,
        r.rating_evidence_notes,
        r.review_title,
        r.review_text,
        r.reviewer_display_name,
        r.is_incentivized,
        r.is_verified_purchase,
        rsm.mapping_status AS sku_mapping_status,
        rsm.confidence_score AS sku_mapping_confidence,
        rsm.mapping_rationale,
        ra.review_analysis_id,
        ra.overall_sentiment AS deterministic_sentiment,
        ra.sentiment_score,
        ra.sentiment_confidence,
        ra.issue_severity,
        ra.provider_identifier AS analysis_provider,
        ra.model_identifier AS analysis_model,
        ra.analysis_version,
        ra.analyzed_at AS analyzed_at_utc,
        themes.theme_assignment_count,
        themes.theme_codes,
        themes.theme_names,
        r.created_at AS review_created_at_utc,
        r.updated_at AS review_updated_at_utc,
        CAST(''captured_review_evidence'' AS VARCHAR(40)) AS evidence_layer
    FROM dbo.reviews AS r
    INNER JOIN dbo.data_sources AS ds ON ds.source_id = r.source_id
    INNER JOIN dbo.review_sku_mappings AS rsm
        ON rsm.review_id = r.review_id
       AND rsm.mapping_status = ''exact''
    INNER JOIN dbo.product_skus AS ps
        ON ps.product_sku_id = rsm.product_sku_id
    INNER JOIN dbo.products AS p ON p.product_id = ps.product_id
    INNER JOIN dbo.brands AS b ON b.brand_id = p.brand_id
    INNER JOIN dbo.product_categories AS pc ON pc.category_id = p.category_id
    LEFT JOIN dbo.review_analyses AS ra
        ON ra.review_id = r.review_id
       AND ra.is_current = 1
    OUTER APPLY
    (
        SELECT
            COUNT_BIG(*) AS theme_assignment_count,
            STRING_AGG(CAST(rt.term_code AS NVARCHAR(MAX)), N'' | '')
                WITHIN GROUP (ORDER BY rt.term_code) AS theme_codes,
            STRING_AGG(CAST(rt.term_name AS NVARCHAR(MAX)), N'' | '')
                WITHIN GROUP (ORDER BY rt.term_code) AS theme_names
        FROM dbo.review_term_assignments AS rta
        INNER JOIN dbo.review_taxonomy_terms AS rt
            ON rt.taxonomy_term_id = rta.taxonomy_term_id
        WHERE rta.review_id = r.review_id
          AND rta.is_current = 1
    ) AS themes
    WHERE JSON_VALUE(r.raw_metadata_json, ''$.evidence_origin'') IS NOT NULL;';

    /* Grain: one row per current review x theme assignment. */
    EXEC sys.sp_executesql N'
    CREATE OR ALTER VIEW dbo.vw_review_theme_facts
    AS
    SELECT
        rta.review_term_assignment_id,
        rta.review_id,
        JSON_VALUE(r.raw_metadata_json, ''$.dataset_review_id'') AS dataset_review_id,
        JSON_VALUE(r.raw_metadata_json, ''$.evidence_origin'') AS dataset_origin,
        JSON_VALUE(r.raw_metadata_json, ''$.panel_pair_id'') AS matched_pair_identity,
        rsm.product_sku_id,
        rsm.product_sku_id AS sku_id,
        ps.product_id,
        b.brand_id,
        b.brand_name AS brand,
        pc.category_id,
        pc.category_name AS category,
        ds.source_id,
        ds.source_name AS source_retailer,
        JSON_VALUE(r.raw_metadata_json, ''$.retailer'') AS retailer_label,
        JSON_VALUE(r.raw_metadata_json, ''$.original_source'') AS source_domain,
        rta.taxonomy_term_id,
        rt.term_code AS theme_code,
        rt.term_name AS theme_name,
        rt.term_group AS theme_group,
        rta.assignment_role,
        rta.theme_sentiment,
        rta.sentiment_score AS theme_sentiment_score,
        rta.confidence_score AS assignment_confidence,
        rta.evidence_excerpt,
        rta.classification_method,
        rta.review_analysis_id,
        ra.analysis_version,
        ra.provider_identifier AS analysis_provider,
        ra.model_identifier AS analysis_model,
        rta.classified_at AS classified_at_utc,
        CAST(''ai_or_rule_derived_theme'' AS VARCHAR(40)) AS evidence_layer
    FROM dbo.review_term_assignments AS rta
    INNER JOIN dbo.reviews AS r ON r.review_id = rta.review_id
    INNER JOIN dbo.review_taxonomy_terms AS rt
        ON rt.taxonomy_term_id = rta.taxonomy_term_id
    INNER JOIN dbo.review_sku_mappings AS rsm
        ON rsm.review_id = r.review_id
       AND rsm.mapping_status = ''exact''
    INNER JOIN dbo.product_skus AS ps
        ON ps.product_sku_id = rsm.product_sku_id
    INNER JOIN dbo.products AS p ON p.product_id = ps.product_id
    INNER JOIN dbo.brands AS b ON b.brand_id = p.brand_id
    INNER JOIN dbo.product_categories AS pc ON pc.category_id = p.category_id
    INNER JOIN dbo.data_sources AS ds ON ds.source_id = r.source_id
    LEFT JOIN dbo.review_analyses AS ra
        ON ra.review_analysis_id = rta.review_analysis_id
       AND ra.review_id = rta.review_id
    WHERE rta.is_current = 1
      AND JSON_VALUE(r.raw_metadata_json, ''$.evidence_origin'') IS NOT NULL;';

    /* Grain: one row per governed generic signal-evidence link. */
    EXEC sys.sp_executesql N'
    CREATE OR ALTER VIEW dbo.vw_intelligence_signal_evidence_facts
    AS
    SELECT
        ise.intelligence_signal_evidence_id,
        ise.intelligence_signal_id,
        s.signal_key,
        ise.evidence_type,
        CONCAT(
            ise.evidence_type, '':'',
            COALESCE(
                CONVERT(NVARCHAR(30), ise.review_id),
                CONVERT(NVARCHAR(30), ise.calculated_metric_id),
                CONVERT(NVARCHAR(30), ise.price_observation_id),
                CONVERT(NVARCHAR(30), ise.rating_review_observation_id),
                CONVERT(NVARCHAR(30), ise.product_specification_id)
            )
        ) AS evidence_key,
        ise.review_id,
        JSON_VALUE(r.raw_metadata_json, ''$.dataset_review_id'') AS dataset_review_id,
        ise.calculated_metric_id,
        cm.calculation_key,
        ise.price_observation_id,
        ise.rating_review_observation_id,
        ise.product_specification_id,
        ise.evidence_note,
        ise.relevance_score,
        ise.created_at AS evidence_link_created_at_utc
    FROM dbo.intelligence_signal_evidence AS ise
    INNER JOIN dbo.intelligence_signals AS s
        ON s.intelligence_signal_id = ise.intelligence_signal_id
    LEFT JOIN dbo.reviews AS r ON r.review_id = ise.review_id
    LEFT JOIN dbo.calculated_metrics AS cm
        ON cm.calculated_metric_id = ise.calculated_metric_id;';

    /* Grain: one row per governed intelligence signal. Stable key: signal ID/key. */
    EXEC sys.sp_executesql N'
    CREATE OR ALTER VIEW dbo.vw_intelligence_signals
    AS
    SELECT
        s.intelligence_signal_id,
        s.signal_key,
        s.generation_version AS analysis_version,
        s.generator_identifier,
        s.signal_type,
        JSON_VALUE(s.supporting_metadata_json, ''$.scope_type'') AS scope_type,
        JSON_VALUE(s.supporting_metadata_json, ''$.scope_reference'') AS scope_reference,
        CASE
            WHEN JSON_VALUE(s.supporting_metadata_json, ''$.scope_type'') = ''matched_product_pair''
            THEN JSON_VALUE(s.supporting_metadata_json, ''$.scope_reference'')
        END AS matched_pair_identity,
        scope.brand_id,
        b.brand_name AS brand,
        scope.category_id,
        pc.category_name AS category,
        scope.product_sku_id,
        scope.product_sku_id AS sku_id,
        ps.product_id,
        COALESCE(ps.model_number, p.model_number) AS canonical_model_number,
        ps.manufacturer_sku,
        s.signal_title AS title,
        s.signal_description AS factual_description,
        JSON_VALUE(s.supporting_metadata_json, ''$.evidence_status'') AS evidence_status,
        TRY_CONVERT(DECIMAL(5,4), JSON_VALUE(s.supporting_metadata_json, ''$.confidence''))
            AS confidence_score,
        TRY_CONVERT(BIGINT, JSON_VALUE(s.supporting_metadata_json, ''$.sample_size''))
            AS sample_size,
        TRY_CONVERT(BIGINT, JSON_VALUE(s.supporting_metadata_json, ''$.evidence_count''))
            AS governed_evidence_count,
        evidence.review_evidence_count,
        evidence.metric_evidence_count,
        evidence.total_evidence_link_count,
        evidence.latest_metric_calculated_at_utc,
        s.severity,
        s.priority,
        s.signal_status AS workflow_status,
        s.reviewed_at AS reviewed_at_utc,
        s.generated_at AS generated_at_utc,
        s.created_at AS signal_created_at_utc,
        s.updated_at AS signal_updated_at_utc,
        CAST(''ai_derived_intelligence_signal'' AS VARCHAR(40)) AS evidence_layer
    FROM dbo.intelligence_signals AS s
    OUTER APPLY
    (
        SELECT
            MAX(cm.brand_id) AS brand_id,
            MAX(cm.category_id) AS category_id,
            MAX(cm.product_sku_id) AS product_sku_id
        FROM dbo.intelligence_signal_evidence AS ise
        INNER JOIN dbo.calculated_metrics AS cm
            ON cm.calculated_metric_id = ise.calculated_metric_id
        WHERE ise.intelligence_signal_id = s.intelligence_signal_id
          AND ise.evidence_type = ''calculated_metric''
    ) AS scope
    OUTER APPLY
    (
        SELECT
            SUM(CASE WHEN ise.evidence_type = ''review'' THEN CONVERT(BIGINT, 1) ELSE 0 END)
                AS review_evidence_count,
            SUM(CASE WHEN ise.evidence_type = ''calculated_metric'' THEN CONVERT(BIGINT, 1) ELSE 0 END)
                AS metric_evidence_count,
            COUNT_BIG(*) AS total_evidence_link_count,
            MAX(cm.calculated_at) AS latest_metric_calculated_at_utc
        FROM dbo.intelligence_signal_evidence AS ise
        LEFT JOIN dbo.calculated_metrics AS cm
            ON cm.calculated_metric_id = ise.calculated_metric_id
        WHERE ise.intelligence_signal_id = s.intelligence_signal_id
    ) AS evidence
    LEFT JOIN dbo.brands AS b ON b.brand_id = scope.brand_id
    LEFT JOIN dbo.product_categories AS pc ON pc.category_id = scope.category_id
    LEFT JOIN dbo.product_skus AS ps ON ps.product_sku_id = scope.product_sku_id
    LEFT JOIN dbo.products AS p ON p.product_id = ps.product_id;';

    /* Grain: one row per governed matched pair (one Kidde SKU + one First Alert SKU). */
    EXEC sys.sp_executesql N'
    CREATE OR ALTER VIEW dbo.vw_competitive_product_pairs
    AS
    WITH PanelSubjects AS
    (
        SELECT DISTINCT
            JSON_VALUE(r.raw_metadata_json, ''$.panel_pair_id'') AS pair_identity,
            JSON_VALUE(r.raw_metadata_json, ''$.original_category'') AS original_category,
            JSON_VALUE(r.raw_metadata_json, ''$.panel_product_url'') AS panel_product_url,
            b.brand_name,
            p.product_id,
            rsm.product_sku_id,
            p.product_name,
            COALESCE(ps.model_number, p.model_number) AS model_number,
            ps.manufacturer_sku,
            pc.category_name
        FROM dbo.reviews AS r
        INNER JOIN dbo.review_sku_mappings AS rsm
            ON rsm.review_id = r.review_id
           AND rsm.mapping_status = ''exact''
        INNER JOIN dbo.product_skus AS ps
            ON ps.product_sku_id = rsm.product_sku_id
        INNER JOIN dbo.products AS p ON p.product_id = ps.product_id
        INNER JOIN dbo.brands AS b ON b.brand_id = p.brand_id
        INNER JOIN dbo.product_categories AS pc ON pc.category_id = p.category_id
        WHERE JSON_VALUE(r.raw_metadata_json, ''$.evidence_origin'') =
              ''preliminary_findings_2026-08-22''
          AND JSON_VALUE(r.raw_metadata_json, ''$.panel_pair_id'') IS NOT NULL
          AND b.brand_name IN (''Kidde'', ''First Alert'')
    ),
    PairSubjects AS
    (
        SELECT
            pair_identity,
            MAX(CASE WHEN brand_name = ''Kidde'' THEN category_name END) AS category,
            MAX(CASE WHEN brand_name = ''Kidde'' THEN product_id END) AS kidde_product_id,
            MAX(CASE WHEN brand_name = ''Kidde'' THEN product_sku_id END) AS kidde_sku_id,
            MAX(CASE WHEN brand_name = ''Kidde'' THEN product_name END) AS kidde_product_name,
            MAX(CASE WHEN brand_name = ''Kidde'' THEN model_number END) AS kidde_model_number,
            MAX(CASE WHEN brand_name = ''Kidde'' THEN manufacturer_sku END) AS kidde_manufacturer_sku,
            MAX(CASE WHEN brand_name = ''Kidde'' THEN panel_product_url END) AS kidde_panel_url,
            MAX(CASE WHEN brand_name = ''First Alert'' THEN product_id END) AS first_alert_product_id,
            MAX(CASE WHEN brand_name = ''First Alert'' THEN product_sku_id END) AS first_alert_sku_id,
            MAX(CASE WHEN brand_name = ''First Alert'' THEN product_name END) AS first_alert_product_name,
            MAX(CASE WHEN brand_name = ''First Alert'' THEN model_number END) AS first_alert_model_number,
            MAX(CASE WHEN brand_name = ''First Alert'' THEN manufacturer_sku END) AS first_alert_manufacturer_sku,
            MAX(CASE WHEN brand_name = ''First Alert'' THEN panel_product_url END) AS first_alert_panel_url
        FROM PanelSubjects
        GROUP BY pair_identity
        HAVING COUNT(DISTINCT CASE WHEN brand_name = ''Kidde'' THEN product_sku_id END) = 1
           AND COUNT(DISTINCT CASE WHEN brand_name = ''First Alert'' THEN product_sku_id END) = 1
    ),
    LatestSpecifications AS
    (
        SELECT
            pspec.product_id,
            sd.specification_name,
            pspec.spec_value,
            ROW_NUMBER() OVER
            (
                PARTITION BY pspec.product_id, sd.specification_name
                ORDER BY pspec.observed_at DESC, pspec.product_specification_id DESC
            ) AS observation_rank
        FROM dbo.product_specifications AS pspec
        INNER JOIN dbo.specification_definitions AS sd
            ON sd.specification_definition_id = pspec.specification_definition_id
        WHERE sd.specification_name IN
            (''power_source'', ''sensor'', ''sensors'', ''product_type'',
             ''interconnection'', ''voice_alert'', ''display'')
    ),
    ProductAttributes AS
    (
        SELECT
            product_id,
            MAX(CASE WHEN specification_name = ''power_source'' THEN spec_value END) AS power_source,
            COALESCE(
                MAX(CASE WHEN specification_name = ''sensors'' THEN spec_value END),
                MAX(CASE WHEN specification_name = ''sensor'' THEN spec_value END)
            ) AS sensor_technology,
            MAX(CASE WHEN specification_name = ''product_type'' THEN spec_value END) AS product_type,
            MAX(CASE WHEN specification_name = ''interconnection'' THEN spec_value END) AS interconnection,
            MAX(CASE WHEN specification_name = ''voice_alert'' THEN spec_value END) AS voice_alert,
            MAX(CASE WHEN specification_name = ''display'' THEN spec_value END) AS display
        FROM LatestSpecifications
        WHERE observation_rank = 1
        GROUP BY product_id
    ),
    PairMetrics AS
    (
        SELECT
            cm.scope_reference AS pair_identity,
            MAX(
                CASE WHEN CHARINDEX('':'', cm.calculation_key) > 1
                     THEN LEFT(cm.calculation_key, CHARINDEX('':'', cm.calculation_key) - 1)
                END
            ) AS analysis_version,
            MAX(CASE WHEN cm.metric_code = ''captured_review_count'' THEN cm.sample_size END)
                AS captured_review_sample_size,
            MAX(cm.calculated_at) AS latest_calculated_at_utc
        FROM dbo.calculated_metrics AS cm
        WHERE cm.scope_type = ''custom''
          AND JSON_VALUE(cm.calculation_metadata_json, ''$.logical_scope_type'') =
              ''matched_product_pair''
        GROUP BY cm.scope_reference
    ),
    PairSignals AS
    (
        SELECT
            JSON_VALUE(s.supporting_metadata_json, ''$.scope_reference'') AS pair_identity,
            MAX(JSON_VALUE(s.supporting_metadata_json, ''$.evidence_status'')) AS evidence_status,
            MAX(s.generation_version) AS analysis_version
        FROM dbo.intelligence_signals AS s
        WHERE JSON_VALUE(s.supporting_metadata_json, ''$.scope_type'') =
              ''matched_product_pair''
        GROUP BY JSON_VALUE(s.supporting_metadata_json, ''$.scope_reference'')
    )
    SELECT
        pair.pair_identity,
        pair.category,
        COALESCE(signal.analysis_version, metric.analysis_version) AS analysis_version,
        signal.evidence_status,
        metric.captured_review_sample_size,
        metric.latest_calculated_at_utc,
        pair.kidde_product_id,
        pair.kidde_sku_id,
        pair.kidde_product_name,
        pair.kidde_model_number,
        pair.kidde_manufacturer_sku,
        kidde_listing.listing_id AS kidde_listing_id,
        kidde_listing.source_retailer AS kidde_source_retailer,
        kidde_listing.product_url AS kidde_product_url,
        kidde_listing.current_price AS kidde_current_price,
        kidde_listing.currency_code AS kidde_currency_code,
        kidde_listing.current_aggregate_rating AS kidde_current_aggregate_rating,
        kidde_listing.current_retailer_aggregate_review_count
            AS kidde_retailer_aggregate_review_count,
        kidde_listing.price_evidence_type AS kidde_price_evidence_type,
        kidde_listing.aggregate_rating_evidence_type
            AS kidde_aggregate_rating_evidence_type,
        kidde_listing.retailer_review_count_evidence_type
            AS kidde_retailer_review_count_evidence_type,
        kidde_listing.latest_price_observed_at_utc AS kidde_price_observed_at_utc,
        kidde_listing.latest_rating_review_observed_at_utc
            AS kidde_rating_review_observed_at_utc,
        kidde_attr.power_source AS kidde_power_source,
        kidde_attr.sensor_technology AS kidde_sensor_technology,
        kidde_attr.product_type AS kidde_product_type,
        kidde_attr.interconnection AS kidde_interconnection,
        kidde_attr.voice_alert AS kidde_voice_alert,
        kidde_attr.display AS kidde_display,
        pair.first_alert_product_id,
        pair.first_alert_sku_id,
        pair.first_alert_product_name,
        pair.first_alert_model_number,
        pair.first_alert_manufacturer_sku,
        fa_listing.listing_id AS first_alert_listing_id,
        fa_listing.source_retailer AS first_alert_source_retailer,
        fa_listing.product_url AS first_alert_product_url,
        fa_listing.current_price AS first_alert_current_price,
        fa_listing.currency_code AS first_alert_currency_code,
        fa_listing.current_aggregate_rating AS first_alert_current_aggregate_rating,
        fa_listing.current_retailer_aggregate_review_count
            AS first_alert_retailer_aggregate_review_count,
        fa_listing.price_evidence_type AS first_alert_price_evidence_type,
        fa_listing.aggregate_rating_evidence_type
            AS first_alert_aggregate_rating_evidence_type,
        fa_listing.retailer_review_count_evidence_type
            AS first_alert_retailer_review_count_evidence_type,
        fa_listing.latest_price_observed_at_utc AS first_alert_price_observed_at_utc,
        fa_listing.latest_rating_review_observed_at_utc
            AS first_alert_rating_review_observed_at_utc,
        fa_attr.power_source AS first_alert_power_source,
        fa_attr.sensor_technology AS first_alert_sensor_technology,
        fa_attr.product_type AS first_alert_product_type,
        fa_attr.interconnection AS first_alert_interconnection,
        fa_attr.voice_alert AS first_alert_voice_alert,
        fa_attr.display AS first_alert_display,
        CASE
            WHEN kidde_listing.current_price IS NOT NULL
             AND fa_listing.current_price IS NOT NULL
             AND kidde_listing.currency_code = fa_listing.currency_code
            THEN kidde_listing.current_price - fa_listing.current_price
        END AS price_difference_kidde_minus_first_alert,
        CASE
            WHEN kidde_listing.current_aggregate_rating IS NOT NULL
             AND fa_listing.current_aggregate_rating IS NOT NULL
            THEN kidde_listing.current_aggregate_rating
                 - fa_listing.current_aggregate_rating
        END AS aggregate_rating_difference_kidde_minus_first_alert
    FROM PairSubjects AS pair
    OUTER APPLY
    (
        SELECT TOP (1)
            listing.listing_id,
            listing.source_retailer,
            listing.product_url,
            listing.current_price,
            listing.currency_code,
            listing.price_evidence_type,
            listing.current_aggregate_rating,
            listing.current_retailer_aggregate_review_count,
            listing.aggregate_rating_evidence_type,
            listing.retailer_review_count_evidence_type,
            listing.latest_price_observed_at_utc,
            listing.latest_rating_review_observed_at_utc
        FROM dbo.vw_product_listing_current AS listing
        WHERE listing.product_id = pair.kidde_product_id
          AND listing.product_sku_id = pair.kidde_sku_id
          AND listing.product_url = pair.kidde_panel_url
        ORDER BY listing.listing_id
    ) AS kidde_listing
    OUTER APPLY
    (
        SELECT TOP (1)
            listing.listing_id,
            listing.source_retailer,
            listing.product_url,
            listing.current_price,
            listing.currency_code,
            listing.price_evidence_type,
            listing.current_aggregate_rating,
            listing.current_retailer_aggregate_review_count,
            listing.aggregate_rating_evidence_type,
            listing.retailer_review_count_evidence_type,
            listing.latest_price_observed_at_utc,
            listing.latest_rating_review_observed_at_utc
        FROM dbo.vw_product_listing_current AS listing
        WHERE listing.product_id = pair.first_alert_product_id
          AND listing.product_sku_id = pair.first_alert_sku_id
          AND listing.product_url = pair.first_alert_panel_url
        ORDER BY listing.listing_id
    ) AS fa_listing
    LEFT JOIN ProductAttributes AS kidde_attr
        ON kidde_attr.product_id = pair.kidde_product_id
    LEFT JOIN ProductAttributes AS fa_attr
        ON fa_attr.product_id = pair.first_alert_product_id
    LEFT JOIN PairMetrics AS metric ON metric.pair_identity = pair.pair_identity
    LEFT JOIN PairSignals AS signal ON signal.pair_identity = pair.pair_identity;';

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;
