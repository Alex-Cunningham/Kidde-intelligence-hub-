/* Additive V2 rating-first serving views. Review date means source posted/submitted date. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
IF OBJECT_ID(N'dbo.product_models',N'U') IS NULL THROW 50112,'Migration 012 requires migration 011.',1;
BEGIN TRY
 BEGIN TRANSACTION;
 EXEC sys.sp_executesql N'CREATE OR ALTER VIEW dbo.vw_v2_review_explorer AS
SELECT r.review_id, r.review_id AS review_key, r.review_date AS review_posted_date,
 r.collected_at AS collected_at_utc, r.external_review_id, r.source_id, COALESCE(rra.retailer_source_id,r.source_id) AS retailer_source_id,
 COALESCE(rds.source_name,ds.source_name) AS retailer,
 ds.source_type, r.listing_id, pl.source_product_id AS retailer_item_id_from_listing,
 r.source_product_reference, r.review_url, pl.listing_url, r.collection_run_id,
 r.star_rating AS rating, r.rating_scale, r.rating_evidence_type,
 r.review_title, r.review_text, r.is_verified_purchase, r.is_incentivized,
 r.helpful_vote_count, r.raw_metadata_json,
 COALESCE(exact_map.mapping_status, fallback_map.mapping_status, ''unmapped'') AS mapping_status,
 exact_map.product_sku_id, ps.manufacturer_sku, ps.model_number AS sku_model_number,
 p.product_id, p.brand_id, b.brand_name AS brand, p.category_id, pc.category_name AS product_class,
 m.model_id, m.model_number, m.display_name AS model_display_name,
 pf.product_family_id, pf.family_name AS product_family,
 g.generation_id, g.generation_name, g.generation_status,
 rs.retailer_sku_id, rs.retailer_sku, rs.retailer_item_id, rs.market_code,
 CASE WHEN exact_map.review_id IS NOT NULL THEN ''exact_model_or_product'' ELSE ''product_only_or_unmapped'' END AS identity_coverage
FROM dbo.reviews r
JOIN dbo.data_sources ds ON ds.source_id=r.source_id
LEFT JOIN dbo.review_retailer_attributions rra ON rra.review_id=r.review_id AND rra.mapping_status=''approved''
LEFT JOIN dbo.data_sources rds ON rds.source_id=rra.retailer_source_id
LEFT JOIN dbo.product_listings pl ON pl.listing_id=r.listing_id
LEFT JOIN dbo.review_sku_mappings exact_map ON exact_map.review_id=r.review_id AND exact_map.mapping_status=''exact''
OUTER APPLY (SELECT TOP(1) x.mapping_status FROM dbo.review_sku_mappings x WHERE x.review_id=r.review_id
 ORDER BY CASE x.mapping_status WHEN ''rejected_cross_variant'' THEN 0 WHEN ''pooled_variant_ambiguous'' THEN 1 WHEN ''candidate'' THEN 2 ELSE 3 END,x.review_sku_mapping_id) fallback_map
LEFT JOIN dbo.product_skus ps ON ps.product_sku_id=exact_map.product_sku_id
LEFT JOIN dbo.products p ON p.product_id=COALESCE(ps.product_id,pl.product_id)
LEFT JOIN dbo.brands b ON b.brand_id=p.brand_id
LEFT JOIN dbo.product_categories pc ON pc.category_id=p.category_id
LEFT JOIN dbo.product_model_sku_memberships msm ON msm.product_sku_id=ps.product_sku_id AND msm.mapping_status=''approved''
LEFT JOIN dbo.product_models m ON m.model_id=msm.model_id AND m.governance_status=''approved'' AND m.brand_id=p.brand_id AND m.category_id=p.category_id
LEFT JOIN dbo.product_families pf ON pf.product_family_id=m.product_family_id
LEFT JOIN dbo.product_generation_memberships gm ON gm.model_id=m.model_id AND gm.mapping_status=''approved''
LEFT JOIN dbo.product_generations g ON g.generation_id=gm.generation_id AND g.governance_status=''approved'' AND g.brand_id=m.brand_id AND g.category_id=m.category_id
LEFT JOIN dbo.retailer_skus rs ON rs.listing_id=r.listing_id AND rs.source_id=COALESCE(rra.retailer_source_id,r.source_id) AND rs.governance_status=''approved''
 AND (m.model_id IS NULL OR EXISTS (SELECT 1 FROM dbo.retailer_sku_model_mappings rmm WHERE rmm.retailer_sku_id=rs.retailer_sku_id AND rmm.model_id=m.model_id AND rmm.mapping_status=''approved''))';

 EXEC sys.sp_executesql N'CREATE OR ALTER VIEW dbo.vw_v2_review_performance AS
SELECT e.review_id,e.review_posted_date,e.collected_at_utc,e.source_id,e.retailer_source_id,e.retailer,e.listing_id,
 e.product_id,e.brand_id,e.brand,e.category_id,e.product_class,e.product_family_id,e.product_family,
 e.generation_id,e.generation_name,e.generation_status,e.model_id,e.model_number,e.model_display_name,
 e.product_sku_id,e.retailer_sku_id,e.retailer_sku,e.market_code,e.mapping_status,
 e.rating,e.rating_scale,e.rating_evidence_type,
 CAST(1 AS BIGINT) AS review_count,
 CASE WHEN e.rating_evidence_type=''source_observed'' AND e.rating_scale=5 AND e.rating IN (1,2,3,4,5) THEN 1 ELSE 0 END AS rated_review_count,
 CASE WHEN e.rating_evidence_type=''source_observed'' AND e.rating_scale=5 AND e.rating IN (1,2,3,4,5) THEN CONVERT(INT,e.rating) END AS rating_star
FROM dbo.vw_v2_review_explorer e';

 EXEC sys.sp_executesql N'CREATE OR ALTER VIEW dbo.vw_v2_rating_distribution AS
SELECT p.review_posted_date,p.source_id,p.retailer_source_id,p.retailer,p.brand_id,p.brand,p.category_id,p.product_class,
 p.generation_id,p.model_id,p.retailer_sku_id,p.rating_star,
 COUNT_BIG(*) AS star_review_count,
 SUM(COUNT_BIG(*)) OVER(PARTITION BY p.review_posted_date,p.source_id,p.retailer_source_id,p.brand_id,p.category_id,p.generation_id,p.model_id,p.retailer_sku_id) AS rated_review_count,
 CONVERT(DECIMAL(9,4),100.0*COUNT_BIG(*)/NULLIF(SUM(COUNT_BIG(*)) OVER(PARTITION BY p.review_posted_date,p.source_id,p.retailer_source_id,p.brand_id,p.category_id,p.generation_id,p.model_id,p.retailer_sku_id),0)) AS star_percentage
FROM dbo.vw_v2_review_performance p
WHERE p.rating_star IS NOT NULL
GROUP BY p.review_posted_date,p.source_id,p.retailer_source_id,p.retailer,p.brand_id,p.brand,p.category_id,p.product_class,p.generation_id,p.model_id,p.retailer_sku_id,p.rating_star';

 EXEC sys.sp_executesql N'CREATE OR ALTER VIEW dbo.vw_v2_review_trend AS
SELECT p.review_posted_date,p.source_id,p.retailer_source_id,p.retailer,p.brand_id,p.brand,p.category_id,p.product_class,
 p.generation_id,p.model_id,p.retailer_sku_id,
 COUNT_BIG(*) AS review_count, SUM(CONVERT(BIGINT,p.rated_review_count)) AS rated_review_count,
 CONVERT(DECIMAL(9,4),SUM(CASE WHEN p.rating_star IS NOT NULL THEN CONVERT(DECIMAL(19,4),p.rating_star) END)/NULLIF(SUM(CONVERT(DECIMAL(19,4),p.rated_review_count)),0)) AS average_rating,
 SUM(CASE WHEN p.rating_star=1 THEN CONVERT(BIGINT,1) ELSE CONVERT(BIGINT,0) END) AS one_star_count,
 SUM(CASE WHEN p.rating_star=2 THEN CONVERT(BIGINT,1) ELSE CONVERT(BIGINT,0) END) AS two_star_count,
 SUM(CASE WHEN p.rating_star=3 THEN CONVERT(BIGINT,1) ELSE CONVERT(BIGINT,0) END) AS three_star_count,
 SUM(CASE WHEN p.rating_star=4 THEN CONVERT(BIGINT,1) ELSE CONVERT(BIGINT,0) END) AS four_star_count,
 SUM(CASE WHEN p.rating_star=5 THEN CONVERT(BIGINT,1) ELSE CONVERT(BIGINT,0) END) AS five_star_count,
 SUM(CASE WHEN p.rating_star IN (1,2) THEN CONVERT(BIGINT,1) ELSE CONVERT(BIGINT,0) END) AS one_two_star_count,
 SUM(CASE WHEN p.rating_star IN (4,5) THEN CONVERT(BIGINT,1) ELSE CONVERT(BIGINT,0) END) AS four_five_star_count,
 CONVERT(DECIMAL(9,4),100.0*SUM(CASE WHEN p.rating_star=1 THEN 1 ELSE 0 END)/NULLIF(SUM(p.rated_review_count),0)) AS one_star_percentage,
 CONVERT(DECIMAL(9,4),100.0*SUM(CASE WHEN p.rating_star=2 THEN 1 ELSE 0 END)/NULLIF(SUM(p.rated_review_count),0)) AS two_star_percentage,
 CONVERT(DECIMAL(9,4),100.0*SUM(CASE WHEN p.rating_star=3 THEN 1 ELSE 0 END)/NULLIF(SUM(p.rated_review_count),0)) AS three_star_percentage,
 CONVERT(DECIMAL(9,4),100.0*SUM(CASE WHEN p.rating_star=4 THEN 1 ELSE 0 END)/NULLIF(SUM(p.rated_review_count),0)) AS four_star_percentage,
 CONVERT(DECIMAL(9,4),100.0*SUM(CASE WHEN p.rating_star=5 THEN 1 ELSE 0 END)/NULLIF(SUM(p.rated_review_count),0)) AS five_star_percentage,
 CONVERT(DECIMAL(9,4),100.0*SUM(CASE WHEN p.rating_star IN (1,2) THEN 1 ELSE 0 END)/NULLIF(SUM(p.rated_review_count),0)) AS one_two_star_percentage,
 CONVERT(DECIMAL(9,4),100.0*SUM(CASE WHEN p.rating_star IN (4,5) THEN 1 ELSE 0 END)/NULLIF(SUM(p.rated_review_count),0)) AS four_five_star_percentage
FROM dbo.vw_v2_review_performance p
GROUP BY p.review_posted_date,p.source_id,p.retailer_source_id,p.retailer,p.brand_id,p.brand,p.category_id,p.product_class,p.generation_id,p.model_id,p.retailer_sku_id';

 EXEC sys.sp_executesql N'CREATE OR ALTER VIEW dbo.vw_v2_product_model_hierarchy AS
SELECT m.model_id,m.model_key,m.model_number,m.display_name,m.brand_id,b.brand_name AS brand,
 m.category_id,pc.category_name AS product_class,m.product_family_id,pf.family_name AS product_family,
 m.lifecycle_status,m.governance_status,m.effective_from,m.effective_to,
 g.generation_id,g.generation_name,g.generation_status,g.generation_ordinal
FROM dbo.product_models m JOIN dbo.brands b ON b.brand_id=m.brand_id
JOIN dbo.product_categories pc ON pc.category_id=m.category_id
LEFT JOIN dbo.product_families pf ON pf.product_family_id=m.product_family_id
LEFT JOIN dbo.product_generation_memberships gm ON gm.model_id=m.model_id AND gm.mapping_status=''approved''
LEFT JOIN dbo.product_generations g ON g.generation_id=gm.generation_id AND g.governance_status=''approved'' AND g.brand_id=m.brand_id AND g.category_id=m.category_id';

 EXEC sys.sp_executesql N'CREATE OR ALTER VIEW dbo.vw_v2_retailer_sku_hierarchy AS
SELECT rs.retailer_sku_id,rs.source_id,ds.source_name AS retailer,rs.market_code,
 rs.retailer_sku,rs.retailer_item_id,rs.manufacturer_sku,rs.pack_configuration,
 rs.listing_id,pl.listing_url,rs.lifecycle_status,rs.governance_status,
 rsm.model_id,m.model_key,m.model_number,m.brand_id,m.category_id,rsm.product_sku_id,
 rsm.mapping_status AS model_mapping_status
FROM dbo.retailer_skus rs JOIN dbo.data_sources ds ON ds.source_id=rs.source_id
LEFT JOIN dbo.product_listings pl ON pl.listing_id=rs.listing_id
LEFT JOIN dbo.retailer_sku_model_mappings rsm ON rsm.retailer_sku_id=rs.retailer_sku_id AND rsm.mapping_status=''approved''
LEFT JOIN dbo.product_models m ON m.model_id=rsm.model_id AND m.governance_status=''approved''';

 EXEC sys.sp_executesql N'CREATE OR ALTER VIEW dbo.vw_v2_generation_comparison AS
SELECT p.review_id,p.review_posted_date,p.source_id,p.retailer_source_id,p.brand_id,p.category_id,p.model_id,p.generation_id,
 rel.model_relationship_id,rel.source_model_id AS current_model_id,rel.target_model_id AS previous_model_id,
 CASE WHEN p.model_id=rel.source_model_id THEN ''current'' ELSE ''previous'' END AS comparison_side,
 p.rating_star,p.rated_review_count,p.retailer_sku_id
FROM dbo.vw_v2_review_performance p
JOIN dbo.product_model_relationships rel ON rel.governance_status=''approved'' AND rel.relationship_type=''predecessor''
 AND p.model_id IN (rel.source_model_id,rel.target_model_id)
JOIN dbo.product_models current_model ON current_model.model_id=rel.source_model_id AND current_model.governance_status=''approved''
JOIN dbo.product_models previous_model ON previous_model.model_id=rel.target_model_id AND previous_model.governance_status=''approved''
 AND previous_model.brand_id=current_model.brand_id AND previous_model.category_id=current_model.category_id
WHERE p.generation_id IS NOT NULL AND ((p.model_id=rel.source_model_id AND p.generation_status=''current'')
 OR (p.model_id=rel.target_model_id AND p.generation_status=''previous''))';

 EXEC sys.sp_executesql N'CREATE OR ALTER VIEW dbo.vw_v2_competitive_comparison AS
SELECT p.review_id,p.review_posted_date,p.source_id,p.retailer_source_id,p.retailer,p.brand_id,p.brand,p.category_id,
 p.model_id,p.generation_id,p.retailer_sku_id,p.rating_star,p.rated_review_count,
 cg.comparable_group_id,cg.group_key,cg.group_name,cg.feature_tier,cg.generation_class,cg.market_code
FROM dbo.vw_v2_review_performance p
JOIN dbo.comparable_group_models cgm ON cgm.model_id=p.model_id AND cgm.membership_status=''approved''
JOIN dbo.comparable_product_groups cg ON cg.comparable_group_id=cgm.comparable_group_id AND cg.governance_status=''approved''
 AND cg.category_id=p.category_id AND (cg.source_id IS NULL OR cg.source_id=p.retailer_source_id)
 AND (cg.market_code IS NULL OR cg.market_code=p.market_code)
 AND (cg.effective_from IS NULL OR p.review_posted_date>=cg.effective_from)
 AND (cg.effective_to IS NULL OR p.review_posted_date<=cg.effective_to)
WHERE p.model_id IS NOT NULL';

 COMMIT TRANSACTION;
END TRY
BEGIN CATCH
 IF XACT_STATE()<>0 ROLLBACK TRANSACTION;
 THROW;
END CATCH;
